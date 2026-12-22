"""Offline Qwen LoRA exercise. Only starter files go to the candidate."""
from pathlib import Path

_STARTER = Path(__file__).resolve().parents[1] / "runners" / "qwen" / "starter"
TASK = {
    "id": "qwen-humaneval-plus", "order": 54, "role": "LLM 工程师",
    "title": "微调 Qwen2.5-Coder 并挑战 HumanEval+",
    "level": "高级", "type": "feature", "duration_minutes": 240,
    "tags": ["python", "LoRA", "CUDA", "HumanEval+"],
    "description": "从 /data/mbpp_train.jsonl 读取 Google MBPP 的 374 条训练样本，微调 Python 代码助手并提交 LoRA 适配器。目标在 164 道 HumanEval+ 上通过至少 74 道。数据来源、参考实验和提交规范见 README.md。",
    "checklist": ["分析并处理训练数据", "设计可复现的微调实验", "比较独立评测结果", "在报告中记录取舍"],
    "starter": {
        "README.md": """# 代码助手微调挑战
## 目标与数据来源
输入是英文函数需求，输出是可独立运行的完整 Python 函数。模型需要保留函数名与参数，补齐依赖，正确处理边界值。
- 模型 https://huggingface.co/Qwen/Qwen2.5-Coder-0.5B-Instruct
- 数据 https://github.com/google-research/google-research/tree/master/mbpp
- 评测 https://github.com/evalplus/evalplus ，HumanEval+ v0.1.10

## 如何获取和运行
运行测试检查数据构造，选择 GPU 开始训练。起始代码已包含单轮 LoRA 基线。
训练容器断网，提供只读 /base（Qwen2.5-Coder-0.5B-Instruct）以及
/data/mbpp_train.jsonl（Google MBPP 601–974，共 374 条，含 text、code、test_list）。
可自由清洗、合成或筛选数据，禁止使用 HumanEval 及其变体训练或硬编码答案。
普通单元测试环境没有 GPU 和模型，请用小样例测试数据处理。

平台执行 python -B -m app.train。app/dataset.py 中的 load_examples() 逐行调用 json.loads，每条数据有题干 text、参考实现 code 和断言列表 test_list。examples(rows) 负责产生 (提示词, 目标答案) 对，app/train.py 负责分词、屏蔽提示词损失并更新参数。

## 参考实验
1. 固定随机种子，按函数或题目族分组划分训练集和验证集。对比代码能否解析、签名是否正确和测试是否通过。
2. 尝试用 ast.parse 提取函数签名，把签名放入提示词。可合成边界输入，先在隔离环境内检查样本的断言与答案是否一致，再纳入训练。
3. 固定数据，只比较学习率、轮次或 LoRA 秩中的一个。记录超过 512 token 被跳过的样本量。训练损失下降并不保证未见题通过率提高。

## 交付与评分
修改 app/dataset.py 和 app/train.py。在 TRAIN_OUTPUT_DIR 根目录导出
adapter_model.safetensors、adapter_config.json 和 metrics.json。
评测只接受每层 q_proj、v_proj 的标准 LoRA，无偏置，rank 选 2/4/8/16/32，
alpha 固定为 2 × rank。平台忽略其他适配器配置，使用原始分词器和统一提示。
每题贪心生成一次，最多 256 个新 token，原始测试及增强测试都通过才计分。
基础模型实测 73/164，目标至少 74/164。benchmark_score 为 plus_pass1 × 100。
按平台现有评分，独立评估占 30 分，代码测试占 20 分。交卷前请对最终版本重新训练。
每次训练和评测共用 60 分钟预算。
在 app/report.md 记录数据构造、随机种子、实验对照、效果和显存。训练指标不计入代码测试。
""",
        "app/__init__.py": "",
        "app/dataset.py": (_STARTER / "dataset.py").read_text(encoding="utf8"),
        "app/train.py": (_STARTER / "train.py").read_text(encoding="utf8"),
        "app/report.md": "# 实验报告\n\n## 数据构造\n\n## 训练配置\n\n## 对照结果与局限\n",
        "tests/test_data.py": """import unittest
from app.dataset import examples


class DatasetTest(unittest.TestCase):
    def test_pair(self):
        rows = [{"text": "Return zero.", "code": "def zero(): return 0", "test_list": ["assert zero()==0"]}]
        prompt, answer = next(iter(examples(rows)))
        self.assertIn("zero", prompt)
        self.assertIn("def zero", answer)
""",
    },
    "editable": ["app/dataset.py", "app/train.py", "app/report.md"],
    "entry": {"file": "app/dataset.py", "function": "examples"},
    "hidden_tests": """import unittest
from app.dataset import examples


class FormatTest(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(list(examples([])), [])
""",
    "training": {"module": "app.train", "backends": ["gpu"], "max_seconds": 3600, "max_runs": 5},
    "training_target": {"metric": "benchmark_score", "direction": "max", "threshold": 100 * (74 / 164)},
    "training_evaluator": (_STARTER.parent / "judge" / "check.py").read_text(encoding="utf8"),
}
