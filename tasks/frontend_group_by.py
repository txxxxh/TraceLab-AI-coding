"""前端工程题：实现 groupBy 分组。"""

TASK = {
    "id": "frontend-group-by", "order": 13, "role": "前端工程师",
    "title": "实现 groupBy 分组函数", "level": "初级", "type": "algorithm",
    "tags": ["javascript", "grouping", "array"], "duration_minutes": 30,
    "description": "根据键函数把数组元素分组，返回一个以分组键为属性、以元素数组为值的对象，并保持元素原有顺序。",
    "checklist": ["按 keyFn 计算分组键", "用对象累积各组元素", "保持组内顺序", "覆盖空数组与字符串键"],
    "starter": {
        "README.md": "# Group By\n\n实现 `groupBy(array, keyFn)`，`keyFn(item)` 返回分组键。返回对象：键为分组键，值为同组元素数组，保持原顺序。空数组返回 `{}`。\n",
        "src/group.js": """export function groupBy(array, keyFn) {\n  // TODO: 按 keyFn 分组\n  return {};\n}\n""",
        "tests/group.test.js": """import test from 'node:test';\nimport assert from 'node:assert/strict';\nimport { groupBy } from '../src/group.js';\n\ntest('groups numbers by parity', () => {\n  const result = groupBy([1, 2, 3, 4], n => (n % 2 === 0 ? 'even' : 'odd'));\n  assert.deepEqual(result.even, [2, 4]);\n  assert.deepEqual(result.odd, [1, 3]);\n});\n\ntest('preserves order', () => {\n  const result = groupBy(['a', 'b', 'c'], s => s.length);\n  assert.deepEqual(result[1], ['a', 'b', 'c']);\n});\n""",
        "package.json": "{\"type\":\"module\"}\n",
    },
    "editable": ["src/group.js"],
    "hidden_tests": """import test from 'node:test';\nimport assert from 'node:assert/strict';\nimport { groupBy } from '../src/group.js';\n\ntest('empty array returns empty object', () => {\n  assert.deepEqual(groupBy([], () => 'x'), {});\n});\n\ntest('groups objects by property', () => {\n  const items = [{ type: 'a', v: 1 }, { type: 'b', v: 2 }, { type: 'a', v: 3 }];\n  const result = groupBy(items, item => item.type);\n  assert.equal(result.a.length, 2);\n  assert.equal(result.b.length, 1);\n  assert.deepEqual(result.a, [items[0], items[2]]);\n});\n\ntest('supports empty string key', () => {\n  const result = groupBy(['', 'x'], s => s);\n  assert.deepEqual(result[''], ['']);\n  assert.deepEqual(result.x, ['x']);\n});\n""",
    "entry": {"file": "src/group.js", "function": "groupBy"},
    "runtime": "node", "image": "node:22-slim", "hidden_test_path": "tests/hidden.test.js",
    "test_command": ["node", "--test"],
}
