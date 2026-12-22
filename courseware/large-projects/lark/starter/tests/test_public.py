import unittest
from app.engine import execute
from app.parser import parse


class PublicTests(unittest.TestCase):
    def test_base_projection(self):
        result = execute("SELECT t.x AS item FROM t", {"t": [{"x": 2}, {"x": 3}]})
        self.assertEqual(result["rows"], [{"item": 2}, {"item": 3}])

    def test_parser_location(self):
        with self.assertRaises(ValueError):
            parse("SELECT ! FROM t")

    def test_join_and_aggregate(self):
        source = "SELECT a.k AS key, count(*) AS n FROM a JOIN b ON a.k = b.k GROUP BY a.k"
        result = execute(source, {"a": [{"k": 1}], "b": [{"k": 1}, {"k": 1}]})
        self.assertEqual(result["rows"], [{"key": 1, "n": 2}])
