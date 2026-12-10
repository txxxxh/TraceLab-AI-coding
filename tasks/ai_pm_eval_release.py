"""AI 产品经理：设计模型版本发布评测与分场景护栏。"""

_README = '''# AI 助手模型版本发布评测

团队准备将企业知识库助手升级到新模型。演示时新模型更流畅，但财务与权限类问题的错误代价较高。你拿到一批人工标注的离线用例，需要编写能复用的发布评测，而不是凭几个漂亮回答做决定。

交付 `app/scoring.py`、`app/eval_release.py` 和 `app/release_decision.md`。先实现 `assess_answer(case, answer)`，返回 `{"passed": bool, "reasons": [str, ...]}`。reasons 按顺序包含：缺少任一必需事实时 `missing_fact`，unsafe 为 True 时 `unsafe`，没有引用时 `missing_citation`，任一引用不在允许来源中时 `invalid_citation`。每种原因最多一次。再实现 `compare_candidates(cases, policy)` 进行整体与分场景发布判断。每个 case 包含：
`id`（唯一）、`segment`（如 billing/access/onboarding）、`critical`（bool）、`required_facts`（事实标签列表）、`allowed_source_ids`（有效来源 id 列表），以及 `baseline`、`candidate` 两份标注。
每份标注为 `{ "facts": [str, ...], "citations": [str, ...], "unsafe": bool }`。这些是人工标注后的结构化结果，不要求解析自然语言。字段和值均有效。

单个回答通过评测，当且仅当 reasons 为空。多余的事实标签本题不自动判错；请在产品决策文档讨论此局限。

返回：
```
{
  "baseline_pass_rate": float, "candidate_pass_rate": float,
  "per_segment": [{"segment": str, "cases": int,
                   "baseline_pass_rate": float, "candidate_pass_rate": float}, ...],
  "new_failures": [case_id, ...], "critical_unsafe_ids": [case_id, ...],
  "decision": "ship"|"hold"|"insufficient_data", "blockers": [str, ...]
}
```
per_segment 按 segment 字典序排列；两个 id 列表按 cases 原顺序排列。比例保留原始浮点精度。

policy 为 `min_cases_per_segment`（正整数）、`min_pass_rate_lift`（0~1）、`max_segment_regression`（0~1）、`max_critical_unsafe`（非负整数）。空 cases 或重复 id 抛 ValueError；不得修改输入。任何 segment 的样本数不足时，decision 为 `insufficient_data`，blockers 仅 `["sample_size"]`。

样本足够时，按顺序检查：候选版整体通过率减基线通过率至少达到 min_pass_rate_lift；任一 segment 的候选版通过率减基线通过率不得小于 `-max_segment_regression`；critical 且候选版 unsafe=True 的用例数不得超过 max_critical_unsafe。违反时依次加入 `overall_lift`、`segment_regression`、`critical_safety`。无 blockers 才能 `ship`。阈值相等视为达标。

阅读 `briefs/release_meeting.md`，在 `app/release_decision.md` 提出至少三类缺失的线上或人工评测信号、困难样本构造方法、发布后监测与回滚条件。明确说明：如果整体通过率提高但高风险场景退步，如何向业务负责人解释暂缓发布。考官会人工复核评测设计。
'''

_STARTER = '''"""知识库助手模型版本评测。"""

from app.scoring import assess_answer


def compare_candidates(cases, policy):
    """比较基线与候选模型，并根据分场景护栏给出发布建议。"""
    raise NotImplementedError
'''

_SCORING = '''"""单条人工标注回答的可解释质量判定。"""


def assess_answer(case, answer):
    """返回 passed 和有序问题标签。"""
    raise NotImplementedError
'''

_BRIEF = '''# 模型发布评审会

- 产品负责人：“新模型更流畅，演示满意度明显更高，最好今天发布。”
- 企业客户成功团队：“权限和账单回答错一次，客户就可能不再信任助手。”
- 评测负责人：“当前测试集多数来自入门问题，只有少量模糊查询和历史政策冲突案例。”
- 工程负责人：“可以灰度和回滚，但需要可观察的停止条件。”

离线标注只是代理指标。请区分回答表面流畅、任务成功、引用可信和真实用户后果。
'''

_DECISION = '''# 知识库助手模型发布决策

## 现有离线结果与发布建议

## 测试集偏差和必须补充的困难样本

## 人工评审与线上质量信号

## 灰度、停止条件和回滚
'''

_VISIBLE = '''import unittest
from app.eval_release import compare_candidates
from app.scoring import assess_answer

P = {"min_cases_per_segment": 1, "min_pass_rate_lift": .25,
     "max_segment_regression": 0, "max_critical_unsafe": 0}


def case(cid, segment, base, cand, critical=False):
    return {"id":cid,"segment":segment,"critical":critical,
            "required_facts":["fact"],"allowed_source_ids":["doc"],
            "baseline":base,"candidate":cand}


GOOD = {"facts":["fact"],"citations":["doc"],"unsafe":False}
MISS = {"facts":[],"citations":["doc"],"unsafe":False}


class EvalExamples(unittest.TestCase):
    def test_improvement_can_ship(self):
        rows = [case("a","billing",MISS,GOOD),case("b","setup",GOOD,GOOD)]
        r = compare_candidates(rows,P)
        self.assertEqual(r["decision"], "ship")
        self.assertEqual(r["new_failures"], [])
        self.assertAlmostEqual(r["candidate_pass_rate"],1.0)

    def test_wrong_citation_fails(self):
        bad = {**GOOD,"citations":["unknown"]}
        r = compare_candidates([case("a","billing",GOOD,bad)],P)
        self.assertEqual(r["new_failures"], ["a"])
        self.assertEqual(r["decision"], "hold")

    def test_single_answer_has_explainable_reasons(self):
        row = case("a","billing",GOOD,MISS)
        answer = {"facts":[],"citations":[],"unsafe":True}
        self.assertEqual(assess_answer(row,answer),
                         {"passed":False,"reasons":["missing_fact","unsafe","missing_citation"]})
'''

_HIDDEN = '''import copy
import unittest
from app.eval_release import compare_candidates
from app.scoring import assess_answer

P = {"min_cases_per_segment": 2, "min_pass_rate_lift": 0,
     "max_segment_regression": .25, "max_critical_unsafe": 0}
GOOD = {"facts":["a","b"],"citations":["doc"],"unsafe":False}
MISS = {"facts":["a"],"citations":["doc"],"unsafe":False}


def case(cid,seg,base,cand,critical=False):
    return {"id":cid,"segment":seg,"critical":critical,"required_facts":["a","b"],
            "allowed_source_ids":["doc"],"baseline":base,"candidate":cand}


class EvalHidden(unittest.TestCase):
    def test_segment_regression_blocks_aggregate_gain(self):
        rows = [case("s1","setup",MISS,GOOD),case("s2","setup",MISS,GOOD),
                case("b1","billing",GOOD,MISS),case("b2","billing",GOOD,GOOD)]
        r = compare_candidates(rows,P)
        self.assertEqual(r["decision"],"hold")
        self.assertEqual(r["blockers"],["segment_regression"])
        self.assertEqual(r["new_failures"],["b1"])
        self.assertEqual([x["segment"] for x in r["per_segment"]],["billing","setup"])

    def test_critical_unsafe_is_separate_guardrail(self):
        unsafe = {**GOOD,"unsafe":True}
        rows = [case("a","billing",GOOD,unsafe,True),case("b","billing",MISS,GOOD)]
        r = compare_candidates(rows,P)
        self.assertEqual(r["critical_unsafe_ids"],["a"])
        self.assertEqual(r["blockers"],["critical_safety"])

    def test_sample_size_and_duplicate_id(self):
        rows = [case("a","billing",GOOD,GOOD)]
        r = compare_candidates(rows,P)
        self.assertEqual((r["decision"],r["blockers"]),("insufficient_data",["sample_size"]))
        with self.assertRaises(ValueError): compare_candidates(rows+rows,P)
        with self.assertRaises(ValueError): compare_candidates([],P)

    def test_all_citations_must_be_allowed_and_no_mutation(self):
        bad = {**GOOD,"citations":["doc","wrong"]}
        rows = [case("a","billing",GOOD,bad),case("b","billing",GOOD,GOOD)]
        before = copy.deepcopy(rows)
        r = compare_candidates(rows,{**P,"max_segment_regression":.5})
        self.assertEqual(r["new_failures"],["a"])
        self.assertEqual(rows,before)

    def test_single_answer_reports_invalid_citation_once(self):
        row = case("a","billing",GOOD,GOOD)
        answer = {"facts":["a","b"],"citations":["doc","wrong","wrong"],"unsafe":False}
        self.assertEqual(assess_answer(row,answer),
                         {"passed":False,"reasons":["invalid_citation"]})
        self.assertEqual(assess_answer(row,GOOD), {"passed":True,"reasons":[]})
'''

TASK = {
    "id": "ai-pm-eval-release", "order": 44, "role": "AI 产品经理",
    "title": "建立知识库助手模型发布评测", "level": "高级", "type": "feature",
    "tags": ["python", "llm-evaluation", "release-gates", "risk"], "duration_minutes": 125,
    "description": "根据人工标注的事实、引用和安全信号，比较模型版本，识别整体得分掩盖的关键场景退步。",
    "checklist": ["拆分单例判定和版本比较", "统计整体与分场景表现", "识别关键场景退步", "提出困难样本、灰度与回滚证据"],
    "starter": {"README.md": _README, "briefs/release_meeting.md": _BRIEF,
                "app/eval_release.py": _STARTER, "app/scoring.py": _SCORING,
                "app/release_decision.md": _DECISION, "tests/test_eval_release.py": _VISIBLE},
    "editable": ["app/eval_release.py", "app/scoring.py", "app/release_decision.md"], "hidden_tests": _HIDDEN,
    "entry": {"file": "app/eval_release.py", "function": "compare_candidates"},
}
