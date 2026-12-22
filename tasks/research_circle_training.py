"""Feature engineering exercise with a runnable linear baseline."""

TASK = {
    "id": "research-circle-training", "order": 53, "role": "Research Scientist",
    "title": "训练圆形区域二分类器", "level": "中级", "type": "feature",
    "duration_minutes": 60, "tags": ["python", "numpy", "cuda", "training"],
    "description": "使用训练脚本生成的 4096 个二维点，改进逻辑回归特征以识别单位圆内的点。独立测试集准确率目标为 97%。采样方式和对照实验见 README.md。",
    "checklist": ["运行线性基线", "补全二次特征", "运行测试并训练", "核对隐藏集准确率"],
    "starter": {
        "README.md": """# 圆内还是圆外？

## 数据来源与获取
无需下载数据。app/train.py 中的 NumPy default_rng(42) 生成形状为 (4096, 2) 的 float32 数组。独立评测重新采样 10000 个点，训练时看不到这些点。
在 [-1.5, 1.5]² 内均匀采样，单位圆内部和边界标为 1，其余为 0。
## 参考方法
画几个半径相同、方向不同的点，观察哪些特征能表示到原点的距离。固定数据和优化器，对比线性项、平方项以及交叉项的作用。可另建包含圆心和边界两侧的单元测试。始终按规定列序导出权重。
每场最多 5 次，每次 3 分钟。训练脚本负责 500 次梯度更新。

## 操作与验收
先点“开始训练”记录基线。修改 app/model.py 的 design 函数，将每行
[x, y] 映射为 [1, x, y, x², xy, y²]，保持输入不变。再运行测试并重新训练。
CPU 使用 NumPy，GPU 使用 PyTorch CUDA。特征构造在 CPU 完成。
训练脚本保存 model.json（上述顺序的六个权重）和 metrics.json。
平台用独立样本按加权和 ≥ 0 判为圆内，要求 holdout_accuracy ≥ 0.97。
""",
        "app/__init__.py": "",
        "app/model.py": """import numpy as np


def design(points):
    x, y = points.T
    # TODO: replace the three zero columns with quadratic features.
    return np.column_stack((np.ones_like(x), x, y, x*0, y*0, y*0))
""",
        "app/train.py": """import json
import os
from pathlib import Path

import numpy as np
from .model import design


def train():
    points = np.random.default_rng(42).uniform(-1.5, 1.5, (4096, 2)).astype('float32')
    X = design(points)
    y = ((points**2).sum(axis=1) <= 1).astype('float32')
    w = np.zeros(6, dtype='float32')
    if os.getenv('TRAIN_BACKEND', 'cpu') == 'gpu':
        import torch
        X, y, w = [torch.as_tensor(a, device='cuda') for a in (X, y, w)]
        print('CUDA:', torch.cuda.get_device_name(), flush=True)
        exp = torch.exp
    else:
        exp = np.exp

    for step in range(500):
        p = 1 / (1 + exp(-(X @ w)))
        w -= 2 * (X.T @ (p - y)) / len(y)
    accuracy = ((X @ w >= 0) == y).sum().item() / len(y)
    print('train_accuracy', accuracy)
    out = Path(os.environ['TRAIN_OUTPUT_DIR'])
    (out / 'model.json').write_text(json.dumps({'weights': w.tolist()}))
    (out / 'metrics.json').write_text(json.dumps({'train_accuracy': accuracy}))


if __name__ == '__main__':
    train()
""",
        "tests/test_model.py": """import unittest
import numpy as np
from app.model import design


class PublicTest(unittest.TestCase):
    def test_features(self):
        np.testing.assert_allclose(design(np.array([[2., -3.]])), [[1, 2, -3, 4, -6, 9]])
""",
    },
    "editable": ["app/model.py"],
    "entry": {"file": "app/model.py", "function": "design"},
    "hidden_tests": """import unittest
import numpy as np
from app.model import design


class HiddenTest(unittest.TestCase):
    def test_batch(self):
        a = np.random.default_rng(19).normal(size=(37, 2))
        original = a.copy()
        x, y = original.T
        np.testing.assert_allclose(design(a), np.column_stack((np.ones(len(a)), x, y, x*x, x*y, y*y)))
        np.testing.assert_array_equal(a, original)
""",
    "training": {"module": "app.train", "backends": ["cpu", "gpu"], "max_seconds": 180, "max_runs": 5},
    "training_target": {"metric": "holdout_accuracy", "direction": "max", "threshold": 0.97},
    "training_evaluator": """import json
import os
from pathlib import Path
import numpy as np

model = json.loads((Path(os.environ['TRAIN_MODEL_DIR']) / 'model.json').read_text())
w = np.asarray(model['weights'], dtype=float)
if w.shape != (6,) or not np.isfinite(w).all():
    raise ValueError('expected six finite weights')
x, y = np.random.default_rng(875).uniform(-1.5, 1.5, (2, 10000))
scores = np.column_stack((np.ones(len(x)), x, y, x*x, x*y, y*y)) @ w
accuracy = float(np.mean((scores >= 0) == (x*x + y*y <= 1)))
(Path(os.environ['TRAIN_SCORE_DIR']) / 'verified_metrics.json').write_text(
    json.dumps({'holdout_accuracy': accuracy}))
""",
}
