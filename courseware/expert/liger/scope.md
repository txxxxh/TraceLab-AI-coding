# 修改地图 · 小语言模型的融合损失与显存优化

补齐多种 Transformer 前向计算路径，在训练中按条件跳过完整 logits 的物化，使用融合线性层与交叉熵，并保持推理和缓存接口兼容。

前向损失一致还不够。反向梯度、掩码、标签移位与推理输出都要正确。显存优化必须在相同硬件和输入下验证。

## 接口与文件

以下路径均相对 repo/。按入口到调用方的顺序核对缺失符号。还要检查导入、常量和注册项，不能只补空方法。具体约定见 docs/upstream.md。

- `src/liger_kernel/ops/cross_entropy.py`　核对现有接口、依赖与调用约定
- `src/liger_kernel/ops/fused_add_rms_norm.py`　核对现有接口、依赖与调用约定
- `src/liger_kernel/ops/fused_linear_cross_entropy.py`　fused_linear_cross_entropy_forward
- `src/liger_kernel/ops/fused_linear_jsd.py`　核对现有接口、依赖与调用约定
- `src/liger_kernel/ops/fused_neighborhood_attention.py`　核对现有接口、依赖与调用约定
- `src/liger_kernel/ops/geglu.py`　geglu_backward, geglu_forward
- `src/liger_kernel/ops/kl_div.py`　核对现有接口、依赖与调用约定
- `src/liger_kernel/ops/layer_norm.py`　核对现有接口、依赖与调用约定
- `src/liger_kernel/ops/llama4_rope.py`　_cast_and_contiguous, _maybe_contiguous, _maybe_to_dtype, _prepare_freqs, _select_kernel_meta, llama4_rope_forward
- `src/liger_kernel/ops/multi_token_attention.py`　核对现有接口、依赖与调用约定
- `src/liger_kernel/ops/poly_norm.py`　核对现有接口、依赖与调用约定
- `src/liger_kernel/ops/qwen2vl_mrope.py`　qwen2vl_mrope_forward
- `src/liger_kernel/ops/rms_norm.py`　rms_norm_backward, rms_norm_forward
- `src/liger_kernel/ops/rope.py`　rope_forward
- `src/liger_kernel/ops/softmax.py`　核对现有接口、依赖与调用约定
- `src/liger_kernel/ops/sparsemax.py`　核对现有接口、依赖与调用约定
- `src/liger_kernel/ops/swiglu.py`　swiglu_backward
- `src/liger_kernel/ops/utils.py`　calculate_settings, is_hip
- `src/liger_kernel/transformers/__init__.py`　核对现有接口、依赖与调用约定
- `src/liger_kernel/transformers/functional.py`　liger_fused_linear_cross_entropy
- `src/liger_kernel/transformers/llama4_rope.py`　apply_liger_llama4_rope_full, liger_llama4_text_rotary_pos_emb
- `src/liger_kernel/transformers/model/falcon_h1.py`　lce_forward
- `src/liger_kernel/transformers/model/gemma.py`　核对现有接口、依赖与调用约定
- `src/liger_kernel/transformers/model/gemma2.py`　核对现有接口、依赖与调用约定
- `src/liger_kernel/transformers/model/gemma3.py`　causal_forward
- `src/liger_kernel/transformers/model/glm4.py`　lce_forward
- `src/liger_kernel/transformers/model/glm4v.py`　核对现有接口、依赖与调用约定
- `src/liger_kernel/transformers/model/glm4v_moe.py`　lce_forward
- `src/liger_kernel/transformers/model/internvl.py`　lce_forward
- `src/liger_kernel/transformers/model/llama.py`　_liger_for_causal_lm_loss, lce_maybe_trainable_lm_head
- `src/liger_kernel/transformers/model/llama4.py`　lce_forward
- `src/liger_kernel/transformers/model/llava.py`　lce_forward
- `src/liger_kernel/transformers/model/loss_utils.py`　LigerForCausalLMLoss, fixed_fused_linear_cross_entropy
- `src/liger_kernel/transformers/model/mistral.py`　核对现有接口、依赖与调用约定
- `src/liger_kernel/transformers/model/mixtral.py`　核对现有接口、依赖与调用约定
- `src/liger_kernel/transformers/model/mllama.py`　lce_forward
- `src/liger_kernel/transformers/model/olmo2.py`　lce_forward
- `src/liger_kernel/transformers/model/phi3.py`　lce_forward
- `src/liger_kernel/transformers/model/qwen2.py`　lce_forward
- `src/liger_kernel/transformers/model/qwen2_5_vl.py`　lce_forward
- `src/liger_kernel/transformers/model/qwen2_vl.py`　lce_forward
- `src/liger_kernel/transformers/model/qwen3.py`　核对现有接口、依赖与调用约定
- `src/liger_kernel/transformers/model/qwen3_moe.py`　lce_forward
- `src/liger_kernel/transformers/model/smollm3.py`　_liger_for_causal_lm_loss, lce_maybe_trainable_lm_head
- `src/liger_kernel/transformers/monkey_patch.py`　核对现有接口、依赖与调用约定
- `src/liger_kernel/transformers/qwen2vl_mrope.py`　liger_multimodal_rotary_pos_emb

## 本地验收范围

本地测试限微型 Qwen2 的前向、融合损失、反向传播、attention_mask、shift_labels、KV 缓存与按需投影。完整的上游多架构收敛测试未包含。对照 Hugging Face 前向，损失绝对与相对容差 1e-4，梯度绝对容差 1e-4、相对容差 1e-3。记录显存，不以机器之间的绝对速度计分。

## 实验建议

对相同随机参数比较损失、梯度及推理输出，覆盖不同序列长度和忽略标签。通过正确性门槛后，再在相同精度和批大小下重复测峰值显存。

以上为离线验收子集，不代表完整上游成绩。未参与改动的依赖可在终端通过 python -m zipfile -l runtime.zip 查看。
