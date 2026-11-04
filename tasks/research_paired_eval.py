"""Research Scientist 题：配对评估。"""

TASK = {
    "id": "research-paired-eval", "order": 31, "role": "Research Scientist",
    "title": "实现模型配对评估", "level": "中级", "type": "algorithm",
    "tags": ["python", "evaluation", "paired-comparison"], "duration_minutes": 60,
    "description": "根据同一批样本上的两个模型分数，计算胜、负、平和平均差值。",
    "checklist": ["检查长度一致", "实现容差平局", "计算平均差", "处理空输入"],
    "starter": {
        "README.md": "# Paired Evaluation\n\n实现 `paired_compare(a, b, tolerance=0)`；返回 wins/losses/ties/mean_delta。非法容差或空输入抛 ValueError。\n",
        "app/eval.py": """def paired_compare(a, b, tolerance=0):\n    return {}\n""",
        "tests/test_eval.py": """import unittest\nfrom app.eval import paired_compare\nclass EvalTest(unittest.TestCase):\n def test_compare(self):\n  self.assertEqual(paired_compare([.8,.5],[.7,.5])['wins'],1)\nif __name__=='__main__': unittest.main()\n""",
    },
    "editable": ["app/eval.py"],
    "hidden_tests": """import unittest\nfrom app.eval import paired_compare\nclass Hidden(unittest.TestCase):\n def test_tolerance(self):\n  r=paired_compare([.81],[.80],.02); self.assertEqual(r['ties'],1)\n def test_delta(self): self.assertAlmostEqual(paired_compare([2,4],[1,1])['mean_delta'],2)\n def test_length(self):\n  with self.assertRaises(ValueError): paired_compare([1],[])\n def test_bad_tolerance(self):\n  with self.assertRaises(ValueError): paired_compare([1],[1],-1)\nif __name__=='__main__': unittest.main()\n""",
    "entry": {"file": "app/eval.py", "function": "paired_compare"},
}
