"""License check: lists the license of every dependency and fails on one that isn't allowed.
No AI involved. Set the repository variable LICENSE_CHECK_OFF to true to stop it.
"""

import argparse
import importlib.metadata
import json
import os
import sys
from pathlib import Path

ALLOWED = {"MIT", "BSD-2-Clause", "BSD-3-Clause", "Apache-2.0", "ISC", "PSF-2.0", "MPL-2.0"}

ALIASES = {
    "apache 2.0": "Apache-2.0",
    "apache license 2.0": "Apache-2.0",
    "apache software license": "Apache-2.0",
    "mit license": "MIT",
    "isc license (iscl)": "ISC",
    "python software foundation license": "PSF-2.0",
}


def is_allowed(expression, allowed=ALLOWED):
    """Checks compound license expressions like 'MIT OR Apache-2.0' or 'MIT AND ISC'."""
    allowed_lower = {item.lower() for item in allowed}
    expr_lower = expression.lower()

    for choice in expr_lower.split(" or "):
        parts = [
            (ALIASES.get(p) or p).lower()
            for part in choice.split(" and ")
            if (p := part.strip())
        ]
        if all(part in allowed_lower for part in parts):
            return True

    return False


def license_from_metadata(meta):
    """Extracts a clean license name from package metadata dict."""
    expr = meta.get("expression")
    if expr and expr.strip():
        return expr.strip()

    lic = meta.get("license")
    if lic and lic.strip() and lic.strip().lower() != "unknown" and len(lic.strip()) < 100:
        return ALIASES.get(lic.strip().lower(), lic.strip())

    prefix = "License :: OSI Approved :: "
    for classifier in meta.get("classifiers") or []:
        if classifier.startswith(prefix):
            name = classifier[len(prefix):].strip()
            mapped = ALIASES.get(name.lower())
            if mapped is not None:
                return mapped

    return None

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
    for dist in dists:
        name = dist.metadata["Name"]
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
