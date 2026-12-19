def plan(tasks, targets):
    """Topologically order the target dependency closure using deterministic ties."""
    # Initial implementation only includes explicit targets.
    return sorted(set(targets))
