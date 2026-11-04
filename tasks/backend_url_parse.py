"""功能实现题（初级 · 后端工程师）：实现 URL 解析函数。"""

_STARTER = '''"""URL 解析：按 README 规则实现 parse_url。"""


def parse_url(url):
    """按 README 中的规则解析 URL，返回 dict。"""
    raise NotImplementedError
'''

_README = '''# URL 解析模块

请实现 `app/url.py` 中的 `parse_url`，把 URL 字符串解析为结构化字段。

输入形如 `scheme://host[:port][path][?query]`，例如 `https://example.com:8080/a/b?x=1`。

返回 dict，键固定为：`scheme`、`host`、`port`、`path`、`query`。规则如下：

1. `scheme` 只支持 `http` 与 `https`，其他值（或缺少 `://`）抛出 `ValueError`。
2. `host` 为不含端口与路径的主机名；为空时抛出 `ValueError`。
3. `port` 为整数；省略时按 scheme 取默认值（`http`→80，`https`→443）；非数字端口抛出 `ValueError`。
4. `path` 以 `/` 开头；省略时返回 `"/"`。
5. `query` 为 `?` 之后的内容（不含 `?`）；无 `?` 时返回空字符串 `""`。

建议：先拆分 scheme、再拆分 query、再拆分 path、最后拆分 host 与 port。
'''

_VISIBLE_TESTS = '''import unittest
from app.url import parse_url


class UrlExamples(unittest.TestCase):
    def test_http_default(self):
        self.assertEqual(parse_url("http://example.com"),
                         {"scheme": "http", "host": "example.com", "port": 80, "path": "/", "query": ""})

    def test_https_default(self):
        self.assertEqual(parse_url("https://example.com")["port"], 443)

    def test_explicit_port(self):
        self.assertEqual(parse_url("http://example.com:8080")["port"], 8080)

    def test_path_and_query(self):
        result = parse_url("https://example.com/a/b?x=1")
        self.assertEqual(result["path"], "/a/b")
        self.assertEqual(result["query"], "x=1")


if __name__ == "__main__":
    unittest.main()
'''

_HIDDEN_TESTS = '''import unittest
from app.url import parse_url


class UrlHidden(unittest.TestCase):
    def test_invalid_scheme(self):
        with self.assertRaises(ValueError):
            parse_url("ftp://example.com")

    def test_missing_scheme(self):
        with self.assertRaises(ValueError):
            parse_url("example.com")

    def test_empty_host(self):
        with self.assertRaises(ValueError):
            parse_url("http://")

    def test_invalid_port(self):
        with self.assertRaises(ValueError):
            parse_url("http://example.com:abc")

    def test_trailing_question(self):
        result = parse_url("http://example.com/path?")
        self.assertEqual(result["path"], "/path")
        self.assertEqual(result["query"], "")

    def test_no_path_with_query(self):
        result = parse_url("https://example.com?q=1")
        self.assertEqual(result["path"], "/")
        self.assertEqual(result["query"], "q=1")


if __name__ == "__main__":
    unittest.main()
'''

TASK = {
    "id": "backend-url-parse",
    "order": 3,
    "role": "后端工程师",
    "title": "实现 URL 解析函数",
    "level": "初级",
    "type": "feature",
    "tags": ["python", "string", "parsing"],
    "duration_minutes": 45,
    "description": "实现一个把 URL 字符串解析为结构化字段的函数，覆盖 scheme、主机、端口、路径与查询串，并处理非法输入。",
    "checklist": ["梳理 scheme/host/port/path/query 的拆分顺序", "实现 app/url.py 的 parse_url", "处理缺省端口与非法输入", "运行测试验证"],
    "starter": {
        "README.md": _README,
        "app/url.py": _STARTER,
        "tests/test_url.py": _VISIBLE_TESTS,
    },
    "editable": ["app/url.py"],
    "hidden_tests": _HIDDEN_TESTS,
    "entry": {"file": "app/url.py", "function": "parse_url"},
}
