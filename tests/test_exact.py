"""Independent exhaustive finite-population checks for the research prototype."""
from fractions import Fraction
from itertools import combinations
from math import comb
import unittest

from faultestimand.exact import complete_interval, partial_interval, recovery_interval


def reference_interval(N, n, x, alpha):
    accepted = []
    for K in range(N+1):
        probabilities = {j:Fraction(comb(K,j)*comb(N-K,n-j),comb(N,n))
            for j in range(max(0,n-(N-K)),min(n,K)+1)}
        left = sum(p for j,p in probabilities.items() if j <= x)
        right = sum(p for j,p in probabilities.items() if j >= x)
        if left > alpha/2 and right > alpha/2:
            accepted.append(K)
    return min(accepted),max(accepted)


class ExactInference(unittest.TestCase):
    def test_inclusive_tail_equality_is_excluded(self):
        self.assertEqual(complete_interval(80,1,0,'0.025'),(0,78))

    def test_all_small_populations_reference_and_coverage(self):
        for N in range(1,13):
            for n in range(N+1):
                for alpha in (Fraction(1,20),Fraction(1,10)):
                    intervals = [complete_interval(N,n,x,alpha) for x in range(n+1)]
                    for x, interval in enumerate(intervals):
                        self.assertEqual(interval,reference_interval(N,n,x,alpha))
                    self.assertEqual(sorted(intervals),intervals)
                    for K in range(N+1):
                        covered = sum(Fraction(comb(K,x)*comb(N-K,n-x),comb(N,n))
                            for x in range(max(0,n-(N-K)),min(n,K)+1)
                            if intervals[x][0] <= K <= intervals[x][1])
                        self.assertGreaterEqual(covered,1-alpha,(N,n,K,alpha))

    def test_arbitrary_reveal_projection(self):
        # Every partial binary count compatible with every latent complete count.
        for N in range(1,13):
            for n in range(N+1):
                for X in range(n+1):
                    complete = complete_interval(N,n,X)
                    for f in range(X+1):
                        for p in range(n-X+1):
                            projected = partial_interval(N,n,f,n-f-p)
                            self.assertLessEqual(projected[0],complete[0])
                            self.assertGreaterEqual(projected[1],complete[1])
                self.assertEqual(partial_interval(N,n,0,n),(0,N))

    def test_census_identification(self):
        self.assertEqual(partial_interval(10,10,2,4),(2,6))
        self.assertEqual(complete_interval(10,10,2),(2,2))
        self.assertGreater(complete_interval(100,5,0)[1],0)

    def test_recovery_design_coverage(self):
        # Enumerate every ordered-free initial sample and recovery sample.
        # Fixed missingness may depend arbitrarily on site identity/outcome.
        alpha = Fraction(1,40)
        for N in range(1,8):
            for K in range(N+1):
                labels = [int(i<K) for i in range(N)]
                masks = [set(),set(range(N)),set(range(K)),set(range(K,N)),set(range(0,N,2))]
                for n in range(N+1):
                    for missing in masks:
                        coverage = Fraction(0)
                        for S in combinations(range(N),n):
                            U = tuple(i for i in S if i in missing)
                            f = sum(labels[i] for i in S if i not in missing)
                            r = min(2,len(U))
                            for recovered in combinations(U,r):
                                y = sum(labels[i] for i in recovered)
                                interval = recovery_interval(N,n,f,len(U),r,y,
                                    initial_error=alpha,recovery_error=alpha)
                                if interval[0] <= K <= interval[1]:
                                    coverage += Fraction(1,comb(N,n)*comb(len(U),r))
                        self.assertGreaterEqual(coverage,1-2*alpha,(N,K,n,missing))

    def test_incomplete_recovery_projection(self):
        for u in range(1,9):
            for r in range(u+1):
                for y in range(r+1):
                    complete = recovery_interval(20,10,1,u,r,y)
                    for f in range(y+1):
                        for p in range(r-y+1):
                            partial = recovery_interval(20,10,1,u,r,f,r-f-p)
                            self.assertLessEqual(partial[0],complete[0])
                            self.assertGreaterEqual(partial[1],complete[1])

    def test_invalid_counts_and_error_types(self):
        for args in [(0,0,0),(True,0,0),(5,6,0),(5,3,4),(5,-1,0),(5,3,1.0)]:
            with self.assertRaises(ValueError):
                complete_interval(*args)
        for error in (0.05,'0','1','NaN'):
            with self.assertRaises(ValueError):
                complete_interval(10,5,1,error)
        with self.assertRaises(ValueError):
            partial_interval(10,5,2,4)
        with self.assertRaises(ValueError):
            recovery_interval(10,5,2,3,4,0)


if __name__ == '__main__':
    unittest.main()
