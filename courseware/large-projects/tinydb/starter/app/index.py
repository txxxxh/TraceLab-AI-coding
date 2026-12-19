class EqIndex:
    """An incremental inverted index for the declared top-level fields."""

    def __init__(self, fields):
        self.fields = frozenset(fields)
        self.postings = {}

    def add(self, doc_id, document):
        # TODO: update field/value postings without scanning other documents.
        pass

    def remove(self, doc_id, document):
        # TODO: remove stale entries, including empty posting lists.
        pass

    def candidates(self, filters):
        """Return candidate ids, or None if no indexed filter is available."""
        return None
