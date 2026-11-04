"""功能实现题（初级 · 数据工程师）：实现记录清洗函数。"""

_STARTER = '''"""数据清洗：按 README 规则实现 clean_records。"""


def clean_records(records):
    """对记录列表执行清洗，返回清洗后的新列表。"""
    raise NotImplementedError
'''

_README = '''# 记录清洗模块

请实现 `app/clean.py` 中的 `clean_records`，对一批字典记录做清洗，返回**新列表**（不修改入参）。

输入 `records` 是 `list[dict]`，每条记录含 `id` 与 `age` 等字段。规则如下：

1. 丢弃 `id` 为 `None` 或空字符串 `""` 的记录。
2. 按 `id` 去重，保留**首次出现**的记录。
3. 将 `age` 转换为 `int`（字符串数字如 `"25"` 转 `25`）；无法转换（含非数字、`None`、缺失）的记录整条丢弃。
4. 每个**字符串**字段值去除首尾空白。

建议：先用局部变量对每条记录做 strip 与类型转换，再统一过滤与去重。
'''

_VISIBLE_TESTS = '''import unittest
from app.clean import clean_records


class CleanExamples(unittest.TestCase):
    def test_basic_clean(self):
        records = [
            {"id": "1", "name": "Alice", "age": "25"},
            {"id": "2", "name": "Bob", "age": 30},
        ]
        result = clean_records(records)
        self.assertEqual(result[0]["age"], 25)
        self.assertEqual(result[1]["age"], 30)

    def test_drop_empty_id(self):
        self.assertEqual(clean_records([{"id": "", "name": "x", "age": 20}]), [])

    def test_keep_order(self):
        records = [
            {"id": "b", "name": "B", "age": 20},
            {"id": "a", "name": "A", "age": 30},
        ]
        self.assertEqual([r["id"] for r in clean_records(records)], ["b", "a"])


if __name__ == "__main__":
    unittest.main()
'''

_HIDDEN_TESTS = '''import unittest
from app.clean import clean_records


class CleanHidden(unittest.TestCase):
    def test_dedupe(self):
        records = [
            {"id": "1", "name": "first", "age": 20},
            {"id": "1", "name": "second", "age": 30},
        ]
        result = clean_records(records)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["name"], "first")

    def test_drop_invalid_age(self):
        records = [
            {"id": "1", "name": "x", "age": "abc"},
            {"id": "2", "name": "y", "age": "30"},
        ]
        self.assertEqual([r["id"] for r in clean_records(records)], ["2"])

    def test_drop_missing_age(self):
        self.assertEqual(clean_records([{"id": "1", "name": "x"}]), [])

    def test_drop_none_id(self):
        self.assertEqual(clean_records([{"id": None, "name": "x", "age": 20}]), [])

    def test_strip_whitespace(self):
        records = [{"id": " 1 ", "name": " Alice ", "age": " 25 "}]
        result = clean_records(records)
        self.assertEqual(result[0]["id"], "1")
        self.assertEqual(result[0]["name"], "Alice")
        self.assertEqual(result[0]["age"], 25)


if __name__ == "__main__":
    unittest.main()
'''

TASK = {
    "id": "data-clean-records",
    "order": 4,
    "role": "数据工程师",
    "title": "实现记录清洗函数",
    "level": "初级",
    "type": "feature",
    "tags": ["python", "data", "dict"],
    "duration_minutes": 45,
    "description": "实现一个数据清洗函数，对记录做空值过滤、按 id 去重、类型转换与空白清理，返回清洗后的新列表。",
    "checklist": ["明确过滤/去重/类型转换规则", "实现 app/clean.py 的 clean_records", "保证不修改入参并保持顺序", "运行测试验证"],
    "starter": {
        "README.md": _README,
        "app/clean.py": _STARTER,
        "tests/test_clean.py": _VISIBLE_TESTS,
    },
    "editable": ["app/clean.py"],
    "hidden_tests": _HIDDEN_TESTS,
    "entry": {"file": "app/clean.py", "function": "clean_records"},
}
