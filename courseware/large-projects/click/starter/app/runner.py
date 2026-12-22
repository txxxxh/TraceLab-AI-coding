from .actions import render
from .cache import Cache, fingerprint
from .graph import plan
from .manifest import safe_path, validate
from .publish import publish


def run(workspace, manifest, targets, variables):
    manifest = validate(manifest, workspace)
    tasks = manifest["tasks"]
    order = plan(tasks, targets)
    cache = Cache(workspace)
    report = {"executed": [], "cached": []}
    for name in order:
        task = tasks[name]
        output = safe_path(workspace, task["output"])
        inputs = [safe_path(workspace, item["file"]).read_bytes() for item in task["inputs"]]
        key = fingerprint(task, inputs, [], variables)
        if cache.hit(name, key, output):
            report["cached"].append(name)
            continue
        result = render(task["action"], inputs, variables)
        publish(output, result)
        cache.record(name, key, output)
        report["executed"].append(name)
    return report
