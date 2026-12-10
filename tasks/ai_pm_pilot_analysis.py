"""AI 产品经理：评估客服 AI 助手灰度试运行。"""

_README = '''# 客服 AI 助手灰度试运行分析

客服团队把 AI 回复建议开放给一半客服人员。业务方看到几条成功案例就要求全量发布；你需要用会话级数据检查效果与护栏。数据已匿名化，每行是一场会话，`session_id` 应唯一。同一用户可以有多场会话，因此本题使用**会话**作为分析单位。

实现 `app/pilot.py` 的 `analyze_pilot(rows, policy)`，不得修改输入。每行：
`{"session_id": str, "arm": "control"|"treatment", "completed": bool, "ai_used": bool, "corrected": bool, "handoff": bool, "cost_cents": int}`。
control 行保证 ai_used/corrected/handoff 为 False 且 cost_cents 为 0；treatment 行中 corrected/handoff 只有在 ai_used 为 True 时才可能为 True。数据类型与字段均有效。

policy 包含 `min_sessions_per_arm`（正整数）、`min_completion_lift`、`max_handoff_rate`、`max_correction_rate`（0~1）以及 `max_avg_cost_cents`（非负数）。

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

在分析笔记里写给业务负责人的结论：本题规则能回答什么、不能回答什么；全量发布前你还会查看哪些用户分层或人工质量样本。考官将人工复核该结论。
'''

_STARTER = '''"""灰度试运行分析。"""


def analyze_pilot(rows, policy):
    """计算两组指标并给出带原因的扩量建议。"""
    raise NotImplementedError
'''

_VISIBLE = '''import unittest
from app.pilot import analyze_pilot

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
'''

_HIDDEN = '''import copy
import unittest
from app.pilot import analyze_pilot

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
'''

TASK = {
    "id": "ai-pm-pilot-analysis", "order": 41, "role": "AI 产品经理",
    "title": "评估客服 AI 助手灰度试运行", "level": "中高级", "type": "feature",
    "tags": ["python", "experiment", "product-metrics", "rollout"], "duration_minutes": 90,
    "description": "基于真实灰度发布会遇到的对照组、采用率、质量护栏和成本约束，形成可复核的扩量判断。",
    "checklist": ["明确各指标分母", "处理重复会话和样本不足", "按优先级生成护栏阻断原因", "解释数据局限和下一步验证"],
    "starter": {"README.md": _README, "app/pilot.py": _STARTER, "tests/test_pilot.py": _VISIBLE},
    "editable": ["app/pilot.py"], "hidden_tests": _HIDDEN,
    "entry": {"file": "app/pilot.py", "function": "analyze_pilot"},
}
