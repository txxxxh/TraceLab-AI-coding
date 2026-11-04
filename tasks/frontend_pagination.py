"""前端工程题：分页模型。"""

TASK = {
    "id": "frontend-pagination", "order": 11, "role": "前端工程师",
    "title": "实现响应式分页模型", "level": "中级", "type": "algorithm",
    "tags": ["javascript", "pagination", "edge-cases"], "duration_minutes": 60,
    "description": "实现分页序列生成器，在页码较多时使用省略号，并处理页码越界。",
    "checklist": ["明确输入输出", "覆盖首尾页", "处理省略号", "验证不超过最大按钮数"],
    "starter": {
        "README.md": "# Pagination\n\n实现 `buildPagination(current, total)`。current 越界时夹到有效范围；total<=0 返回空数组。\n",
        "src/pagination.js": """export function buildPagination(current, total) {\n  // TODO: 返回页码与字符串 '...' 组成的数组\n  return [];\n}\n""",
        "tests/pagination.test.js": """import test from 'node:test';\nimport assert from 'node:assert/strict';\nimport { buildPagination } from '../src/pagination.js';\ntest('shows all short ranges',()=>assert.deepEqual(buildPagination(2,4),[1,2,3,4]));\ntest('middle range',()=>assert.deepEqual(buildPagination(5,10),[1,'...',4,5,6,'...',10]));\n""",
        "package.json": "{\"type\":\"module\"}\n",
    },
    "editable": ["src/pagination.js"],
    "hidden_tests": """import test from 'node:test';\nimport assert from 'node:assert/strict';\nimport { buildPagination } from '../src/pagination.js';\ntest('empty total',()=>assert.deepEqual(buildPagination(1,0),[]));\ntest('clamps current',()=>assert.deepEqual(buildPagination(0,4),[1,2,3,4]));\ntest('near start',()=>assert.deepEqual(buildPagination(2,10),[1,2,3,'...',10]));\ntest('near end',()=>assert.deepEqual(buildPagination(9,10),[1,'...',8,9,10]));\n""",
    "entry": {"file": "src/pagination.js", "function": "buildPagination"},
    "runtime": "node", "image": "node:22-slim", "hidden_test_path": "tests/hidden.test.js",
    "test_command": ["node", "--test"],
}
