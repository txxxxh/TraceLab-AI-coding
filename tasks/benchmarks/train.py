import json
import os
from pathlib import Path
from .search import optimize
from .validation import summarize
from lab.engine import evaluate
from lab.scenario import replay


def train():
    # TODO: 实验记录、独立验证、导出前一致性检查
    policy = optimize(list(range(12)), 42)
    metrics = evaluate(policy, list(range(12, 18)), replay)
    print(metrics, flush=True)
    output = Path(os.environ['TRAIN_OUTPUT_DIR'])
    (output / 'policy.json').write_text(json.dumps(policy, allow_nan=False))
    (output / 'metrics.json').write_text(json.dumps(metrics, allow_nan=False))


if __name__ == '__main__':
    train()
