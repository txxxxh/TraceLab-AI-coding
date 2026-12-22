# CPU / GPU 训练任务

训练是独立于 18 秒代码测试的长任务。考生只可在题目明确配置 `training` 时提交；
每次提交固定当前工作区文件与 revision，并记录日志、指标和产物。

## 配置平台

可用 `python -c "import secrets; print(secrets.token_urlsafe(48))"` 生成密钥，
并在平台 `.env` 中设置 `TRAIN_WORKER_TOKEN`（至少 32 字符）。
CPU/GPU Worker 使用同一密钥。生产环境使用 HTTPS，保护密钥和代码快照。
题目中的 `training` 字段格式：

```json
{"module":"app.train","backends":["cpu","gpu"],"max_seconds":600,"max_runs":5}
```

训练脚本以 `python -B -m app.train` 运行。数据可放在只读的题目初始文件中。
`/workspace` 是只读代码快照，`TRAIN_OUTPUT_DIR=/output` 是唯一可写产物目录。
脚本可写 `metrics.json`（扁平 JSON 对象）和至多 8 个根目录文件；
单个产物默认最多 100 MB。脚本指标仅作参考。题目可配置服务端的
`training_evaluator` 和 `training_target`：Worker 在另一个无网络容器中只读挂载模型文件，
运行隐藏评估脚本，并根据可信指标判断是否达到目标。隐藏评估脚本不会进入考生工作区。

## 本机 CPU

先启动 Docker 并运行 `./start.sh`，它会构建含 NumPy 的 Python 评测镜像。
再开一个终端，在同一项目根目录运行：

```sh
python workers/train_worker.py --backend cpu
```

Worker 默认连接 `http://127.0.0.1:8000`，使用 `TRAIN_WORKER_TOKEN`。
可以通过 `TRAIN_CPU_IMAGE` 改用预装其他 Python 依赖的镜像。
在 Windows PowerShell 中，可先运行 `docker build -t tracelab-python-runner:3.12-v1 -f runners/python/Dockerfile .`，
再分别启动 `python -m uvicorn app:app --host 127.0.0.1 --port 8000` 和上述 Worker 命令。

## 已租 GPU 主机

GPU 主机需要 Linux、Docker、NVIDIA 驱动及
[NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html)。
在主机上部署此仓库并安装 `requirements.txt`；主机必须能通过 HTTPS 访问平台。
例如可先拉取与主机驱动兼容的 [PyTorch 官方 CUDA 镜像](https://hub.docker.com/r/pytorch/pytorch/tags)：

```sh
docker pull pytorch/pytorch:2.9.0-cuda12.8-cudnn9-runtime
```

先确认 `docker run --rm --gpus device=0 <镜像> python -c 'import torch; print(torch.cuda.is_available())'`
输出 `True`。该镜像必须在 GPU 主机本地，并包含 `python` 和题目所需依赖。
设置 `TRAIN_GPU_IMAGE=pytorch/pytorch:2.9.0-cuda12.8-cudnn9-runtime`（或与驱动兼容的镜像）、
`TRAIN_GPU_DEVICE` 为 GPU 编号，
`TRAIN_API_URL` 为平台的 **HTTPS** 地址，并配置与平台相同的 `TRAIN_WORKER_TOKEN`。
在 GPU 主机运行：

```sh
python workers/train_worker.py --backend gpu --id gpu-host-1
```

GPU Worker 主动连接平台，无需把远端 Docker daemon 暴露到网络。
平台不会自动租赁或关闭云主机；GPU 主机的计费与生命周期仍由租用方管理。

## 运行约束与运维

- CPU Worker 默认限制 2 CPU、4 GB 内存；GPU Worker 默认限制 4 CPU、16 GB 内存，并只分配指定 GPU。可用 `TRAIN_CPU_CPUS`、`TRAIN_CPU_MEMORY`、`TRAIN_GPU_CPUS`、`TRAIN_GPU_MEMORY` 调整。
- 容器禁用网络、以非特权用户运行，代码快照只读，超时或取消会强制停止容器。
- 单个输出文件默认最多 100 MB，总输出超过 500 MB 时 Worker 会停止任务；可用 `TRAIN_MAX_ARTIFACT_MB`、`TRAIN_MAX_OUTPUT_MB` 调整。
- Worker 与平台失联时停止训练，避免产生无法追踪的持续算力消耗。
- 产物保存在 `DATABASE_PATH` 所在目录下的 `training_artifacts/`。备份和清理时应包含此目录。
- 一个 Worker 同时运行一个任务；要增加并发可启动多个不同 ID 的 Worker，并为 GPU 指定不同设备。
- 隐藏评估仅接收模型产物，不挂载考生代码快照；它产出的指标与目标达成情况单独展示，不改动原有代码测试评分。

## 圆形区域二分类训练题

重启平台和 Worker 后，创建考试时选择“训练圆形区域二分类器”
（research-circle-training）。直接训练可得到线性基线，按题内 README
补全特征后再次训练。两次训练均计入 5 次限额。独立评估使用 10000 个样本。

Worker 将 TRAIN_BACKEND 设为 cpu 或 gpu。此题 CPU 镜像需要 NumPy，
GPU 镜像需要 NumPy 和支持 CUDA 的 PyTorch。GPU 模式下没有 CUDA 会报错。
旧 Worker 未传此变量时，脚本默认使用 CPU。

在已准备好镜像的机器上，可用隔离测试数据库和真实 Docker 容器验证提交、
领取、训练、独立评估和模型下载。PowerShell 示例：

~~~powershell
$env:CIRCLE_TRAIN_IMAGE = 'tracelab-python-runner:3.12-v1'
$env:CIRCLE_TRAIN_BACKEND = 'cpu'
python -m pytest tests/test_training.py -k circle_training_worker -qs
~~~

验证 GPU 时将上述两个变量分别改为本地 CUDA 镜像名和 gpu，再执行测试。
该测试使用参考解，未设置 CIRCLE_TRAIN_IMAGE 时跳过。

## Qwen2.5-Coder 代码微调考试

题目 ID 为 `qwen-humaneval-plus`。在 GPU Worker 所在的机器上按
[准备说明](runners/qwen/README.md) 构建镜像并下载只读资源。平台需同步更新
`training.py`、题库和 Worker。考试时长建议 240 分钟，每人最多训练 5 次。
每次作业的 3600 秒上限包括训练、GPU 生成和 CPU 执行测试。
正式交卷会读取当前 revision 最后一次完成的作业，改动报告或代码后须重新训练。

## 如何识别训练题

题库可搜索 `GPUsupport`，标记来自题目的 training.backends。它表示允许提交 GPU 作业。
是否有在线 Worker 请看考生工作区的训练后端选择器，是否使用 CUDA 取决于训练代码。
点开考生端题目详情的“数据来源、获取方式与参考方法”，或直接阅读工作区 README.md。
新建考试使用最新版题面，已创建的考试仍绑定创建时的版本。

- `qwen-humaneval-plus` 用 MBPP 训练集微调代码助手，由 HumanEval+ 独立评测。
- `qwen-multiarith` 用 MultiArith 训练集微调算术应用题模型，评测纯数字输出和准确率。
- 两道小模型题都只支持 GPU。[离线资源、数据清洗与基线复测](runners/qwen/README.md)。
- 线性预测、圆形分类与四道模拟策略题支持 CPU 和 GPU Worker。圆形分类的 GPU 分支使用 CUDA，其余示例默认用 CPU 运算。

## 从考官端接入 SSH 算力

适用于网站在本地、远端 Linux 主机只允许 SSH 入站的情况。网站主动连接 SSH，
通过同一条加密通道发送任务、接收心跳、日志、训练产物和评测结果。
远端无需回连网站，不需要公开 Docker 端口，也不需要平台的 TRAIN_WORKER_TOKEN。
原有主动连接 HTTPS 的 Worker 仍可使用。

### 1. 启用管理权限

- 在网站主机安装 requirements.txt 中的依赖。用考官账号登录后访问 /api/auth/me，
  复制 id。在平台的 .env 中设置 TRAIN_SSH_ADMIN_IDS，多个可信考官 ID 用逗号分隔。
  考官可自行注册，因此默认不向任何账号开放 SSH 管理。授权账号可建立到服务器的出站连接，
  请限制到受信任的管理员。
- 按本文开头的方法设置 TRAIN_WORKER_TOKEN，至少 32 个字符。该值仅在平台内部使用。
  重启网站后进入“考官工作台 → SSH 算力”（/ssh）。管理入口限本机回环地址或 HTTPS。
- 单进程运行 Uvicorn，确保网站进程可以通过 127.0.0.1 和自身监听端口访问训练 API。
  推荐关闭 --reload。连接由当前进程持有，关闭浏览器不会断开，重启服务需重新接入。

### 2. 准备 Linux 主机

只连接能被信任处理考生代码、模型和评测数据的专用机器。远端账号需要通过非交互 SSH
直接使用 python3（3.10 或更高版本）及 docker，无需 sudo 提示。网站会将 Worker 和推理脚本
送入临时目录，正常退出时清理。首次连接前仍需自行安装 Docker 和所需镜像。
可通过可信的服务商终端检查环境和 SSH 主机公钥指纹，例如：

~~~sh
python3 --version
docker version
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub -E sha256
~~~

有多把主机密钥时应核实协商使用的那一把。若服务商使用 SSH 网关，请向服务商核实实际入口的指纹。
填入完整的 SHA256:… 字段，不能使用用户登录密钥的指纹。指纹不符时中止认证。

- CPU 节点先准备本文 CPU 小节中的 Python 镜像。
- GPU 节点先准备 NVIDIA Container Toolkit 和带 CUDA 的 PyTorch 镜像，并核对显卡编号。
- 要接收 Qwen 题，按 [Qwen 部署说明](runners/qwen/README.md) 在远端准备两套数据和模型。
  填写根目录绝对路径和镜像名。未填根目录的节点不会出现在 Qwen 训练列表中。

### 3. 连接与调度

填写节点别名、主机、端口、用户名、指纹、密码或私钥文件、训练后端和镜像。
支持 Ed25519、RSA、ECDSA 私钥，可提供解密口令。平台不把登录凭据保存到数据库或下发给考生。
点击“验证并接入”后会登录、校验 Docker 环境并启动临时 Worker。
管理页展示连接状态，以及 nvidia-smi 可用时的显卡型号、显存和利用率。

考生在“训练后端”中明确选择带 SSH 和别名的选项，才会把代码快照送到对应服务器。
节点别名对所有有相应训练题的考生可见，请勿包含地址或敏感信息。
普通 CPU/GPU 队列与指定节点队列相互隔离。节点掉线不会将任务自动转发给其他机器。
任务完成或取消后可在管理页断开连接。断开 SSH 不会关停云主机或停止计费。
若主机异常断电或网络中断，重连前请检查是否有遗留的 tracelab-train- 容器。
