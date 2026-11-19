"""前端工程题：实现深拷贝。"""

TASK = {
    "id": "frontend-deep-clone", "order": 12, "role": "前端工程师",
    "title": "实现深拷贝", "level": "中级", "type": "feature",
    "tags": ["javascript", "recursion", "immutability"], "duration_minutes": 45,
    "description": "实现一个深拷贝函数，递归复制普通对象与数组，保证拷贝结果与原对象互不共享嵌套引用。",
    "checklist": ["递归处理对象与数组", "原样返回原始类型与 null", "保证嵌套引用独立", "覆盖空结构边界"],
    "starter": {
        "README.md": "# Deep Clone\n\n实现 `deepClone(value)`，深拷贝普通对象与数组；原始类型与 null 原样返回。\n\n不要求处理 Date、RegExp、Map/Set、函数与循环引用。\n",
        "src/clone.js": """export function deepClone(value) {\n  // TODO: 递归克隆对象与数组\n  return value;\n}\n""",
        "tests/clone.test.js": """import test from 'node:test';\nimport assert from 'node:assert/strict';\nimport { deepClone } from '../src/clone.js';\n\ntest('clones primitives', () => {\n  assert.equal(deepClone(42), 42);\n  assert.equal(deepClone('hi'), 'hi');\n  assert.equal(deepClone(null), null);\n});\n\ntest('clones nested object without sharing reference', () => {\n  const original = { a: 1, b: { c: 2 } };\n  const clone = deepClone(original);\n  assert.deepEqual(clone, original);\n  assert.notEqual(clone, original);\n  assert.notEqual(clone.b, original.b);\n});\n""",
        "package.json": "{\"type\":\"module\"}\n",
    },
    "editable": ["src/clone.js"],
    "hidden_tests": """import test from 'node:test';\nimport assert from 'node:assert/strict';\nimport { deepClone } from '../src/clone.js';\n\ntest('clones arrays deeply', () => {\n  const original = [1, [2, 3], { x: 4 }];\n  const clone = deepClone(original);\n  assert.deepEqual(clone, original);\n  assert.notEqual(clone, original);\n  assert.notEqual(clone[1], original[1]);\n  assert.notEqual(clone[2], original[2]);\n});\n\ntest('clone is independent', () => {\n  const original = { list: [{ n: 1 }] };\n  const clone = deepClone(original);\n  clone.list[0].n = 99;\n  assert.equal(original.list[0].n, 1);\n});\n\ntest('handles empty structures', () => {\n  assert.deepEqual(deepClone({}), {});\n  assert.deepEqual(deepClone([]), []);\n});\n""",
    "entry": {"file": "src/clone.js", "function": "deepClone"},
    "runtime": "node", "image": "node:22-slim", "hidden_test_path": "tests/hidden.test.js",
    "test_command": ["node", "--test"],
}
