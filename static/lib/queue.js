/* TraceLab queue-state -> display-text conversion (browser + Node). */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.TraceLabQueue = factory();
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  function queueDisplay(state) {
    if (state && state.state === 'queued') {
      const ahead = Math.max(0, (Number(state.position) || 0) - 1);
      return {
        buttonText: ahead ? `排队中 · 前面 ${ahead} 人` : '排队中 · 即将执行',
        miniText: `测试排队中 · ${state.active}/${state.max_concurrent} 个容器运行中`,
      };
    }
    if (state && state.state === 'running') {
      return {
        buttonText: `正在执行 · ${state.active}/${state.max_concurrent}`,
        miniText: 'Docker 隔离测试执行中',
      };
    }
    return { buttonText: '正在进入测试队列...', miniText: null };
  }

  return { queueDisplay };
});
