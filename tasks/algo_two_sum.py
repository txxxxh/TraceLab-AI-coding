"""算法题（初级 · 算法工程师）：两数之和。"""

_STARTER = '''"""两数之和：实现 two_sum。"""


def two_sum(nums, target):
    """返回数组中两个和为 target 的元素下标（升序）。假定恰好有一组解。"""
    raise NotImplementedError
'''

_README = '''# 两数之和

请实现 `app/solution.py` 中的 `two_sum`。

给定整数数组 `nums` 与整数 `target`，返回**两个不同下标** `i < j`，使得 `nums[i] + nums[j] == target`。题目保证**恰好存在一组解**。

返回一个列表 `[i, j]`（下标升序）。

要求：函数应尽可能高效。暴力 O(n²) 能通过测试，但建议思考更优的做法。

示例：
- `two_sum([2, 7, 11, 15], 9)` → `[0, 1]`
- `two_sum([3, 3], 6)` → `[0, 1]`
'''

_VISIBLE_TESTS = '''import unittest
from app.solution import two_sum


class TwoSumExamples(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(two_sum([2, 7, 11, 15], 9), [0, 1])

    def test_later_pair(self):
        self.assertEqual(two_sum([1, 2, 3, 4], 7), [2, 3])

    def test_negative(self):
        self.assertEqual(two_sum([-3, 4, 3, 90], 0), [0, 2])


if __name__ == "__main__":
    unittest.main()
'''

_HIDDEN_TESTS = '''import unittest
from app.solution import two_sum


class TwoSumHidden(unittest.TestCase):
    def test_duplicate_values(self):
        self.assertEqual(two_sum([3, 3], 6), [0, 1])

    def test_zero_pair(self):
        self.assertEqual(two_sum([0, 4, 3, 0], 0), [0, 3])

    def test_larger_array(self):
        nums = list(range(100))
        self.assertEqual(two_sum(nums, 197), [98, 99])

    def test_negative_target(self):
        self.assertEqual(two_sum([-1, -2, -3, -4, -5], -8), [2, 4])


if __name__ == "__main__":
    unittest.main()
'''

TASK = {
    "id": "algo-two-sum",
    "order": 5,
    "role": "算法工程师",
    "title": "两数之和",
    "level": "初级",
    "type": "algorithm",
    "tags": ["python", "array", "hashmap"],
    "duration_minutes": 30,
    "description": "实现经典的两数之和：在数组中找出两个和为 target 的元素下标。",
    "checklist": ["理解唯一解与下标升序约束", "实现 app/solution.py 的 two_sum", "考虑重复元素与负数", "运行测试验证"],
    "starter": {
        "README.md": _README,
        "app/solution.py": _STARTER,
        "tests/test_two_sum.py": _VISIBLE_TESTS,
    },
    "editable": ["app/solution.py"],
    "hidden_tests": _HIDDEN_TESTS,
    "entry": {"file": "app/solution.py", "function": "two_sum"},
}
