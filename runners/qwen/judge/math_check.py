import json
import re
from pathlib import Path


def score(rows, predictions):
    if len(rows) != 180 or set(predictions) != {str(i) for i in range(180)}:
        raise ValueError("Expected one answer for each of 180 MultiArith questions")
    correct = valid = 0
    for i, row in enumerate(rows):
        answer = predictions[str(i)].strip()
        if re.fullmatch(r"[0-9]+", answer):
            valid += 1
            correct += int(answer) == int(row["final_ans"])
    return {"correct": correct, "valid": valid, "total": len(rows), "accuracy": correct / len(rows)}


if __name__ == "__main__":
    tasks = json.loads(Path("/benchmark/multiarith.json").read_text())
    predictions = json.loads(Path("/predictions/solutions.json").read_text())
    print("RESULT", json.dumps(score(tasks, predictions)))
