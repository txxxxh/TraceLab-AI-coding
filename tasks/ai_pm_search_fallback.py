"""AI 产品经理：设计企业智能搜索的低置信度与故障体验。"""

_README = '''# 企业智能搜索的可信降级体验

企业内搜索同时连接知识库和工单系统。用户反馈：无结果时不知道下一步；不同文档对同一政策给出冲突答案；部分数据源故障时界面仍像“查全了”；权限不足的结果也曾泄露标题。请用 AI Coding 构建一个可测试的展示模型和可评审界面。

交付 `src/rank.js`、`src/search_view.js`、`src/index.html` 和 `src/experience_plan.md`。先实现 `selectResults(results, sourceHealth, policy)`：按下文 1、2 条规则过滤、去重，再按第 4 条的顺序排序，返回**全部**合格原始结果对象（不截断、不改写）；再实现 `resolveSearch(query, results, sourceHealth, policy)` 处理状态、冲突和展示。输入约定：
- results 每项：`{doc_id, source_id, title, snippet, score, age_days, accessible, claim_key, claim_value}`。score 为 0~1；age_days 为非负整数；claim_key/value 可为空字符串。相同 doc_id 可能重复出现。
- sourceHealth 为对象，如 `{kb:'up', tickets:'down'}`，值仅为 up/down；results 的 source_id 均在其中。
- policy 为 `{min_score, max_age_days, max_results}`，max_results 为正整数。字段和值均有效。不得修改输入。

先处理空白 query（trim 后为空）：返回 empty_query，空卡片/警告/冲突。若所有数据源均 down，返回 unavailable，空卡片/警告/冲突。其余情况下：
1. 只保留 accessible、来源 up、score **大于等于** min_score、age_days **小于等于** max_age_days 的结果。
2. 相同 doc_id 只保留 score 最高者；同分取 age_days 最小者；再同分保留输入中先出现者。
3. 对**全部合格去重结果**检查 claim：同一非空 claim_key 下出现至少两个不同的非空 claim_value，视为来源冲突。conflict_keys 按字典序排列。即使某结果因 max_results 未显示，仍须检测冲突。
4. 卡片按 score 降序、age_days 升序、doc_id 字典序升序，取前 max_results，且只包含 `doc_id,title,snippet,source_id,score`。
5. 任一数据源 down 时 warnings 含 `partial_outage`；有冲突时再含 `conflicting_sources`，顺序固定。不要因为过滤了无权限文档而暴露其存在。
6. state：有冲突为 `needs_review`；否则有卡片为 `results`；否则为 `no_results`。

返回 `{state, cards, warnings, conflict_keys}`。空 query 和全部来源故障时优先返回，对应 warnings 均为空。

在 `src/index.html` 中制作不依赖网络的交互原型，提供至少“正常结果、无结果、来源冲突、部分故障”四个可切换状态。界面应让用户知道下一步如何继续，且不得显示无权限文档。自动测试只覆盖数据模型；考官会人工检查原型。

阅读 `briefs/search_incidents.md`，在 `src/experience_plan.md` 说明：冲突时是否应自动生成统一答案；部分故障时如何避免用户误以为搜索完整；权限过滤后为何不能提示“有隐藏结果”；你会用什么指标观察降级体验是否有效。提出一个会推翻当前设计的用户研究发现。
'''

_MODEL = '''import { selectResults } from './rank.js';

export function resolveSearch(query, results, sourceHealth, policy) {
  // TODO: 过滤、去重、识别冲突并返回可信的界面状态
  return { state: 'no_results', cards: [], warnings: [], conflict_keys: [] };
}
'''

_RANK = '''export function selectResults(results, sourceHealth, policy) {
  // TODO: 权限和时效过滤，按文档去重并排序；保留完整原始结果对象
  return [];
}
'''

_BRIEF = '''# 企业搜索事故与用户反馈

- 财务人员搜“退款期限”，知识库写 30 天，近期工单写 15 天；AI 曾直接给出“30 天”的单一答案。
- 一次工单源故障持续 40 分钟，搜索页面只显示知识库结果，却没有提示覆盖不完整。
- 权限受限的文档曾泄露标题，使用户知道了尚未公布的组织调整。
- 客服认为“不确定就一律隐藏答案”会增加咨询量；安全团队认为错误自信更危险。

请把用户任务、错误代价和继续操作的路径放在一起考虑。
'''

_PLAN = '''# 智能搜索降级体验决策

## 四种状态的用户任务与下一步

## 来源冲突与部分故障的解释方式

## 权限、误导风险和人工接管边界

## 监测指标与可能推翻方案的证据
'''

_HTML = '''<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>企业智能搜索体验评审</title></head>
<body>
  <main>
    <h1>企业智能搜索</h1>
    <nav aria-label="情景切换">
      <button data-scenario="normal">正常结果</button>
      <button data-scenario="empty">无结果</button>
      <button data-scenario="conflict">来源冲突</button>
      <button data-scenario="outage">部分故障</button>
    </nav>
    <section id="search-state" aria-live="polite"></section>
  </main>
  <script type="module">
    import { resolveSearch } from './search_view.js';
    const policy = {min_score:.6,max_age_days:90,max_results:5};
    const doc = (doc_id,source_id,title,claim_value) => ({doc_id,source_id,title,snippet:'请以最新政策为准',score:.9,age_days:10,accessible:true,claim_key:'退款期限',claim_value});
    const scenarios = {
      normal: {results:[doc('d1','kb','退款帮助','30天')],health:{kb:'up',tickets:'up'}},
      empty: {results:[],health:{kb:'up',tickets:'up'}},
      conflict: {results:[doc('d1','kb','退款帮助','30天'),doc('d2','tickets','客服记录','15天')],health:{kb:'up',tickets:'up'}},
      outage: {results:[doc('d1','kb','退款帮助','30天')],health:{kb:'up',tickets:'down'}}
    };
    // TODO: 绑定按钮；根据 state/warnings/cards 提供明确说明、继续操作和来源信息
    const current = scenarios.normal;
    document.querySelector('#search-state').textContent = JSON.stringify(resolveSearch('退款',current.results,current.health,policy),null,2);
  </script>
</body>
</html>
'''

_VISIBLE = '''import test from 'node:test';
import assert from 'node:assert/strict';
import { resolveSearch } from '../src/search_view.js';
import { selectResults } from '../src/rank.js';

const policy = {min_score:.6,max_age_days:90,max_results:5};
const health = {kb:'up',tickets:'up'};
const doc = (id,source,score=.9,claim='30天') =>
  ({doc_id:id,source_id:source,title:id,snippet:'摘要',score,age_days:10,accessible:true,claim_key:'退款期限',claim_value:claim});

test('shows eligible results', () => {
  const r = resolveSearch('退款',[doc('d1','kb')],health,policy);
  assert.equal(r.state,'results');
  assert.deepEqual(r.cards,[{doc_id:'d1',source_id:'kb',title:'d1',snippet:'摘要',score:.9}]);
});

test('conflicting policy values require review', () => {
  const r = resolveSearch('退款',[doc('d1','kb'),doc('d2','tickets',.8,'15天')],health,policy);
  assert.equal(r.state,'needs_review');
  assert.deepEqual(r.conflict_keys,['退款期限']);
  assert.deepEqual(r.warnings,['conflicting_sources']);
});

test('ranking module keeps full eligible records', () => {
  const rows = [doc('d1','kb',.7),doc('d2','tickets',.9)];
  const ranked = selectResults(rows,health,{...policy,max_results:1});
  assert.deepEqual(ranked.map(x=>x.doc_id),['d2','d1']);
  assert.equal(ranked[0].claim_key,'退款期限');
});
'''

_HIDDEN = '''import test from 'node:test';
import assert from 'node:assert/strict';
import { resolveSearch } from '../src/search_view.js';
import { selectResults } from '../src/rank.js';

const policy = {min_score:.6,max_age_days:90,max_results:1};
const health = {kb:'up',tickets:'up'};
const doc = (id,source,score,age,claim_key='',claim_value='',accessible=true) =>
  ({doc_id:id,source_id:source,title:id,snippet:'内容',score,age_days:age,accessible,claim_key,claim_value});

test('empty query and all sources down take precedence', () => {
  const rows=[doc('d','kb',.9,1)];
  assert.deepEqual(resolveSearch('  ',rows,health,policy),
    {state:'empty_query',cards:[],warnings:[],conflict_keys:[]});
  assert.deepEqual(resolveSearch('q',rows,{kb:'down',tickets:'down'},policy),
    {state:'unavailable',cards:[],warnings:[],conflict_keys:[]});
});

test('deduplicates by score then freshness and includes threshold boundary', () => {
  const rows=[doc('d','kb',.6,90),doc('d','tickets',.8,50),doc('d','kb',.8,5)];
  const r=resolveSearch('q',rows,health,policy);
  assert.equal(r.cards.length,1);
  assert.equal(r.cards[0].source_id,'kb');
  assert.equal(r.cards[0].score,.8);
  assert.equal(resolveSearch('q',[rows[0]],health,policy).state,'results');
});

test('detects conflict before display limit and ignores inaccessible documents', () => {
  const rows=[doc('a','kb',.9,1,'规则','A'),doc('b','tickets',.8,1,'规则','B'),
              doc('secret','kb',.99,1,'规则','C',false)];
  const r=resolveSearch('q',rows,health,policy);
  assert.equal(r.state,'needs_review');
  assert.deepEqual(r.conflict_keys,['规则']);
  assert.deepEqual(r.cards.map(x=>x.doc_id),['a']);
  assert.equal(JSON.stringify(r).includes('secret'),false);
});

test('partial outage warning and no result state', () => {
  const r=resolveSearch('q',[doc('a','tickets',.9,1)],{kb:'up',tickets:'down'},policy);
  assert.deepEqual(r,{state:'no_results',cards:[],warnings:['partial_outage'],conflict_keys:[]});
});

test('does not mutate inputs', () => {
  const rows=[doc('a','kb',.9,1)]; const before=structuredClone(rows);
  resolveSearch('q',rows,health,policy);
  assert.deepEqual(rows,before);
});

test('ranking module filters permission and chooses freshest tie', () => {
  const rows=[doc('secret','kb',.99,1,'','',false),
    doc('a','kb',.8,20),doc('a','tickets',.8,5),doc('b','tickets',.6,90)];
  const ranked=selectResults(rows,health,policy);
  assert.deepEqual(ranked.map(x=>x.doc_id),['a','b']);
  assert.equal(ranked[0].source_id,'tickets');
});
'''

TASK = {
    "id": "ai-pm-search-fallback", "order": 45, "role": "AI 产品经理",
    "title": "设计企业智能搜索的可信降级体验", "level": "高级", "type": "feature",
    "tags": ["javascript", "search", "trust", "prototype"], "duration_minutes": 150,
    "description": "处理企业搜索中的无结果、权限过滤、来源冲突与部分服务故障，交付可测试状态模型和可评审原型。",
    "checklist": ["跨文件完成过滤排序与状态展示", "检测显示数量之外的冲突", "制作四种状态的降级界面", "说明权限与错误代价取舍"],
    "starter": {"README.md": _README, "briefs/search_incidents.md": _BRIEF,
                "src/search_view.js": _MODEL, "src/rank.js": _RANK,
                "src/index.html": _HTML, "src/experience_plan.md": _PLAN,
                "tests/search_view.test.js": _VISIBLE, "package.json": '{"type":"module"}\n'},
    "editable": ["src/search_view.js", "src/rank.js", "src/index.html", "src/experience_plan.md"], "hidden_tests": _HIDDEN,
    "entry": {"file": "src/search_view.js", "function": "resolveSearch"},
    "runtime": "node", "image": "node:22-slim", "hidden_test_path": "tests/hidden.test.js",
    "test_command": ["node", "--test"],
}
