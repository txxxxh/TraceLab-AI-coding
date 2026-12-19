def key_equal(left, right):
    return left is not None and right is not None and type(left) is type(right) and left == right


def matches(row, predicates):
    # TODO: implement typed comparison, NULL predicates and AND semantics.
    return all(key_equal(row.get(p.column.key), p.value) for p in predicates)
