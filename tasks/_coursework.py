"""大作业题构造器。用固定输入输出生成独立用例，参考实现不进入题目。"""
import json


def _python_cases(cases, extra=""):
    suite = """import copy
import math
import unittest
from app.solution import solve


class Contract(unittest.TestCase):
    def check(self, actual, expected):
        if isinstance(expected, list):
            self.assertIsInstance(actual, list)
            self.assertEqual(len(actual), len(expected))
            for a, b in zip(actual, expected):
                self.check(a, b)
        elif isinstance(expected, float):
            self.assertIn(type(actual), (int, float))
            self.assertTrue(math.isclose(actual, expected, rel_tol=1e-6, abs_tol=1e-6),
                            f'{actual!r} != {expected!r}')
        else:
            self.assertIs(type(actual), type(expected))
            self.assertEqual(actual, expected)
"""
    for i, (args, expected) in enumerate(cases):
        suite += f"""
    def test_{i:02d}(self):
        args = {args!r}
        before = copy.deepcopy(args)
        self.check(solve(*args), {expected!r})
        self.assertEqual(args, before)
"""
    if extra:
        suite += "\n    def test_scale(self):" + extra
    return suite


def _node_cases(cases, extra=""):
    suite = """import test from 'node:test';
import assert from 'node:assert/strict';
import {solve} from '../src/solution.js';
"""
    for i, (args, expected) in enumerate(cases):
        suite += f"""
test('case {i}', () => {{
    const args = {json.dumps(args)};
    const before = structuredClone(args);
    assert.deepEqual(solve(...args), {json.dumps(expected)});
    assert.deepEqual(args, before);
}});
"""
    if extra:
        suite += "\ntest('scale', () => {" + extra + "});\n"
    return suite


def _cpp_cases(cases, extra=""):
    suite = """#include <iostream>
#include <vector>
using Rows = std::vector<std::vector<int>>;
Rows solve(const Rows& rows);
int main() {
    int passed = 0;
"""
    def literal(rows):
        return json.dumps(rows).replace('[', '{').replace(']', '}')
    for i, (args, expected) in enumerate(cases):
        suite += f'    if (solve(Rows{literal(args[0])}) == Rows{literal(expected)}) ++passed;\n'
        suite += f'    else std::cerr << "case {i} failed\\n";\n'
    count = len(cases) + bool(extra)
    return suite + extra + f'    std::cout << "TRACELAB_RESULT " << passed << " {count}\\n";\n    return passed != {count};\n}}\n'


def project(number, slug, title, source, role, kind, tags, spec, code, public, hidden, runtime="python", extra=""):
    options = {"runtime": runtime}
    extras = {}
    if runtime == "node":
        path, test, build = "src/solution.js", "tests/public.test.js", _node_cases
        extras["package.json"] = '{"type":"module"}\n'
        options.update(image="node:22-slim", test_command=["node", "--test"],
                       hidden_test_path="tests/hidden.test.js")
    elif runtime == "cpp":
        path, test, build = "src/solution.cpp", "tests/public.cpp", _cpp_cases
        def compile_test(name):
            return ["sh", "-c", f"g++ -std=c++20 -O2 -Wall -Wextra -Werror -pedantic {path} tests/{name}.cpp -o /tmp/check && /tmp/check"]
        options.update(image="tracelab-gcc-runner:14-v1", test_command=compile_test("public"),
                       hidden_test_command=compile_test("hidden"), hidden_test_path="tests/hidden.cpp",
                       test_count_per_suite=len(public))
    else:
        path, test, build = "app/solution.py", "tests/test_public.py", _python_cases
        extras["app/__init__.py"] = ""
    example, expected = public[0]
    readme = f"""# {title}

项目背景来自{source}。在 `{path}` 中完成 solve，保持函数签名。现有实现可能包含错误。

{spec}

## 样例
依次传入下列参数（外层数组表示参数列表）
{json.dumps(example, ensure_ascii=False)}

期望返回
{json.dumps(expected, ensure_ascii=False)}

## 验收
使用标准库，不改动输入。返回数组对应 Python list、JS Array 或 C++ Rows。
浮点结果允许 1e-6 的绝对或相对误差，整数和字符串精确匹配。
在分析记录中写明失败用例、修复依据、时间和空间复杂度，并说明如何验证边界条件。
"""
    return dict(id="course-"+slug, order=200+number, title=title, role=role, type=kind,
                level="高级", tags=[runtime, *tags], duration_minutes=120,
                description=spec, checklist=tags,
                starter={"README.md": readme, path: code, test: build(public), **extras},
                editable=[path], entry={"file": path, "function": "solve"},
                hidden_test_count=len(hidden) + bool(extra), hidden_tests=build(hidden, extra), **options)
