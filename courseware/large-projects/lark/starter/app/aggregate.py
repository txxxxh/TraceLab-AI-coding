def project(rows, query):
    # Basic non-grouped projection. Implement grouped COUNT/SUM and empty-input rules.
    return [{item.alias: row.get(item.column.key) for item in query.projections} for row in rows]
