import json
from pathlib import Path
from tinydb.storages import Storage


class AtomicStorage(Storage):
    def __init__(self, path):
        self.path = Path(path)

    def read(self):
        if not self.path.exists():
            return None
        return json.loads(self.path.read_text(encoding="utf8"))

    def write(self, data):
        # Existing baseline: vulnerable to partial writes. Replace with atomic publication.
        self.path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf8")
