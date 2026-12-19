import hashlib
import json
from pathlib import Path


def digest(content):
    return hashlib.sha256(content).hexdigest()


def fingerprint(task, input_bytes, dependency_bytes, variables):
    # TODO: include ordered input contents, dependencies and effective variables.
    return digest(json.dumps(task, sort_keys=True).encode("utf8"))


class Cache:
    def __init__(self, workspace):
        self.path = Path(workspace) / ".flowcache.json"
        self.entries = {}

    def hit(self, task_id, key, output):
        return False

    def record(self, task_id, key, output):
        # TODO: persist validated fingerprint/output hash records atomically.
        pass
