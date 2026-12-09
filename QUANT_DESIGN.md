# Quant 因子题与算力方案

## 已实现的第一题

`tasks/quant_factor_mining.py` 是 Research Scientist 方向的 90 分钟编程题。
随题提供 5 只虚构股票、8 个交易日的固定 CSV。考生实现两个仅依赖历史的因子，
再以次日收益计算逐日横截面 Rank IC。公开和隐藏测试覆盖时间对齐、乱序数据、
并列名次、零成交量及无效窗口。题目不声称因子具有样本外预测能力。

## 开源参考

- [Microsoft Qlib](https://github.com/microsoft/qlib)：提供 Alpha158、因子表达式、数据处理和模型评估流程。适合作为后续扩展研究环境的参考；本题无需引入完整 Qlib。
- [FinRL](https://github.com/AI4Finance-Foundation/FinRL)：展示行情获取、特征工程、训练和回测的分层流程；强化学习与 GPU 训练超出当前编程题范围。
- [AKShare](https://github.com/akfamily/akshare)：可作为以后由服务端采集 A 股历史行情的适配器。接口及其上游数据源可能变化，不能让考试中的代码依赖实时抓取。

## 数据如何进入网页

现有题目把 CSV 放在 `starter`，创建考试时服务端保存到会话文件，网页通过自身 API
读取并展示。评测容器从同一份题目快照恢复文件，`--network=none` 禁止联网。
现有内容安全策略的 `connect-src 'self'` 也不允许网页直接请求第三方行情接口。
因此本题无需新增取数权限或前端 API。考生可以直接在网页编辑器查看 CSV，
也可用 `csv.DictReader` 在代码中读取。

若以后改用真实行情，建议考前由服务端定时采集，人工检查来源许可与可再分发范围，
再固定为有版本号的数据快照。记录股票池、复权方式、交易日历、缺失值规则、
采集时间和文件校验值；公开样本与隐藏评测样本分开管理。考生只读取该场考试快照，
外部数据源的可用性不影响考试。[Qlib 当前 README](https://github.com/microsoft/qlib#data-preparation)
也注明其官方数据集暂时不可用，
因此不把它当作这道题运行时的下载依赖。

## CPU、GPU 与训练

当前评测运行在服务端 Docker 容器，限制为半个 CPU、128 MB 内存和 18 秒，
没有 GPU 映射。本题只处理几十行数据和简单排名，CPU 足够，完全无需训练模型。

网页无法自动把服务端 Python 评测切换到考生电脑运行。浏览器可通过 WebGPU
使用支持该 API 的本机 GPU，但需要另写 JavaScript/WebGPU 或浏览器模型执行路径，
设备支持、速度与可信度也会不同；[WebGPU 的浏览器支持与安全上下文要求](https://developer.mozilla.org/en-US/docs/Web/API/WebGPU_API)
需另行核对。考生本机 Python 环境可用于自学和探索，
正式考试仍应由服务端对固定数据重新评测。

后续如要考大型模型训练，应设计独立的异步任务队列，先做 CPU 基线，再按题目需要
接入自有 GPU 或按量租用云 GPU。容器需要相应的 GPU 运行时配置
（如 [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/docker-specialized.html)）。
服务端统一提供镜像、数据快照、随机种子、
时长与费用上限，并在受控容器中复现结果。不要把完整训练放进现有同步、18 秒的评测请求。
