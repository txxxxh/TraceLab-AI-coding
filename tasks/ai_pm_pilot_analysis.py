"""AI 产品经理：评估客服 AI 助手灰度试运行。"""

_README = '''# 客服 AI 助手灰度试运行分析

客服团队把 AI 回复建议开放给一半客服人员。业务方看到几条成功案例就要求全量发布；你需要用会话级数据检查效果与护栏。数据已匿名化，每行是一场会话，`session_id` 应唯一。同一用户可以有多场会话，因此本题使用**会话**作为分析单位。

交付 `app/metrics.py`、`app/pilot.py` 和 `app/experiment_plan.md`。前者计算单组指标，后者组合发布判断；产品文档解释是否值得扩量。不得修改输入。每行：
`{"session_id": str, "arm": "control"|"treatment", "completed": bool, "ai_used": bool, "corrected": bool, "handoff": bool, "cost_cents": int}`。
control 行保证 ai_used/corrected/handoff 为 False 且 cost_cents 为 0；treatment 行中 corrected/handoff 只有在 ai_used 为 True 时才可能为 True。数据类型与字段均有效。

policy 包含 `min_sessions_per_arm`（正整数）、`min_completion_lift`、`max_handoff_rate`、`max_correction_rate`（0~1）以及 `max_avg_cost_cents`（非负数）。

先实现 `summarize_arm(rows, treatment=False)`：control 模式返回 `{"sessions", "completion_rate"}`；treatment 模式额外返回 `adoption_rate`、`handoff_rate`、`correction_rate`、`avg_cost_cents`。然后实现 `analyze_pilot(rows, policy)` 组合两组指标与发布护栏。

返回：
```
{
  "control": {"sessions": int, "completion_rate": float},
  "treatment": {"sessions": int, "completion_rate": float,
                "adoption_rate": float, "handoff_rate": float,
                "correction_rate": float, "avg_cost_cents": float},
  "completion_lift": float,
  "decision": "expand"|"hold"|"insufficient_data",
  "blockers": [str, ...]
}
```

所有比例保留原始浮点结果，不提前四舍五入。完成率以各组全部会话为分母；采用率为 treatment 中 ai_used 的比例；转人工率、人工修正率以 treatment 中 **ai_used 的会话数**为分母；平均成本以 treatment 全部会话为分母。分母为 0 时相应指标为 0.0。`completion_lift = treatment.completion_rate - control.completion_rate`。

先检查重复 session_id，重复则抛 `ValueError`。若任一组样本数小于 min_sessions_per_arm，返回 `insufficient_data`，blockers 仅为 `["sample_size"]`。样本足够时，按顺序检查：完成率提升至少达到 min_completion_lift；转人工率不高于 max_handoff_rate；修正率不高于 max_correction_rate；平均成本不高于 max_avg_cost_cents。未达标分别添加 `completion_lift`、`handoff_rate`、`correction_rate`、`avg_cost`。blockers 为空才 `expand`，否则 `hold`。阈值相等视为达标。

阅读 `briefs/stakeholders.md`，在 `app/experiment_plan.md` 写给业务负责人的结论：本题规则能回答什么、不能回答什么；是否存在样本选择偏差；哪种分层表现会改变你的决定；人工质量复核与分阶段扩量、回滚条件。须明确回应三个利益相关方的诉求。考官将人工复核该结论。
'''

_STARTER = '''"""灰度试运行分析。"""

from app.metrics import summarize_arm


def analyze_pilot(rows, policy):
    """计算两组指标并给出带原因的扩量建议。"""
    raise NotImplementedError
'''

_METRICS = '''"""会话级指标，供灰度分析与仪表盘复用。"""


def summarize_arm(rows, treatment=False):
    """按 README 的分母规则汇总单组会话。"""
    raise NotImplementedError
'''

_BRIEF = '''# 灰度复盘会上收到的三种声音

- 销售负责人：“有两家大客户称赞 AI 回复很快，希望本周全量发布。”
- 客服主管：“部分客服会默默修改 AI 草稿，完成率没下降不代表质量没问题。”
- 财务负责人：“平均成本看起来尚可，但少数复杂会话可能很贵。”

补充背景：分组按客服团队而非随机会话分配；新员工和资深员工的分布可能不均。当前数据只有会话级结果，没有用户满意度、错误严重度与成本尾部数据。
'''

_PLAN = '''# AI 客服助手灰度复盘与扩量建议

## 当前证据与结论

## 指标口径和样本偏差

## 三方诉求的取舍

## 需要补充的分层、质量抽检和成本尾部证据

## 分阶段扩量与回滚条件
'''

_VISIBLE = '''import unittest
from app.pilot import analyze_pilot
from app.metrics import summarize_arm

P = {"min_sessions_per_arm": 2, "min_completion_lift": .25,
     "max_handoff_rate": .5, "max_correction_rate": .5, "max_avg_cost_cents": 5}


def row(sid, arm, completed, ai_used=False, corrected=False, handoff=False, cost=0):
    return {"session_id": sid, "arm": arm, "completed": completed, "ai_used": ai_used,
            "corrected": corrected, "handoff": handoff, "cost_cents": cost}


class PilotExamples(unittest.TestCase):
    def test_expand_when_lift_and_guardrails_pass(self):
        rows = [row("c1", "control", True), row("c2", "control", False),
                row("t1", "treatment", True, True, cost=4),
                row("t2", "treatment", True, True, corrected=True, cost=6)]
        result = analyze_pilot(rows, P)
        self.assertEqual(result["decision"], "expand")
        self.assertEqual(result["blockers"], [])
        self.assertAlmostEqual(result["completion_lift"], .5)
        self.assertAlmostEqual(result["treatment"]["correction_rate"], .5)

    def test_small_sample_is_not_rollout_evidence(self):
        result = analyze_pilot([row("t1", "treatment", True, True)], P)
        self.assertEqual((result["decision"], result["blockers"]),
                         ("insufficient_data", ["sample_size"]))

    def test_metrics_module_uses_ai_user_denominator(self):
        rows = [row("t1", "treatment", True, True, corrected=True, cost=4),
                row("t2", "treatment", False, False, cost=0)]
        m = summarize_arm(rows, treatment=True)
        self.assertEqual(m["sessions"], 2)
        self.assertAlmostEqual(m["adoption_rate"], .5)
        self.assertAlmostEqual(m["correction_rate"], 1.0)
        self.assertAlmostEqual(m["avg_cost_cents"], 2.0)
'''

_HIDDEN = '''import copy
import unittest
from app.pilot import analyze_pilot
from app.metrics import summarize_arm

P = {"min_sessions_per_arm": 2, "min_completion_lift": .1,
     "max_handoff_rate": .25, "max_correction_rate": .25, "max_avg_cost_cents": 3}


def row(sid, arm, completed, ai_used=False, corrected=False, handoff=False, cost=0):
    return {"session_id": sid, "arm": arm, "completed": completed, "ai_used": ai_used,
            "corrected": corrected, "handoff": handoff, "cost_cents": cost}


class PilotHidden(unittest.TestCase):
    def test_denominators_and_all_blockers(self):
        rows = [row("c1", "control", True), row("c2", "control", True),
                row("t1", "treatment", True, True, True, True, 8),
                row("t2", "treatment", False, False, cost=0),
                row("t3", "treatment", False, True, True, False, 4),
                row("t4", "treatment", False, False, cost=0)]
        r = analyze_pilot(rows, P)
        self.assertEqual(r["control"], {"sessions": 2, "completion_rate": 1.0})
        self.assertEqual(r["treatment"]["sessions"], 4)
        self.assertAlmostEqual(r["treatment"]["adoption_rate"], .5)
        self.assertAlmostEqual(r["treatment"]["handoff_rate"], .5)
        self.assertAlmostEqual(r["treatment"]["correction_rate"], 1.0)
        self.assertAlmostEqual(r["treatment"]["avg_cost_cents"], 3.0)
        self.assertEqual(r["blockers"], ["completion_lift", "handoff_rate", "correction_rate"])
        self.assertEqual(r["decision"], "hold")

    def test_zero_ai_use_rates_are_zero(self):
        rows = [row("c1", "control", False), row("c2", "control", False),
                row("t1", "treatment", True), row("t2", "treatment", True)]
        r = analyze_pilot(rows, P)
        self.assertEqual(r["treatment"]["handoff_rate"], 0.0)
        self.assertEqual(r["treatment"]["correction_rate"], 0.0)
        self.assertEqual(r["treatment"]["adoption_rate"], 0.0)

    def test_duplicate_session_rejected(self):
        rows = [row("x", "control", True), row("x", "treatment", True)]
        with self.assertRaises(ValueError): analyze_pilot(rows, P)

    def test_threshold_equality_and_no_mutation(self):
        policy = {**P, "min_completion_lift": .5, "max_avg_cost_cents": 2}
        rows = [row("c1", "control", True), row("c2", "control", False),
                row("t1", "treatment", True, True, cost=4), row("t2", "treatment", True)]
        before = copy.deepcopy((rows, policy))
        r = analyze_pilot(rows, policy)
        self.assertEqual(r["decision"], "expand")
        self.assertEqual((rows, policy), before)

    def test_metrics_module_handles_empty_and_control(self):
        self.assertEqual(summarize_arm([], treatment=False),
                         {"sessions":0,"completion_rate":0.0})
        self.assertEqual(summarize_arm([row("c1","control",True)], treatment=False),
                         {"sessions":1,"completion_rate":1.0})
        self.assertEqual(summarize_arm([], treatment=True),
                         {"sessions":0,"completion_rate":0.0,"adoption_rate":0.0,
                          "handoff_rate":0.0,"correction_rate":0.0,"avg_cost_cents":0.0})
'''

TASK = {
    "id": "ai-pm-pilot-analysis", "order": 41, "role": "AI 产品经理",
    "title": "评估客服 AI 助手灰度试运行", "level": "中高级", "type": "feature",
    "tags": ["python", "experiment", "product-metrics", "rollout"], "duration_minutes": 120,
    "description": "基于真实灰度发布会遇到的对照组、采用率、质量护栏和成本约束，形成可复核的扩量判断。",
    "checklist": ["拆分指标与发布护栏", "处理重复会话和样本不足", "解释分组偏差和指标盲区", "提出分阶段扩量及回滚方案"],
    "starter": {"README.md": _README, "briefs/stakeholders.md": _BRIEF,
                "app/pilot.py": _STARTER, "app/metrics.py": _METRICS,
                "app/experiment_plan.md": _PLAN, "tests/test_pilot.py": _VISIBLE},
    "editable": ["app/pilot.py", "app/metrics.py", "app/experiment_plan.md"], "hidden_tests": _HIDDEN,
    "entry": {"file": "app/pilot.py", "function": "analyze_pilot"},
}
