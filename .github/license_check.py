"""License check: lists the license of every dependency and fails on one that isn't allowed.
No AI involved. Set the repository variable LICENSE_CHECK_OFF to true to stop it.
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


def split_outside_parens(expression, word):
    """Splits on a word like 'or', but leaves anything inside parentheses in one piece."""
    parts = [[]]
    depth = 0
    for token in expression.split():
        if depth == 0 and token.lower() == word:
            parts.append([])
        else:
            parts[-1].append(token)
            depth += token.count("(") - token.count(")")

    return [" ".join(part) for part in parts]


def is_allowed(expression, allowed=ALLOWED):
    """Checks compound license expressions like 'MIT OR Apache-2.0' or '(MIT OR ISC) AND BSD-3-Clause'."""
    choices = split_outside_parens(expression, "or")
    if len(choices) > 1:
        return any(is_allowed(choice, allowed) for choice in choices)

    parts = split_outside_parens(expression, "and")
    if len(parts) > 1:
        return all(is_allowed(part, allowed) for part in parts)

    name = parts[0]
    if name.startswith("(") and name.endswith(")"):
        return is_allowed(name[1:-1], allowed)

    return ALIASES.get(name.lower(), name).lower() in {item.lower() for item in allowed}


def license_from_metadata(meta):
    """Extracts a clean license name from package metadata dict."""
    expr = meta.get("expression")
    if expr and expr.strip():
        return expr.strip()

    lic = meta.get("license")
    if lic and lic.strip() and lic.strip().lower() != "unknown" and len(lic.strip()) < 100:
        return ALIASES.get(lic.strip().lower(), lic.strip())

    # A whole GNU license text wins over the classifiers, or an MIT classifier would hide it.
    gnu = GNU_LICENSE.search(" ".join((lic or "").split())[:TEXT_START])
    if gnu:
        return gnu.group()

    names = []
    for classifier in meta.get("classifiers") or []:
        if classifier.startswith("License :: "):
            name = classifier.split(" :: ")[-1].strip()
            name = ALIASES.get(name.lower(), name)
            if name != "OSI Approved" and name not in names:
                names.append(name)

    # Several classifiers don't say "and" or "or", so every one of them must be allowed.
    return " AND ".join(names) or None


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
    if os.environ.get("LICENSE_CHECK_OFF", "").strip().lower() == "true":
        print("LICENSE_CHECK_OFF is true: doing nothing.")
        return 0

    parser = argparse.ArgumentParser(description="Check dependency licenses.")
    parser.add_argument("--badge", metavar="PATH", help="Write Shields.io badge JSON to PATH")
    args = parser.parse_args(argv)

    found = installed_licenses()
    bad, unknown = judge(found)

    print(build_report(found, bad, unknown))

    if args.badge:
        write_badge(args.badge, badge_data(found, bad, unknown))

    return exit_code(bad, unknown)


if __name__ == "__main__":
    sys.exit(main())
