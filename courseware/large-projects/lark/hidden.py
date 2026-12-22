import json
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.engine import execute
from app.parser import parse
from app.predicates import key_equal


class QueryWorkloads(unittest.TestCase):
    def test_parser_complete_tree(self):
        query = parse('select a.k as key, SUM(b.amount) AS total, COUNT(*) AS n\n'
                      'from a JOIN b ON a.id=b.id WHERE a.name = "a\\\"b" AND b.amount >= -1.2e2 '
                      'AND a.missing IS NULL group by a.k order by total desc limit 7;')
        self.assertEqual(query.source, "a")
        self.assertEqual(query.join.table, "b")
        self.assertEqual(query.join.left.key, "a.id")
        self.assertEqual(query.projections[1].kind, "sum")
        self.assertEqual(query.projections[2].kind, "count")
        self.assertEqual(query.predicates[0].value, 'a"b')
        self.assertEqual(query.predicates[1].value, -120.0)
        self.assertEqual(query.predicates[2].operator, "is_null")
        self.assertEqual(query.groups[0].key, "a.k")
        self.assertEqual(query.order, ("total", "desc"))
        self.assertEqual(query.limit, 7)

    def test_typed_predicates_and_nulls(self):
        tables = {"t": [{"x": 1, "id": "int"}, {"x": 1.0, "id": "float"},
                        {"x": True, "id": "bool"}, {"x": None, "id": "null"}, {"id": "missing"},
                        {"x": "1", "id": "str"}, {"x": -2, "id": "negative"}]}
        prefix = "SELECT t.id AS id FROM t WHERE "
        def ids(condition):
            return [row["id"] for row in execute(prefix + condition, tables)["rows"]]
        self.assertEqual(ids("t.x = 1"), ["int"])
        self.assertEqual(ids("t.x = true"), ["bool"])
        self.assertEqual(ids("t.x = null"), [])
        self.assertEqual(ids("t.x IS NULL"), ["null", "missing"])
        self.assertEqual(ids("t.x IS NOT NULL AND t.x >= 1"), ["int", "float"])
        self.assertEqual(ids("t.x != 1"), ["float", "bool", "str", "negative"])

    def test_join_duplicates_and_missing(self):
        tables = {"a": [{"k": 1, "name": "a1"}, {"k": 1, "name": "a2"}, {"k": None}, {"k": True}],
                  "b": [{"k": 1, "name": "b1"}, {"k": 1, "name": "b2"}, {"k": 1.0}, {"k": None}, {"k": True, "name": "bool"}]}
        before = json.dumps(tables)
        rows = execute("SELECT a.name AS left_name, b.name AS right_name FROM a JOIN b ON a.k=b.k", tables)["rows"]
        self.assertEqual(rows, [{"left_name": "a1", "right_name": "b1"}, {"left_name": "a1", "right_name": "b2"},
                               {"left_name": "a2", "right_name": "b1"}, {"left_name": "a2", "right_name": "b2"},
                               {"left_name": None, "right_name": "bool"}])
        self.assertEqual(json.dumps(tables), before)

    def test_group_and_aggregate(self):
        tables = {"t": [{"k": 1, "amount": 4}, {"k": True, "amount": 8}, {"k": 1, "amount": None},
                        {"amount": 3}, {"k": None}, {"k": "x", "amount": None}]}
        result = execute("SELECT t.k AS name, COUNT(*) AS n, SUM(t.amount) AS total FROM t GROUP BY t.k", tables)
        self.assertEqual(result["rows"], [{"name": 1, "n": 2, "total": 4}, {"name": True, "n": 1, "total": 8},
                                         {"name": None, "n": 2, "total": 3}, {"name": "x", "n": 1, "total": None}])
        with self.assertRaises(ValueError):
            execute("SELECT SUM(t.x) AS n FROM t", {"t": [{"x": True}]})

    def test_empty_aggregates_and_large_integer(self):
        source = "SELECT COUNT(*) AS n, SUM(t.x) AS total FROM t"
        self.assertEqual(execute(source, {"t": []})["rows"], [{"n": 0, "total": None}])
        self.assertEqual(execute(source, {"t": [{"x": 2**54}, {"x": 1}]})["rows"], [{"n": 2, "total": 2**54+1}])
        self.assertEqual(execute(source + " GROUP BY t.k", {"t": []})["rows"], [])

    def test_ordering_stability(self):
        tables = {"t": [{"k": None, "id": "null"}, {"k": 2, "id": "two"}, {"k": 2.0, "id": "two-float"},
                        {"k": False, "id": "false"}, {"k": "a", "id": "a"}, {"k": -1, "id": "negative"}, {"id": "missing"}]}
        source = "SELECT t.k AS key, t.id AS id FROM t ORDER BY key"
        self.assertEqual([r["id"] for r in execute(source, tables)["rows"]],
                         ["false", "negative", "two", "two-float", "a", "null", "missing"])
        self.assertEqual([r["id"] for r in execute(source + " DESC LIMIT 4", tables)["rows"]], ["a", "two", "two-float", "negative"])
        self.assertEqual(execute(source + " LIMIT 0", tables)["rows"], [])

    def test_invalid_queries(self):
        tables = {"a": [], "b": []}
        for source in ("SELECT a.k AS x, a.v AS x FROM a", "SELECT z.k AS x FROM a",
                       "SELECT a.k AS x FROM missing", "SELECT a.k AS x FROM a ORDER BY z",
                       "SELECT a.k AS x, count(*) AS n FROM a", "SELECT a.k AS x FROM a GROUP BY a.v",
                       "SELECT a.k AS x FROM a JOIN b ON b.k=a.k", "SELECT a.k AS x FROM a LIMIT -1",
                       "SELECT a.k AS x FROM a; SELECT b.k AS y FROM b"):
            with self.subTest(source=source):
                with self.assertRaises(ValueError):
                    execute(source, tables)
        for bad in ([{"x": float("nan")}], [{"x": []}], [1]):
            with self.assertRaises(ValueError):
                execute("SELECT a.k AS x FROM a", {"a": [], "b": bad})

    def test_hash_join_comparison_benchmark(self):
        rng = random.Random(934)
        keys = list(range(1600))
        rng.shuffle(keys)
        tables = {"a": [{"key": i} for i in range(1200)], "b": [{"key": i, "value": i*3} for i in keys]}
        query = "SELECT a.key AS k, b.value AS v FROM a JOIN b ON a.key=b.key"
        with patch("app.join.key_equal", wraps=key_equal) as compared:
            result = execute(query, tables)
            self.assertEqual(result["rows"], [{"k": i, "v": i*3} for i in range(1200)])
            self.assertEqual(result["stats"]["join_pairs"], compared.call_count)
            self.assertGreaterEqual(compared.call_count, 1200)
            self.assertLessEqual(compared.call_count, 2400)

    def test_join_filter_group_differential(self):
        rng = random.Random(197)
        left = [{"k": rng.randrange(12), "group": rng.randrange(4)} for _ in range(70)]
        right = [{"k": rng.randrange(12), "v": rng.randrange(-3, 8)} for _ in range(90)]
        expected = {}
        for a in left:
            for b in right:
                if a["k"] == b["k"] and b["v"] >= 0:
                    n, total = expected.get(a["group"], (0, 0))
                    expected[a["group"]] = n+1, total+b["v"]
        rows = [{"g": key, "n": n, "total": total} for key, (n, total) in sorted(expected.items())]
        query = "SELECT a.group AS g, COUNT(*) AS n, SUM(b.v) AS total FROM a JOIN b ON a.k=b.k WHERE b.v >= 0 GROUP BY a.group ORDER BY g"
        self.assertEqual(execute(query, {"a": left, "b": right})["rows"], rows)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as directory:
            query = Path(directory) / "query.txt"
            data = Path(directory) / "tables.json"
            query.write_text("SELECT t.x AS x FROM t ORDER BY x DESC LIMIT 1", encoding="utf8")
            data.write_text(json.dumps({"t": [{"x": 2}, {"x": 4}]}), encoding="utf8")
            result = subprocess.run([sys.executable, "-B", "-m", "app.cli", str(query), str(data)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["rows"], [{"x": 4}])
            query.write_text("SELECT !", encoding="utf8")
            invalid = subprocess.run([sys.executable, "-B", "-m", "app.cli", str(query), str(data)], capture_output=True, text=True)
            self.assertNotEqual(invalid.returncode, 0)
            self.assertNotIn("Traceback", invalid.stderr)
