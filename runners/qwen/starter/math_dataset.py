"""Build supervised pairs from the offline MultiArith training partition."""
import json
from pathlib import Path

INSTRUCTION = "Solve the word problem. Return only the final integer, without explanation or units.\n\n"


def examples(rows):
    for row in rows:
        question = row["question"].strip()
        answer = row["final_ans"].strip()
        if question and answer.isascii() and answer.isdecimal():
            yield INSTRUCTION + question, str(int(answer))


def load_examples():
    path = Path("/data/multiarith.json")
    return list(examples(json.loads(path.read_text(encoding="utf8"))))
