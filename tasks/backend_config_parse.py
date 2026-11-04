"""Bug 修复题（中级 · 后端工程师）：配置文件行解析的边界 Bug。"""

_STARTER = '''"""配置文件解析：请修复对行内注释与空键值的边界处理。"""


def parse_config_line(line):
    """解析一行 'key=value' 配置，返回 (key, value) 元组；空行或注释行返回 None。"""
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    if "=" not in line:
        raise ValueError("非法配置行")
    key, value = line.split("=", 1)
    return key.strip(), value.strip()
'''

_README = '''# 配置文件解析模块

你需要修复 `app/config.py` 中的 `parse_config_line`，使其正确解析 `.conf` 文件的每一行。

格式约定：每行形如 `key = value`。要求：

1. 空行、或 `#` 开头的整行注释，返回 `None`。
2. 行内注释：`value` 中第一次出现的 `#` 及其后内容应被忽略（例如 `port = 8080  # 监听端口` 解析为 `("port", "8080")`）。
3. `key` 与 `value` 均去除首尾空白。
4. 不含 `=` 的行、或 `key` 为空（如 `=123`）抛出 `ValueError`。
5. `value` 允许为空字符串（如 `debug =` 解析为 `("debug", "")`）。

建议：先运行测试复现失败用例，再补齐边界判断。
'''

_VISIBLE_TESTS = '''import unittest
from app.config import parse_config_line


class ConfigExamples(unittest.TestCase):
    def test_blank_line(self):
        self.assertIsNone(parse_config_line("   "))

    def test_full_comment(self):
        self.assertIsNone(parse_config_line("# this is a comment"))

    def test_basic_pair(self):
        self.assertEqual(parse_config_line("host=example.com"), ("host", "example.com"))

    def test_missing_equals(self):
        with self.assertRaises(ValueError):
            parse_config_line("just-a-keyword")


if __name__ == "__main__":
    unittest.main()
'''

_HIDDEN_TESTS = '''import unittest
from app.config import parse_config_line


class ConfigHidden(unittest.TestCase):
    def test_inline_comment(self):
        self.assertEqual(parse_config_line("port = 8080  # 监听端口"), ("port", "8080"))

    def test_inline_comment_no_space(self):
        self.assertEqual(parse_config_line("mode=fast#quick"), ("mode", "fast"))

    def test_empty_key(self):
        with self.assertRaises(ValueError):
            parse_config_line("=123")

    def test_empty_value(self):
        self.assertEqual(parse_config_line("debug ="), ("debug", ""))

    def test_surrounding_whitespace(self):
        self.assertEqual(parse_config_line("  host  =  example.com  "), ("host", "example.com"))

    def test_multiple_equals(self):
        self.assertEqual(parse_config_line("url=http://a/b?c=d"), ("url", "http://a/b?c=d"))


if __name__ == "__main__":
    unittest.main()
'''

TASK = {
    "id": "backend-config-parse",
    "order": 2,
    "role": "后端工程师",
    "title": "修复配置文件解析的边界 Bug",
    "level": "中级",
    "type": "bug-fix",
    "tags": ["python", "parsing", "string"],
    "duration_minutes": 45,
    "description": "一个配置加载器的单行解析函数在处理行内注释、空键值和首尾空白时表现不正确。请阅读需求与测试，定位边界问题并修复。",
    "checklist": ["运行测试复现失败", "定位行内注释与空键的边界", "修改 app/config.py", "重新执行测试验证"],
    "starter": {
        "README.md": _README,
        "app/config.py": _STARTER,
        "tests/test_config.py": _VISIBLE_TESTS,
    },
    "editable": ["app/config.py"],
    "hidden_tests": _HIDDEN_TESTS,
    "entry": {"file": "app/config.py", "function": "parse_config_line"},
}
