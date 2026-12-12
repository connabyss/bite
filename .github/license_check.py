"""License check: lists the license of every dependency and fails on one that isn't allowed.
No AI involved. Set the repository variable LICENSE_CHECK_OFF to true to stop it.
It checks the packages installed where it runs (in CI: Ubuntu, Python 3.13). Built by mohamednabel91 (bite PR 455).
"""

import argparse
import importlib.metadata
import json
import os
import re
import sys
from pathlib import Path

ALLOWED = {"MIT", "BSD", "BSD-2-Clause", "BSD-3-Clause", "Apache-2.0", "ISC", "PSF-2.0", "MPL-2.0"}

ALIASES = {
    "apache 2": "Apache-2.0",
    "apache-2": "Apache-2.0",
    "apache 2.0": "Apache-2.0",
    "apache 2.0 license": "Apache-2.0",
    "apache license 2.0": "Apache-2.0",
    "apache license version 2.0": "Apache-2.0",
    "apache license, version 2.0": "Apache-2.0",
    "apache software license": "Apache-2.0",
    "mit license": "MIT",
    "the mit license": "MIT",
    "the mit license (mit)": "MIT",
    "bsd license": "BSD",
    "bsd 2-clause": "BSD-2-Clause",
    "bsd 2-clause license": "BSD-2-Clause",
    "2-clause bsd license": "BSD-2-Clause",
    "bsd 3-clause": "BSD-3-Clause",
    "bsd 3-clause license": "BSD-3-Clause",
    "3-clause bsd license": "BSD-3-Clause",
    "new bsd": "BSD-3-Clause",
    "new bsd license": "BSD-3-Clause",
    "isc license (iscl)": "ISC",
    "mozilla public license 2.0 (mpl 2.0)": "MPL-2.0",
    "mpl 2.0": "MPL-2.0",
    "psf": "PSF-2.0",
    "psf license": "PSF-2.0",
    "python software foundation license": "PSF-2.0",
}


# Only the start of a license text says which license it is: the MPL's own text mentions the GPL further down.
TEXT_START = 500
GNU_LICENSE = re.compile(r"GNU (?:Affero |Lesser |Library )?General Public License", re.IGNORECASE)


TOKEN = re.compile(r"\(|\)|[^\s()]+")


class Malformed(ValueError):
    """An expression with an empty side ("MIT OR ") or unmatched parentheses: never allowed."""


def parse(expression):
    """'(MIT OR ISC) AND BSD-3-Clause' -> ("and", [("or", ["MIT", "ISC"]), "BSD-3-Clause"]). Parentheses are their
    own tokens, so "(MIT)OR(Apache-2.0)" parses too. A name can be several words ("Apache Software License")."""
    tokens = TOKEN.findall(expression or "")
    at = 0

    def peek():
        return tokens[at] if at < len(tokens) else None

    def word(t):
        return t is not None and t not in ("(", ")") and t.lower() not in ("and", "or")

    def factor():
        nonlocal at
        if peek() == "(":
            at += 1
            inner = either()
            if peek() != ")":
                raise Malformed("a ( with no )")
            at += 1
            return inner
        name = []
        while word(peek()):
            name.append(peek())
            at += 1
        if not name:
            raise Malformed("an empty side")
        return " ".join(name)

    def joined(op, part):
        nonlocal at
        items = [part()]
        while peek() is not None and peek().lower() == op:
            at += 1
            items.append(part())
        return items[0] if len(items) == 1 else (op, items)

    def both():
        return joined("and", factor)

    def either():
        return joined("or", both)

    tree = either()
    if at != len(tokens):
        raise Malformed("something left over")
    return tree


def is_allowed(expression, allowed=ALLOWED):
    """Checks compound license expressions like 'MIT OR Apache-2.0' or '(MIT OR ISC) AND BSD-3-Clause'. A malformed
    one ("MIT OR ", "OR MIT", unmatched parentheses) is never allowed."""
    sources = getattr(expression, "sources", None)
    if sources is not None:  # several sources (License field, classifiers): each judged alone, every one must pass
        return bool(sources) and all(source_allowed(kind, text, allowed) for kind, text in sources)
    # a known name that carries its own parentheses ("ISC License (ISCL)") becomes its short id before parsing,
    # only where it stands as a whole word: "ORISC License (ISCL)" is not that name
    for alias in sorted((k for k in ALIASES if "(" in k), key=len, reverse=True):
        expression = re.sub(r"(?<![^\s(])" + re.escape(alias).replace(r"\ ", r"\s+"), f" {ALIASES[alias]} ",
                            expression or "", flags=re.IGNORECASE)
    try:
        tree = parse(expression)
    except Malformed:
        return False
    names = {item.lower() for item in allowed}

    def ok(node):
        if isinstance(node, str):
            return ALIASES.get(node.lower(), node).lower() in names
        op, items = node
        return any(map(ok, items)) if op == "or" else all(map(ok, items))
    return ok(tree)


class Licenses(str):
    """What a package says about its license, shown as one line, but judged source by source (.sources:
    [("expression" or "name", text)]), so text from one source can never borrow another's parentheses or operators
    (CodeRabbit on PR 456)."""

    def __new__(cls, shown, sources):
        made = super().__new__(cls, shown)
        made.sources = sources
        return made


def source_allowed(kind, text, allowed=ALLOWED):
    """A classifier is a plain name (alias lookup only); a License field or License-Expression is parsed alone."""
    if kind == "name":
        return ALIASES.get(text.lower(), text).lower() in {item.lower() for item in allowed}
    whole = ALIASES.get(text.strip().lower())
    return is_allowed(whole or text, allowed)


def license_from_metadata(meta):
    """Extracts a clean license name from package metadata dict."""
    expr = meta.get("expression")
    if expr and expr.strip():
        return expr.strip()

    lic = meta.get("license")
    names = []
    for classifier in meta.get("classifiers") or []:
        if classifier.startswith("License :: "):
            name = classifier.split(" :: ")[-1].strip()
            name = ALIASES.get(name.lower(), name)
            if name != "OSI Approved" and name not in names:
                names.append(name)

    if lic and lic.strip() and lic.strip().lower() != "unknown" and len(lic.strip()) < 100:
        short = ALIASES.get(lic.strip().lower(), lic.strip())
        # a short License field never hides a classifier that says something else: each must be allowed on its own
        others = [n for n in names if n.lower() != short.lower()]
        if not others:
            return short
        return Licenses("; ".join([short] + others), [("expression", short)] + [("name", n) for n in others])

    # A whole GNU license text wins over the classifiers, or an MIT classifier would hide it.
    gnu = GNU_LICENSE.search(" ".join((lic or "").split())[:TEXT_START])
    if gnu:
        return gnu.group()

    # Several classifiers don't say "and" or "or", so every one of them must be allowed, each as a plain name.
    if not names:
        return None
    return Licenses(" AND ".join(names), [("name", n) for n in names])


def judge(found, allowed=ALLOWED):
    """found is a dict like {"requests": "Apache-2.0"}. Returns (bad, unknown)."""
    bad = []
    unknown = []

    for pkg, lic in found.items():
        if not lic:
            unknown.append(pkg)
        elif not is_allowed(lic, allowed):
            bad.append(pkg)

    return bad, unknown


def installed_licenses(dists=None):
    """Returns a dict mapping installed package names to their license (or None)."""
    if dists is None:
        dists = importlib.metadata.distributions()

    result = {}
    for number, dist in enumerate(dists, 1):
        name = dist.metadata.get("Name") or f"package {number} (no name)"
        meta = {
            "expression": dist.metadata.get("License-Expression"),
            "license": dist.metadata.get("License"),
            "classifiers": dist.metadata.get_all("Classifier") or [],
        }
        result[name] = license_from_metadata(meta)

    return result


def exit_code(bad, unknown):
    """Returns 1 if any disallowed license is found, otherwise 0."""
    return 1 if bad else 0


def build_report(found, bad, unknown):
    """Builds a plain-English summary report of the license check."""
    if not bad and not unknown:
        return f"Checked {len(found)} dependencies; all licenses are allowed."

    lines = []
    if bad:
        items = ", ".join(f"{pkg} ({found[pkg]})" for pkg in bad)
        lines.append(f"Disallowed licenses: {items}.")
        lines.append("Fix: replace the package or ask a maintainer to add the license to the allowed list.")

    if unknown:
        items = ", ".join(unknown)
        lines.append(f"Could not read a license for: {items}. Please check them by hand.")

    return "\n".join(lines)


def badge_data(found, bad, unknown):
    """Builds a Shields.io endpoint dict summarizing detected licenses."""
    unique_licenses = sorted({lic for lic in found.values() if lic})
    message = ", ".join(unique_licenses) if unique_licenses else "none"

    if bad:
        color = "red"
    elif unknown:
        color = "yellow"
    else:
        color = "green"

    return {
        "schemaVersion": 1,
        "label": "licenses",
        "message": message,
        "color": color,
    }


def write_badge(path, data):
    """Writes the badge dictionary as formatted UTF-8 JSON to the given path."""
    Path(path).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def main(argv=None):
    """Runs the license check CLI and returns an exit code."""
    parser = argparse.ArgumentParser(description="Check dependency licenses.")
    parser.add_argument("--badge", metavar="PATH", help="Write Shields.io badge JSON to PATH")
    args = parser.parse_args(argv)

    if os.environ.get("LICENSE_CHECK_OFF", "").strip().lower() == "true":
        print("LICENSE_CHECK_OFF is true: doing nothing.")
        if args.badge and Path(args.badge).exists():
            Path(args.badge).unlink()  # no scan, no badge: an old file would vouch for a scan that didn't run
        return 0

    found = installed_licenses()
    bad, unknown = judge(found)

    print(build_report(found, bad, unknown))

    if args.badge:
        write_badge(args.badge, badge_data(found, bad, unknown))

    return exit_code(bad, unknown)


if __name__ == "__main__":
    sys.exit(main())
