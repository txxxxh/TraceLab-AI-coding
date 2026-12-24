/* TraceLab canonical pure helpers shared by classic browser pages and Node tests.
 *
 * UMD-style: exposes `window.TraceLabUtils` in browsers and `module.exports`
 * for Node (which imports the thin ESM adapter `utils.mjs`). Keep this file
 * dependency-free so the same implementation runs in both runtimes.
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.TraceLabUtils = factory();
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  function escapeHTML(value) {
    return String(value ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function parseCsrfToken(cookieString) {
    const entry = String(cookieString ?? '').split('; ').find((x) => x.startsWith('tracelab_csrf='));
    if (!entry) return '';
    const raw = entry.split('=').slice(1).join('=');
    try {
      return decodeURIComponent(raw);
    } catch (e) {
      return raw;
    }
  }

  function pad(n) {
    return String(Math.max(0, Number(n) || 0)).padStart(2, '0');
  }

  function draftKey(sessionId) {
    return sessionId ? `tracelabDraft:${sessionId}` : null;
  }

  function remainingSeconds(session, nowMs) {
    if (!session) return 0;
    if (session.status === 'paused') return Math.max(0, Number(session.remaining_seconds) || 0);
    const deadline = new Date(session.deadline_at).getTime();
    if (Number.isNaN(deadline)) return 0;
    const now = nowMs === undefined ? Date.now() : nowMs;
    return Math.max(0, Math.floor((deadline - now) / 1000));
  }

  function formatDuration(start, end, nowMs) {
    const startMs = new Date(start).getTime();
    const endMs = end ? new Date(end).getTime() : (nowMs === undefined ? Date.now() : nowMs);
    if (Number.isNaN(startMs) || Number.isNaN(endMs)) return '00:00';
    const seconds = Math.max(0, Math.floor((endMs - startMs) / 1000));
    return pad(Math.floor(seconds / 60)) + ':' + pad(seconds % 60);
  }

  function formatTime(iso, locale) {
    const text = String(iso ?? '');
    const d = new Date(iso);
    if (text === '' || Number.isNaN(d.getTime())) return text;
    return d.toLocaleString(locale || 'zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit' });
  }

  function projectCategory(task) {
    if (task.level === '专家级') return 'expert';
    return task.tags?.includes('大型工程') ? 'large' : 'regular';
  }

  // Describe compute requirements independently of worker availability.
  function gpuSupport(task) {
    if (task?.id === 'expert-liger') return 'GPUsupport · CUDA 评测';
    const backends = task?.training?.backends;
    if (!Array.isArray(backends) || !backends.includes('gpu')) return '';
    return backends.includes('cpu') ? 'GPUsupport · CPU/GPU' : 'GPUsupport · 仅 GPU';
  }

  function gpuBadge(task) {
    const label = gpuSupport(task);
    return label ? `<span class="gpu-support" title="${label}">GPUsupport</span>` : '';
  }

  return { projectCategory, gpuSupport, gpuBadge, escapeHTML, parseCsrfToken, pad, draftKey, remainingSeconds, formatDuration, formatTime };
});
