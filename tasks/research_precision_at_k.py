"""Bug 修复题（初级 · Research Scientist）：Precision@k 边界 Bug。"""

TASK = {
    "id": "research-precision-at-k", "order": 32, "role": "Research Scientist",
    "title": "修复 Precision@k 的边界 Bug", "level": "初级", "type": "bug-fix",
    "tags": ["python", "metrics", "evaluation"], "duration_minutes": 40,
    "description": "一个检索评测指标 Precision@k 在召回数少于 k 时除错分母、且未校验非法 k。请阅读需求与测试，定位并修复。",
    "checklist": ["运行测试复现失败", "定位分母与 k 校验问题", "修改 app/metrics.py", "重新执行测试验证"],
    "starter": {
        "README.md": "# Precision@k\n\n修复 `app/metrics.py` 的 `precision_at_k(relevant, retrieved, k)`。\n\n- `relevant` 为相关项集合或列表；`retrieved` 为有序召回列表；`k` 为正整数。\n- 返回前 `k` 个召回项中相关项占比，分母为 `min(k, len(retrieved))`。\n- `k <= 0` 抛 `ValueError`；分母为 0 时返回 `0.0`。\n",
        "app/metrics.py": """def precision_at_k(relevant, retrieved, k):\n    \"\"\"返回前 k 个召回项中相关项的占比。\"\"\"\n    top = retrieved[:k]\n    hits = sum(1 for item in top if item in relevant)\n    return hits / k\n""",
        "tests/test_metrics.py": """import unittest\nfrom app.metrics import precision_at_k\n\n\nclass PrecisionExamples(unittest.TestCase):\n    def test_perfect(self):\n        self.assertEqual(precision_at_k({1, 2, 3}, [1, 2, 3, 4], 3), 1.0)\n\n    def test_short_retrieved(self):\n        self.assertEqual(precision_at_k({1, 2}, [1, 2, 3], 10), 2 / 3)\n\n    def test_empty_retrieved(self):\n        self.assertEqual(precision_at_k({1}, [], 3), 0.0)\n\n\nif __name__ == \"__main__\":\n    unittest.main()\n""",
    },
    "editable": ["app/metrics.py"],
    "hidden_tests": """import unittest\nfrom app.metrics import precision_at_k\n\n\nclass PrecisionHidden(unittest.TestCase):\n    def test_zero_k(self):\n        with self.assertRaises(ValueError):\n            precision_at_k({1}, [1], 0)\n\n    def test_negative_k(self):\n        with self.assertRaises(ValueError):\n            precision_at_k({1}, [1], -2)\n\n    def test_no_hits(self):\n        self.assertEqual(precision_at_k({9}, [1, 2, 3], 3), 0.0)\n\n    def test_relevant_is_list(self):\n        self.assertEqual(precision_at_k([1, 2], [1, 2], 2), 1.0)\n\n    def test_exact_k(self):\n        self.assertEqual(precision_at_k({2}, [1, 2], 1), 0.0)\n\n\nif __name__ == \"__main__\":\n    unittest.main()\n""",
    "entry": {"file": "app/metrics.py", "function": "precision_at_k"},
}
