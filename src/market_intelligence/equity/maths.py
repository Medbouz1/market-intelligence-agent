"""Small numeric functions on plain lists: no numpy, no scipy. None in, None out, never a guessed value."""
from __future__ import annotations

import math
import statistics


def ratio(a, b):
    """a / b, None when one is missing or the denominator is nil."""
    return None if a is None or b is None or b == 0 else a / b


def change(new, old):
    """Relative change; None when the base is missing or not positive (a change of sign has no percentage)."""
    return None if new is None or old is None or old <= 0 else new / old - 1.0


def clamp(x, low, high):
    return max(low, min(high, x))


def known(values):
    return [v for v in values if v is not None]


def median(values):
    found = known(values)
    return statistics.median(found) if found else None


def mean(values):
    found = known(values)
    return sum(found) / len(found) if found else None


def stdev(values):
    """Sample standard deviation, None under two values."""
    found = known(values)
    return statistics.stdev(found) if len(found) > 1 else None


def quantile(values, q):
    """Linear interpolation between the order statistics (the usual definition), None when empty."""
    found = sorted(known(values))
    if not found:
        return None
    place = q * (len(found) - 1)
    low = math.floor(place)
    high = min(low + 1, len(found) - 1)
    return found[low] + (found[high] - found[low]) * (place - low)


def percentile_of(values, x):
    """Share of the values strictly under x, in [0, 1]."""
    found = known(values)
    return None if not found or x is None else sum(1 for v in found if v < x) / len(found)


def cagr(first, last, years):
    """Compound annual growth; None when a bound is not positive."""
    if first is None or last is None or first <= 0 or last <= 0 or years <= 0:
        return None
    return (last / first) ** (1.0 / years) - 1.0


def linear_fit(xs, ys):
    """(slope, intercept, R2, n) of the least squares line, None under three points or without dispersion."""
    n = len(xs)
    if n < 3:
        return None
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return sxy / sxx, my - sxy / sxx * mx, (sxy ** 2 / (sxx * syy) if syy else 0.0), n


def correlation(xs, ys):
    fit = linear_fit(xs, ys)
    if fit is None:
        return None
    return math.copysign(math.sqrt(fit[2]), fit[0]) if fit[2] else 0.0


def solve(function, low, high, tolerance=1e-7, steps=200):
    """Root of a continuous function between two bounds by bisection, None when its sign does not change."""
    a, b = function(low), function(high)
    if a is None or b is None or a * b > 0:
        return None
    for _ in range(steps):
        middle = (low + high) / 2
        value = function(middle)
        if value == 0 or (high - low) / 2 < tolerance:
            return middle
        if a * value > 0:
            low, a = middle, value
        else:
            high = middle
    return (low + high) / 2


def moments(values):
    """(mean, sample deviation, skewness, excess kurtosis) of a list of at least four values, else None."""
    n = len(values)
    if n < 4:
        return None
    m = sum(values) / n
    m2 = sum((v - m) ** 2 for v in values) / n
    if m2 == 0:
        return None
    m3 = sum((v - m) ** 3 for v in values) / n
    m4 = sum((v - m) ** 4 for v in values) / n
    return m, math.sqrt(m2 * n / (n - 1)), m3 / m2 ** 1.5, m4 / m2 ** 2 - 3.0


def scale(x, zero, ten):
    """Score from 0 (at ``zero``) to 10 (at ``ten``), linear between, None for a missing value."""
    if x is None:
        return None
    return clamp(10.0 * (x - zero) / (ten - zero), 0.0, 10.0)
