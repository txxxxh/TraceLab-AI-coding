"""AI 产品经理：从零散反馈构建 MVP 优先级与评审原型。"""

_README = '''# 从用户反馈到可评审的 MVP

一家团队协作 SaaS 正考虑增加 AI 会议纪要。客服、销售和研究访谈给出了相互重复、甚至冲突的反馈。你需要用 AI Coding 做一个可评审的小原型，帮助团队看清最值得先验证的问题，而不是直接堆功能。

工作区有研究摘录、`src/scoring.js`、`src/backlog.js`、`src/index.html` 和 `src/product_decision.md`。完成数据模型、交互原型和产品决策三部分：

**A. 可测试的数据模型**：在 `src/scoring.js` 实现 `scoreTheme(themeFeedback, accounts)`，返回 `{affected_accounts, score}`。themeFeedback 只包含同一 theme，可含 resolved 或未知客户。按下述规则忽略无效行并对同一客户取最高 severity。在 `src/backlog.js` 实现 `buildBacklog(feedback, accounts, limit)`，组合计分、引语和排序。
- feedback 每项：`{id, theme, account_id, severity, status, quote}`。severity 为 1~3；status 为 `open` 或 `resolved`。
- accounts 每项：`{id, plan}`，plan 为 `free`、`team` 或 `enterprise`，权重分别为 1、2、4。字段类型有效；feedback 的 id 唯一。
- 忽略 resolved 反馈和找不到 account_id 的反馈。按 theme 聚合，同一客户在同一 theme 下只算一次，采用该客户反馈中的**最高 severity**。
- 一个 theme 的 score 为每个受影响客户的 `最高 severity × plan 权重`之和。quotes 取该 theme 有效反馈中按输入顺序出现的前两条**非空且不重复**的 quote；首尾空白不影响是否为空，保留原文内容。
- 返回按 score 降序、同分时 theme 字典序升序排列的前 limit 个卡片：`{theme, affected_accounts, score, quotes}`。limit 为非负整数；不得修改输入。

**B. 可评审界面**：在 `src/index.html` 中用这些卡片做一页交互原型，至少展示 Top 3 的分数、客户数和原声反馈；点击某卡片时展示你选择的一个 MVP 用户流程与明确不做的范围。页面可以使用本地模拟数据，不能依赖网络或第三方库。考官会人工查看页面。

**C. 产品判断**：阅读 `briefs/interviews.md`，在 `src/product_decision.md` 说明排序公式的偏差、哪条反馈可能被误判、企业客户与大量免费用户冲突时如何补充验证、MVP 假设、排除范围和验收信号。明确写出至少一个会推翻你当前优先级的证据。自动测试仅覆盖 A 部分，不代替产品评审。
'''

_MODEL = '''import { scoreTheme } from './scoring.js';

export function buildBacklog(feedback, accounts, limit) {
  // TODO: 汇总有效反馈并生成确定性排序的卡片
  return [];
}
'''

_SCORING = '''export function scoreTheme(themeFeedback, accounts) {
  // TODO: 以客户为单位合并重复反馈，按最高严重度与客户权重计分
  return { affected_accounts: 0, score: 0 };
}
'''

_BRIEF = '''# AI 会议纪要：访谈摘录

- 销售：“企业客户非常在意行动项遗漏，一次漏掉负责人可能影响续约。”
- 研究：“免费用户更常抱怨无法追溯摘要来源；这个群体占绝大多数。”
- 设计：“‘多语言’反馈看起来少，但可能是跨区团队被迫放弃产品的原因。”
- 工程：“录音转写质量不稳定，即使界面做好，行动项提取也可能误判。”

这些摘录尚未代表全部用户。请区分‘排序结果’和‘应当先做的产品决策’。
'''

_DECISION = '''# AI 会议纪要 MVP 决策

## 排序结果与可能的偏差

## 被低估的问题和反证

## 首个 MVP 流程及明确排除范围

## 用户验证方法与验收信号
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
    import { buildBacklog } from './backlog.js';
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
import { scoreTheme } from '../src/scoring.js';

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

test('scores a theme per unique customer', () => {
  const rows = [
    {id:'1',theme:'X',account_id:'a',severity:1,status:'open',quote:'a'},
    {id:'2',theme:'X',account_id:'a',severity:3,status:'open',quote:'b'},
    {id:'3',theme:'X',account_id:'b',severity:2,status:'open',quote:'c'}
  ];
  assert.deepEqual(scoreTheme(rows,accounts), {affected_accounts:2,score:16});
});
'''

_HIDDEN = '''import test from 'node:test';
import assert from 'node:assert/strict';
import { buildBacklog } from '../src/backlog.js';
import { scoreTheme } from '../src/scoring.js';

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

test('scoring module excludes resolved and unknown customers', () => {
  const rows = [f('1','X','e',2),f('2','X','e',3),
    f('3','X','missing',3),f('4','X','t',3,'resolved')];
  assert.deepEqual(scoreTheme(rows,accounts), {affected_accounts:1,score:12});
  assert.deepEqual(scoreTheme([],accounts), {affected_accounts:0,score:0});
});
'''

TASK = {
    "id": "ai-pm-feedback-mvp", "order": 42, "role": "AI 产品经理",
    "title": "从用户反馈构建 AI 功能 MVP", "level": "高级", "type": "feature",
    "tags": ["javascript", "product-discovery", "prototype", "prioritization"], "duration_minutes": 150,
    "description": "对重复且冲突的用户反馈做客户级汇总，构建可交互的需求评审原型，并说明 MVP 假设和优先级偏差。",
    "checklist": ["跨文件完成客户计分与主题排序", "处理无效反馈和引语", "制作可点击的 Top 3 评审界面", "记录 MVP 取舍、反证与验收信号"],
    "starter": {"README.md": _README, "briefs/interviews.md": _BRIEF,
                "src/backlog.js": _MODEL, "src/scoring.js": _SCORING,
                "src/index.html": _HTML, "src/product_decision.md": _DECISION,
                "tests/backlog.test.js": _VISIBLE, "package.json": '{"type":"module"}\n'},
    "editable": ["src/backlog.js", "src/scoring.js", "src/index.html", "src/product_decision.md"], "hidden_tests": _HIDDEN,
    "entry": {"file": "src/backlog.js", "function": "buildBacklog"},
    "runtime": "node", "image": "node:22-slim", "hidden_test_path": "tests/hidden.test.js",
    "test_command": ["node", "--test"],
}
