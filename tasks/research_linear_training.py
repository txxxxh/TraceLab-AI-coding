"""End-to-end training question for the CPU/GPU worker flow."""

TASK = {
    "id": "research-linear-training", "order": 52, "role": "Research Scientist",
    "title": "训练并交付可复现的线性预测模型", "level": "中级", "type": "feature",
    "tags": ["python", "numpy", "training", "regression"], "duration_minutes": 180,
    "description": "从随题提供的 data/train.csv 读取 9 组观测值，拟合一元线性模型并导出参数。独立样本均方误差须不超过 0.01。数据格式和拟合建议见 README.md。",
    "checklist": ["实现模型拟合与预测", "读取训练集并固定随机种子", "训练结果写入 TRAIN_OUTPUT_DIR",
                  "产出 model.json 和 metrics.json", "运行单元测试与独立训练任务"],
    "starter": {
        "README.md": """# 线性预测模型训练

## 数据来源与获取
这是平台构造的无噪声数值样本。工作区的 data/train.csv 有标题行 x,y 和 9 行数据，x 从 -4 到 4。无需联网，用 csv.DictReader 逐行读取并转为浮点数。评估会使用训练区间外的点，请勿按行号记答案。

## 参考方法
先用常数均值预测作为对照，再用中心化最小二乘拟合。先求 x、y 的均值，用两列偏差的乘积和除以 x 的偏差平方和得到斜率，再由均值求截距。为输入长度不一致或 x 方差为零定义处理方式。用另一组正负斜率样本检验函数是否通用。
初始代码含待实现部分，先通过代码测试再开始训练。每场最多 5 次，每次 10 分钟。CPU 足以完成本题，选择 GPU Worker 也不会自动把普通 Python 运算转到显卡。

## 接口与验收
实现 `app/model.py` 和 `app/train.py`。训练数据在 `data/train.csv`，列为 x,y。
模型形式为 y = slope * x + intercept。`fit_linear(xs, ys)` 返回 `(slope, intercept)`，
`predict(xs, slope, intercept)` 返回预测值列表。训练脚本须读取数据并固定随机种子，
把 `model.json`（含 slope、intercept）和 `metrics.json`（含 train_mse）写到
环境变量 `TRAIN_OUTPUT_DIR` 指向的目录。该目录可能是容器中的 `/output`。

先运行测试，再点“开始训练”。训练使用启动时的代码快照；可查看日志、指标和产物。
平台会在训练后用未公开的数据独立评估 `model.json`，目标是 holdout_mse ≤ 0.01。
本题允许 CPU/GPU 后端，示例数据很小，GPU 主要用于检验同一项目的远程执行流程。
""",
        "data/train.csv": "x,y\n-4,-7\n-3,-5\n-2,-3\n-1,-1\n0,1\n1,3\n2,5\n3,7\n4,9\n",
        "app/__init__.py": "",
        "app/model.py": """def fit_linear(xs, ys):
    \"\"\"Return slope and intercept for y = slope*x + intercept.\"\"\"
    raise NotImplementedError


def predict(xs, slope, intercept):
    raise NotImplementedError
""",
        "app/train.py": """\"\"\"Train a model and write model.json + metrics.json to TRAIN_OUTPUT_DIR.\"\"\"

from .model import fit_linear, predict


def train():
    # TODO: read data/train.csv, fit model, calculate MSE, save artifacts.
    raise NotImplementedError


if __name__ == '__main__':
    train()
""",
        "tests/test_model.py": """import unittest
from app.model import fit_linear, predict


class PublicTest(unittest.TestCase):
    def test_fit_and_predict(self):
        slope, intercept = fit_linear([-1, 0, 1], [-1, 1, 3])
        self.assertAlmostEqual(slope, 2, places=3)
        self.assertAlmostEqual(intercept, 1, places=3)
        self.assertEqual(len(predict([2, 3], slope, intercept)), 2)
""",
    },
    "editable": ["app/model.py", "app/train.py"],
    "hidden_tests": """import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from app.model import fit_linear, predict


class HiddenTest(unittest.TestCase):
    def test_fit_varied_samples(self):
        slope, intercept = fit_linear([2, 4, 8, 10], [7, 13, 25, 31])
        self.assertAlmostEqual(slope, 3, places=3)
        self.assertAlmostEqual(intercept, 1, places=3)
        self.assertAlmostEqual(predict([6], slope, intercept)[0], 19, places=3)

    def test_training_artifacts(self):
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run([sys.executable, '-B', '-m', 'app.train'],
                                    env={**os.environ, 'TRAIN_OUTPUT_DIR': folder},
                                    capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)
            model = json.loads((Path(folder) / 'model.json').read_text())
            metrics = json.loads((Path(folder) / 'metrics.json').read_text())
            self.assertAlmostEqual(model['slope'], 2, places=2)
            self.assertAlmostEqual(model['intercept'], 1, places=2)
            self.assertLess(metrics['train_mse'], 0.01)
""",
    "entry": {"file": "app/model.py", "function": "fit_linear"},
    "training": {"module": "app.train", "backends": ["cpu", "gpu"], "max_seconds": 600, "max_runs": 5},
    "training_target": {"metric": "holdout_mse", "direction": "min", "threshold": 0.01},
    "training_evaluator": """import json
import os
from pathlib import Path

model_dir = Path(os.environ['TRAIN_MODEL_DIR'])
score_dir = Path(os.environ['TRAIN_SCORE_DIR'])
model = json.loads((model_dir / 'model.json').read_text(encoding='utf-8'))
xs = [-9, -6, 5, 7, 11]
ys = [2 * x + 1 for x in xs]
predictions = [float(model['slope']) * x + float(model['intercept']) for x in xs]
mse = sum((actual - predicted) ** 2 for actual, predicted in zip(ys, predictions)) / len(xs)
(score_dir / 'verified_metrics.json').write_text(json.dumps({'holdout_mse': mse}), encoding='utf-8')
""",
}
