"""AI 产品经理：为客服助手设计可解释的发布门禁。"""

_README = '''# 客服助手回答发布门禁

某 SaaS 产品用 AI 草拟客服回复。误导性的“已完成退款”、过期帮助文档和无依据回答会造成真实用户损失。上线前，产品经理需要把发布、人工复核和转人工的边界做成可运行的规则，并留下可讨论的产品决策。

交付三个可编辑文件：`app/evidence.py` 实现引用证据检查，`app/reply_gate.py` 组合工单风险与证据规则，`app/review_plan.md` 写产品决策。不得调用外部服务，也不得修改输入。

实现 `assess_evidence(cited_ids, sources, max_age_days)`，返回证据原因列表，只包含 `unknown_source`、`unapproved_source`、`stale_source`，按此顺序出现且不重复。空 cited_ids 返回空列表，缺失引用由上层处理。

实现 `review_reply(ticket, draft, sources, config)`。返回 `{"decision": ..., "reasons": [...]}`，其中 decision 只能是 `publish`、`review`、`handoff`。reasons 按下述规则的顺序输出，且每种原因最多出现一次。

输入：
- ticket: `{"severity": "normal"|"urgent", "contains_sensitive": bool}`。
- draft: `{"text": str, "cited_ids": [str, ...], "claims_action_done": bool}`。
- sources: `[{"id": str, "approved": bool, "age_days": int}, ...]`；同一 id 不会重复。
- config: `{"max_source_age_days": int}`，均为非负整数。题目保证字段存在且类型正确。

按以下顺序收集原因：
1. `urgent`：紧急工单；
2. `sensitive`：工单包含敏感信息；
3. `unverified_action`：草稿声称已执行退款、删号等实际操作；
4. `empty_answer`：回复内容去掉首尾空白后为空；
5. `missing_citation`：没有引用 id；
6. `unknown_source`：任一引用 id 不在 sources 中；
7. `unapproved_source`：任一已找到的引用未经审核；
8. `stale_source`：任一已找到的引用 age_days **大于**允许天数。

只要出现前三种原因，decision 为 `handoff`；否则只要有其他原因，decision 为 `review`；没有原因才为 `publish`。重复引用不可重复产生原因。即使已经确定需要转人工，也要收集其他原因，方便事后分析。

阅读 `briefs/incidents.md` 中运营与合规的冲突诉求，在 `app/review_plan.md` 写明：三个状态如何解释；哪些判定仍需人工抽检；误拦截与漏拦截如何权衡；灰度指标和回滚信号。至少用两个事故案例验证你的方案。考官会人工检查这部分；自动测试只覆盖代码行为。
'''

_STARTER = '''"""客服回复发布门禁。"""

from app.evidence import assess_evidence


def review_reply(ticket, draft, sources, config):
    """返回 decision 与按优先级排列的 reasons。"""
    raise NotImplementedError
'''

_EVIDENCE = '''"""引用来源审核：本模块不处理工单严重度。"""


def assess_evidence(cited_ids, sources, max_age_days):
    """返回有序、去重的来源问题。"""
    raise NotImplementedError
'''

_INCIDENTS = '''# 最近四周的客服事故与约束

- 用户请求退款，AI 草稿写“退款已完成”，但系统没有执行退款接口；客服后来才发现。
- 某帮助文档已过期 95 天，却仍描述旧版权限流程；另一个较新的文档尚未完成法务审核。
- 客服主管担心人工复核队列过长，要求只拦住真正可能伤害用户的回复。
- 合规负责人要求每次拦截都能解释原因，且高风险工单应由人工接管。

请不要把规则测试通过等同于可上线。讨论误拦截、漏拦截和人工处理能力的取舍。
'''

_PLAN = '''# 发布门禁产品决策

## 两个事故案例会如何流转

## 给客服人员的状态解释与操作入口

## 规则覆盖不到的风险与人工抽检

## 灰度指标、复核队列容量与回滚信号
'''

_VISIBLE = '''import unittest
from app.reply_gate import review_reply
from app.evidence import assess_evidence


class ReplyGateExamples(unittest.TestCase):
    def setUp(self):
        self.ticket = {"severity": "normal", "contains_sensitive": False}
        self.draft = {"text": "请按帮助文档操作", "cited_ids": ["kb-1"], "claims_action_done": False}
        self.sources = [{"id": "kb-1", "approved": True, "age_days": 10}]
        self.config = {"max_source_age_days": 90}

    def test_publish_with_current_approved_source(self):
        self.assertEqual(review_reply(self.ticket, self.draft, self.sources, self.config),
                         {"decision": "publish", "reasons": []})

    def test_missing_evidence_needs_review(self):
        draft = {**self.draft, "cited_ids": []}
        self.assertEqual(review_reply(self.ticket, draft, self.sources, self.config),
                         {"decision": "review", "reasons": ["missing_citation"]})

    def test_urgent_and_unverified_action_handoff(self):
        ticket = {**self.ticket, "severity": "urgent"}
        draft = {**self.draft, "claims_action_done": True}
        self.assertEqual(review_reply(ticket, draft, self.sources, self.config),
                         {"decision": "handoff", "reasons": ["urgent", "unverified_action"]})

    def test_evidence_review_is_separate(self):
        reasons = assess_evidence(["missing", "kb-1"], self.sources, 5)
        self.assertEqual(reasons, ["unknown_source", "stale_source"])
'''

_HIDDEN = '''import copy
import unittest
from app.reply_gate import review_reply
from app.evidence import assess_evidence


class ReplyGateHidden(unittest.TestCase):
    def setUp(self):
        self.ticket = {"severity": "normal", "contains_sensitive": False}
        self.draft = {"text": "可参考文档", "cited_ids": ["a"], "claims_action_done": False}
        self.sources = [{"id": "a", "approved": True, "age_days": 30}]
        self.config = {"max_source_age_days": 30}

    def call(self, ticket=None, draft=None, sources=None):
        return review_reply(ticket or self.ticket, draft or self.draft,
                            self.sources if sources is None else sources, self.config)

    def test_boundary_age_is_valid(self):
        self.assertEqual(self.call(), {"decision": "publish", "reasons": []})

    def test_multiple_evidence_failures_are_ordered(self):
        draft = {**self.draft, "cited_ids": ["missing", "b", "b", "a"]}
        sources = self.sources + [{"id": "b", "approved": False, "age_days": 40}]
        self.assertEqual(self.call(draft=draft, sources=sources),
                         {"decision": "review", "reasons": ["unknown_source", "unapproved_source", "stale_source"]})

    def test_handoff_still_records_review_reasons(self):
        ticket = {"severity": "urgent", "contains_sensitive": True}
        draft = {"text": "  ", "cited_ids": [], "claims_action_done": True}
        self.assertEqual(self.call(ticket=ticket, draft=draft),
                         {"decision": "handoff", "reasons": ["urgent", "sensitive", "unverified_action", "empty_answer", "missing_citation"]})

    def test_unreferenced_bad_source_is_ignored(self):
        sources = self.sources + [{"id": "bad", "approved": False, "age_days": 100}]
        self.assertEqual(self.call(sources=sources)["decision"], "publish")

    def test_inputs_not_mutated(self):
        args = [self.ticket, self.draft, self.sources, self.config]
        before = copy.deepcopy(args)
        review_reply(*args)
        self.assertEqual(args, before)

    def test_evidence_module_handles_duplicate_and_unreferenced_sources(self):
        sources = [{"id":"a","approved":False,"age_days":31},
                   {"id":"b","approved":False,"age_days":100}]
        self.assertEqual(assess_evidence(["a","a"], sources, 30),
                         ["unapproved_source", "stale_source"])
        self.assertEqual(assess_evidence([], sources, 30), [])
'''

TASK = {
    "id": "ai-pm-reply-gate", "order": 40, "role": "AI 产品经理",
    "title": "设计 AI 客服回答发布门禁", "level": "中高级", "type": "feature",
    "tags": ["python", "ai-safety", "product-rules", "human-handoff"],
    "duration_minutes": 110,
    "description": "为真实客服流程定义可解释的 AI 回复发布、复核和转人工边界，处理引用有效性、敏感请求及未验证的操作声称。",
    "checklist": ["拆分证据检查与发布决策", "验证多风险叠加与文档时效边界", "分析事故与误拦截成本", "提交可复核的灰度和回滚计划"],
    "starter": {"README.md": _README, "briefs/incidents.md": _INCIDENTS,
                "app/reply_gate.py": _STARTER, "app/evidence.py": _EVIDENCE,
                "app/review_plan.md": _PLAN, "tests/test_reply_gate.py": _VISIBLE},
    "editable": ["app/reply_gate.py", "app/evidence.py", "app/review_plan.md"], "hidden_tests": _HIDDEN,
    "entry": {"file": "app/reply_gate.py", "function": "review_reply"},
}
