"""功能实现题（中级 · 后端工程师）：实现 URL 友好 slug 生成。"""

TASK = {
    "id": "backend-slugify", "order": 5, "role": "后端工程师",
    "title": "实现 URL 友好 slug 生成", "level": "中级", "type": "feature",
    "tags": ["python", "string", "normalization"], "duration_minutes": 45,
    "description": "把任意文本规范化为 URL 友好的 slug：转小写、仅保留字母数字、用连字符连接，并支持长度上限。",
    "checklist": ["转小写并过滤非字母数字字符", "合并空白并用连字符连接", "实现 max_length 截断", "处理空输入与非法参数"],
    "starter": {
        "README.md": "# Slugify\n\n实现 `slugify(text, max_length=None)`，把文本转成 URL 友好的 slug。\n\n规则：转小写；把非 `a-z0-9` 的字符替换为空格；按空白切分后用 `-` 连接；无有效字符时返回 `\"\"`。\n\n`max_length` 为正整数时，结果长度不超过该值（截断后去掉末尾 `-`）；`max_length < 1` 抛 `ValueError`。\n",
        "app/slug.py": """def slugify(text, max_length=None):\n    raise NotImplementedError\n""",
        "tests/test_slug.py": """import unittest\nfrom app.slug import slugify\n\n\nclass SlugExamples(unittest.TestCase):\n    def test_lowercase_and_hyphens(self):\n        self.assertEqual(slugify(\"Hello World\"), \"hello-world\")\n\n    def test_strips_punctuation(self):\n        self.assertEqual(slugify(\"Hello, World!!\"), \"hello-world\")\n\n    def test_empty(self):\n        self.assertEqual(slugify(\"\"), \"\")\n        self.assertEqual(slugify(\"!!! \"), \"\")\n\n    def test_collapse_spaces(self):\n        self.assertEqual(slugify(\"  Hello   World  \"), \"hello-world\")\n\n\nif __name__ == \"__main__\":\n    unittest.main()\n""",
    },
    "editable": ["app/slug.py"],
    "hidden_tests": """import unittest\nfrom app.slug import slugify\n\n\nclass SlugHidden(unittest.TestCase):\n    def test_max_length(self):\n        self.assertEqual(slugify(\"hello world\", 5), \"hello\")\n\n    def test_max_length_trims_hyphen(self):\n        self.assertEqual(slugify(\"hello world\", 6), \"hello\")\n\n    def test_numbers(self):\n        self.assertEqual(slugify(\"Release 2.0\"), \"release-2-0\")\n\n    def test_invalid_max_length(self):\n        with self.assertRaises(ValueError):\n            slugify(\"x\", 0)\n        with self.assertRaises(ValueError):\n            slugify(\"x\", -3)\n\n    def test_multiple_separators(self):\n        self.assertEqual(slugify(\"A--B\", None), \"a-b\")\n\n\nif __name__ == \"__main__\":\n    unittest.main()\n""",
    "entry": {"file": "app/slug.py", "function": "slugify"},
}
