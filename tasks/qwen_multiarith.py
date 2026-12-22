"""Offline arithmetic fine-tuning task."""
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1] / "runners" / "qwen"
_STARTER = _ROOT / "starter"

TASK = {
    "id": "qwen-multiarith", "order": 55, "role": "LLM 工程师", "level": "高级",
    "title": "微调 Qwen2.5-Coder 解多步算术应用题", "type": "feature", "duration_minutes": 240,
    "tags": ["python", "LoRA", "CUDA", "MultiArith"],
    "description": "使用 MultiArith 的 402 条去重训练样本微调 0.5B 模型。训练时从 /data/multiarith.json 读取问答，可合成运算树样本。测试集共 180 题，目标答对至少 36 题。数据来源、运行步骤与评分见 README.md。",
    "checklist": ["区分格式和计算错误", "构造无泄漏的验证集", "比较原始与增强数据", "交付 LoRA 权重和报告"],
    "starter": {
        "README.md": (_STARTER / "multiarith.md").read_text(encoding="utf8"),
        "app/__init__.py": "",
        "app/train.py": (_STARTER / "train.py").read_text(encoding="utf8"),
        "app/dataset.py": (_STARTER / "math_dataset.py").read_text(encoding="utf8"),
        "app/report.md": "# 算术微调实验\n\n## 数据划分与增强\n\n## 训练配置\n\n## 格式与准确率对照\n",
        "tests/test_data.py": """import unittest
from app.dataset import examples


class PairTest(unittest.TestCase):
    def test_example(self):
        row = {"question": "Six boxes of eight, remove thirteen. How many remain?", "final_ans": "35"}
        prompt, target = next(iter(examples([row])))
        self.assertIn(row["question"], prompt)
        self.assertEqual(target, "35")
""",
    },
    "editable": ["app/dataset.py", "app/train.py", "app/report.md"],
    "entry": {"file": "app/dataset.py", "function": "examples"},
    "hidden_tests": """import unittest
from app.dataset import examples


class FormatTest(unittest.TestCase):
    def test_integer(self):
        rows = [{"question": "Count the remaining pens", "final_ans": " 007 "}]
        pairs = list(examples(rows))
        self.assertIn("7", [answer for _, answer in pairs])
        for _, answer in pairs:
            self.assertRegex(answer, r"^[0-9]+$")
""",
    "training": {"module": "app.train", "backends": ["gpu"], "max_seconds": 3600, "max_runs": 5},
    "training_target": {"metric": "benchmark_score", "direction": "max", "threshold": 20},
    "training_evaluator": (_ROOT / "judge" / "math_check.py").read_text(encoding="utf8"),
}
