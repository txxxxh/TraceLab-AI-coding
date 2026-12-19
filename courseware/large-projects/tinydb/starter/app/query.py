from copy import deepcopy


def lookup(table, index, filters):
    """Return matching TinyDB Documents, sorted by doc_id, and number examined."""
    # Correct basic full-scan baseline; TODO: support indexed candidates.
    rows = table.all()
    matches = [deepcopy(row) for row in rows
               if all(k in row and type(row[k]) is type(v) and row[k] == v for k, v in filters.items())]
    return sorted(matches, key=lambda row: row.doc_id), len(rows)
