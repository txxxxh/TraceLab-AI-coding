/* TraceLab examiner render data: timeline, score, and status formatting. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.TraceLabRenderData = factory();
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  function eventInfo(event) {
    const d = event.detail || {};
    switch (event.type) {
      case 'exam_started': return ['考试开始', d.candidate_name || d.title, '▶'];
      case 'code_edited': return ['代码已更新', `${d.path} · +${d.added} / -${d.removed} 行`, '±'];
      case 'analysis_updated': return ['分析记录更新', `${d.chars} 字 · ${d.preview || ''}`, '✎'];
      case 'agent_prompt': return ['向 AI 提问', d.prompt, '✦'];
      case 'agent_reply': return ['AI 已回复', `${d.mode === 'demo' ? '模拟' : '真实模型'} · ${(d.answer || '').slice(0, 180)}`, '↳'];
      case 'tests_ran': return ['执行测试', d.summary, '▷'];
      case 'exam_submitted': return ['提交考试', `自动评分小计：${d.auto_subtotal} 分`, '✓'];
      default: return [event.type, JSON.stringify(d), '○'];
    }
  }

  function statusText(status) {
    if (status === 'waiting') return '考试入口';
    if (status === 'active') return '进行中';
    return '已提交';
  }

  function detailStatusText(status) {
    if (status === 'waiting') return '待加入';
    if (status === 'submitted') return '已提交';
    return '进行中';
  }

  function formatScore(value) {
    return value === null || value === undefined ? '待评' : value;
  }

  function scorePercent(value, max) {
    if (value === null || value === undefined) return 0;
    return Math.min(100, value / max * 100);
  }

  return { eventInfo, statusText, detailStatusText, formatScore, scorePercent };
});
