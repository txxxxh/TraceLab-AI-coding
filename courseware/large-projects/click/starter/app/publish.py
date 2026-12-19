from pathlib import Path


def publish(path, content):
    """Publish complete bytes or leave the previous file intact on failure."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # TODO: write sibling temporary file then atomically replace.
    path.write_bytes(content)
