import gzip
import json
import re
import sys
import time
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model, get_peft_model_state_dict, set_peft_model_state_dict
from safetensors.torch import load_file
from transformers import AutoModelForCausalLM, AutoTokenizer

INSTRUCTION = "Write a complete Python function for the following task. Include necessary imports. Return only Python code in a single fenced code block.\n\n"


def load_adapter(model):
    # Never load candidate Python, tokenizer, pickle or arbitrary PEFT configuration.
    path = Path("/adapter")
    r = json.loads((path/"adapter_config.json").read_text())["r"]
    if type(r) is not int or r not in (2, 4, 8, 16, 32):
        raise ValueError("bad LoRA rank")
    peft = get_peft_model(model, LoraConfig(task_type="CAUSAL_LM", r=r, lora_alpha=2*r,
                                            target_modules=["q_proj", "v_proj"]))
    expected = get_peft_model_state_dict(peft)
    weights = load_file(path/"adapter_model.safetensors")
    if weights.keys() != expected.keys() or any(
            w.shape != expected[k].shape or not w.is_floating_point() or not torch.isfinite(w).all()
            for k, w in weights.items()):
        raise ValueError("invalid adapter weights")
    set_peft_model_state_dict(peft, weights)
    return peft.merge_and_unload(safe_merge=True)


@torch.inference_mode()
def main():
    start = time.monotonic()
    torch.manual_seed(42)
    print("CUDA", torch.cuda.get_device_name())
    tok = AutoTokenizer.from_pretrained("/base", padding_side="left")
    model = AutoModelForCausalLM.from_pretrained("/base", torch_dtype=torch.float16).cuda()
    if Path("/adapter").is_dir():
        model = load_adapter(model)
    model.eval()
    math_task = "--multiarith" in sys.argv
    if math_task:
        rows = json.loads(Path("/benchmark/multiarith.json").read_text())
        if len(rows) != 180:
            raise ValueError("Wrong MultiArith split")
        problems = [{"task_id": str(i), "prompt": row["question"].strip()} for i, row in enumerate(rows)]
        instruction = "Solve the word problem. Return only the final integer, without explanation or units.\n\n"
    else:
        problems = list(map(json.loads, gzip.open("/benchmark/HumanEvalPlus.jsonl.gz")))
        assert len(problems) == 164
        instruction = INSTRUCTION
    solutions = {}
    for i in range(0, len(problems), 8):
        batch = problems[i:i+8]
        texts = [tok.apply_chat_template([dict(role="user", content=instruction+p["prompt"])],
                                         tokenize=False, add_generation_prompt=True) for p in batch]
        inputs = tok(texts, padding=True, return_tensors="pt").to("cuda")
        output = model.generate(**inputs, max_new_tokens=12 if math_task else 256, do_sample=False, num_beams=1,
                                temperature=None, top_k=None, top_p=None, pad_token_id=tok.pad_token_id)
        for p, answer in zip(batch, tok.batch_decode(output[:, inputs.input_ids.size(1):],
                                                    skip_special_tokens=True)):
            if math_task:
                solutions[p["task_id"]] = answer.strip()
                continue
            match = re.search(r"```(?:python|py)?\s*\n(.*?)(?:```|$)", answer, re.S | re.I)
            solutions[p["task_id"]] = (match.group(1) if match else answer).strip()
        print("generated", len(solutions), round(time.monotonic()-start, 1), "s")
    Path("/output/solutions.json").write_text(json.dumps(solutions))
    print("peak MiB", round(torch.cuda.max_memory_allocated()/2**20))


if __name__ == "__main__":
    main()
