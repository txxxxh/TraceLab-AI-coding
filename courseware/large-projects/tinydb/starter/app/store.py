from copy import deepcopy
from threading import RLock
from tinydb import TinyDB
from tinydb.storages import MemoryStorage
from .storage import AtomicStorage
from .transaction import Transaction


class Store:
    def __init__(self, path, indexes=None):
        self.storage = AtomicStorage(path)
        self.indexes = deepcopy(indexes or {})
        self.lock = RLock()

    def begin(self):
        # TODO: pin revision and take an independent consistent snapshot.
        snapshot = TinyDB(storage=MemoryStorage)
        snapshot.storage.write(deepcopy(self.storage.read() or {}))
        return Transaction(self, snapshot, 0)

    def commit(self, transaction):
        # TODO: compare published revision under lock and publish all tables atomically.
        self.storage.write(transaction.db.storage.read() or {})
        return 0
