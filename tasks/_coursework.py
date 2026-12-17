"""大作业题构造器。用固定输入输出生成独立用例，参考实现不进入题目。"""

import json


def _python_cases(cases, extra, component):
    suite = """import copy
import math
import unittest
from app.pipeline import solve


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
    suite = suite.replace("from app.pipeline import solve", "from app.pipeline import solve, " + component)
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


def _node_cases(cases, extra, imports):
    suite = (
        """import test from 'node:test';
import assert from 'node:assert/strict';
"""
        + imports
        + "\n"
    )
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


def _cpp_cases(cases, extra, component, check):
    suite = (
        """#include <iostream>
#include <vector>
using Rows = std::vector<std::vector<int>>;
Rows solve(const Rows& rows);
"""
        + f"""int {component}(const std::vector<int>&);
int main() {{
    int passed = ({check});
"""
    )

    def literal(rows):
        return json.dumps(rows).replace("[", "{").replace("]", "}")

    for i, (args, expected) in enumerate(cases):
        suite += f"    if (solve(Rows{literal(args[0])}) == Rows{literal(expected)}) ++passed;\n"
        suite += f'    else std::cerr << "case {i} failed\\n";\n'
    count = len(cases) + bool(extra) + 1
    return (
        suite
        + extra
        + f'    std::cout << "TRACELAB_RESULT " << passed << " {count}\\n";\n    return passed != {count};\n}}\n'
    )


def project(number, slug, title, source, role, kind, tags, spec, public, hidden, signature="", extra=""):
    from ._repositories import PY, JS, native_project, node_project, python_project

    if slug in PY:
        bundle = python_project(slug, signature, public, hidden, extra, _python_cases)
    elif slug in JS:
        bundle = node_project(slug, public, hidden, extra, _node_cases)
    else:
        bundle = native_project(slug, public, hidden, extra, _cpp_cases)
    files, assets, editable, note, private, options, entry = bundle
    for path in files:
        parts = path.split("/")
        if (
            parts[0] == "repo"
            and path not in editable
            and path not in assets
            and not {"test", "tests", "unittest", "deps"}.intersection(parts)
            and not parts[-1].startswith("test_")
            and ".test." not in path
            and not path.endswith(("replay.h", "jest.config.js", "lex_sql.cpp", "yacc_sql.cpp"))
            and path.endswith((".py", ".cpp", ".h", ".js", ".css", ".html", ".y", ".l"))
        ):
            editable.append(path)
    example, expected = public[0]
    from ._review import REVIEW

    review = REVIEW[slug]
    description = f"{spec}\n\n{note}\n\n工程复核：{review}"
    files[
        "README.md"
    ] = f"""# {title}

本次接手的项目是{source}。仓库在 repo/ 下，原有应用、配置和历史测试供定位问题。先梳理调用链，再修改生产模块。禁止修改验收驱动和测试。

## 业务需求

{spec}

## 模块契约与验收

{note}

## 工程复核

{review}

在分析记录中引用实际的文件路径和函数名，说明一个跨模块回归风险，记录修复前后的运行结果。考官结合 Git 差异与原仓库复核。

## 示例

参数列表：{json.dumps(example,ensure_ascii=False)}
预期输出：{json.dumps(expected,ensure_ascii=False)}

不改动输入。浮点允许绝对或相对误差 1e-6。评测包含模块契约、完整回放和规模用例。
在分析记录中说明原仓库的关键调用路径、跨模块变更、复杂度和复测证据。
"""
    return dict(
        id="course-" + slug,
        order=200 + number,
        title=title,
        role=role,
        type=kind,
        level="高级",
        tags=[options["runtime"], *tags],
        duration_minutes=180,
        description=description,
        checklist=tags,
        starter=files,
        editable=editable,
        entry={"file": editable[0], "function": entry},
        hidden_test_count=len(hidden) + 2,
        hidden_tests=private,
        repository=True,
        assets=assets,
        **options,
    )
