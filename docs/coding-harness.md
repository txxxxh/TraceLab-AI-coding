# Coding Harness 实现与验收

课程选题介绍第 8 页要求展示自研的模型执行控制层。TraceLab 使用千问推理和 Docker 容器，下面的上下文组织、动作协议、调度、状态管理和证据记录由项目代码实现。

| 答辩演示点 | 代码入口 | 可观察结果 |
| --- | --- | --- |
| 组织上下文 | app.py 的 QwenModelController | 附加题面、可编辑路径、最近 6 条对话和最近 14 条相关事件，限制读取结果长度。隐藏测试不提供给模型 |
| 多步控制 | harness.py 的 HarnessRunner.run | 每步请求一个 JSON 动作，校验后分发，工具结果回到下一轮。聊天默认上限 12 步，连续 3 次格式或工具异常终止 |
| 文件与终端 | WorkspaceTools 和 _apply_session_file_write | 列目录、读文件、局部替换、整文件写入、容器命令和公开测试。考生聊天中的编辑写回会话并记录 Git 版本，独立演练 API 只修改副本 |
| 中止与错误 | HarnessRunner.abort、QwenModelController._stream_action | 停止标志触发模型异步请求取消或容器清理。已经提交的修改保留，可从历史版本回退 |
| 验证 | runner.verification、agent_reply、执行过程 | 完成动作和测试结论独立记录。再次写入会使旧结论失效。公开测试通过只代表测试命令返回成功，隐藏测试由评测器另行运行 |

## 离线复现

准备项目 Python 评测镜像和 Docker，安装 requirements-dev.txt 后在仓库根目录运行以下命令。

```sh
python -m pytest -s -q tests/unit/test_harness.py -k 'replay_python or cancel_pending or recovers or invalidates'
```

演示使用订单精度题和固定动作序列，使控制层可重复验收。原有三个公开用例无法暴露这个缺陷，演示额外加入 2.675 的舍入回归用例。实测第一次执行 4 项中 1 项失败，得到 2.67。局部修改 app/pricing.py 引入 Decimal 和 ROUND_HALF_UP，再次运行 4 项全部通过，结果为 2.68。这个测试不调用模型，不能据此推断模型独立解题率。

## 真实模型演示

配置千问后进入考试，在 AI 面板选择直接改码，输入“先运行公开测试，阅读源码，修复失败用例，重新运行并报告仍未解决的问题”。展开执行过程，核对每次工具调用、文件差异、最后一次测试状态和 Git 历史。再发起一次请求并点停止，核对不会继续写文件。选择仅分析时提交改码请求，后端应拒绝写入。Docker 或镜像缺失时不在宿主机执行考生代码。
