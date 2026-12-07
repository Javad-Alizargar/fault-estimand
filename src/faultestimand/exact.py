"""Integer-exact hypergeometric test inversion and compatible-outcome projection.

The inferential population is a fixed finite list of deterministic binary
outcomes. Coverage is over uniform fixed-size sampling without replacement.
Neither completion order nor the missingness mechanism is assumed random.
The original sample set and size must remain fixed. This is established
test inversion and set projection, not a new statistical method.
"""
from fractions import Fraction
from functools import lru_cache
from math import comb


def _integer(value, name, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")


def _error(value):
    if not isinstance(value, (str, Fraction)):
        raise ValueError("error probability must be a decimal/rational string or Fraction")
    error = Fraction(value)
    if not 0 < error < 1:
        raise ValueError("error probability must be between zero and one")
    return error


@lru_cache(maxsize=100000)
def _tail_weight(N, K, n, x, upper):
    low, high = max(0, n-(N-K)), min(n, K)
    if upper:
        low = max(low, x)
    else:
        high = min(high, x)
    return sum(comb(K, j)*comb(N-K, n-j) for j in range(low, high+1))


@lru_cache(maxsize=20000)
def _complete(N, n, x, error):
    if n == 0:
        return 0, N
    if n == N:
        return x, x
    denominator = comb(N, n)
    # Retain K only when both inclusive tails are strictly greater than alpha/2.
    def accepted_tail(K, upper):
        return 2*error.denominator*_tail_weight(N, K, n, x, upper) > error.numerator*denominator
    lo, hi = x, N-n+x
    while lo < hi:
        mid = (lo+hi)//2
        if accepted_tail(mid, True):
            hi = mid
        else:
            lo = mid+1
    lower = lo
    lo, hi = x, N-n+x
    while lo < hi:
        mid = (lo+hi+1)//2
        if accepted_tail(mid, False):
            lo = mid
        else:
            hi = mid-1
    return lower, lo


def complete_interval(N, n, failures, error="0.05"):
    """Inclusive integer limits for the population failure total, not a rate."""
    _integer(N, 'N', 1)
    _integer(n, 'n')
    _integer(failures, 'failures')
    if n > N or failures > n:
        raise ValueError('Require failures <= n <= N')
    return _complete(N, n, failures, _error(error))


def partial_interval(N, n, failures, unresolved, error="0.05"):
    """Envelope over every completion of the fixed sample's unresolved labels.

    unresolved includes all planned IDs without a trustworthy verdict, including
    not-yet-launched ones. A verified DUT deadline miss is a failure when the
    prespecified endpoint says so; a host interruption is not such a verdict.
    """
    _integer(unresolved, 'unresolved')
    _integer(failures, 'failures')
    _integer(n, 'n')
    if failures+unresolved > n:
        raise ValueError('Resolved failures plus unresolved IDs exceed the fixed plan')
    return (complete_interval(N, n, failures, error)[0],
            complete_interval(N, n, failures+unresolved, error)[1])


def recovery_interval(N, n, initial_failures, initial_unresolved,
                      recovery_size, recovery_failures, recovery_unresolved=0,
                      initial_error="0.025", recovery_error="0.025"):
    """Two-stage conservative interval using a frozen random recovery plan.

    Recovery is fixed-size SRSWOR from the INITIAL unresolved set. Its verdicts
    use exactly the original event and endpoint. The initial and recovery error
    allowances add; no independence of the two coverage events is required.
    Changing either sample adaptively is outside this function's guarantee.
    """
    _integer(initial_unresolved, 'initial_unresolved')
    _integer(initial_failures, 'initial_failures')
    _integer(recovery_size, 'recovery_size')
    _integer(recovery_failures, 'recovery_failures')
    _integer(recovery_unresolved, 'recovery_unresolved')
    first, second = _error(initial_error), _error(recovery_error)
    if first+second >= 1:
        raise ValueError('Combined error allowance must be less than one')
    complete_interval(N, n, initial_failures, first)
    if initial_failures+initial_unresolved > n:
        raise ValueError('Initial counts exceed sample size')
    if recovery_size > initial_unresolved or recovery_failures+recovery_unresolved > recovery_size:
        raise ValueError('Recovery counts exceed the frozen unresolved population or recovery plan')
    if initial_unresolved == 0:
        return complete_interval(N, n, initial_failures, first)
    low, high = partial_interval(initial_unresolved, recovery_size, recovery_failures,
                                recovery_unresolved, second)
    return (complete_interval(N, n, initial_failures+low, first)[0],
            complete_interval(N, n, initial_failures+high, first)[1])
