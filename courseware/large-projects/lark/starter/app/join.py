from .predicates import key_equal


def join_rows(left, right, left_key, right_key, stats):
    # Functional nested-loop baseline. Replace with a typed hash index on the right.
    rows = []
    for a in left:
        for b in right:
            stats["join_pairs"] += 1
            if key_equal(a.get(left_key), b.get(right_key)):
                rows.append({**a, **b})
    return rows
