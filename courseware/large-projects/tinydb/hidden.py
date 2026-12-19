import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import Store, ConflictError, ClosedTransactionError
from app.batch import execute
from app.index import EqIndex
from tinydb.table import Table, Document


class DatabaseWorkloads(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "store.json"
        self.store = Store(self.path, {"devices": ["serial", "state", "zone"]})

    def test_legacy_and_reopen(self):
        self.path.write_text(json.dumps({"devices": {"5": {"serial": "legacy"}}}))
        tx = self.store.begin()
        self.assertEqual(tx.revision, 0)
        self.assertEqual(tx.find("devices", {})[0].doc_id, 5)
        self.assertEqual(tx.insert("devices", {"serial": "new"}), 6)
        tx.insert("log", {"status": "ok"})
        self.assertEqual(tx.commit(), 1)
        reopened = Store(self.path).begin()
        self.assertEqual(reopened.revision, 1)
        self.assertEqual([row.doc_id for row in reopened.find("devices", {})], [5, 6])
        self.assertEqual(reopened.find("log", {})[0]["status"], "ok")

    def test_snapshot_conflict_and_closed(self):
        a, b, reader = [self.store.begin() for _ in range(3)]
        a.insert("devices", {"serial": "a"})
        b.insert("devices", {"serial": "b"})
        self.assertEqual(a.commit(), 1)
        self.assertEqual(reader.find("devices", {}), [])
        self.assertEqual(reader.commit(), 0)
        with self.assertRaises(ConflictError):
            b.commit()
        for call in (lambda: a.find("devices", {}), lambda: b.insert("devices", {}), a.rollback):
            with self.assertRaises(ClosedTransactionError):
                call()
        self.assertEqual(self.store.begin().find("devices", {})[0]["serial"], "a")

    def test_failed_publication_and_retry(self):
        execute(self.store, [{"op": "insert", "table": "devices", "document": {"serial": "old"}}])
        before = self.path.read_bytes()
        tx = self.store.begin()
        tx.insert("devices", {"serial": "new"})
        with patch("os.replace", side_effect=OSError("injected")):
            with self.assertRaises(OSError):
                tx.commit()
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.assertEqual(tx.commit(), 2)

    def test_input_and_result_aliasing(self):
        tx = self.store.begin()
        source = {"serial": "s", "detail": {"items": [1]}}
        ident = tx.insert("devices", source)
        source["detail"]["items"].append(2)
        result = tx.find("devices", {"serial": "s"})[0]
        self.assertIsInstance(result, Document)
        self.assertEqual(result["detail"]["items"], [1])
        result["detail"]["items"].append(3)
        self.assertEqual(tx.find("devices", {})[0]["detail"]["items"], [1])
        self.assertTrue(tx.replace("devices", ident, {"serial": "t"}))
        self.assertNotIn("detail", tx.find("devices", {})[0])

    def test_invalid_and_atomic_batch(self):
        operations = [{"op": "insert", "table": "devices", "document": {"serial": "a"}},
                      {"op": "replace", "table": "devices", "doc_id": 1, "document": {"x": float('nan')}}]
        with self.assertRaises(ValueError):
            execute(self.store, iter(operations))
        self.assertEqual(self.store.begin().find("devices", {}), [])
        self.assertFalse(self.path.exists())
        tx = self.store.begin()
        with self.assertRaises(ValueError):
            tx.insert("_meta", {})
        with self.assertRaises(ValueError):
            tx.find("devices", {"serial": []})
        self.assertFalse(tx.replace("devices", 999, {}))
        self.assertFalse(tx.delete("devices", 999))
        self.assertEqual(tx.commit(), 0)

    def test_ordered_batch_results(self):
        result = execute(self.store, iter([
            {"op": "insert", "table": "devices", "document": {"serial": "a"}},
            {"op": "replace", "table": "devices", "doc_id": 1, "document": {"serial": "b"}},
            {"op": "find", "table": "devices", "filters": {"serial": "b"}},
            {"op": "delete", "table": "devices", "doc_id": 1},
            {"op": "find", "table": "devices", "filters": {}}]))
        self.assertEqual(result, [1, True, [{"id": 1, "document": {"serial": "b"}}], True, []])

    def test_index_types_and_intersection(self):
        index = EqIndex(["a", "b"])
        for ident, doc in enumerate([{"a": 1, "b": "x"}, {"a": True, "b": "x"},
                                     {"a": 1.0}, {"a": None}, {"b": "x"}], 1):
            index.add(ident, doc)
        self.assertEqual(index.candidates({"a": 1, "b": "x"}), {1})
        self.assertEqual(index.candidates({"a": None}), {4})
        self.assertEqual(index.candidates({"a": False}), set())
        self.assertIsNone(index.candidates({"c": 1}))
        index.remove(1, {"a": 1, "b": "x"})
        self.assertEqual(index.candidates({"a": 1}), set())

    def test_index_workload_no_rebuild(self):
        tx = self.store.begin()
        rng = random.Random(791)
        expected = {}
        for i in range(1200):
            doc = {"serial": f"{i:04d}", "zone": rng.randrange(8), "state": i % 3}
            expected[tx.insert("devices", doc)] = doc
        tx.commit()
        tx = self.store.begin()
        self.assertEqual(len(tx.find("devices", {"serial": "0050"})), 1)
        # After first lookup, indexed paths must not rebuild by reading every row.
        with patch.object(Table, "all", side_effect=AssertionError("full scan after index build")):
            for i in range(0, 1200, 13):
                filters = {"serial": f"{i:04d}", "zone": expected[i+1]["zone"]}
                self.assertEqual([r.doc_id for r in tx.find("devices", filters)], [i+1])
                self.assertLessEqual(tx.examined, 1)
            self.assertEqual(tx.find("devices", {"serial": "absent"}), [])
            self.assertEqual(tx.examined, 0)
            tx.replace("devices", 51, {"serial": "changed", "state": 0})
            tx.delete("devices", 52)
            self.assertEqual(tx.find("devices", {"serial": "0050"}), [])
            self.assertEqual(tx.find("devices", {"serial": "0051"}), [])
            self.assertEqual([r.doc_id for r in tx.find("devices", {"serial": "changed"})], [51])

    def test_corrupt_storage(self):
        self.path.write_text("{unclosed")
        with self.assertRaises(ValueError):
            self.store.begin()
        self.assertEqual(self.path.read_text(), "{unclosed")
