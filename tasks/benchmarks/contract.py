import unittest
from app.validation import choose, summarize
from app.search import optimize
from lab.engine import evaluate
from lab.scenario import replay


class Contract(unittest.TestCase):
    def test_summary(self):
        self.assertEqual(tuple(summarize([1, 3])), (2, 1, 1))

    def test_robust(self):
        self.assertEqual(choose([('a', [100, 20]), ('b', [55, 55])]), 'b')

    def test_smoke(self):
        policy = optimize([0, 1], 7)
        self.assertGreaterEqual(evaluate(policy, [2], replay)['benchmark_score'], 0)
