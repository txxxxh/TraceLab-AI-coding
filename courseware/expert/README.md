# 专家级大型工程

在「考官工作台 → 新建考试 → 题目分类」中选择「专家级大型工程」，可叠加岗位筛选。题库管理页也提供分类筛选。考生从题面展开工程范围，或在文件树中阅读 README.md、docs/scope.md 和 docs/upstream.md。

## 首次部署

网站使用 Python 3.11 或更新版本。Docker 需运行 Linux 容器，在仓库根目录执行以下命令。

~~~sh
python -m pip install -r requirements.txt
python runners/expert/build.py
python -m uvicorn app:app --host 127.0.0.1 --port 8018
~~~

若要运行 Liger 题，构建命令改为 `python runners/expert/build.py --gpu`。需要可用的 NVIDIA 驱动、容器 GPU 支持和足够显存。脚本可复用已有的 tracelab-qwen:1，缺失时会构建基础镜像，不下载模型权重。部署前跑一次 GPU 验收以确认驱动和 Triton 可用。普通启动脚本不会自动下载大型专家镜像。镜像名由 EXPERT_CPU_IMAGE 和 EXPERT_GPU_IMAGE 控制，显卡编号由 TRAIN_GPU_DEVICE 控制。

DeepSeek 使用考官端[模型管理](../../MODEL_MANAGEMENT.md)。服务器和各开发机的令牌独立配置。评测容器不持有平台 API 凭据。真实模型请求会向已选择的模型服务发送相关题面和考生代码，测试前请确认授权和额度。

## 题目与验收

这些题是固定版本的离线改编。每题有 3 项站内公开测试，另有以下隐藏测试。通过数由同一批次的参考实现复核。部分项目在缺少接口时无法导入或收集，按整组未通过处理。上游全套回归、联网服务和原始排行榜协议不在本地成绩范围内。

|ID|主要工作|隐藏验收|
|---|---|---|
|expert-marc|Open Library 多语种书目、二进制 MARC 与 XML 对齐|64，包含 11 个待修复和 53 个回归用例|
|expert-cargo|Meson 清单、版本范围和平台表达式转换|16，Cargo 测试|
|expert-intersphinx|Sphinx 索引、缓存与跨站引用|28，使用本地模拟服务|
|expert-models|MLflow 模型生命周期、文件与 SQL 接口|26，主要验收文件存储|
|expert-coordinates|Xarray 坐标变换与索引一致性|14，坐标变换目标测试|
|expert-wheel|Setuptools 构建参数、Wheel 和 ABI 标签|30，包括实际编译扩展|
|expert-tracing|MLflow 追踪、反馈与异步上下文|56，包含文件与 SQLite 两种存储|
|expert-liger|Liger Kernel 融合损失和模型前向|11，本站微型 Qwen2 CUDA 数值和行为测试|

Liger 题通过考试的「运行测试」使用网站所在机器的 GPU，独立于长训练 Worker。输入为固定种子的随机微型模型及序列，验证损失、梯度、缓存、掩码、按需保留 logits 和投影分支。显存峰值只作参考。未执行上游大模型训练收敛矩阵。

## 资源与执行边界

- 专家题使用 repository 模式，考生编辑器、终端和助手共享指定文件范围。初始工作区文本上限 16 MB，单次保存上限 100 万字符。普通题保留原限制。题目建议 480 分钟，AI 单轮至多 100 步，一轮可包含多次写入。
- 普通专家题使用 2 CPU、3 GiB 内存，Liger 使用 2 CPU、4 GiB 容器内存和指定 GPU。正式测试公开组和隐藏组各限 180 秒，临时文件系统 1 GiB，关闭外网、非特权运行、工作区只读。只在 GPU 题的临时文件系统上允许加载即时编译的共享对象。超时按容器名强制清理。
- 每题的 starter.zip 包含待修改模块、上游接口说明和许可证；runtime.zip 仅包含其余配套源码和资源，按 SHA-256 核对。测试时在容器临时目录组装项目，考生可用 `python -B tests/run.py` 运行公开测试。正式评测使用另一个容器，额外挂载 checks.zip 中的目标用例。部署目录和后台题库仅应提供给可信维护者。旧题目版本需保留匹配的资源包。
- 每个项目的 spec.json 记录仓库、提交、数据集版本和实例 ID。题面文件中保留上游原题接口，使用站内路径、时间限制和验收范围。题库没有打包完整参考补丁、原始数据集或模型权重。

## 来源

- [SWE-bench Pro V2](https://huggingface.co/datasets/ScaleAI/SWE-bench_Pro) 的 Open Library 困难任务。使用其 base_commit 的起始源码，给独立测试目录应用 test_patch，按原定测试 ID 运行。参考验收时额外应用实现补丁。
- [FeatureBench](https://huggingface.co/datasets/LiberCoders/FeatureBench) 的七道 Level 1 任务。按 base_commit 检出项目，对目标源码应用功能移除补丁，隔离目标测试。保留运行包中所需的非目标模块。参考验收以对应原始实现覆盖相同目标文件。Sphinx 禁用开发版的 Git 版本探测，MLflow 和 Setuptools 在离线包中提供安装元数据，Liger 使用本站 GPU 测试。
- 本文的原题来源及 task-index 信息供考官备课使用，学生环境不应挂载平台源码、上游 Git 历史或解题补丁。
