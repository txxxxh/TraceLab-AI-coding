import unittest
from app.validation import choose, summarize
from app.search import optimize
from lab.engine import evaluate
from lab.scenario import replay


class Checks(unittest.TestCase):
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
