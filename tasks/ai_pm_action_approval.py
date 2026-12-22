"""AI 产品经理：设计 AI 代理执行客户数据操作时的确认流程。"""

_README = '''# AI 代理的高风险操作确认

企业知识库助手新增“替用户修改共享设置”的能力。客服反馈说 AI 偶尔重复发起操作、审批后状态不清晰，甚至在未批准时尝试执行。你需要把用户可理解的确认流程落成一个事件回放模型，以供前端和审计系统共用。

交付 `app/transition.py`、`app/approvals.py` 和 `app/approval_design.md`。先实现 `transition(status, event_type)`：返回 `{ "status": 新状态, "violation": None或错误码 }`；非法事件保持原状态。status 只可能是 pending/ready/rejected/executed，event_type 只可能是 approve/reject/execute。然后实现 `replay_actions(events)` 组合请求建立、状态转移和审计结果。events 按时间顺序排列，元素均含 `type` 与 `id`：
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

阅读 `briefs/incident.md`，在 `app/approval_design.md` 说明：用户批准前需要看到哪些操作细节；如何防止审批记录被另一用户复用；工具执行超时时，界面和日志如何表达不确定状态；何时允许重试、何时必须人工核对。请给出至少一个会导致资金或权限损失的失败链路和对应防线。考官会人工复核这部分。
'''

_STARTER = '''"""AI 工具操作审批事件回放。"""

from app.transition import transition


def replay_actions(events):
    """返回操作状态、实际执行清单和违规事件。"""
    raise NotImplementedError
'''

_TRANSITION = '''"""纯状态转移：不处理事件索引、请求去重或审计存储。"""


def transition(status, event_type):
    """返回新状态与违规原因；非法转移不改变状态。"""
    raise NotImplementedError
'''

_BRIEF = '''# 生产事故：共享文档权限被重复修改

1. 用户请 AI 读取一份共享文档的权限，AI 又提出把它设为“所有人可见”。
2. 用户在移动端点击确认时网络断开；界面不知道工具是否执行成功。
3. 客户端自动重试，后台收到两个执行请求；审计日志中只看到第二次。
4. 另一个员工打开同一会话，看到之前用户的确认按钮。

工程团队希望快速恢复操作，安全团队坚持每次写操作都能追溯到具体批准人与具体资源。题目代码只模拟本地事件回放，方案文档需说明真实系统还需哪些控制。
'''

_DESIGN = '''# 高风险操作确认方案

## 用户看到的操作预览与确认文案

## 身份绑定、资源绑定和审批有效期

## 超时、重试、幂等与审计证据

## 一条失败链路及防线
'''

_VISIBLE = '''import unittest
from app.approvals import replay_actions
from app.transition import transition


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

    def test_transition_requires_approval(self):
        self.assertEqual(transition("pending","execute"),
                         {"status":"pending","violation":"approval_required"})
        self.assertEqual(transition("pending","approve"),
                         {"status":"ready","violation":None})
'''

_HIDDEN = '''import copy
import unittest
from app.approvals import replay_actions
from app.transition import transition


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

    def test_transition_terminal_states(self):
        self.assertEqual(transition("ready","reject"),
                         {"status":"rejected","violation":None})
        self.assertEqual(transition("rejected","execute"),
                         {"status":"rejected","violation":"invalid_transition"})
        self.assertEqual(transition("executed","approve"),
                         {"status":"executed","violation":"invalid_transition"})
'''

TASK = {
    "id": "ai-pm-action-approval", "order": 43, "role": "AI 产品经理",
    "title": "设计 AI 代理高风险操作确认流程", "level": "高级", "type": "feature",
    "tags": ["python", "agent", "human-approval", "audit"], "duration_minutes": 120,
    "description": "将 AI 工具调用的用户确认、拒绝、执行和重复事件建模为可审计的状态流程。",
    "checklist": ["拆分状态转移和事件回放", "处理重复请求与重复执行", "保留审计证据", "设计身份绑定、超时与重试防线"],
    "starter": {"README.md": _README, "briefs/incident.md": _BRIEF,
                "app/approvals.py": _STARTER, "app/transition.py": _TRANSITION,
                "app/approval_design.md": _DESIGN, "tests/test_approvals.py": _VISIBLE},
    "editable": ["app/approvals.py", "app/transition.py", "app/approval_design.md"], "hidden_tests": _HIDDEN,
    "entry": {"file": "app/approvals.py", "function": "replay_actions"},
}
