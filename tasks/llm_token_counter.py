"""LLM 工程题：估算 token 数量。"""

TASK = {
    "id": "llm-token-counter", "order": 22, "role": "LLM 工程师",
    "title": "实现 Token 估算器", "level": "初级", "type": "feature",
    "tags": ["python", "llm", "tokenizer"], "duration_minutes": 30,
    "description": "按明确规则估算一段文本的 token 数：每个 CJK 字符计 1，每段连续 ASCII 字母数字计 1，其余字符不计。",
    "checklist": ["识别 CJK 字符", "识别 ASCII 字母数字连续段", "正确处理混合与标点", "覆盖空字符串"],
    "starter": {
        "README.md": "# Token Estimator\n\n实现 `estimate_tokens(text)`：每个 CJK 字符（U+4E00–U+9FFF）计 1；每段连续 ASCII 字母数字（`[A-Za-z0-9]+`）计 1；其余字符（空白、标点等）计 0。返回整数。\n",
        "app/tokens.py": """def estimate_tokens(text):\n    return 0\n""",
        "tests/test_tokens.py": """import unittest\nfrom app.tokens import estimate_tokens\n\n\nclass TokenExamples(unittest.TestCase):\n    def test_english_words(self):\n        self.assertEqual(estimate_tokens(\"Hello world\"), 2)\n\n    def test_cjk(self):\n        self.assertEqual(estimate_tokens(\"你好世界\"), 4)\n\n    def test_mixed(self):\n        self.assertEqual(estimate_tokens(\"Hello 世界\"), 3)\n\n    def test_empty(self):\n        self.assertEqual(estimate_tokens(\"\"), 0)\n\n\nif __name__ == \"__main__\":\n    unittest.main()\n""",
    },
    "editable": ["app/tokens.py"],
    "hidden_tests": """import unittest\nfrom app.tokens import estimate_tokens\n\n\nclass TokenHidden(unittest.TestCase):\n    def test_punctuation_ignored(self):\n        self.assertEqual(estimate_tokens(\"Hello, world!!\"), 2)\n\n    def test_numbers_and_cjk(self):\n        self.assertEqual(estimate_tokens(\"温度 25 度\"), 4)\n\n    def test_alnum_run_counts_once(self):\n        self.assertEqual(estimate_tokens(\"abc123 xyz\"), 2)\n\n    def test_no_double_count(self):\n        self.assertEqual(estimate_tokens(\"温度abc\"), 3)\n\n\nif __name__ == \"__main__\":\n    unittest.main()\n""",
    "entry": {"file": "app/tokens.py", "function": "estimate_tokens"},
}
