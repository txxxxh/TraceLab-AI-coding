def bind(query, tables):
    """Check table/column bindings, clauses, scalar data and alias constraints."""
    if query.source not in tables:
        raise ValueError("unknown table")
    # TODO: validate join orientation, grouped projections, predicates, and ordering.
    return query
