# 大作业改编题 · 考官选题指南

本批 16 道高级题均进入正式题库，建议时长 120 分钟，建场时由考官设置。每题提供 3 个公开用例和 7 个隐藏用例。初级题的随机抽题池保持独立。

| 项目来源 | 题名 | 语言 | 重点 | 题目文件 |
| --- | --- | --- | --- | --- |
| 声波人体存在检测 | 声波检测：训练带早停的二分类器 | Python | 批量梯度、正则化、早停回滚 | [course-acoustic-train](../tasks/course_acoustic_train.py) |
| 声波人体存在检测 | 声谱前端：分帧与快速频谱变换 | Python | 周期窗、尾帧补零、基二FFT | [course-acoustic-fft](../tasks/course_acoustic_fft.py) |
| DDPG 投资组合环境 | DDPG：有仓位上限的调仓回测 | Python | 欧氏投影、换手成本、净值回撤 | [course-ddpg-rebalance](../tasks/course_ddpg_rebalance.py) |
| DDPG 投资组合环境 | DDPG：多步回报与截断自举 | Python | 回合边界、折扣自举、滑动窗口 | [course-ddpg-target](../tasks/course_ddpg_target.py) |
| 软件工程问答系统的检索与上下文组装 | RAG：合并多路检索并稳定截断 | Python | 去重排名、加权融合、稳定排序 | [course-rag-fusion](../tasks/course_rag_fusion.py) |
| 软件工程问答系统的检索与上下文组装 | RAG：在上下文预算内选择互斥证据 | Python | 分组背包、方案重建、平局规则 | [course-rag-budget](../tasks/course_rag_budget.py) |
| 未央城多学科答题 Agent | 电路求解器：任意电阻网络的等效电阻 | Python | 连通分量、节点电压、数值消元 | [course-circuit](../tasks/course_circuit.py) |
| 未央城多学科答题 Agent | 答案解析：多求解器精确投票 | Python | 有理数归一化、来源限票、冲突裁决 | [course-agent-vote](../tasks/course_agent_vote.py) |
| TDB 数据库实验 | 缓冲池：带引用计数的脏页淘汰 | Python | 固定页、脏页回写、有序索引 | [course-buffer-pool](../tasks/course_buffer_pool.py) |
| TDB 数据库实验 | 事务引擎：实现快照隔离与写冲突检测 | Python | 多版本读、墓碑、原子提交 | [course-mvcc](../tasks/course_mvcc.py) |
| TDB 数据库实验 | C++：动态索引的范围聚合和顺序统计 | C++20 | 离散化、动态排名、重复键 | [course-range-index](../tasks/course_range_index.py) |
| OOP 平台游戏的运动与碰撞模块 | C++：修复高速移动时的穿台问题 | C++20 | 连续碰撞、精确分数、边界裁决 | [course-platform](../tasks/course_platform.py) |
| 电影院选座 Web 项目 | 智能选座：优化孤座数量和观影视角 | JavaScript | 滑动窗口、空闲区间、稳定裁决 | [course-seat-plan](../tasks/course_seat_plan.py) |
| 25 组电影院选座项目 | 影院预订：处理过期、抢座和原子支付 | JavaScript | 事件顺序、超时回收、原子性 | [course-seat-holds](../tasks/course_seat_holds.py) |
| 电影院选座 Web 项目 | 电子票：优惠分摊与部分退款对账 | JavaScript | 整数精度、最大余数法、幂等退款 | [course-cinema-ledger](../tasks/course_cinema_ledger.py) |
| OOP 平台游戏的运动与碰撞模块 | 平台 AI：周期门与一次冲刺的最短路 | Python | 时间取模、多层状态、最短路 | [course-timed-path](../tasks/course_timed_path.py) |

## 如何选择

- 考察 AI 协作和排错时，可选声波训练、事务快照、预订超时。要求考生提供一个初始代码失败的输入，说明模型建议中哪些可采纳，再运行测试。
- 考察算法效率时，可选多步回报、频谱变换、缓冲池和动态索引。规模用例能识别部分低效解法，渐进复杂度仍需要结合实现和分析记录复核。
- 声波训练题使用小型合成特征训练逻辑回归分类器，验证梯度、正则和早停。DDPG 两题单独考察算法模块。所有题都可离线运行，不使用原项目数据、权重、外部模型或 GPU。

## 验收与维护

运行 `python -m pytest tests/integration/test_coursework.py -q` 检查分库、版本校验、建场、加入、隐藏测试回显和超时计分。题面、起始代码与固定样例放在对应题目模块，公共构造逻辑见 [题目构造器](../tasks/_coursework.py)。题目定义中的 public 和 hidden 存放参数列表与期望返回值，extra 是额外的规模或性质验证。

所有初始实现至少有一个公开用例失败。参考实现仅用于出题验收，不随考生工作区下发。正式考试时应限制考生访问含隐藏用例的仓库。首次启动会将新题加入数据库，已经入库的同 ID 题目通过题库管理保存新版本。
