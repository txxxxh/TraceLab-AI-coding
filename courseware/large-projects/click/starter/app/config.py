import json
from pathlib import Path


def load(path):
    return json.loads(Path(path).read_text(encoding="utf8"))


def resolve_variables(manifest, profile, environment, overrides):
    # Baseline: only the manifest defaults. Implement the defined precedence chain.
    return dict(manifest.get("vars", {}))
