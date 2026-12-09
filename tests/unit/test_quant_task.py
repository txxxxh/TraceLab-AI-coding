"""Check that the bundled factor question is solvable with its stated rules."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

from tasks.quant_factor_mining import TASK


REFERENCE = textwrap.dedent('''
    from collections import defaultdict
    from math import sqrt

    def _ranks(values):
        order = sorted(range(len(values)), key=lambda i: values[i])
        ranks = [0.0] * len(values)
        start = 0
        while start < len(order):
            end = start + 1
            while end < len(order) and values[order[end]] == values[order[start]]:
                end += 1
            average = ((start + 1) + end) / 2
            for pos in order[start:end]:
                ranks[pos] = average
            start = end
        return ranks

    def _spearman(xs, ys):
        if len(xs) < 2:
            return None
        x, y = _ranks(xs), _ranks(ys)
        x_mean, y_mean = sum(x) / len(x), sum(y) / len(y)
        numerator = sum((a-x_mean)*(b-y_mean) for a, b in zip(x, y))
        x_var = sum((a-x_mean)**2 for a in x)
        y_var = sum((b-y_mean)**2 for b in y)
        return numerator / sqrt(x_var * y_var) if x_var and y_var else None

    def mine_factors(rows, window=3):
        if isinstance(window, bool) or not isinstance(window, int) or window < 2:
            raise ValueError("window must be an integer >= 2")
        by_symbol = defaultdict(list)
        for row in rows:
            by_symbol[row["symbol"]].append({
                "date": row["date"], "symbol": row["symbol"],
                "close": float(row["close"]), "volume": float(row["volume"]),
            })
        signals = []
        evaluation = defaultdict(lambda: defaultdict(list))
        for symbol, series in by_symbol.items():
            series.sort(key=lambda row: row["date"])
            for index in range(window, len(series)):
                current = series[index]
                prior = series[index-window:index]
                average_volume = sum(item["volume"] for item in prior) / window
                factors = {
                    "momentum": current["close"] / series[index-window]["close"] - 1,
                    "volume_spike": current["volume"] / average_volume - 1 if average_volume else None,
                }
                signals.append({"date": current["date"], "symbol": symbol, **factors})
                if index + 1 < len(series):
                    target = series[index+1]["close"] / current["close"] - 1
                    for name, value in factors.items():
                        if value is not None:
                            evaluation[name][current["date"]].append((value, target))
        scores = {}
        for name in ("momentum", "volume_spike"):
            daily = []
            for pairs in evaluation[name].values():
                score = _spearman([pair[0] for pair in pairs], [pair[1] for pair in pairs])
                if score is not None:
                    daily.append(score)
            scores[name] = sum(daily) / len(daily) if daily else None
        return {"signals": sorted(signals, key=lambda row: (row["date"], row["symbol"])), "ic": scores}
''')


def test_quant_task_validates_and_reference_passes_bundled_tests(isolated_app):
    assert isolated_app.validate_task_definition(TASK)["id"] == "quant-factor-mining"
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for name, content in TASK["starter"].items():
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        (root / "app/factors.py").write_text(REFERENCE, encoding="utf-8")
        (root / "tests/test_hidden.py").write_text(TASK["hidden_tests"], encoding="utf-8")
        result = subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-v"],
            cwd=root, capture_output=True, text=True, timeout=20,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
        assert result.returncode == 0, result.stdout + result.stderr
