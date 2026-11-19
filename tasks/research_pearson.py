"""Research Scientist 题：皮尔逊相关系数。"""

TASK = {
    "id": "research-pearson", "order": 33, "role": "Research Scientist",
    "title": "计算皮尔逊相关系数", "level": "中级", "type": "algorithm",
    "tags": ["python", "statistics", "correlation"], "duration_minutes": 50,
    "description": "实现皮尔逊相关系数，衡量两个等长数值序列的线性相关程度，处理长度不一致、空输入与常数序列等边界。",
    "checklist": ["校验等长与非空", "计算均值与协方差", "处理零方差", "返回 [-1, 1] 区间结果"],
    "starter": {
        "README.md": "# Pearson Correlation\n\n实现 `pearson(x, y)`，返回两个等长数值序列的皮尔逊相关系数。\n\n长度不一致或空输入抛 `ValueError`；任一序列方差为 0（常数序列）返回 `0.0`。\n",
        "app/corr.py": """def pearson(x, y):\n    return 0.0\n""",
        "tests/test_corr.py": """import unittest\nfrom app.corr import pearson\n\n\nclass PearsonExamples(unittest.TestCase):\n    def test_perfect_positive(self):\n        self.assertAlmostEqual(pearson([1, 2, 3], [2, 4, 6]), 1.0)\n\n    def test_perfect_negative(self):\n        self.assertAlmostEqual(pearson([1, 2, 3], [6, 4, 2]), -1.0)\n\n    def test_zero_correlation(self):\n        self.assertAlmostEqual(pearson([1, 2, 1, 2], [1, 1, 2, 2]), 0.0)\n\n\nif __name__ == \"__main__\":\n    unittest.main()\n""",
    },
    "editable": ["app/corr.py"],
    "hidden_tests": """import unittest\nfrom app.corr import pearson\n\n\nclass PearsonHidden(unittest.TestCase):\n    def test_length_mismatch(self):\n        with self.assertRaises(ValueError):\n            pearson([1, 2], [1])\n\n    def test_empty(self):\n        with self.assertRaises(ValueError):\n            pearson([], [])\n\n    def test_constant_variable(self):\n        self.assertAlmostEqual(pearson([1, 2, 3], [5, 5, 5]), 0.0)\n\n    def test_partial_positive(self):\n        self.assertAlmostEqual(pearson([1, 2, 3, 4, 5], [1, 3, 2, 5, 4]), 0.8)\n\n    def test_does_not_mutate_input(self):\n        x = [1, 2, 3]\n        y = [2, 4, 6]\n        pearson(x, y)\n        self.assertEqual(x, [1, 2, 3])\n        self.assertEqual(y, [2, 4, 6])\n\n\nif __name__ == \"__main__\":\n    unittest.main()\n""",
    "entry": {"file": "app/corr.py", "function": "pearson"},
}
