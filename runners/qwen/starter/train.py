import json
import os
import random
import time
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer
from .dataset import load_examples

LR = 0.0001
RANK = 8
ACCUM = 4
EPOCHS = 1


def train():
    start = time.monotonic()
    random.seed(42)
    torch.manual_seed(42)
    tokenizer = AutoTokenizer.from_pretrained("/base")
    model = AutoModelForCausalLM.from_pretrained("/base", torch_dtype=torch.float16).cuda()
    model.config.use_cache = False
    config = LoraConfig(task_type="CAUSAL_LM", r=RANK, lora_alpha=2*RANK,
                        target_modules=["q_proj", "v_proj"], lora_dropout=0.05)
    model = get_peft_model(model, config)
    model.train()
    model.print_trainable_parameters()
    optimizer = torch.optim.AdamW((p for p in model.parameters() if p.requires_grad), lr=LR)
    scaler = torch.amp.GradScaler("cuda", init_scale=1024)
    samples = []
    for prompt, answer in load_examples():
        prefix = tokenizer.apply_chat_template([dict(role="user", content=prompt)],
                                               add_generation_prompt=True)
        target = tokenizer.encode(answer, add_special_tokens=False) + [tokenizer.eos_token_id]
        if len(prefix) + len(target) <= 512:
            samples.append((prefix + target, [-100]*len(prefix) + target))
    assert samples, "No usable examples"
    losses = []
    for epoch in range(EPOCHS):
        random.shuffle(samples)
        for i, (tokens, labels) in enumerate(samples):
            with torch.autocast("cuda", dtype=torch.float16):
                loss = model(input_ids=torch.tensor([tokens], device="cuda"),
                             labels=torch.tensor([labels], device="cuda")).loss
            if not torch.isfinite(loss):
                raise RuntimeError("nonfinite loss")
            divisor = min(ACCUM, len(samples) - i//ACCUM*ACCUM)
            scaler.scale(loss/divisor).backward()
            losses.append(loss.item())
            if (i+1) % ACCUM == 0 or i+1 == len(samples):
                scaler.unscale_(optimizer)
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                scaler.step(optimizer)
                scaler.update()
                optimizer.zero_grad(set_to_none=True)
            if i % 50 == 0:
                print(epoch, i, len(samples), "loss", losses[-1], "scale", scaler.get_scale())
    out = Path(os.environ["TRAIN_OUTPUT_DIR"])
    model.save_pretrained(out, safe_serialization=True)
    metrics = dict(examples=len(losses), loss=sum(losses)/len(losses),
                   train_seconds=round(time.monotonic()-start, 2),
                   peak_mib=round(torch.cuda.max_memory_allocated()/2**20))
    print(metrics)
    (out/"metrics.json").write_text(json.dumps(metrics))


if __name__ == "__main__":
    train()
