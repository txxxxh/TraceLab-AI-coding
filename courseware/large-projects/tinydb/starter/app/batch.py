def execute(store, operations):
    """Execute one atomic batch; see docs for operation and result schemas."""
    transaction = store.begin()
    # TODO: validate and dispatch the complete operation stream; rollback on error.
    results = []
    for operation in operations:
        if operation.get("op") == "insert":
            results.append(transaction.insert(operation["table"], operation["document"]))
        else:
            raise NotImplementedError(operation.get("op"))
    transaction.commit()
    return results
