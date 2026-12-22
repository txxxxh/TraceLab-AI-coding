# TraceLab 测试结果与覆盖率分析报告

> 更新日期：2026-12-19
> 测试分支：`feature/test-automation`（基于最新 `main` `2e2852a`，与 `origin/main` 0 提交落后）
> 运行环境：Windows 11 / Python 3.12.5 / pytest 8.4.2 / Node.js v24.14.0

## 1. 与最新 `main` 分支一致性核查

- `feature/test-automation` 直接基于最新 `main`（`2e2852a`）演进，`main` 分支上合入的所有功能均已同步并纳入测试覆盖：
  - 评分细则重构与考官人工评分（HMAC 完整性签名、未提交禁评、前端报告渲染）
  - 题库管理与考官自主出题（版本控制、冲突校验、归档、题目定义合法性校验）
  - C / C++ 编程题评测支持（GCC 隔离容器配置、原生编译输出解析、结构检查）
  - 前端工作区（嵌套文件/文件夹创建、路径穿越拦截、沙箱终端容器执行与超时/输出截断）
  - 量化题（`quant-factor-mining` 参考实现与隐藏测试校验）
- 业务核心代码 `app.py` 与 `tasks/` 与 `main` 保持完全一致，无未同步变更。

## 2. 测试执行总览

| 测试层级 | 执行命令 | 用例数 | 通过 | 失败 | 跳过 | 覆盖率 | 状态 |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| 后端单元测试 + 集成/功能测试 + 夹具冒烟 | `python scripts/test.py coverage` | 90 | 90 | 0 | 0 | **92.01%**（门槛 80%） | ✅ 通过 |
| 后端性能与并发测试 | `python scripts/test.py performance` | 5 | 5 | 0 | 0 | N/A（不开启覆盖率插桩） | ✅ 通过 |
| 前端单元测试与考官评分回归测试 | `python scripts/test.py frontend` / `npm run test:coverage` | 27 | 27 | 0 | 0 | **96.60%** 行 / **100%** 函数 | ✅ 通过 |
| 静态语法与字节码检查 | `python scripts/test.py static` | — | — | — | — | `app.py`, `tasks/`, `tests/` | ✅ 通过 |
| **合计** | `python scripts/test.py all` + `coverage` | **122** | **122** | **0** | **0** | **后端 92.01% / 前端 96.60%** | **✅ 全部通过** |

## 3. 各测试类型覆盖详情

### 3.1 单元测试（`tests/unit/`）

- `tests/unit/test_core_logic.py`：
  - Python / C / C++ 静态结构检查（含不执行顶层代码安全验证）
  - 评分细则与防过期代码未测评分、Demo Agent 不计 AI 分
  - 内存队列（`DockerTestQueue`）与 Redis 队列（`RedisTestQueue` + `FakeRedis`）FIFO、容量限制、重复会话冲突、超时清理、过期活跃槽位回收
  - 题库隐藏测试过滤与按岗位推荐排序
  - LLM 配置解析、401/超时（504）/连接错误（502）密钥脱敏（已强制 `trust_env=False` 避免系统代理干扰 Mock）
  - 题目定义校验（`validate_task_definition`）全字段非法输入拦截及 C++ 运行时校验
  - SQLite 历史库迁移兼容性（`setup_db`）
- `tests/unit/test_infrastructure.py`：
  - PostgreSQL 连接占位符转换、事务提交/回滚与建表迁移
  - 登录失败限流、登出、语言偏好切换、健康检查
  - 隔离测试容器执行（Python / Node / C++ 输出解析、超时处理、候选人新建模块挂载）
  - 沙箱终端容器执行（`run_terminal_container` 正常结束、10s 超时清理、输出超限截断）
- `tests/unit/test_quant_task.py`：量化因子挖掘题校验与参考解通过全部隐藏测试
- `tests/unit/test_test_runner.py`：跨平台测试编排脚本（`scripts/test.py`）测试发现、命令构建、失败续跑、报告归属与性能/覆盖率命令

### 3.2 功能 / 集成测试（`tests/integration/` & `tests/test_fixture_smoke.py`）

- `tests/integration/test_auth_and_lifecycle.py`：
  - 认证异常、角色权限隔离、HTML 页面路由与未登录/跨角色重定向（`/login`、`/`、`/examiner`）
  - CSRF 令牌校验
  - 完整考试生命周期（建考、编辑、笔记、Demo AI、执行测试、交卷、完整性校验、交卷后只读锁定）
  - 考官实时查看会话、Git 版本历史回溯、乐观锁冲突（409）、管理端数据库备份
  - 工作区嵌套目录/文件创建与路径穿越防护、沙箱终端命令与目录越界拦截
- `tests/integration/test_exams_and_llm.py`：
  - 考试码生成/预览/多人复用/AI 次数上限
  - 时间窗口校验（未开始 403、已过期 410、起止倒置 422）、指定考生名单校验（422/403）
  - 考官控制动作（`revoke` 撤销、`pause` 暂停、`resume` 恢复、`extend` 进行中/暂停中延时、`end` 强制交卷）与到期自动交卷
  - 考官候选人列表（`GET /api/candidates`）与测试队列状态查询（`GET /api/sessions/{sid}/test-queue`）
  - 人工评分流程（`POST /api/sessions/{sid}/grade`）与未提交禁评（409）
  - 题库管理版本化与归档（`/question-bank`、`/api/admin/tasks`）
  - Qwen 实时 API Mock 联调与密钥零泄露、未配置密钥提示
  - 岗位筛选、推荐、Node/Python/GCC 运行时声明校验
- `tests/test_fixture_smoke.py`：测试隔离夹具自检（确保绝不污染生产 `data/` 目录）

### 3.3 性能与并发测试（`tests/performance/test_performance.py`）

使用 `@pytest.mark.performance` 标记，验证关键路径延迟与并发稳定性：

| 测试项 | 验证内容 | 预设 SLA 门槛 | 结果 |
| --- | --- | --- | --- |
| `test_api_read_endpoints_latency_sla` | `/api/health`、`/api/tasks`、`/api/tasks/recommend` 各 30 次请求 | p95 < 250ms | ✅ 通过 |
| `test_session_lifecycle_latency_sla` | 创建会话 → 改代码 → 记笔记 → 交卷全流程 | 总耗时 < 5000ms | ✅ 通过 |
| `test_concurrent_candidate_exam_joins_and_saves` | 6 名考生并发注册、加入同一考试并保存代码（含 Git 初始化与提交） | 100% 成功、无锁冲突、总耗时 < 25000ms | ✅ 通过 |
| `test_docker_test_queue_concurrency_throughput` | 12 线程并发提交 24 个测试任务，`max_concurrent=4` | 峰值并发 ≤ 4、全部完成 < 5.0s | ✅ 通过 |
| `test_scoring_and_structural_check_throughput` | 连续 300 次 `structural_check` + `score_session` | 吞吐 ≥ 100 ops/s | ✅ 通过 |

### 3.4 前端自动化测试（`tests/frontend/`）

- `tests/frontend/queue.test.mjs`：队列状态文案映射（排队位置、运行中、空状态回退）
- `tests/frontend/utils.test.mjs`：HTML XSS 转义、CSRF Cookie 解析、时间格式化、倒计时、草稿键
- `tests/frontend/render-data.test.mjs`：事件时间线、对话气泡、代码 Diff 高亮、评分报告与完整性告警渲染、工程质量评分解析（`parseQualityScore`）与评分报告防误刷判定（`shouldUpdateReport`）
- `tests/frontend/examiner-grade.test.mjs`：考官界面工程质量人工复核回归测试（验证 1s 计时刷新与 2s 轮询不再销毁/重置评分与评语输入框、连续加减至 6 分以上不回退、失焦与保存评分闭环、空分拦截及会话切换重置）

## 4. 测试覆盖率分析

### 4.1 后端模块覆盖率明细

| 模块 | 语句数 | 未覆盖 | 覆盖率 |
| --- | ---: | ---: | ---: |
| `app.py` | 1443 | 119 | **92%** |
| `tasks/__init__.py` | 33 | 2 | **94%** |
| `tasks/*.py`（全部 20 道题目） | 39 | 0 | **100%** |
| **后端总计** | **1515** | **121** | **92.01%** |

**未覆盖代码（119 行）分析**：
- 后台定时线程启动与无限循环（`app.py:2074-2093`）：`deadline_sweeper` 守护线程在 `TestClient` 请求级测试中被刻意旁路，其核心交卷逻辑已通过 `test_p0_attempt_limit_assignment_controls_and_server_auto_submit` 覆盖。
- PostgreSQL 生产环境备份与数据库方言分支（`app.py:1050-1058` 等）：默认本地/CI 测试使用 SQLite 沙箱，真实 PostgreSQL 路径属于 `real_service` 范畴。
- 极端异常与防御性分支（如 `docker rm -f` 失败、`ProcessLookupError`、超大 500KB/750KB 载荷、极少数边缘校验分支）：不影响主流程正确性。

### 4.2 前端辅助库覆盖率明细（`npm run test:coverage`）

| 文件 | 行覆盖率 | 分支覆盖率 | 函数覆盖率 |
| --- | ---: | ---: | ---: |
| `static/lib/queue.js` / `queue.mjs` | 93.10% / 100.00% | 80.00% / 100.00% | 100.00% |
| `static/lib/render-data.js` / `render-data.mjs` | 98.25% / 100.00% | 91.15% / 100.00% | 100.00% |
| `static/lib/utils.js` / `utils.mjs` | 93.75% / 100.00% | 86.49% / 100.00% | 100.00% |
| **前端总计** | **96.60%** | **89.29%** | **100.00%** |

> 说明：DOM 事件绑定层（`static/app.js`、`static/examiner.js`、`static/question-bank.js`）未引入浏览器 E2E 框架，核心纯逻辑与渲染函数已抽取至 `static/lib/` 接受 Node 单元测试验证。

## 5. 自动化测试与 CI 配置状态

- **跨平台编排器**：`scripts/test.py` 支持 `all` / `backend` / `unit` / `integration` / `performance` / `coverage` / `frontend` / `static` / `quick`，具备 Windows 临时目录权限自动回退机制。
- **Windows 快捷脚本**：`run_tests.ps1` 自动优先使用 `.venv\Scripts\python.exe`，支持 `-BackendOnly` / `-FrontendOnly` / `-PerformanceOnly` / `-Coverage` / `-Quick`。
- **Pytest 配置**：`pytest.ini` 已注册 `real_service` 与 `performance` 标记并固定 `basetemp`。
- **GitLab CI（`.gitlab-ci.yml`）**：在 `main` 推送与 MR 流水线中并行执行 3 个任务：
  1. `backend-test`（`python:3.12`）：静态编译检查 + 单元/集成测试 + 80% 覆盖率门槛 + JUnit/Cobertura/HTML 产物。
  2. `performance-test`（`python:3.12`）：独立执行性能与并发测试套件并产出 JUnit/HTML 报告。
  3. `frontend-test`（`node:22`）：执行 TAP 报告与 Node 原生覆盖率输出。
