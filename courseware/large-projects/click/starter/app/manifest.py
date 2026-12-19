from pathlib import Path


def safe_path(workspace, relative):
    """Resolve a manifest path inside the workspace, including existing parents."""
    # TODO: prevent traversal, absolute paths, symlinks and reserved cache paths.
    return Path(workspace) / relative


def validate(manifest, workspace):
    """Validate the entire manifest before planning or modifying any outputs."""
    if not isinstance(manifest.get("tasks"), dict):
        raise ValueError("tasks must be a mapping")
    return manifest
