import json
import sys


def solve(payload):
    raise NotImplementedError("调用修复后的上游库")


def run_lines(lines):
    # Baseline lacks failure isolation and duplicate detection.
    for line in lines:
        if line.strip():
            request = json.loads(line)
            yield {"id": request["id"], "ok": True, "result": solve(request["payload"])}


def main(source, target):
    # TODO: atomic publication, same-file guard and error diagnostics.
    with open(source, encoding="utf8") as stream, open(target, "w", encoding="utf8") as output:
        for row in run_lines(stream):
            print(json.dumps(row, ensure_ascii=False), file=output)


if __name__ == "__main__":
    main(*sys.argv[1:])
