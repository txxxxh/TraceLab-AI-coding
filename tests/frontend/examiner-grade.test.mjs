import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import utils from '../../static/lib/utils.mjs';
import renderData from '../../static/lib/render-data.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const examinerScriptPath = path.resolve(__dirname, '../../static/examiner.js');
const examinerScript = fs.readFileSync(examinerScriptPath, 'utf8');

function createClassList(initial = []) {
  const set = new Set(initial);
  return {
    add: (...cls) => cls.forEach(c => set.add(c)),
    remove: (...cls) => cls.forEach(c => set.delete(c)),
    toggle: (cls, force) => {
      if (force === undefined) {
        if (set.has(cls)) { set.delete(cls); return false; }
        set.add(cls); return true;
      }
      if (force) set.add(cls); else set.delete(cls);
      return Boolean(force);
    },
    contains: cls => set.has(cls),
  };
}

function createElement(id = '') {
  return {
    id,
    value: '',
    defaultValue: '',
    textContent: '',
    hidden: false,
    disabled: false,
    dataset: {},
    selectedOptions: [],
    classList: createClassList(),
    onclick: null,
    onchange: null,
    replaceChildren() {},
    querySelectorAll() { return []; },
    _innerHTML: '',
    get innerHTML() { return this._innerHTML; },
    set innerHTML(val) { this._innerHTML = String(val); },
  };
}

function createSubmittedSession(id, quality = null, comment = '') {
  const graded = quality !== null;
  return {
    id,
    status: 'submitted',
    candidate_name: `考生-${id}`,
    exam_code: `EXAM-${id}`,
    duration_minutes: 60,
    ai_limit: 10,
    ai_used: 1,
    created_at: '2026-12-19T10:00:00Z',
    started_at: '2026-12-19T10:01:00Z',
    event_count: 2,
    events: [{ type: 'exam_started', at: '2026-12-19T10:01:00Z', detail: { candidate_name: `考生-${id}` } }],
    files: { 'solution.py': 'def solve():\n    return 42\n' },
    notes: '分析笔记',
    diff: '+return 42',
    last_result: { passed: 5, total: 5, summary: '5/5 passed', output: 'ok' },
    task: { title: '工程题', repository: false, editable: ['solution.py'], starter: { 'solution.py': '' } },
    audit_integrity: true,
    submission_integrity: true,
    manual_grade_integrity: true,
    submission: {
      at: '2026-12-19T10:20:00Z',
      score: {
        result: 45,
        process: 18,
        agent: 12,
        quality,
        quality_comment: comment,
        quality_grader: graded ? '主考官' : null,
        quality_at: graded ? '2026-12-19T10:25:00Z' : null,
        auto_subtotal: 75,
        max_auto: 85,
        total: graded ? 75 + quality : null,
        remark: '自动评分完成',
        checklist: ['边界条件'],
      },
    },
  };
}

async function flushMicrotasks() {
  for (let i = 0; i < 4; i += 1) {
    await new Promise(resolve => setTimeout(resolve, 0));
  }
}

function setupExaminerHarness(initialSessions) {
  const sessionsById = new Map(initialSessions.map(s => [s.id, s]));
  const elements = new Map();
  const intervals = [];
  const alerts = [];
  const gradeRequests = [];
  let reportRenderCount = 0;

  const getEl = id => {
    if (!elements.has(id)) elements.set(id, createElement(id));
    return elements.get(id);
  };

  const reportEl = getEl('examinerReport');
  Object.defineProperty(reportEl, 'innerHTML', {
    get() { return this._innerHTML; },
    set(html) {
      reportRenderCount += 1;
      this._innerHTML = String(html);
      const qMatch = this._innerHTML.match(/id="qualityInput"[^>]*value="([^"]*)"/);
      const cMatch = this._innerHTML.match(/id="qualityComment"[^>]*value="([^"]*)"/);
      if (qMatch) {
        const input = createElement('qualityInput');
        input.max = this._innerHTML.match(/id="qualityInput"[^>]*max="(\d+)"/)[1];
        input.value = qMatch[1];
        input.defaultValue = qMatch[1];
        elements.set('qualityInput', input);
        const comment = createElement('qualityComment');
        comment.value = cMatch ? cMatch[1] : '';
        comment.defaultValue = comment.value;
        elements.set('qualityComment', comment);
        elements.set('gradeSubmit', createElement('gradeSubmit'));
      } else {
        elements.delete('qualityInput');
        elements.delete('qualityComment');
        elements.delete('gradeSubmit');
      }
    },
  });

  const syncStateEl = createElement('sync-state-wrapper');
  const document = {
    cookie: 'tracelab_csrf=test-csrf',
    activeElement: null,
    getElementById: id => {
      if (id === 'qualityInput' || id === 'qualityComment' || id === 'gradeSubmit') {
        return elements.get(id) || null;
      }
      return getEl(id);
    },
    querySelector: sel => (sel === '.sync-state' ? syncStateEl : null),
    querySelectorAll: () => [],
  };

  const fetch = async (url, options = {}) => {
    const method = (options.method || 'GET').toUpperCase();
    if (url === '/api/auth/me') {
      return { ok: true, status: 200, json: async () => ({ display_name: '主考官', username: 'examiner', role: 'examiner', permissions: ['manage_exams','grade_exams','view_candidates'], locale: 'zh-CN' }) };
    }
    if (url === '/api/sessions' && method === 'GET') {
      return { ok: true, status: 200, json: async () => [...sessionsById.values()] };
    }
    const detailMatch = url.match(/^\/api\/sessions\/([^/]+)$/);
    if (detailMatch && method === 'GET') {
      const sid = decodeURIComponent(detailMatch[1]);
      return { ok: true, status: 200, json: async () => structuredClone(sessionsById.get(sid)) };
    }
    const gradeMatch = url.match(/^\/api\/sessions\/([^/]+)\/grade$/);
    if (gradeMatch && method === 'POST') {
      const sid = decodeURIComponent(gradeMatch[1]);
      const payload = JSON.parse(options.body);
      gradeRequests.push({ sid, payload });
      const updated = createSubmittedSession(sid, payload.quality, payload.comment);
      sessionsById.set(sid, updated);
      return { ok: true, status: 200, json: async () => structuredClone(updated) };
    }
    throw new Error(`Unexpected fetch: ${method} ${url}`);
  };

  const windowObj = {
    TraceLabUtils: utils,
    TraceLabRenderData: renderData,
    TraceI18n: { setLocale: async () => {} },
  };

  const context = vm.createContext({
    window: windowObj,
    document,
    fetch,
    location: { href: '/examiner' },
    Option: function Option(text, value) { return { text, value }; },
    alert: msg => alerts.push(msg),
    confirm: () => true,
    setInterval: (fn, ms) => { intervals.push({ fn, ms }); return intervals.length; },
    encodeURIComponent,
    Number,
    Date,
    JSON,
    Object,
    Set,
    Boolean,
  });

  vm.runInContext(examinerScript, context, { filename: 'examiner.js' });

  return {
    document,
    elements,
    intervals,
    alerts,
    gradeRequests,
    getReportRenderCount: () => reportRenderCount,
    selectSession: id => vm.runInContext(`selectSession(${JSON.stringify(id)})`, context),
  };
}

test('examiner grade inputs survive 1s timer ticks and 2s refresh polling without reverting, and save reliably', async () => {
  const harness = setupExaminerHarness([
    createSubmittedSession('s1', null, ''),
    createSubmittedSession('s2', 11, '已有评语'),
  ]);
  await flushMicrotasks();

  assert.equal(harness.getReportRenderCount(), 1, 'initial report renders once');
  const initialInput = harness.elements.get('qualityInput');
  const initialComment = harness.elements.get('qualityComment');
  assert.ok(initialInput && initialComment);

  const tickTimer = harness.intervals.find(item => item.ms === 1000);
  const refreshTimer = harness.intervals.find(item => item.ms === 2000);
  assert.ok(tickTimer && refreshTimer);

  // Simulate stepping score past 6 (0 -> 1 -> ... -> 10) while 1s timer and 2s refresh keep firing.
  harness.document.activeElement = initialInput;
  for (let step = 1; step <= 10; step += 1) {
    initialInput.value = String(step);
    tickTimer.fn();
    if (step % 2 === 0) {
      await refreshTimer.fn();
    }
    assert.strictEqual(harness.elements.get('qualityInput'), initialInput, 'input node must not be replaced');
    assert.equal(harness.elements.get('qualityInput').value, String(step), 'score must not revert during polling');
  }

  // Simulate typing into comment box across multiple polling cycles.
  harness.document.activeElement = initialComment;
  initialComment.value = '代码结构清晰，边界条件完整';
  tickTimer.fn();
  await refreshTimer.fn();
  tickTimer.fn();
  await refreshTimer.fn();

  assert.strictEqual(harness.elements.get('qualityComment'), initialComment, 'comment node must not be replaced');
  assert.equal(harness.elements.get('qualityComment').value, '代码结构清晰，边界条件完整');
  assert.equal(harness.getReportRenderCount(), 1, 'report DOM should not thrash while editing');

  // Even after blurring (e.g. clicking Save button), polling must not discard unsaved edits.
  harness.document.activeElement = null;
  await refreshTimer.fn();
  assert.equal(harness.elements.get('qualityInput').value, '10');
  assert.equal(harness.elements.get('qualityComment').value, '代码结构清晰，边界条件完整');

  // Submit grade and verify POST + forced report re-render.
  harness.elements.get('gradeSubmit').onclick();
  await flushMicrotasks();

  assert.deepEqual(harness.gradeRequests, [{
    sid: 's1',
    payload: { quality: 10, comment: '代码结构清晰，边界条件完整' },
  }]);
  assert.equal(harness.getReportRenderCount(), 2, 'report re-renders immediately after saving grade');
  assert.equal(harness.elements.get('qualityInput').value, '10');
  assert.equal(harness.elements.get('qualityComment').value, '代码结构清晰，边界条件完整');
  assert.ok(harness.elements.get('examinerReport').innerHTML.includes('更新评分'));

  // Switching to another session must immediately render the new session's grade form.
  await harness.selectSession('s2');
  await flushMicrotasks();
  assert.equal(harness.getReportRenderCount(), 3);
  assert.equal(harness.elements.get('qualityInput').value, '11');
  assert.equal(harness.elements.get('qualityComment').value, '已有评语');
});

test('examiner grade form rejects empty score input instead of saving 0', async () => {
  const harness = setupExaminerHarness([createSubmittedSession('s1', null, '')]);
  await flushMicrotasks();

  harness.elements.get('qualityInput').value = '';
  harness.elements.get('gradeSubmit').onclick();
  await flushMicrotasks();

  assert.equal(harness.gradeRequests.length, 0);
  assert.deepEqual(harness.alerts, ['人工评分须为 0–15 的整数']);
});
