import gzip
import json
import sys
import time
from pathlib import Path

from evalplus.eval import PASS, untrusted_check
from evalplus.gen.util import trusted_exec


def check(problem, solution, suite):
    inputs = problem[suite + "_input"]
    expected, times = trusted_exec(problem["prompt"] + problem["canonical_solution"],
                                   inputs, problem["entry_point"], record_time=True)
    status, _ = untrusted_check("humaneval", solution, inputs, problem["entry_point"],
                                expected, problem["atol"], times, fast_check=True)
    return status == PASS


def main():
    start = time.monotonic()
    predictions = json.loads(Path("/predictions/solutions.json").read_text())
    problems = list(map(json.loads, gzip.open("/benchmark/HumanEvalPlus.jsonl.gz")))
    assert len(problems) == len(predictions) == 164
    base, plus = [], []
    for i, p in enumerate(problems):
        tid = p["task_id"]
        if check(p, predictions[tid], "base"):
            base.append(tid)
            if check(p, predictions[tid], "plus"):
                plus.append(tid)
        if i % 32 == 0:
            print("EvalPlus", i+1, "/", len(problems), flush=True)
    print("passed", json.dumps(plus))
    print("RESULT", json.dumps(dict(humaneval_pass1=len(base)/164, plus_pass1=len(plus)/164,
                                     plus_passed=len(plus), total=164,
                                     check_seconds=round(time.monotonic()-start, 2))))


if __name__ == "__main__":
    main()
