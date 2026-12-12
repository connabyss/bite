"""License check: lists the license of every dependency and fails on one that isn't allowed.
No AI involved. Set the repository variable LICENSE_CHECK_OFF to true to stop it.
"""

ALLOWED = {"MIT", "BSD-2-Clause", "BSD-3-Clause", "Apache-2.0", "ISC", "PSF-2.0"}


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
