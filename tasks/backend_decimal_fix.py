"""Bug 修复题（初级 · 后端工程师）：订单总价精度问题。"""

_STARTER = '''"""订单总价计算：请修复边界条件中的精度错误。"""


def calculate_total(prices, discount_percent=0):
    """返回带两位小数的金额字符串，例如 '12.30'。"""
    subtotal = sum(float(p) for p in prices)
    total = subtotal * (1 - discount_percent / 100)
    return f"{round(total, 2):.2f}"
'''

_README = '''# 小型电商结算模块

你需要修复 `app/pricing.py` 中的 `calculate_total`。

要求：
1. `prices` 是由非负金额字符串组成的列表，如 `["19.99", "5.01"]`。
2. `discount_percent` 是 0 到 100（含）的整数折扣百分比。
3. 先求小计再打折，最终金额按十进制 `ROUND_HALF_UP` 规则保留两位小数。
4. 返回字符串，固定保留两位小数，例如 `"0.00"`。
5. 非法折扣或负金额应抛出 `ValueError`；空列表返回 `"0.00"`。

建议：先运行已有测试复现问题，再考虑浮点数精度与输入校验。
'''

_VISIBLE_TESTS = '''import unittest
from app.pricing import calculate_total


class PricingExamples(unittest.TestCase):
    def test_ordinary_discount(self):
        self.assertEqual(calculate_total(["19.99", "5.01"], 20), "20.00")

    def test_empty_order(self):
        self.assertEqual(calculate_total([], 0), "0.00")

    def test_half_up(self):
        self.assertEqual(calculate_total(["0.05"], 10), "0.05")


if __name__ == "__main__":
    unittest.main()
'''

_HIDDEN_TESTS = '''import unittest
from app.pricing import calculate_total


class PricingHidden(unittest.TestCase):
    def test_no_discount(self):
        self.assertEqual(calculate_total(["0.10", "0.20"]), "0.30")

    def test_half_up_two(self):
        self.assertEqual(calculate_total(["0.15"], 10), "0.14")

    def test_full_discount(self):
        self.assertEqual(calculate_total(["99.99"], 100), "0.00")

    def test_zero_percent(self):
        self.assertEqual(calculate_total(["12.30"], 0), "12.30")

    def test_invalid_discount(self):
        with self.assertRaises(ValueError):
            calculate_total(["1.00"], 101)
        with self.assertRaises(ValueError):
            calculate_total(["1.00"], -1)

    def test_negative_price(self):
        with self.assertRaises(ValueError):
            calculate_total(["-0.01"], 0)

    def test_big_decimal(self):
        self.assertEqual(calculate_total(["1000000000.01", "0.01"]), "1000000000.02")


if __name__ == "__main__":
    unittest.main()
'''

TASK = {
    "id": "backend-decimal-fix",
    "order": 1,
    "role": "后端工程师",
    "title": "修复订单结算中的精度 Bug",
    "level": "初级",
    "type": "bug-fix",
    "tags": ["python", "decimal", "rounding"],
    "duration_minutes": 60,
    "description": "你接手了一个小型电商订单结算模块。当前代码在折扣、四舍五入和异常输入时表现不可靠。请阅读需求与测试，定位问题并修复实现。",
    "checklist": ["复现至少一个失败用例", "分析问题根因并记录", "修改 app/pricing.py", "重新执行测试验证修复", "提交代码与结论"],
    "starter": {
        "README.md": _README,
        "app/pricing.py": _STARTER,
        "tests/test_pricing.py": _VISIBLE_TESTS,
    },
    "editable": ["app/pricing.py"],
    "hidden_tests": _HIDDEN_TESTS,
    "entry": {"file": "app/pricing.py", "function": "calculate_total"},
}
