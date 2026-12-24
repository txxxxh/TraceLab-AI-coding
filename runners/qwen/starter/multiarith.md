# MultiArith 多步算术应用题

## 任务与交付
给定英文应用题，微调 Qwen2.5-Coder-0.5B-Instruct，让它只返回最终的非负整数。例：仓库收到 6 箱笔，每箱 8 支，送出 13 支。目标输出是 35，不能附带单位、推理或代码。你需要同时解决输出格式错误和运算错误。

## 数据来源与获取
公开分区 https://huggingface.co/datasets/ChilleD/MultiArith 。平台保留 test.json 的全部 180 行。对 train.json 的 420 行按题干忽略大小写、合并空白后比对，剔除 6 行跨集重复，再去除 12 行训练集内部重复，保留 402 行。此处理不排除近义改写。
训练容器断网，无需下载。app/dataset.py 的 load_examples() 用 json.loads 读取 /data/multiarith.json。文件为 JSON 数组，每行对象有 question 和 final_ans 两个字符串字段。测试集只在独立评测阶段挂载。
基座来自 https://huggingface.co/Qwen/Qwen2.5-Coder-0.5B-Instruct ，只读路径 /base。普通代码测试使用内置小样例，不挂载模型和训练集。

## 运行与改进
1. 先运行测试，再选 GPU 开始训练。平台执行 python -B -m app.train，原始脚本可直接运行。app/dataset.py 构造问答，app/train.py 控制优化器和训练轮次。
2. 用固定种子从训练集留出约 10% 验证。把错误分成格式、运算顺序和数量关系三类，先比较只改答案格式的效果。
3. 可编写模板合成样本。先生成整数运算树，再按树生成题干和标签。做除法时先采样商与非零除数，反推被除数。按模板分组划分，避免同一故事只换数字就跨集。
4. 可以改变真实与合成数据的混合比例、学习率、轮次和 rank。每次只改变一项，用 app/report.md 记录来源、去重规则、种子、验证结果和失败案例。禁止使用测试集训练或查表作答。

## 验收
训练和评测合计上限 60 分钟，每场最多训练 5 次。提交前对最终文件版本再训练一次。
平台只读取 TRAIN_OUTPUT_DIR 根目录的 adapter_model.safetensors 和 adapter_config.json，另存 metrics.json 记录训练指标。使用每层 q_proj、v_proj 的标准无偏置 LoRA，rank 可选 2、4、8、16、32，alpha 固定为 2 倍 rank。
评测使用起始脚本中的固定英文指令、贪心解码，每题最多 12 个新 token。去掉首尾空白后必须只含 ASCII 数字，按整数值比较。valid 为格式合规数，correct 为答对数，accuracy = correct / 180。无效输出计错。benchmark_score 是百分制准确率，公开测试占 30 分，独立评估占 40 分。
本机未微调基座按此严格格式答对 2/180，仅 16 条格式合规。挑战目标为至少 36/180。请分别分析格式改善和算术能力，避免把两者混为一谈。
