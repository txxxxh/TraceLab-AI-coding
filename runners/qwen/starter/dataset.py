import json
from pathlib import Path

INSTRUCTION = "Write a complete Python function for the following task. Include necessary imports. Return only Python code in a single fenced code block.\n\n"


def examples(rows):
    for row in rows:
        yield INSTRUCTION + row["text"], "```python\n" + row["code"].strip() + "\n```"


def load_examples():
    with Path("/data/mbpp_train.jsonl").open(encoding="utf8") as f:
        return list(examples(map(json.loads, f)))
