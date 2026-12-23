"""Container entry point. Materialize the pinned library only inside the private tmpfs."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from zipfile import ZipFile


def main():
    workspace = Path('/workspace')
    hidden = sys.argv[1:] == ['hidden']
    info = json.loads((workspace/'tests/runner.json').read_text(encoding='utf8'))
    root = Path(tempfile.mkdtemp(prefix='suite-'))
    # Only courseware archives staged by the server are extracted.
    with ZipFile(workspace/'runtime.zip') as archive:
        archive.extractall(root)
    shutil.copytree(workspace/'repo', root, dirs_exist_ok=True)
    if hidden:
        with ZipFile(workspace/'checks.zip') as archive:
            archive.extractall(root)
    else:
        shutil.copy2(workspace/'tests/test_public.py', root/'test_public.py')
    os.chdir(root)
    sys.path[:0] = [str(root/'src'), str(root)]
    os.environ.update(HOME='/tmp', PYTHONDONTWRITEBYTECODE='1', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',
                      MLFLOW_ENABLE_ARTIFACTS_PROGRESS_BAR='false', MLFLOW_TRACKING_URI=(root/'runs').as_uri(),
                      MLFLOW_ALLOW_FILE_STORE='true', MLFLOW_DISABLE_TELEMETRY='true',
                      HF_HUB_OFFLINE='1', TOKENIZERS_PARALLELISM='false')
    import pytest
    targets = info['tests'] if hidden else ['test_public.py']
    if hidden and info['id'] == 'marc':
        targets = json.loads(Path('selection.json').read_text())
    args = ['-q', '--tb=short', '--disable-warnings', '-p', 'no:cacheprovider', '--color=no']
    if info['id'] == 'tracing':
        args += ['-p', 'pytest_asyncio.plugin', '--asyncio-mode=auto']
    plugin = Counts()
    code = pytest.main(args + targets, plugins=[plugin])
    total = len(plugin.outcomes)
    passed = sum(plugin.outcomes.values())
    if info['id'] == 'liger' and 'torch' in sys.modules:
        import torch
        print('CUDA peak allocated MiB:', round(torch.cuda.max_memory_allocated() / 2**20, 2))
    print('EXPERT_RESULT', int(code), passed, total, flush=True)
    return int(code)


class Counts:
    def __init__(self):
        self.outcomes = {}

    def pytest_runtest_logreport(self, report):
        if report.failed:
            self.outcomes[report.nodeid] = False
        elif report.when == 'call' and report.passed:
            self.outcomes[report.nodeid] = True


if __name__ == '__main__':
    sys.exit(main())
