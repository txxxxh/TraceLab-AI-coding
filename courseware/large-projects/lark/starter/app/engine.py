from .aggregate import project
from .join import join_rows
from .ordering import finish
from .parser import parse
from .predicates import matches
from .semantics import bind


def qualified(name, records):
    return [{f"{name}.{key}": value for key, value in row.items()} for row in records]


def execute(source, tables):
    query = bind(parse(source), tables)
    rows = qualified(query.source, tables[query.source])
    stats = {"join_pairs": 0}
    if query.join is not None:
        join = query.join
        rows = join_rows(rows, qualified(join.table, tables[join.table]), join.left.key, join.right.key, stats)
    rows = [row for row in rows if matches(row, query.predicates)]
    return {"rows": finish(project(rows, query), query), "stats": stats}
