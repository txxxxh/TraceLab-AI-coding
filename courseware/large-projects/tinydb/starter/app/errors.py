class ConflictError(RuntimeError):
    """A write transaction is based on an obsolete committed revision."""


class ClosedTransactionError(RuntimeError):
    """The transaction is no longer usable."""
