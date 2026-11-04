"""前端工程题：实现不可变 Todo reducer。"""

TASK = {
    "id": "frontend-todo-reducer", "order": 10, "role": "前端工程师",
    "title": "实现不可变 Todo Reducer", "level": "初级", "type": "feature",
    "tags": ["javascript", "state", "immutability"], "duration_minutes": 45,
    "description": "补全 Todo 状态管理逻辑，正确处理新增、切换和删除操作，并保证状态不可变。",
    "checklist": ["阅读公开测试", "实现三类 action", "避免修改原数组和对象", "运行测试并记录边界情况"],
    "starter": {
        "README.md": "# Todo Reducer\n\n补全 `src/todos.js`。未知 action 应返回原状态；ADD 的 id 重复时抛出错误。\n",
        "src/todos.js": """export function todoReducer(state, action) {\n  // TODO: ADD / TOGGLE / REMOVE\n  return state;\n}\n""",
        "tests/todos.test.js": """import test from 'node:test';\nimport assert from 'node:assert/strict';\nimport { todoReducer } from '../src/todos.js';\ntest('adds a todo without mutating state', () => {\n  const state = []; const next = todoReducer(state, {type:'ADD', id:1, text:'read'});\n  assert.deepEqual(next, [{id:1,text:'read',done:false}]); assert.notEqual(next, state);\n});\ntest('toggles an existing todo', () => {\n  assert.equal(todoReducer([{id:1,text:'x',done:false}], {type:'TOGGLE',id:1})[0].done, true);\n});\n""",
        "package.json": "{\"type\":\"module\"}\n",
    },
    "editable": ["src/todos.js"],
    "hidden_tests": """import test from 'node:test';\nimport assert from 'node:assert/strict';\nimport { todoReducer } from '../src/todos.js';\ntest('removes by id',()=>assert.deepEqual(todoReducer([{id:1},{id:2}],{type:'REMOVE',id:1}),[{id:2}]));\ntest('unknown returns same state',()=>{const s=[];assert.equal(todoReducer(s,{type:'NOOP'}),s)});\ntest('duplicate id throws',()=>assert.throws(()=>todoReducer([{id:1}],{type:'ADD',id:1,text:'x'})));\ntest('toggle does not mutate item',()=>{const item={id:1,done:false};todoReducer([item],{type:'TOGGLE',id:1});assert.equal(item.done,false)});\n""",
    "entry": {"file": "src/todos.js", "function": "todoReducer"},
    "runtime": "node", "image": "node:22-slim", "hidden_test_path": "tests/hidden.test.js",
    "test_command": ["node", "--test"],
}
