import unittest
from app.validation import choose, summarize
from app.search import optimize
from lab.engine import evaluate
from lab.scenario import replay


class Checks(unittest.TestCase):
    def audit(self, policy, seed):
        from app.audit import reconcile
        from copy import deepcopy
        trace = []
        expected = replay(policy, seed, trace)
        original = deepcopy(trace)
        actual = reconcile(trace)
        self.assertEqual(original, trace)
        for key, value in expected.items():
            self.assertAlmostEqual(actual[key], value, delta=1e-7)

    def test_constant(self):
        self.audit([[-1, -1, 0, None]], 219)

    def test_thresholds(self):
        self.audit([[1, -1, .6, .2], [4, 0, .4, .1]], 397)

    def test_interactions(self):
        self.audit([[0, 4, -.3, None], [2, -1, .8, None], [5, 6, .5, None]], 853)

    def test_saturation(self):
        self.audit([[-1, -1, 5, None], [3, 7, -2, None]], 991)

    def test_invalid(self):
        for values in ([], [float('nan')], [True], ['1'], [float('inf')]):
            with self.assertRaises(ValueError):
                summarize(values)

    def test_ties(self):
        self.assertEqual(choose([('z', [3]), ('a', [3])]), 'a')
        with self.assertRaises(ValueError):
            choose([])

    def test_dispersion(self):
        self.assertAlmostEqual(summarize([2, 4, 9])[2], (26/3)**.5)

    def test_reproducible(self):
        p = optimize([3, 4], 17)
        self.assertEqual(p, optimize([3, 4], 17))
        self.assertNotEqual(p, [[-1, -1, 0, None]])
        evaluate(p, [5], replay)
