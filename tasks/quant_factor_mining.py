"""Research Scientist 题：从固定行情样本构建并检验横截面因子。"""

_DATES = [
    "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05",
    "2024-01-08", "2024-01-09", "2024-01-10", "2024-01-11",
]
_SERIES = {
    "AAA": ([100, 102, 103, 101, 104, 106, 105, 108], [100, 110, 105, 125, 120, 135, 130, 140]),
    "BBB": ([50, 49, 51, 53, 52, 55, 54, 56], [90, 100, 95, 110, 105, 120, 115, 125]),
    "CCC": ([80, 82, 81, 84, 83, 85, 87, 86], [130, 120, 140, 135, 150, 145, 160, 155]),
    "DDD": ([120, 119, 121, 122, 120, 123, 125, 127], [80, 85, 90, 95, 100, 105, 110, 115]),
    "EEE": ([35, 36, 37, 36, 38, 39, 41, 40], [150, 145, 155, 160, 170, 165, 180, 175]),
}
_csv_lines = ["date,symbol,close,volume"]
for _i, _date in enumerate(_DATES):
    for _symbol, (_closes, _volumes) in _SERIES.items():
        _csv_lines.append(f"{_date},{_symbol},{_closes[_i]},{_volumes[_i]}")
SAMPLE_CSV = "\n".join(_csv_lines) + "\n"


TASK = {
    "id": "quant-factor-mining", "order": 34, "role": "Research Scientist",
    "title": "从行情数据挖掘并检验因子", "level": "中级", "type": "algorithm",
    "tags": ["python", "quant", "factors", "rank-ic"], "duration_minutes": 90,
    "description": (
        "给定多只股票的日收盘价与成交量，构建动量和放量两个历史因子，"
        "再用下一交易日收益计算逐日横截面 Rank IC。重点考察时间对齐、缺失值和避免未来信息泄漏。"
    ),
    "checklist": [
        "读取 data/prices.csv，确认每个代码按日期排序",
        "仅用当日及此前数据计算两个因子",
        "只在评估时使用下一交易日收益，逐日计算 Rank IC",
        "运行公开测试，并说明样本内 IC 不等于真实可交易收益",
    ],
    "starter": {
        "README.md": """# 因子挖掘：动量与放量

`data/prices.csv` 是**合成**日行情；列为 `date,symbol,close,volume`，
其中 `close` 可视为已复权价格。数据仅供编程考试，不代表真实股票。
请实现 `app/factors.py` 的 `mine_factors(rows, window=3)`。
`rows` 是字典组成的可迭代对象（例如 `csv.DictReader`），数值可以是字符串或数字；
输入顺序可能打乱。无需联网、机器学习训练或第三方库。

## 返回格式

返回 `{"signals": [...], "ic": {"momentum": 数值或 None, "volume_spike": 数值或 None}}`。
每条 signal 为 `{"date": 原日期字符串, "symbol": 原代码字符串,
"momentum": float, "volume_spike": float 或 None}`，按 `(date, symbol)` 升序排列。
每只股票不足 `window` 条历史记录的日期不生成 signal；最后一天仍生成 signal。

## 因子定义

- `momentum(t) = close(t) / close(t-window) - 1`。
- `volume_spike(t) = volume(t) / mean(volume(t-window), ..., volume(t-1)) - 1`。
  历史成交量均值为 0 时，该因子值为 `None`。
- `window` 必须是大于等于 2 的整数（`bool` 不算整数），否则抛 `ValueError`。
  其他输入满足列完整、日期可排序、价格大于 0、成交量非负，且同一股票日期不重复。

## 因子检验

同一股票的下一条交易记录收益 `close(t+1) / close(t) - 1` **仅作为标签**，
不得参与当日因子计算。
按日期分组，对当日有因子值且有下一交易日收益的股票，计算因子和标签的
Spearman 排名相关系数（相同值取平均名次）。少于 2 只股票、任一侧名次恒定，
或该因子值为 `None` 的股票，都不参与该日该因子的 IC。
`ic` 是所有有效日期 IC 的算术平均；没有有效日期则为 `None`。

这只是样本内相关性练习，不涉及交易成本、股票池变化、训练集/测试集切分，
也不应据此推断策略收益。公开测试可帮助确认接口；隐藏测试会覆盖乱序输入、
未来数据隔离、并列名次和零成交量。
""",
        "data/prices.csv": SAMPLE_CSV,
        "app/factors.py": """def mine_factors(rows, window=3):
    \"\"\"返回因子序列和逐日横截面 Rank IC；完整规则见 README.md。\"\"\"
    raise NotImplementedError
""",
        "tests/test_factors.py": """import csv
import unittest

from app.factors import mine_factors


class FactorExamples(unittest.TestCase):
    def test_sample_file_and_first_signal(self):
        with open("data/prices.csv", newline="", encoding="utf-8") as source:
            result = mine_factors(list(csv.DictReader(source)))
        self.assertEqual(len(result["signals"]), 25)
        first = result["signals"][0]
        self.assertEqual((first["date"], first["symbol"]), ("2024-01-05", "AAA"))
        self.assertAlmostEqual(first["momentum"], 0.01)
        self.assertAlmostEqual(first["volume_spike"], 125 / 105 - 1)
        for name in ("momentum", "volume_spike"):
            self.assertIsInstance(result["ic"][name], float)
            self.assertGreaterEqual(result["ic"][name], -1)
            self.assertLessEqual(result["ic"][name], 1)

    def test_known_rank_ic(self):
        rows = [
            {"date": date, "symbol": symbol, "close": close, "volume": volume}
            for symbol, closes, volumes in (
                ("A", [10, 11, 12, 15], [100, 100, 100, 100]),
                ("B", [10, 10, 11, 12], [100, 100, 200, 100]),
                ("C", [10, 9, 9, 8], [100, 100, 50, 100]),
            )
            for date, close, volume in zip(("d1", "d2", "d3", "d4"), closes, volumes)
        ]
        result = mine_factors(rows, window=2)
        self.assertAlmostEqual(result["ic"]["momentum"], 1.0)
        self.assertAlmostEqual(result["ic"]["volume_spike"], 0.5)


if __name__ == "__main__":
    unittest.main()
""",
    },
    "editable": ["app/factors.py"],
    "hidden_tests": """import math
import unittest

from app.factors import mine_factors


def panel(closes, volumes):
    return [
        {"date": f"d{i}", "symbol": symbol, "close": close, "volume": volume}
        for symbol, series in closes.items()
        for i, (close, volume) in enumerate(zip(series, volumes[symbol]))
    ]


class FactorHidden(unittest.TestCase):
    def test_invalid_window(self):
        for value in (0, 1, -2, 2.5, True, "3"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                mine_factors([], value)

    def test_unsorted_input_and_no_lookahead(self):
        closes = {"B": [10, 11, 12, 14], "A": [10, 11, 12, 13]}
        volumes = {"A": [10, 20, 30, 40], "B": [20, 20, 20, 20]}
        rows = panel(closes, volumes)
        base = mine_factors(list(reversed(rows)), 2)["signals"]
        changed = panel({"A": [10, 11, 12, 130], "B": [10, 11, 12, 140]}, volumes)
        updated = mine_factors(changed, 2)["signals"]
        self.assertEqual([(x["date"], x["symbol"]) for x in base],
                         [("d2", "A"), ("d2", "B"), ("d3", "A"), ("d3", "B")])
        self.assertEqual(base[:2], updated[:2])

    def test_zero_volume_and_no_valid_ic(self):
        rows = panel({"A": [10, 11, 12], "B": [20, 22, 24]},
                     {"A": [0, 0, 5], "B": [0, 0, 0]})
        result = mine_factors(rows, 2)
        self.assertEqual(len(result["signals"]), 2)
        self.assertTrue(all(x["volume_spike"] is None for x in result["signals"]))
        self.assertEqual(result["ic"], {"momentum": None, "volume_spike": None})

    def test_average_rank_ties(self):
        rows = panel(
            {"A": [10, 10, 11, 12], "B": [10, 10, 11, 13], "C": [10, 10, 12, 15]},
            {"A": [10, 10, 10, 10], "B": [10, 10, 10, 10], "C": [10, 10, 20, 10]},
        )
        result = mine_factors(rows, 2)
        self.assertAlmostEqual(result["ic"]["momentum"], math.sqrt(3) / 2)
        self.assertAlmostEqual(result["ic"]["volume_spike"], math.sqrt(3) / 2)

    def test_constant_cross_section(self):
        rows = panel({"A": [10, 10, 11, 12], "B": [20, 20, 22, 24]},
                     {"A": [10, 10, 10, 10], "B": [10, 10, 10, 10]})
        result = mine_factors(rows, 2)
        self.assertIsNone(result["ic"]["momentum"])
        self.assertIsNone(result["ic"]["volume_spike"])


if __name__ == "__main__":
    unittest.main()
""",
    "entry": {"file": "app/factors.py", "function": "mine_factors"},
}
