"""算法题（中级 · 算法工程师）：实现 LRU 缓存。"""

_STARTER = '''"""LRU 缓存：实现 get / put，容量满时淘汰最久未使用的键。"""


class LRUCache:
    """最近最少使用缓存。"""

    def __init__(self, capacity):
        raise NotImplementedError

    def get(self, key):
        raise NotImplementedError

    def put(self, key, value):
        raise NotImplementedError
'''

_README = '''# LRU 缓存

请实现 `app/lru.py` 中的 `LRUCache` 类，实现最近最少使用（LRU）缓存。

- `__init__(capacity)`：`capacity` 为正整数，表示最大容量。
- `get(key)`：键存在返回其值，否则返回 `-1`；一次成功的 `get` 会把该键视为**最近使用**。
- `put(key, value)`：键存在则更新值；不存在则插入。插入后若缓存大小超过容量，淘汰**最久未使用**的键。

要求：`get` 与 `put` 均应在 O(1) 平均时间内完成（可用 `collections.OrderedDict` 或 `dict` + 双向链表）。

示例（LeetCode 146 标准用例）：

```text
LRUCache(2)
put(1, 1); put(2, 2); get(1) → 1
put(3, 3)   # 淘汰 2
get(2) → -1
put(4, 4)   # 淘汰 1
get(1) → -1; get(3) → 3; get(4) → 4
```
'''

_VISIBLE_TESTS = '''import unittest
from app.lru import LRUCache


class LruExamples(unittest.TestCase):
    def test_basic_get_put(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(2, 2)
        self.assertEqual(cache.get(1), 1)

    def test_missing_key(self):
        cache = LRUCache(1)
        self.assertEqual(cache.get(99), -1)


if __name__ == "__main__":
    unittest.main()
'''

_HIDDEN_TESTS = '''import unittest
from app.lru import LRUCache


class LruHidden(unittest.TestCase):
    def test_eviction(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(2, 2)
        self.assertEqual(cache.get(1), 1)
        cache.put(3, 3)  # 淘汰 2
        self.assertEqual(cache.get(2), -1)
        cache.put(4, 4)  # 淘汰 1
        self.assertEqual(cache.get(1), -1)
        self.assertEqual(cache.get(3), 3)
        self.assertEqual(cache.get(4), 4)

    def test_update_existing(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(1, 10)
        self.assertEqual(cache.get(1), 10)
        cache.put(2, 2)
        cache.put(3, 3)
        self.assertEqual(cache.get(1), -1)
        self.assertEqual(cache.get(2), 2)

    def test_capacity_one(self):
        cache = LRUCache(1)
        cache.put(1, 1)
        cache.put(2, 2)
        self.assertEqual(cache.get(1), -1)
        self.assertEqual(cache.get(2), 2)

    def test_get_refreshes_order(self):
        cache = LRUCache(2)
        cache.put(1, 1)
        cache.put(2, 2)
        self.assertEqual(cache.get(1), 1)  # 1 变为最近使用
        cache.put(3, 3)                    # 淘汰 2
        self.assertEqual(cache.get(2), -1)
        self.assertEqual(cache.get(1), 1)
        self.assertEqual(cache.get(3), 3)


if __name__ == "__main__":
    unittest.main()
'''

TASK = {
    "id": "algo-lru-cache",
    "order": 6,
    "role": "算法工程师",
    "title": "实现 LRU 缓存",
    "level": "中级",
    "type": "algorithm",
    "tags": ["python", "data-structure", "hashmap", "linked-list"],
    "duration_minutes": 45,
    "description": "实现一个 O(1) 的最近最少使用（LRU）缓存，正确处理容量淘汰与访问顺序。",
    "checklist": ["选型 OrderedDict 或 dict+链表", "实现 get/put 与淘汰策略", "处理更新已存在键与容量为 1 的边界", "运行测试验证"],
    "starter": {
        "README.md": _README,
        "app/lru.py": _STARTER,
        "tests/test_lru.py": _VISIBLE_TESTS,
    },
    "editable": ["app/lru.py"],
    "hidden_tests": _HIDDEN_TESTS,
    "entry": {"file": "app/lru.py", "function": "LRUCache"},
}
