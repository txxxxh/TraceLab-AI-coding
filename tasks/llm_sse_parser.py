"""LLM 工程题：解析流式 SSE 事件。"""

TASK = {
    "id": "llm-sse-parser", "order": 23, "role": "LLM 工程师",
    "title": "实现 SSE 流解析器", "level": "中级", "type": "algorithm",
    "tags": ["python", "llm", "streaming", "parsing"], "duration_minutes": 60,
    "description": "解析 LLM 流式响应中的 Server-Sent Events 行，提取每个事件的 data 内容并正确处理注释、多行与结束标记。",
    "checklist": ["忽略注释行", "解析 data: 前缀", "用空行切分事件", "处理 [DONE] 结束标记"],
    "starter": {
        "README.md": "# SSE Parser\n\n实现 `parse_sse(lines)`，`lines` 是字符串行列表。返回每个事件的 data 字符串列表。\n\n规则：`:` 开头为注释，忽略；`data:` 开头取其后内容（若紧跟单个空格则去掉该空格）；空行切分事件，事件内多条 data 用 `\\n` 连接；遇到 `data: [DONE]` 停止解析；末尾未闭合的 data 也要输出。\n",
        "app/sse.py": """def parse_sse(lines):\n    return []\n""",
        "tests/test_sse.py": """import unittest\nfrom app.sse import parse_sse\n\n\nclass SseExamples(unittest.TestCase):\n    def test_single_event(self):\n        self.assertEqual(parse_sse([\"data: {\\\"a\\\":1}\", \"\"]), [\"{\\\"a\\\":1}\"])\n\n    def test_multiline_data(self):\n        self.assertEqual(parse_sse([\"data: line1\", \"data: line2\", \"\"]), [\"line1\\nline2\"])\n\n    def test_done_stops(self):\n        self.assertEqual(parse_sse([\"data: x\", \"data: [DONE]\", \"data: y\"]), [\"x\"])\n\n    def test_comments_ignored(self):\n        self.assertEqual(parse_sse([\": keepalive\", \"data: hi\", \"\"]), [\"hi\"])\n\n\nif __name__ == \"__main__\":\n    unittest.main()\n""",
    },
    "editable": ["app/sse.py"],
    "hidden_tests": """import unittest\nfrom app.sse import parse_sse\n\n\nclass SseHidden(unittest.TestCase):\n    def test_multiple_events(self):\n        self.assertEqual(parse_sse([\"data: a\", \"\", \"data: b\", \"\"]), [\"a\", \"b\"])\n\n    def test_trailing_event_flushed(self):\n        self.assertEqual(parse_sse([\"data: tail\"]), [\"tail\"])\n\n    def test_single_space_after_colon(self):\n        self.assertEqual(parse_sse([\"data:  spaced\", \"\"]), [\" spaced\"])\n\n    def test_empty_events_skipped(self):\n        self.assertEqual(parse_sse([\"\", \"\", \"data: z\", \"\"]), [\"z\"])\n\n\nif __name__ == \"__main__\":\n    unittest.main()\n""",
    "entry": {"file": "app/sse.py", "function": "parse_sse"},
}
