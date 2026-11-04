"""Research Scientist 题：实验汇总。"""

TASK = {
    "id": "research-experiment-summary", "order": 30, "role": "Research Scientist",
    "title": "汇总可复现实验结果", "level": "初级", "type": "feature",
    "tags": ["python", "statistics", "reproducibility"], "duration_minutes": 50,
    "description": "汇总多次实验指标，忽略缺失值并返回均值、样本标准差和有效样本数。",
    "checklist": ["过滤 None", "使用样本标准差", "处理单样本", "固定输出字段"],
    "starter": {
        "README.md": "# Experiment Summary\n\n实现 `summarize(values)`，返回 count/mean/std；空有效样本抛 ValueError，单样本 std=0。\n",
        "app/stats.py": """def summarize(values):\n    return {}\n""",
        "tests/test_stats.py": """import unittest\nfrom app.stats import summarize\nclass StatsTest(unittest.TestCase):\n def test_values(self):\n  r=summarize([1.0,2.0,3.0]); self.assertEqual(r['count'],3); self.assertAlmostEqual(r['mean'],2); self.assertAlmostEqual(r['std'],1)\nif __name__=='__main__': unittest.main()\n""",
    },
    "editable": ["app/stats.py"],
    "hidden_tests": """import unittest\nfrom app.stats import summarize\nclass Hidden(unittest.TestCase):\n def test_missing(self): self.assertEqual(summarize([None,2.0])['std'],0)\n def test_empty(self):\n  with self.assertRaises(ValueError): summarize([None])\n def test_no_mutation(self):\n  x=[1,None,2]; summarize(x); self.assertEqual(x,[1,None,2])\nif __name__=='__main__': unittest.main()\n""",
    "entry": {"file": "app/stats.py", "function": "summarize"},
}
