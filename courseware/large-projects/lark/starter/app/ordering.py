def finish(rows, query):
    # TODO: stable typed ordering with nulls last in both directions.
    return rows if query.limit is None else rows[:query.limit]
