"""AI 产品经理：从零散反馈构建 MVP 优先级与评审原型。"""

_README = '''# 从用户反馈到可评审的 MVP

一家团队协作 SaaS 正考虑增加 AI 会议纪要。客服、销售和研究访谈给出了相互重复、甚至冲突的反馈。你需要用 AI Coding 做一个可评审的小原型，帮助团队看清最值得先验证的问题，而不是直接堆功能。

工作区有 `src/backlog.js`、`index.html` 和示例反馈。完成两部分：

**A. 可测试的数据模型**：实现 `buildBacklog(feedback, accounts, limit)`。
- feedback 每项：`{id, theme, account_id, severity, status, quote}`。severity 为 1~3；status 为 `open` 或 `resolved`。
- accounts 每项：`{id, plan}`，plan 为 `free`、`team` 或 `enterprise`，权重分别为 1、2、4。字段类型有效；feedback 的 id 唯一。
- 忽略 resolved 反馈和找不到 account_id 的反馈。按 theme 聚合，同一客户在同一 theme 下只算一次，采用该客户反馈中的**最高 severity**。
- 一个 theme 的 score 为每个受影响客户的 `最高 severity × plan 权重`之和。quotes 取该 theme 有效反馈中按输入顺序出现的前两条**非空且不重复**的 quote；首尾空白不影响是否为空，保留原文内容。
- 返回按 score 降序、同分时 theme 字典序升序排列的前 limit 个卡片：`{theme, affected_accounts, score, quotes}`。limit 为非负整数；不得修改输入。

**B. 可评审界面**：在 `index.html` 中用这些卡片做一页交互原型，至少展示 Top 3 的分数、客户数和原声反馈；点击某卡片时展示你选择的一个 MVP 用户流程与明确不做的范围。页面可以使用本地模拟数据，不能依赖网络或第三方库。考官会人工查看页面与分析笔记。

在分析笔记说明：这个排序公式的偏差是什么；当企业客户反馈与大量免费用户反馈冲突时，你会如何补充验证；你选择的 MVP 假设和验收信号是什么。自动测试仅覆盖 A 部分，不代替产品评审。
'''

_MODEL = '''export function buildBacklog(feedback, accounts, limit) {
  // TODO: 汇总有效反馈并生成确定性排序的卡片
  return [];
}
'''

_HTML = '''<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>AI 会议纪要 MVP 评审</title></head>
<body>
  <main>
    <h1>AI 会议纪要：用户问题评审</h1>
    <p>请将下面的模拟反馈整理成可评审的 Top 3 问题和 MVP 流程。</p>
    <section id="backlog"></section>
    <section id="proposal" aria-live="polite"></section>
  </main>
  <script type="module">
    import { buildBacklog } from './src/backlog.js';
    const accounts = [{id:'a',plan:'enterprise'},{id:'b',plan:'team'},{id:'c',plan:'free'},{id:'d',plan:'team'}];
    const feedback = [
      {id:'f1',theme:'行动项遗漏',account_id:'a',severity:3,status:'open',quote:'纪要经常漏掉谁负责跟进。'},
      {id:'f2',theme:'行动项遗漏',account_id:'a',severity:2,status:'open',quote:'希望能显示负责人。'},
      {id:'f3',theme:'行动项遗漏',account_id:'b',severity:2,status:'open',quote:'会议后还要人工抄任务。'},
      {id:'f4',theme:'来源不清',account_id:'c',severity:3,status:'open',quote:'不知道摘要来自哪段录音。'},
      {id:'f5',theme:'来源不清',account_id:'d',severity:2,status:'open',quote:'能否点回原文？'},
      {id:'f6',theme:'多语言',account_id:'b',severity:1,status:'open',quote:'跨区会议需要双语纪要。'}
    ];
    const cards = buildBacklog(feedback, accounts, 3);
    // TODO: 用 cards 渲染可点击卡片，并在 #proposal 显示 MVP 流程和不做的范围
    document.querySelector('#backlog').textContent = JSON.stringify(cards, null, 2);
  </script>
</body>
</html>
'''

_VISIBLE = '''import test from 'node:test';
import assert from 'node:assert/strict';
import { buildBacklog } from '../src/backlog.js';

const accounts = [{id:'a',plan:'enterprise'},{id:'b',plan:'team'},{id:'c',plan:'free'}];

test('deduplicates customer within a theme using highest severity', () => {
  const feedback = [
    {id:'1',theme:'行动项',account_id:'a',severity:1,status:'open',quote:'第一条'},
    {id:'2',theme:'行动项',account_id:'a',severity:3,status:'open',quote:'第二条'},
    {id:'3',theme:'行动项',account_id:'b',severity:2,status:'open',quote:'第三条'}
  ];
  assert.deepEqual(buildBacklog(feedback, accounts, 5),
    [{theme:'行动项',affected_accounts:2,score:16,quotes:['第一条','第二条']}]);
});

test('ignores resolved feedback', () => {
  const feedback = [{id:'1',theme:'X',account_id:'a',severity:3,status:'resolved',quote:'已解决'}];
  assert.deepEqual(buildBacklog(feedback, accounts, 3), []);
});
'''

_HIDDEN = '''import test from 'node:test';
import assert from 'node:assert/strict';
import { buildBacklog } from '../src/backlog.js';

const accounts = [{id:'e',plan:'enterprise'},{id:'t',plan:'team'},{id:'f',plan:'free'}];
const f = (id,theme,account_id,severity,status='open',quote='用户反馈') =>
  ({id,theme,account_id,severity,status,quote});

test('sorts by score and then theme, applies limit', () => {
  const rows = [f('1','B','t',2),f('2','A','e',1),f('3','C','f',1)];
  assert.deepEqual(buildBacklog(rows,accounts,2).map(x=>x.theme),['A','B']);
  assert.deepEqual(buildBacklog(rows,accounts,0),[]);
});

test('ignores unknown accounts and duplicate or blank quotes', () => {
  const rows = [f('1','X','unknown',3,'open','ignore'),f('2','X','f',1,'open','  '),
    f('3','X','f',2,'open','原声'),f('4','X','t',1,'open','原声'),
    f('5','X','t',1,'open','另一条')];
  assert.deepEqual(buildBacklog(rows,accounts,3),
    [{theme:'X',affected_accounts:2,score:4,quotes:['原声','另一条']}]);
});

test('does not mutate source data', () => {
  const rows = [f('1','X','e',3)];
  const before = structuredClone(rows);
  buildBacklog(rows,accounts,1);
  assert.deepEqual(rows,before);
});
'''

TASK = {
    "id": "ai-pm-feedback-mvp", "order": 42, "role": "AI 产品经理",
    "title": "从用户反馈构建 AI 功能 MVP", "level": "高级", "type": "feature",
    "tags": ["javascript", "product-discovery", "prototype", "prioritization"], "duration_minutes": 110,
    "description": "对重复且冲突的用户反馈做客户级汇总，构建可交互的需求评审原型，并说明 MVP 假设和优先级偏差。",
    "checklist": ["按客户去重并计算主题得分", "处理无效反馈、引语和排序", "制作可点击的 Top 3 评审界面", "记录 MVP 取舍与验证信号"],
    "starter": {"README.md": _README, "src/backlog.js": _MODEL, "index.html": _HTML,
                "tests/backlog.test.js": _VISIBLE, "package.json": '{"type":"module"}\n'},
    "editable": ["src/backlog.js", "index.html"], "hidden_tests": _HIDDEN,
    "entry": {"file": "src/backlog.js", "function": "buildBacklog"},
    "runtime": "node", "image": "node:22-slim", "hidden_test_path": "tests/hidden.test.js",
    "test_command": ["node", "--test"],
}
