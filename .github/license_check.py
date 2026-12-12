"""License check: lists the license of every dependency and fails on one that isn't allowed.
No AI involved. Set the repository variable LICENSE_CHECK_OFF to true to stop it.
"""

import importlib.metadata

ALLOWED = {"MIT", "BSD-2-Clause", "BSD-3-Clause", "Apache-2.0", "ISC", "PSF-2.0"}

CLASSIFIER_MAP = {"MIT License": "MIT", "Apache Software License": "Apache-2.0", "ISC License (ISCL)": "ISC", "Python Software Foundation License": "PSF-2.0",
}


def is_allowed(expression, allowed=ALLOWED):
    """Checks compound license expressions like 'MIT OR Apache-2.0' or 'MIT AND ISC'."""
    allowed_lower = {item.lower() for item in allowed}
    expr_lower = expression.lower()

    choices = expr_lower.split(" or ")

    for choice in choices:
        parts = [part.strip() for part in choice.split(" and ")]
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
        return lic.strip()

    prefix = "License :: OSI Approved :: "
    for classifier in meta.get("classifiers") or []:
        if classifier.startswith(prefix):
            name = classifier[len(prefix):].strip()
            if name in CLASSIFIER_MAP:
                return CLASSIFIER_MAP[name]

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
