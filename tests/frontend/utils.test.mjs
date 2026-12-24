import test from 'node:test';
import assert from 'node:assert/strict';
import {
  escapeHTML,
  parseCsrfToken,
  pad,
  draftKey,
  remainingSeconds,
  formatDuration,
  formatTime,
} from '../../static/lib/utils.mjs';

test('escapeHTML escapes XSS-sensitive characters and handles nullish input', () => {
  assert.equal(
    escapeHTML(`<script>alert("x")&'</script>`),
    '&lt;script&gt;alert(&quot;x&quot;)&amp;&#39;&lt;/script&gt;',
  );
  assert.equal(escapeHTML(null), '');
  assert.equal(escapeHTML(undefined), '');
  assert.equal(escapeHTML(0), '0');
});

test('parseCsrfToken extracts and decodes the CSRF cookie', () => {
  assert.equal(parseCsrfToken('a=1; tracelab_csrf=abc123; b=2'), 'abc123');
  assert.equal(parseCsrfToken('tracelab_csrf='), '');
  assert.equal(parseCsrfToken('no=token'), '');
  assert.equal(parseCsrfToken(''), '');
  assert.equal(parseCsrfToken(null), '');
  assert.equal(parseCsrfToken('tracelab_csrf=hello%20world'), 'hello world');
  assert.equal(parseCsrfToken('tracelab_csrf=a=b=c'), 'a=b=c');
});

test('pad zero-pads to two digits and clamps negatives/non-numbers', () => {
  assert.equal(pad(3), '03');
  assert.equal(pad(59), '59');
  assert.equal(pad(0), '00');
  assert.equal(pad(-5), '00');
  assert.equal(pad(undefined), '00');
});

test('draftKey is stable for a session id and null when absent', () => {
  assert.equal(draftKey('session-1'), 'tracelabDraft:session-1');
  assert.equal(draftKey(''), null);
  assert.equal(draftKey(null), null);
  assert.equal(draftKey(undefined), null);
});

test('remainingSeconds handles active, paused, null, and invalid deadlines', () => {
  const now = 1_700_000_000_000; // fixed epoch ms
  const deadline90s = new Date(now + 90_000).toISOString();
  assert.equal(remainingSeconds({ status: 'active', deadline_at: deadline90s }, now), 90);
  assert.equal(remainingSeconds({ status: 'paused', remaining_seconds: 42 }, now), 42);
  assert.equal(remainingSeconds({ status: 'paused', remaining_seconds: -3 }, now), 0);
  assert.equal(remainingSeconds(null, now), 0);
  assert.equal(remainingSeconds({ status: 'active', deadline_at: null }, now), 0);
  assert.equal(remainingSeconds({ status: 'active', deadline_at: 'not-a-date' }, now), 0);
  assert.equal(remainingSeconds({ status: 'active', deadline_at: new Date(now - 1000).toISOString() }, now), 0);
});

test('formatDuration returns mm:ss and falls back for invalid dates', () => {
  const start = '2026-01-01T00:00:00Z';
  const startMs = new Date(start).getTime();
  assert.equal(formatDuration(start, '2026-01-01T00:01:05Z'), '01:05');
  assert.equal(formatDuration(start, 'not-a-date'), '00:00');
  assert.equal(formatDuration('not-a-date', '2026-01-01T00:01:05Z'), '00:00');
  assert.equal(formatDuration(start, null, startMs + 65_000), '01:05');
});

test('formatTime returns the input unchanged for invalid dates', () => {
  assert.equal(formatTime('not-a-date'), 'not-a-date');
  assert.equal(formatTime(null), '');
});

test('GPU labels follow supported backends, not arbitrary tags', async () => {
  const {gpuSupport, gpuBadge} = await import('../../static/lib/utils.mjs');
  assert.equal(gpuSupport({tags:['cuda']}), '');
  assert.equal(gpuBadge({training:{backends:['cpu']}}), '');
  assert.equal(gpuSupport({training:{backends:['gpu']}}), 'GPUsupport · 仅 GPU');
  assert.match(gpuBadge({training:{backends:['gpu','cpu']}}), /CPU\/GPU/);
});

test('expert category and CUDA evaluation stay separate from training jobs', async () => {
  const {projectCategory,gpuSupport} = await import('../../static/lib/utils.mjs');
  assert.equal(projectCategory({tags:['大型工程'],level:'专家级'}), 'expert');
  assert.equal(projectCategory({tags:['大型工程'],level:'高级'}), 'large');
  assert.equal(projectCategory({level:'中级'}), 'regular');
  assert.equal(gpuSupport({id:'expert-liger'}), 'GPUsupport · CUDA 评测');
  assert.equal(gpuSupport({id:'expert-wheel'}), '');
});
