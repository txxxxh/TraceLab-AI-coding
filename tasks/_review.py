"""Manual engineering review for each repository task, alongside executable contracts."""

REVIEW = {
    "acoustic-train": "对比 resnet.py 的 train_epoch、validate 与 ensemble.py 的 train_ensemble。定位训练和验证的边界，说明回滚参数时如何避免多个成员共享同一份可变检查点。给出一次过拟合后早停的复现记录。",
    "acoustic-fft": "沿两个训练入口追踪 preprocessing → STFTDataset → 模型首层。指出原始信号的样本轴、通道轴和时间轴，解释周期窗及末帧补零如何影响特征形状，给出一个与原始 STFT 默认行为不一致的样例。",
    "ddpg-rebalance": "追踪 actor 输出、环境 step 和 EpisodeMetrics.add_step，说明目标权重与收盘权重应分别在哪一层记录，举出连续两日目标不变却有交易成本的例子。",
    "ddpg-target": "阅读 ReplayBuffer.add、sample 和训练器的网络更新函数。指出为何随机采样后不能按数组相邻位置取多步回报，并说明容量回绕、截断、真终止各如何处理。",
    "rag-fusion": "从 main.py 的 hybrid_rag_answer 追踪 API 返回值、extract_context 和提示词路由。定位丢失文档标识的位置，说明如何在格式化文本前完成多路去重，列出一组能改变最终次序的输入。",
    "rag-budget": "追踪 simple_chunk、extract_context、build_prompt 和提示词路由中的上下文组装。说明模板开销应在哪里扣减，为什么直接按 top_n 截断会丢失预算内最优解，给出反例。",
    "circuit": "追踪 Agent.solve、学科注册、结构化题分发、求解器的置信度判定。说明一般电阻网络怎样接入现有串并联路径，如何隔离无关分量并处理奇异方程。",
    "agent-vote": "阅读 Agent.solve、检索器的候选筛选和模型自检。说明检索副本和自检结果如何追溯到相同来源。举出一个若把自检当作独立票就会改变最终结论的例子。",
    "buffer-pool": "比较 db_lab1、db_lab5 与 TDB-main 的 FrameManager、BufferPool 以及日志管理模块。沿申请、固定、解固定、淘汰追踪一页，说明日志刷盘与脏页回写的先后关系，以及写回失败时怎样保留页。",
    "mvcc": "从执行器的事务结束命令追到 mvcc_trx、record_manager 和日志管理器。用两个并发事务说明如何防止部分写入，并说明在原项目里如何区分已删除、不可见和未提交。",
    "range-index": "沿优化器、IndexScanPhysicalOperator、BplusTreeIndex 到叶页扫描器定位上下界处理。说明删除一个重复键后如何维护秩与范围和，给出跨叶页重复键的回归用例。",
    "platform": "追踪游戏窗口更新、角色碰撞检测和平台几何坐标。说明从场景坐标到脚底点的转换，给出一个帧末碰撞检测漏判、连续检测命中的例子，并说明如何避免同刻重复落地。",
    "timed-path": "追踪游戏窗口定时器、AI 决策和角色移动。区分逻辑步和渲染帧，说明怎样把规划结果应用到下一次更新，并提供必须重复访问同一格的地图。",
    "seat-plan": "从 index.html 的选择入口追踪 handleAutoSelect、findBestBlockInRow 和画布渲染。说明现有行号、座号和数组下标的转换，以及怎样在保留年龄限制的同时应用新的推荐策略。",
    "seat-holds": "对照 main.test.js、倒计时回调、expireReservations 和付款入口，解释为何旧定时器可能释放同座位的新订单。给出一组取消、再预订、旧计时器触发的事件序列。",
    "cinema-ledger": "从表单、购票、预订付款追到 handleRefund。定位应保存原订单分摊快照的位置，用一次分批退款说明为什么不能对剩余票再次分摊优惠。",
}
