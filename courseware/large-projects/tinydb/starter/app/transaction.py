from copy import deepcopy
from .index import EqIndex
from .query import lookup


class Transaction:
    def __init__(self, store, db, revision):
        self.store = store
        self.db = db
        self.revision = revision
        self.closed = False
        self.dirty = False
        self.indexes = {}
        self.examined = 0

    def insert(self, table, document):
        self.dirty = True
        return self.db.table(table).insert(deepcopy(document))

    def replace(self, table, doc_id, document):
        # TODO: replace entire document, rather than merging fields.
        raise NotImplementedError

    def delete(self, table, doc_id):
        raise NotImplementedError

    def find(self, table, filters):
        index = self.indexes.setdefault(table, EqIndex(self.store.indexes.get(table, ())))
        rows, self.examined = lookup(self.db.table(table), index, filters)
        return rows

    def commit(self):
        return self.store.commit(self)

    def rollback(self):
        self.closed = True
