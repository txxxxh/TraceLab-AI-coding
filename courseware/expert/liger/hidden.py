import torch
import pytest
from transformers import Qwen2Config, Qwen2ForCausalLM
from liger_kernel.transformers.model.qwen2 import lce_forward


def build(seed):
    torch.manual_seed(seed)
    cfg = Qwen2Config(vocab_size=512, hidden_size=64, num_hidden_layers=1,
                      num_attention_heads=4, num_key_value_heads=2, intermediate_size=128)
    return Qwen2ForCausalLM(cfg).cuda(), torch.randint(1, 512, (2, seed), device="cuda")


@pytest.mark.parametrize("length", [11, 32, 47])
@pytest.mark.parametrize("shift", [False, True])
def test_backward(length, shift):
    model, ids = build(length)
    labels = ids.clone()
    labels[:, 2::5] = -100
    model.train()
    ref = model(ids, labels=labels, use_cache=False)
    ref.loss.backward()
    grads = {k:p.grad.clone() for k,p in model.named_parameters() if p.grad is not None}
    model.zero_grad(set_to_none=True)
    target = dict(labels=labels)
    if shift:
        target = dict(shift_labels=torch.nn.functional.pad(labels[:, 1:], (0,1), value=-100))
    out = lce_forward(model, input_ids=ids, use_cache=False, **target)
    assert out.logits is None
    torch.testing.assert_close(out.loss, ref.loss, atol=1e-4, rtol=1e-4)
    out.loss.backward()
    for name, p in model.named_parameters():
        if name in grads:
            torch.testing.assert_close(p.grad, grads[name], rtol=1e-3, atol=1e-4)


@pytest.mark.parametrize("keep", [0, 1, 3])
def test_logits(keep):
    model, ids = build(17)
    model.eval()
    mask = torch.ones_like(ids)
    mask[:, :2] = 0
    with torch.no_grad():
        ref = model(ids, attention_mask=mask, use_cache=True)
        output = lce_forward(model, input_ids=ids, attention_mask=mask, use_cache=True, logits_to_keep=keep)
    assert output.past_key_values is not None
    torch.testing.assert_close(output.logits, ref.logits[:, -keep:])


def test_invalid_skip():
    model, ids = build(8)
    with pytest.raises(ValueError):
        lce_forward(model, input_ids=ids, skip_logits=True)


def test_skip_projection():
    model, ids = build(24)
    model.train()
    hook = model.lm_head.register_forward_hook(lambda *args: pytest.fail('dense logits materialized'))
    try:
        out = lce_forward(model, input_ids=ids, labels=ids)
        assert out.logits is None and out.loss.isfinite()
    finally:
        hook.remove()
