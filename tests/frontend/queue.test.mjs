import test from 'node:test';
import assert from 'node:assert/strict';
import { queueDisplay } from '../../static/lib/queue.mjs';

test('queueDisplay maps queued state to position-aware text', () => {
  assert.deepEqual(queueDisplay({ state: 'queued', position: 1, active: 2, max_concurrent: 4 }), {
    buttonText: '排队中 · 即将执行',
    miniText: '测试排队中 · 2/4 个容器运行中',
  });
  assert.deepEqual(queueDisplay({ state: 'queued', position: 3, active: 2, max_concurrent: 4 }), {
    buttonText: '排队中 · 前面 2 人',
    miniText: '测试排队中 · 2/4 个容器运行中',
  });
});

test('queueDisplay maps running state', () => {
  assert.deepEqual(queueDisplay({ state: 'running', active: 3, max_concurrent: 4 }), {
    buttonText: '正在执行 · 3/4',
    miniText: 'Docker 隔离测试执行中',
  });
});

test('queueDisplay falls back to entering-queue for unknown states', () => {
  assert.deepEqual(queueDisplay({ state: 'idle' }), {
    buttonText: '正在进入测试队列...',
    miniText: null,
  });
  assert.deepEqual(queueDisplay(null), {
    buttonText: '正在进入测试队列...',
    miniText: null,
  });
});
