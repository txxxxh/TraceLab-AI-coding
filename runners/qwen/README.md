# Qwen 微调与 HumanEval+ 评测

需要 Python 3.11、Linux Docker 引擎和 NVIDIA GPU。以下 PowerShell 命令从仓库根目录执行。
所有接收此题的 GPU Worker 都需安装这些资源，未配置的旧 Worker 无法运行此题。
训练期只挂载 model 和 train 两个目录，保持其中内容只读且不放入其他数据。

~~~powershell
$env:TRAIN_QWEN_ROOT = "$PWD\tmp\llm"
$env:TRAIN_QWEN_IMAGE = 'tracelab-qwen:1'
$env:TRAIN_GPU_IMAGE = 'pytorch/pytorch:2.6.0-cuda12.6-cudnn9-runtime'
$env:TRAIN_GPU_MEMORY = '4g'
$env:TRAIN_GPU_DEVICE = '0'
docker pull $env:TRAIN_GPU_IMAGE
python runners/qwen/prepare.py $env:TRAIN_QWEN_ROOT
python -m pip download --only-binary=:all: --no-deps --require-hashes --platform manylinux2014_x86_64 --python-version 311 -r runners/qwen/requirements.txt -d tmp/llm/wheels
docker build --network=none -t $env:TRAIN_QWEN_IMAGE -f runners/qwen/Dockerfile tmp/llm/wheels
python runners/qwen/baseline.py $env:TRAIN_QWEN_ROOT
# 按 TRAINING.md 配置 TRAIN_API_URL 与 TRAIN_WORKER_TOKEN
python workers/train_worker.py --backend gpu
~~~

- 模型为 [Qwen2.5-Coder-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-Coder-0.5B-Instruct/tree/ea3f2471cf1b1f0db85067f1ef93848e38e88c25)，权重及分词器摘要在 model.json。
- 训练数据来自 [Google MBPP](https://github.com/google-research/google-research/tree/master/mbpp)，仅使用原始训练分区 601–974。在 /data/mbpp_train.jsonl 可读 text、code、test_list 等字段。
- 使用 [EvalPlus](https://github.com/evalplus/evalplus) 0.3.1 的 trusted_exec 与 untrusted_check 对 HumanEval+ v0.1.10 原始和扩展输入逐题核验。基础测试失败即计失败。测试集公开，无法排除预训练污染或参赛者记忆答案，正式考试还需审查数据来源。
- 统一使用模型聊天模板与 judge/generate.py 的提示，每题贪心生成一次，最多 256 个新 token，批大小 8。提取首个 Python 代码块或整段纯代码。提示与截断策略属于本平台的配置，分数不宜直接和其他榜单比较。
- 第一阶段在断网 GPU 容器中训练；第二阶段只读加载固定基座与经过形状检查的 safetensors 适配器；第三阶段在无 GPU、无网络的独立容器中执行生成代码。不要在宿主机直接运行 check.py。运行不可信代码仍应使用专用隔离主机。
- 原始指标 plus_pass1 为通过增强评测的题数除以 164。benchmark_score 是百分制通过率，delta_pp 相对本地 73/164 基线计算。达到 74 题视为达标。平台按公开测试 30 分、独立评估 40 分、AI 协作 15 分和工程质量 15 分评分。目标判断与得分分开计算。变更模型、解码策略或评测版本时要重新测量基线并同步更新阈值。
- 显存不足时先关闭其他 GPU 任务，再考虑缩短训练序列或启用梯度检查点。TRAIN_GPU_MEMORY 限制容器系统内存，不能用来限制显存。

## MultiArith 算术微调考试

与代码题共用基座和镜像。更新已有部署时在 GPU Worker 上重新执行
`python runners/qwen/prepare.py $env:TRAIN_QWEN_ROOT`，然后重启网站和 Worker。
使用 `python runners/qwen/baseline.py $env:TRAIN_QWEN_ROOT --multiarith` 复测未微调基座。
原始数据取自 [ChilleD/MultiArith 固定版本](https://huggingface.co/datasets/ChilleD/MultiArith/tree/144d44c3fb87c0b9097ac9593c789e716a282e3e)。
准备脚本校验 SHA-256，按题干合并空白并忽略大小写，从训练集删除与测试集重合的 6 行和内部重复的 12 行。
原始训练文件留在资源根目录，只有处理后的 402 条记录挂载到 /data/multiarith.json。
评测阶段读取 math_test 中的全部 180 条记录，题干不去重。评分不执行模型生成的代码。

每题使用固定英文指令、贪心解码和最多 12 个新 token。去掉首尾空白后只允许 ASCII 数字，
按整数值比较。valid 表示格式合规数，correct 表示正确数，accuracy 的分母始终是 180。
benchmark_score 为百分制准确率，挑战目标 20 分，delta_pp 相对本机基座 2/180 计算。
这个结果包含指令遵循和运算两方面的影响，不宜直接推断通用数学能力。
