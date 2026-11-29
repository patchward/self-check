"""Exact confidence intervals — pure stdlib, no dependencies.

These are the same routines used by patchward's published `verify_counts.py`,
retaining the same interval definition (stable log-space for larger n) as the
reference result you are comparing yourself against.
"""
import math

ALPHA = 0.05


def binom_cdf(k, n, p):
    if p == 0:
        return 1.0
    if p == 1:
        return float(k >= n)
    if n <= 200:
        return sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k + 1))
    # Log-space terms avoid overflowing integer-to-float conversion at realistic dataset sizes.
    log_p, log_q = math.log(p), math.log1p(-p)
    total = math.lgamma(n + 1)
    return min(1.0, math.fsum(math.exp(total - math.lgamma(i + 1) - math.lgamma(n - i + 1)
                                     + i * log_p + (n - i) * log_q) for i in range(k + 1)))


def _bisect(f, lo=0.0, hi=1.0):
    for _ in range(200):
        mid = (lo + hi) / 2
        if f(mid) < 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def clopper_pearson(x, n, alpha=ALPHA):
    """Exact (Clopper-Pearson) two-sided CI for a binomial proportion x/n."""
    if type(x) is not int or type(n) is not int or not 0 <= x <= n or not 0 < alpha < 1:
        raise ValueError("invalid binomial counts or alpha")
    if n == 0:
        return None
    # both lambdas are decreasing in p, as _bisect requires
    lo = 0.0 if x == 0 else _bisect(lambda p: alpha / 2 - (1 - binom_cdf(x - 1, n, p)))
    hi = 1.0 if x == n else _bisect(lambda p: binom_cdf(x, n, p) - alpha / 2)
    return lo, hi
