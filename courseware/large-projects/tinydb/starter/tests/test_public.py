import tempfile
import unittest
from pathlib import Path
from tinydb import TinyDB, Query
from tinydb.storages import MemoryStorage
from app import Store
from app.batch import execute


class PublicTests(unittest.TestCase):
    def test_upstream_query(self):
        db = TinyDB(storage=MemoryStorage)
        db.insert({"kind": "a"})
        self.assertEqual(len(db.search(Query().kind == "a")), 1)

    def test_persist_insert(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data.json"
            store = Store(path)
            self.assertEqual(execute(store, [{"op": "insert", "table": "items", "document": {"x": 1}}]), [1])
            self.assertEqual(Store(path).begin().find("items", {"x": 1})[0].doc_id, 1)

    def test_indexed_lookup(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "data.json", {"items": ["x"]})
            tx = store.begin()
            for i in range(20):
                tx.insert("items", {"x": i})
            self.assertEqual([row.doc_id for row in tx.find("items", {"x": 5})], [6])
            self.assertLessEqual(tx.examined, 1)
