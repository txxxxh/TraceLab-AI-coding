import unittest
from app.validation import choose, summarize
from app.search import optimize
from lab.engine import evaluate
from lab.scenario import replay


class Contract(unittest.TestCase):
    def test_audit(self):
        from app.audit import reconcile
        trace = []
        expected = replay([[0, -1, .5, None]], 0, trace)
        actual = reconcile(trace)
        for key, value in expected.items():
            self.assertAlmostEqual(actual[key], value, delta=1e-7)

    def test_summary(self):
        self.assertEqual(tuple(summarize([1, 3])), (2, 1, 1))

    def test_robust(self):
        self.assertEqual(choose([('a', [100, 20]), ('b', [55, 55])]), 'b')

    def test_smoke(self):
        policy = optimize([0, 1], 7)
        self.assertGreaterEqual(evaluate(policy, [2], replay)['benchmark_score'], 0)
