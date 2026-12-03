import test from 'node:test';
import assert from 'node:assert/strict';
import {
  eventInfo,
  statusText,
  detailStatusText,
  formatScore,
  scorePercent,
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
