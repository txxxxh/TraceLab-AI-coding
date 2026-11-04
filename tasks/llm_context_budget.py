"""LLM 工程题：上下文预算。"""

TASK = {
    "id": "llm-context-budget", "order": 20, "role": "LLM 工程师",
    "title": "实现对话上下文预算器", "level": "中级", "type": "feature",
    "tags": ["python", "llm", "context-window"], "duration_minutes": 60,
    "description": "在 token 预算内选择尽可能新的完整消息，同时始终保留 system 消息。",
    "checklist": ["处理 system 消息", "从新到旧选择", "保持原始顺序", "验证单条消息超预算"],
    "starter": {
        "README.md": "# Context Budget\n\n实现 `select_messages(messages, budget)`。消息含 role/content/tokens；预算非法时抛 ValueError。\n",
        "app/context.py": """def select_messages(messages, budget):\n    \"\"\"Return messages that fit the token budget.\"\"\"\n    return []\n""",
        "tests/test_context.py": """import unittest\nfrom app.context import select_messages\nclass ContextTest(unittest.TestCase):\n def test_keeps_system_and_newest(self):\n  m=[{'role':'system','tokens':2},{'role':'user','tokens':4},{'role':'assistant','tokens':3}]\n  self.assertEqual(select_messages(m,5),[m[0],m[2]])\nif __name__=='__main__': unittest.main()\n""",
    },
    "editable": ["app/context.py"],
    "hidden_tests": """import unittest\nfrom app.context import select_messages\nclass Hidden(unittest.TestCase):\n def test_order(self):\n  m=[{'role':'user','tokens':2},{'role':'assistant','tokens':2}]; self.assertEqual(select_messages(m,4),m)\n def test_invalid(self):\n  with self.assertRaises(ValueError): select_messages([], -1)\n def test_oversized_system(self):\n  m=[{'role':'system','tokens':8},{'role':'user','tokens':1}]; self.assertEqual(select_messages(m,3),[m[0]])\nif __name__=='__main__': unittest.main()\n""",
    "entry": {"file": "app/context.py", "function": "select_messages"},
}
