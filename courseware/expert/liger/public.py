import torch


def test_device():
    assert torch.cuda.is_available()
    assert torch.cuda.get_device_properties(0).total_memory > 0


def test_fused_imports():
    from liger_kernel.transformers.model.qwen2 import lce_forward
    from liger_kernel.transformers.fused_linear_cross_entropy import LigerFusedLinearCrossEntropyLoss
    assert callable(lce_forward) and issubclass(LigerFusedLinearCrossEntropyLoss, torch.nn.Module)


def test_inference():
    from transformers import Qwen2Config, Qwen2ForCausalLM
    from liger_kernel.transformers.model.qwen2 import lce_forward
    cfg = Qwen2Config(vocab_size=128, hidden_size=64, num_hidden_layers=1, num_attention_heads=4,
                      num_key_value_heads=2, intermediate_size=96)
    model = Qwen2ForCausalLM(cfg).cuda().eval()
    tokens = torch.tensor([[1, 3, 7, 2]], device='cuda')
    with torch.no_grad():
        expected = model(tokens, use_cache=False).logits[:, -1:]
        result = lce_forward(model, input_ids=tokens, use_cache=False, logits_to_keep=1)
        torch.testing.assert_close(result.logits, expected)
