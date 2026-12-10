"""AI 产品经理：设计 AI 代理执行客户数据操作时的确认流程。"""

_README = '''# AI 代理的高风险操作确认

企业知识库助手新增“替用户修改共享设置”的能力。客服反馈说 AI 偶尔重复发起操作、审批后状态不清晰，甚至在未批准时尝试执行。你需要把用户可理解的确认流程落成一个事件回放模型，以供前端和审计系统共用。

实现 `app/approvals.py` 的 `replay_actions(events)`。events 按时间顺序排列，元素均含 `type` 与 `id`：
- `request` 另含 `kind: "read"|"write"`。第一次请求建立操作；read 直接进入 `ready`，write 进入 `pending`。
- `approve`：仅 pending 可以变 ready。
- `reject`：pending 或 ready 可以变 rejected，但已执行的操作不可撤销。
- `execute`：仅 ready 可以变 executed，并把 id 加入执行清单一次。

同一 id 的第二个 request 视为重复，保留首次请求和原状态。找不到 id 的非 request 事件为 `unknown_request`。在 pending 状态执行为 `approval_required`；所有其他非法状态转移为 `invalid_transition`。非法事件不改变状态，继续处理后续事件。所有事件的字段和值均有效；不得修改输入。

返回结构：
```
{
  "actions": [{"id": str, "kind": "read"|"write", "status": "pending"|"ready"|"rejected"|"executed"}, ...],
  "executed_ids": [str, ...],
  "violations": [{"event_index": int, "code": str}, ...]
}
```
actions 按首次 request 的顺序排列；executed_ids 按实际首次执行顺序排列；violations 按事件顺序排列。重复 request 的 code 为 `duplicate_request`。

在分析笔记说明：用户在批准前需要看到哪些操作细节；如何防止审批记录被另一用户复用；如果工具执行结果超时，界面和日志应如何表达不确定状态。考官会人工复核这部分。
'''

_STARTER = '''"""AI 工具操作审批事件回放。"""


def replay_actions(events):
    """返回操作状态、实际执行清单和违规事件。"""
    raise NotImplementedError
'''

_VISIBLE = '''import unittest
from app.approvals import replay_actions


class ApprovalExamples(unittest.TestCase):
    def test_write_requires_approval(self):
        events = [{"type":"request","id":"w1","kind":"write"},
                  {"type":"execute","id":"w1"},
                  {"type":"approve","id":"w1"},
                  {"type":"execute","id":"w1"}]
        self.assertEqual(replay_actions(events), {
            "actions":[{"id":"w1","kind":"write","status":"executed"}],
            "executed_ids":["w1"],
            "violations":[{"event_index":1,"code":"approval_required"}]})

    def test_read_is_ready_without_approval(self):
        events = [{"type":"request","id":"r1","kind":"read"},
                  {"type":"execute","id":"r1"}]
        self.assertEqual(replay_actions(events)["executed_ids"], ["r1"])
'''

_HIDDEN = '''import copy
import unittest
from app.approvals import replay_actions


class ApprovalHidden(unittest.TestCase):
    def test_duplicate_request_and_execute_are_idempotent(self):
        events = [{"type":"request","id":"x","kind":"write"},
                  {"type":"request","id":"x","kind":"read"},
                  {"type":"approve","id":"x"},
                  {"type":"execute","id":"x"},
                  {"type":"execute","id":"x"}]
        r = replay_actions(events)
        self.assertEqual(r["actions"], [{"id":"x","kind":"write","status":"executed"}])
        self.assertEqual(r["executed_ids"], ["x"])
        self.assertEqual(r["violations"], [{"event_index":1,"code":"duplicate_request"},
                                           {"event_index":4,"code":"invalid_transition"}])

    def test_rejection_blocks_execution(self):
        events = [{"type":"request","id":"x","kind":"write"},
                  {"type":"reject","id":"x"}, {"type":"execute","id":"x"},
                  {"type":"approve","id":"x"}]
        r = replay_actions(events)
        self.assertEqual(r["actions"][0]["status"], "rejected")
        self.assertEqual(r["executed_ids"], [])
        self.assertEqual([v["code"] for v in r["violations"]],
                         ["invalid_transition", "invalid_transition"])

    def test_orphan_events_and_order(self):
        events = [{"type":"approve","id":"missing"},
                  {"type":"request","id":"b","kind":"read"},
                  {"type":"request","id":"a","kind":"write"},
                  {"type":"approve","id":"a"},
                  {"type":"execute","id":"a"},
                  {"type":"execute","id":"b"}]
        r = replay_actions(events)
        self.assertEqual([x["id"] for x in r["actions"]], ["b", "a"])
        self.assertEqual(r["executed_ids"], ["a", "b"])
        self.assertEqual(r["violations"], [{"event_index":0,"code":"unknown_request"}])

    def test_ready_can_be_rejected_and_input_is_untouched(self):
        events = [{"type":"request","id":"x","kind":"read"},
                  {"type":"reject","id":"x"}]
        before = copy.deepcopy(events)
        self.assertEqual(replay_actions(events)["actions"][0]["status"], "rejected")
        self.assertEqual(events, before)
'''

TASK = {
    "id": "ai-pm-action-approval", "order": 43, "role": "AI 产品经理",
    "title": "设计 AI 代理高风险操作确认流程", "level": "高级", "type": "feature",
    "tags": ["python", "agent", "human-approval", "audit"], "duration_minutes": 90,
    "description": "将 AI 工具调用的用户确认、拒绝、执行和重复事件建模为可审计的状态流程。",
    "checklist": ["明确读写操作的审批门槛", "处理重复请求与重复执行", "保留事件顺序与违规证据", "说明界面确认信息和超时处理"],
    "starter": {"README.md": _README, "app/approvals.py": _STARTER, "tests/test_approvals.py": _VISIBLE},
    "editable": ["app/approvals.py"], "hidden_tests": _HIDDEN,
    "entry": {"file": "app/approvals.py", "function": "replay_actions"},
}
