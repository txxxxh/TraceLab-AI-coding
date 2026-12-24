/* TraceLab examiner render data: timeline, score, status formatting, and the
 * examiner HTML renderers (chat, timeline, diff, report). Pure string-in /
 * string-out helpers shared by classic browser pages and Node tests. */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory(require('./utils.js'));
  } else {
    root.TraceLabRenderData = factory(root.TraceLabUtils);
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function (utils) {
  'use strict';

  var escapeHTML = utils.escapeHTML;
  var formatTime = utils.formatTime;

  function eventInfo(event) {
    const d = event.detail || {};
    switch (event.type) {
      case 'exam_started': return ['考试开始', d.candidate_name || d.title, '▶'];
      case 'code_edited': return [d.restored ? '代码已回退' : '代码已更新', `${d.path} · +${d.added} / -${d.removed} 行`, '±'];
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

  function renderChat(events) {
    const messages = events.filter(e => e.type === 'agent_prompt' || e.type === 'agent_reply');
    if (!messages.length) return '<div class="examiner-empty">候选人尚未使用 AI 助手</div>';
    return messages.map(e => {
      const user = e.type === 'agent_prompt';
      const text = user ? e.detail.prompt : e.detail.answer;
      return `<div class="bubble ${user ? 'user' : ''}"><div class="bubble-label">${user ? '候选人' : e.detail.mode === 'demo' ? 'DEMO AGENT' : `千问 · ${escapeHTML(e.detail.model || 'Qwen')}`}</div><div class="bubble-body">${escapeHTML(text)}</div></div>`;
    }).join('');
  }

  function renderTimeline(events) {
    if (!events.length) return '<div class="examiner-empty">暂无操作记录</div>';
    return [...events].reverse().map(e => {
      const [title, detail, symbol] = eventInfo(e);
      return `<div class="event-item"><div class="event-symbol">${escapeHTML(symbol)}</div><div><h4>${escapeHTML(title)}</h4><p>${escapeHTML(detail)}</p><time>${formatTime(e.at)}</time></div></div>`;
    }).join('');
  }

  function renderDiff(diff) {
    return diff ? diff.split('\n').map(line => {
      const cls = line.startsWith('+++') || line.startsWith('---') || line.startsWith('@@') ? 'meta' : line.startsWith('+') ? 'plus' : line.startsWith('-') ? 'minus' : '';
      return `<span class="${cls}">${escapeHTML(line)}</span>`;
    }).join('\n') : '尚未修改代码';
  }

  function renderReport(session) {
    if (!session.submission) return '<div class="report-empty card-base"><div class="empty-art">▥</div><h3>考试尚未提交</h3><p>提交后将在此显示规则评分报告。</p></div>';
    const score = session.submission.score;
    const integrity = session.audit_integrity && session.submission_integrity && session.manual_grade_integrity !== false;
    const warning = integrity ? '' : '<div class="integrity-warning">安全警告：成绩签名或操作日志校验失败，请勿直接采用该成绩。</div>';
    const graded = score.quality !== null && score.quality !== undefined;
    const total = graded ? score.total : score.auto_subtotal;
    const totalMax = graded ? 100 : score.rubric_version === 2 ? score.framework_auto_max : score.max_auto;
    const pm = score.category_max?.quality === 50;
    const max = pm ? 50 : 15;
    const items = score.rubric_version === 2 ? [
      ['正确性', score.result, 70, score.benchmark ? '公开 30 + 独立评估 40' : '公开 30 + 隐藏 40'],
      ['AI 协作', score.agent, 15, '模型交互与复测'],
      ['工程质量', score.quality, 15, '人工复核'],
    ] : pm ? [
      ['测试结果', score.result, 30, '功能验证'],
      ['过程方法', score.process, 15, '时序证据'],
      ['AI 协作', score.agent, 5, '真实模型'],
      ['产品判断与方案质量', score.quality, 50, '人工复核'],
    ] : [
      ['正确性', score.result, 50, '公开 20 + 隐藏 30'],
      ['过程方法', score.process, 20, '时序证据'],
      ['AI 协作', score.agent, 15, '真实模型'],
      ['工程质量', score.quality, 15, '人工复核'],
    ];
    const checklist = (score.checklist || []).map(c => `<span class="chip">${escapeHTML(c)}</span>`).join('') || '<span class="chip">该题未定义踩分点</span>';
    const gradeForm = session.status === 'submitted'
      ? `<div class="grade-form card-base"><h4>${pm?"产品判断与方案质量":"工程质量"}人工复核（0–${max} 分）</h4><p>${score.quality_criteria ? escapeHTML(score.quality_criteria) : pm?"结合工作区文件与分析笔记，复核业务目标、风险取舍、验证计划及可执行性。":"对照题目踩分点与代码 Diff，评定可维护性、边界处理与代码规范。"}</p><div class="grade-inputs"><input id="qualityInput" type="number" min="0" max="${max}" step="1" value="${graded ? score.quality : ''}" placeholder="0–${max}"><input id="qualityComment" type="text" maxlength="2000" placeholder="评语（可选）" value="${escapeHTML(score.quality_comment || '')}"><button id="gradeSubmit">${graded ? '更新评分' : '保存评分'}</button></div>${graded ? `<p class="grade-meta">已由 ${escapeHTML(score.quality_grader || '考官')} 评定${score.quality_at ? ' · ' + formatTime(score.quality_at) : ''}</p>` : ''}</div>`
      : '';
    return `<div class="examiner-report">${warning}<div class="report-summary card-base"><div><div class="score-big">${total === null ? '—' : total}<small> / ${totalMax}</small></div><div class="score-caption">${integrity ? '完整性校验通过' : '完整性异常'}</div></div><div><h2>${escapeHTML(session.candidate_name)} · 已提交</h2><p>${score.result_note ? escapeHTML(score.result_note) + '。' : ''}提交时间 ${formatTime(session.submission.at)}。</p></div></div><div class="report-grid">${items.map(([name, value, max, sub]) => `<div class="score-card card-base"><small>${name}<em>${sub}</em></small><h3>${formatScore(value)}<span> / ${max}</span></h3><div class="score-track"><div class="score-fill" style="width:${scorePercent(value, max)}%"></div></div></div>`).join('')}</div><div class="rubric-card card-base"><h3>评分依据 · 题目踩分点</h3><div class="preview-chips">${checklist}</div><p class="rubric-note">${escapeHTML(score.remark)}</p></div>${gradeForm}</div>`;
  }

  function parseQualityScore(rawValue, maximum = 15) {
    const raw = String(rawValue ?? '').trim();
    if (!raw) return null;
    const score = Number(raw);
    if (!Number.isInteger(score) || score < 0 || score > maximum) return null;
    return score;
  }

  function shouldUpdateReport(state) {
    if (state.force) return true;
    if (state.prevSessionId !== state.nextSessionId) return true;
    if (state.prevHtml === state.nextHtml) return false;
    if (state.editing) return false;
    return true;
  }

  return { eventInfo, statusText, detailStatusText, formatScore, scorePercent, renderChat, renderTimeline, renderDiff, renderReport, parseQualityScore, shouldUpdateReport };
});
