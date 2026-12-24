import test from 'node:test';
import assert from 'node:assert/strict';
import {
  eventInfo,
  statusText,
  detailStatusText,
  formatScore,
  scorePercent,
  renderChat,
  renderTimeline,
  renderDiff,
  renderReport,
  parseQualityScore,
  shouldUpdateReport,
} from '../../static/lib/render-data.mjs';

test('eventInfo formats known event types', () => {
  assert.deepEqual(
    eventInfo({ type: 'exam_started', detail: { candidate_name: '张三', title: 'T' } }),
    ['考试开始', '张三', '▶'],
  );
  assert.deepEqual(
    eventInfo({ type: 'code_edited', detail: { path: 'app.py', added: 3, removed: 1 } }),
    ['代码已更新', 'app.py · +3 / -1 行', '±'],
  );
  assert.deepEqual(eventInfo({ type: 'tests_ran', detail: { summary: '5/5' } }), ['执行测试', '5/5', '▷']);
  assert.deepEqual(
    eventInfo({ type: 'exam_submitted', detail: { auto_subtotal: 82 } }),
    ['提交考试', '自动评分小计：82 分', '✓'],
  );
});

test('eventInfo falls back for unknown event types', () => {
  assert.deepEqual(
    eventInfo({ type: 'exam_auto_submitted', detail: { reason: 'time_expired' } }),
    ['exam_auto_submitted', '{"reason":"time_expired"}', '○'],
  );
  assert.deepEqual(eventInfo({ type: 'mystery' }), ['mystery', '{}', '○']);
});

test('statusText and detailStatusText preserve existing mappings', () => {
  assert.equal(statusText('waiting'), '考试入口');
  assert.equal(statusText('active'), '进行中');
  assert.equal(statusText('submitted'), '已提交');
  assert.equal(statusText('paused'), '已提交');
  assert.equal(detailStatusText('waiting'), '待加入');
  assert.equal(detailStatusText('submitted'), '已提交');
  assert.equal(detailStatusText('active'), '进行中');
  assert.equal(detailStatusText('paused'), '进行中');
});

test('formatScore renders null as 待评 and numbers as-is', () => {
  assert.equal(formatScore(null), '待评');
  assert.equal(formatScore(undefined), '待评');
  assert.equal(formatScore(32), 32);
});

test('scorePercent clamps to 100 and handles null', () => {
  assert.equal(scorePercent(null, 40), 0);
  assert.equal(scorePercent(undefined, 40), 0);
  assert.equal(scorePercent(32, 40), 80);
  assert.equal(scorePercent(100, 40), 100);
});

test('renderChat escapes prompt/answer and marks demo agent', () => {
  const events = [
    { type: 'agent_prompt', detail: { prompt: '<script>alert(1)</script>' } },
    { type: 'agent_reply', detail: { mode: 'demo', answer: '回复 <b>x</b>' } },
  ];
  const html = renderChat(events);
  assert.ok(html.includes('&lt;script&gt;alert(1)&lt;/script&gt;'));
  assert.ok(html.includes('&lt;b&gt;x&lt;/b&gt;'));
  assert.ok(html.includes('DEMO AGENT'));
  assert.equal(renderChat([]), '<div class="examiner-empty">候选人尚未使用 AI 助手</div>');
});

test('renderTimeline reverses events and escapes fields', () => {
  const events = [
    { type: 'exam_started', at: '2026-01-01T00:00:00Z', detail: { candidate_name: '张<三>' } },
    { type: 'tests_ran', at: '2026-01-01T00:01:00Z', detail: { summary: '5/5' } },
  ];
  const html = renderTimeline(events);
  assert.ok(html.indexOf('执行测试') < html.indexOf('考试开始'), 'latest event renders first');
  assert.ok(html.includes('张&lt;三&gt;'));
  assert.equal(renderTimeline([]), '<div class="examiner-empty">暂无操作记录</div>');
});

test('renderDiff classifies added/removed/meta/context lines and escapes', () => {
  const diff = '+++ b/app.py\n@@ -1 +1 @@\n-<old>\n+<new>\n unchanged';
  const html = renderDiff(diff);
  assert.ok(html.includes('<span class="meta">+++ b/app.py</span>'));
  assert.ok(html.includes('<span class="minus">-&lt;old&gt;</span>'));
  assert.ok(html.includes('<span class="plus">+&lt;new&gt;</span>'));
  assert.ok(html.includes('<span class=""> unchanged</span>'));
  assert.equal(renderDiff(null), '尚未修改代码');
  assert.equal(renderDiff(''), '尚未修改代码');
});

test('new submissions use three categories and the task-specific review rubric', () => {
  const score = {
    rubric_version: 2, category_max: {result:70,agent:15,quality:15},
    result:52.5, agent:10, auto_subtotal:62.5, framework_auto_max:85,
    quality_criteria:'实验对照与复现', remark:'评分说明',
  };
  const session = { status:'submitted', submission:{ score, at:'2026-12-24T00:00:00Z' } };
  const html = renderReport(session);
  assert.match(html, /公开 30 \+ 隐藏 40/);
  assert.ok(html.includes('52.5<span> / 70</span>'));
  assert.ok(html.includes('实验对照与复现'));
  assert.ok(!html.includes('过程方法'));
  assert.ok(html.includes('max="15"'));
  score.benchmark = {points:20};
  assert.match(renderReport(session), /独立评估 40/);
});

test('renderReport shows integrity warning, checklist, and updated rubric score cards', () => {
  const session = {
    status: 'submitted',
    candidate_name: '李<四>',
    audit_integrity: false,
    submission_integrity: true,
    manual_grade_integrity: true,
    submission: {
      at: '2026-01-01T00:02:00Z',
      score: {
        result: 40, process: 20, agent: null, quality: null,
        auto_subtotal: 60, max_auto: 85, remark: '备注 <提示>',
        checklist: ['边界条件 <check>'],
      },
    },
  };
  const html = renderReport(session);
  assert.ok(html.includes('李&lt;四&gt;'));
  assert.ok(html.includes('integrity-warning'));
  assert.ok(html.includes('备注 &lt;提示&gt;'));
  assert.ok(html.includes('边界条件 &lt;check&gt;'));
  assert.ok(html.includes('40<span> / 50</span>'));
  assert.ok(html.includes('待评<span> / 15</span>'));
  assert.ok(html.includes('gradeSubmit'));
  assert.ok(html.includes('保存评分'));
});

test('renderReport renders graded total and flags manual grade integrity failure', () => {
  const session = {
    status: 'submitted',
    candidate_name: '赵',
    audit_integrity: true,
    submission_integrity: true,
    manual_grade_integrity: false,
    submission: {
      at: '2026-01-01T00:02:00Z',
      score: {
        result: 45, process: 20, agent: 15, quality: 12,
        auto_subtotal: 80, max_auto: 85, total: 92,
        quality_comment: '代码<规范>', quality_grader: '考官A',
        remark: '', checklist: [],
      },
    },
  };
  const html = renderReport(session);
  assert.ok(html.includes('integrity-warning'));
  assert.ok(html.includes('92<small> / 100</small>'));
  assert.ok(html.includes('12<span> / 15</span>'));
  assert.ok(html.includes('代码&lt;规范&gt;'));
  assert.ok(html.includes('更新评分'));
});

test('renderReport shows empty state when no submission', () => {
  const html = renderReport({ candidate_name: 'x' });
  assert.ok(html.includes('考试尚未提交'));
});

test('renderReport omits warning when integrity passes', () => {
  const session = {
    candidate_name: '王',
    audit_integrity: true,
    submission_integrity: true,
    submission: {
      at: '2026-01-01T00:02:00Z',
      score: { result: null, process: 0, agent: null, quality: null, auto_subtotal: 0, max_auto: 20, remark: '' },
    },
  };
  const html = renderReport(session);
  assert.ok(!html.includes('integrity-warning'));
  assert.ok(html.includes('完整性校验通过'));
});

test('eventInfo distinguishes a version restore from an edit', () => {
  assert.equal(eventInfo({ type: 'code_edited', detail: { restored: true } })[0], '代码已回退');
});

test('parseQualityScore accepts 0..15 integers and rejects empty or out-of-range inputs', () => {
  assert.equal(parseQualityScore('0'), 0);
  assert.equal(parseQualityScore('8'), 8);
  assert.equal(parseQualityScore(' 15 '), 15);
  assert.equal(parseQualityScore(''), null);
  assert.equal(parseQualityScore('   '), null);
  assert.equal(parseQualityScore(null), null);
  assert.equal(parseQualityScore('-1'), null);
  assert.equal(parseQualityScore('16'), null);
  assert.equal(parseQualityScore('7.5'), null);
  assert.equal(parseQualityScore('abc'), null);
});

test('shouldUpdateReport avoids wiping grade inputs during polling while allowing session switch and saves', () => {
  assert.equal(
    shouldUpdateReport({ prevSessionId: 's1', nextSessionId: 's1', prevHtml: '<div>a</div>', nextHtml: '<div>a</div>', editing: false, force: false }),
    false,
  );
  assert.equal(
    shouldUpdateReport({ prevSessionId: 's1', nextSessionId: 's1', prevHtml: '<div>a</div>', nextHtml: '<div>b</div>', editing: true, force: false }),
    false,
  );
  assert.equal(
    shouldUpdateReport({ prevSessionId: 's1', nextSessionId: 's1', prevHtml: '<div>a</div>', nextHtml: '<div>b</div>', editing: false, force: false }),
    true,
  );
  assert.equal(
    shouldUpdateReport({ prevSessionId: 's1', nextSessionId: 's1', prevHtml: '<div>a</div>', nextHtml: '<div>a</div>', editing: true, force: true }),
    true,
  );
  assert.equal(
    shouldUpdateReport({ prevSessionId: 's1', nextSessionId: 's2', prevHtml: '<div>a</div>', nextHtml: '<div>a</div>', editing: true, force: false }),
    true,
  );
});
