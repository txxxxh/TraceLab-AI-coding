"""AI 产品经理：为客服助手设计可解释的发布门禁。"""

_README = '''# 客服助手回答发布门禁

某 SaaS 产品用 AI 草拟客服回复。误导性的“已完成退款”、过期帮助文档和无依据回答会造成真实用户损失。上线前，产品经理需要把发布、人工复核和转人工的边界做成可运行的规则，并留下可讨论的产品决策。

实现 `app/reply_gate.py` 的 `review_reply(ticket, draft, sources, config)`。不得调用外部服务，也不得修改输入。返回 `{"decision": ..., "reasons": [...]}`，其中 decision 只能是 `publish`、`review`、`handoff`。reasons 按下述规则的顺序输出，且每种原因最多出现一次。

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

请在平台的分析笔记中补充：你会如何向客服人员解释这三个状态，以及上线前还需要哪些人工抽检和反馈指标。考官会人工检查这部分；自动测试只覆盖函数行为。
'''

_STARTER = '''"""客服回复发布门禁。"""


def review_reply(ticket, draft, sources, config):
    """返回 decision 与按优先级排列的 reasons。"""
    raise NotImplementedError
'''

_VISIBLE = '''import unittest
from app.reply_gate import review_reply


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
'''

_HIDDEN = '''import copy
import unittest
from app.reply_gate import review_reply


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
'''

TASK = {
    "id": "ai-pm-reply-gate", "order": 40, "role": "AI 产品经理",
    "title": "设计 AI 客服回答发布门禁", "level": "中高级", "type": "feature",
    "tags": ["python", "ai-safety", "product-rules", "human-handoff"],
    "duration_minutes": 75,
    "description": "为真实客服流程定义可解释的 AI 回复发布、复核和转人工边界，处理引用有效性、敏感请求及未验证的操作声称。",
    "checklist": ["梳理发布与人工接管边界", "实现有序且去重的原因列表", "验证多风险叠加与文档时效边界", "在分析笔记写明解释和上线监测方案"],
    "starter": {"README.md": _README, "app/reply_gate.py": _STARTER, "tests/test_reply_gate.py": _VISIBLE},
    "editable": ["app/reply_gate.py"], "hidden_tests": _HIDDEN,
    "entry": {"file": "app/reply_gate.py", "function": "review_reply"},
}
