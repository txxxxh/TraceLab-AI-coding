"""LLM 工程题：工具调用校验。"""

TASK = {
    "id": "llm-tool-validation", "order": 21, "role": "LLM 工程师",
    "title": "修复工具调用参数校验器", "level": "中级", "type": "bug-fix",
    "tags": ["python", "tool-calling", "validation"], "duration_minutes": 60,
    "description": "修复工具调用校验器，拒绝未知工具、缺失字段、错误类型和多余参数。",
    "checklist": ["分析 schema", "修复必填字段", "校验基本类型", "拒绝额外参数"],
    "starter": {
        "README.md": "# Tool Validator\n\n实现 `validate_call(call, schemas)`，成功返回 True，非法输入抛 ValueError。\n",
        "app/tools.py": """def validate_call(call, schemas):\n    # BUG: 当前实现没有做任何校验\n    return True\n""",
        "tests/test_tools.py": """import unittest\nfrom app.tools import validate_call\nSCHEMAS={'weather':{'city':str,'days':int}}\nclass ToolTest(unittest.TestCase):\n def test_valid(self): self.assertTrue(validate_call({'name':'weather','arguments':{'city':'北京','days':2}},SCHEMAS))\n def test_missing(self):\n  with self.assertRaises(ValueError): validate_call({'name':'weather','arguments':{'city':'北京'}},SCHEMAS)\nif __name__=='__main__': unittest.main()\n""",
    },
    "editable": ["app/tools.py"],
    "hidden_tests": """import unittest\nfrom app.tools import validate_call\nS={'search':{'query':str,'limit':int}}\nclass Hidden(unittest.TestCase):\n def test_unknown(self):\n  with self.assertRaises(ValueError): validate_call({'name':'x','arguments':{}},S)\n def test_type(self):\n  with self.assertRaises(ValueError): validate_call({'name':'search','arguments':{'query':'x','limit':'2'}},S)\n def test_extra(self):\n  with self.assertRaises(ValueError): validate_call({'name':'search','arguments':{'query':'x','limit':2,'x':1}},S)\nif __name__=='__main__': unittest.main()\n""",
    "entry": {"file": "app/tools.py", "function": "validate_call"},
}
