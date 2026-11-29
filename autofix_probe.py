"""Throwaway module for proving the bot autofix end to end. This pull request is never merged."""


def average(values):
    """Return the mean of values, or 0.0 when values is empty."""
    if not values:
        return 0.0
    return sum(values) / len(values)


def clamp(x, low, high):
    """Return x limited to the range [low, high]."""
    return max(low, min(x, high))
