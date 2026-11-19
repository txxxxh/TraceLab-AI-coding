"""算法题（中级 · 后端工程师）：实现 LRU 缓存。"""

TASK = {
    "id": "backend-lru-cache", "order": 4, "role": "后端工程师",
    "title": "实现 LRU 缓存", "level": "中级", "type": "algorithm",
    "tags": ["python", "cache", "data-structure", "ordered-dict"], "duration_minutes": 60,
    "description": "实现一个最近最少使用（LRU）缓存类，支持 get/put，并在容量满时淘汰最久未访问的键，要求 get 与 put 平均 O(1)。",
    "checklist": ["设计有序的数据结构", "实现 get/put 并维护访问顺序", "处理容量溢出淘汰", "校验非法容量并运行测试"],
    "starter": {
        "README.md": "# LRU Cache\n\n实现 `LRUCache` 类：`__init__(capacity)`、`get(key)`、`put(key, value)`。\n\n- 容量为正整数，否则抛 `ValueError`。\n- `get(key)` 命中返回 value，未命中返回 -1；命中会刷新访问顺序。\n- `put(key, value)` 更新或插入；超过容量时淘汰最久未使用的键。\n",
        "app/lru.py": """class LRUCache:\n    def __init__(self, capacity):\n        raise NotImplementedError\n\n    def get(self, key):\n        raise NotImplementedError\n\n    def put(self, key, value):\n        raise NotImplementedError\n""",
        "tests/test_lru.py": """import unittest\nfrom app.lru import LRUCache\n\n\nclass LruExamples(unittest.TestCase):\n    def test_basic_get_put(self):\n        c = LRUCache(2)\n        c.put(1, \"a\")\n        c.put(2, \"b\")\n        self.assertEqual(c.get(1), \"a\")\n        c.put(3, \"c\")  # 淘汰 2\n        self.assertEqual(c.get(2), -1)\n        self.assertEqual(c.get(3), \"c\")\n\n    def test_update_value(self):\n        c = LRUCache(1)\n        c.put(1, \"a\")\n        c.put(1, \"b\")\n        self.assertEqual(c.get(1), \"b\")\n\n\nif __name__ == \"__main__\":\n    unittest.main()\n""",
    },
    "editable": ["app/lru.py"],
    "hidden_tests": """import unittest\nfrom app.lru import LRUCache\n\n\nclass LruHidden(unittest.TestCase):\n    def test_get_refreshes_recency(self):\n        c = LRUCache(2)\n        c.put(1, \"a\")\n        c.put(2, \"b\")\n        self.assertEqual(c.get(1), \"a\")\n        c.put(3, \"c\")  # 应淘汰 2，而不是 1\n        self.assertEqual(c.get(1), \"a\")\n        self.assertEqual(c.get(2), -1)\n\n    def test_invalid_capacity(self):\n        with self.assertRaises(ValueError):\n            LRUCache(0)\n        with self.assertRaises(ValueError):\n            LRUCache(-1)\n\n    def test_missing_key(self):\n        self.assertEqual(LRUCache(1).get(10), -1)\n\n    def test_eviction_order(self):\n        c = LRUCache(3)\n        for i in range(3):\n            c.put(i, i * 10)\n        c.put(3, 30)  # 淘汰 0\n        self.assertEqual(c.get(0), -1)\n        self.assertEqual(c.get(1), 10)\n\n\nif __name__ == \"__main__\":\n    unittest.main()\n""",
    "entry": {"file": "app/lru.py", "function": "LRUCache"},
}
