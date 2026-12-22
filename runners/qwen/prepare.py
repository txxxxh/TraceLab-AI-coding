"""Prepare versioned, separate offline assets for Qwen training and evaluation."""
import hashlib
import json
from pathlib import Path
import sys
import urllib.request

REVISION = "ea3f2471cf1b1f0db85067f1ef93848e38e88c25"
REPO = "Qwen/Qwen2.5-Coder-0.5B-Instruct"


def fetch(path, url, digest):
    if not path.exists():
        tmp = path.with_suffix(path.suffix + ".partial")
        urllib.request.urlretrieve(url, tmp)
        if sha(tmp) != digest:
            raise ValueError(f"Checksum mismatch: {path}")
        tmp.replace(path)
    if sha(path) != digest:
        raise ValueError(f"Checksum mismatch: {path}")


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def prepare(root):
    for name in ("model", "train", "eval"):
        (root/name).mkdir(parents=True, exist_ok=True)
    for name, digest in json.loads(Path(__file__).with_name("model.json").read_text()).items():
        fetch(root/"model"/name, f"https://huggingface.co/{REPO}/resolve/{REVISION}/{name}", digest)
    fetch(root/"eval/HumanEvalPlus.jsonl.gz",
          "https://github.com/evalplus/humanevalplus_release/releases/download/v0.1.10/HumanEvalPlus.jsonl.gz",
          "272720b90ac375502c8ed23cd791c2a93dfb22a911641a494da74a426c09f101")
    fetch(root/"mbpp.jsonl", "https://raw.githubusercontent.com/google-research/google-research/master/mbpp/mbpp.jsonl",
          "ccf64ceae9c5403bf50a044cb6d505bfd2a2963ee58338ba268fd65beab92a9f")
    rows = [r for r in map(json.loads, (root/"mbpp.jsonl").read_text(encoding="utf8").splitlines())
            if 601 <= r["task_id"] <= 974]
    assert sorted(r["task_id"] for r in rows) == list(range(601, 975))
    (root/"train/mbpp_train.jsonl").write_text("".join(json.dumps(r)+"\n" for r in rows), encoding="utf8")


MATH_SOURCE = "https://huggingface.co/datasets/ChilleD/MultiArith/resolve/144d44c3fb87c0b9097ac9593c789e716a282e3e"


def clean_multiarith(train, test):
    def key(row):
        return " ".join(row["question"].casefold().split())

    seen = {key(row) for row in test}
    for row in train:
        if key(row) not in seen:
            seen.add(key(row))
            yield row


def prepare_multiarith(root):
    for folder in ("math_train", "math_test"):
        (root/folder).mkdir(parents=True, exist_ok=True)
    train = root/"multiarith_train.json"
    test = root/"math_test/multiarith.json"
    fetch(train, MATH_SOURCE+"/train.json", "36a88b1587623e6b8acfdd365722afd7bc2889b56d57a5b3db3ed50b4751fdca")
    fetch(test, MATH_SOURCE+"/test.json", "c3a154a48f87e7c38b41f2ad9d878f4b274c843efdabb4ebc0b9958d61f5887c")
    rows = list(clean_multiarith(json.loads(train.read_text(encoding="utf8")),
                                 json.loads(test.read_text(encoding="utf8"))))
    if len(rows) != 402:
        raise ValueError("Unexpected MultiArith training split")
    (root/"math_train/multiarith.json").write_text(json.dumps(rows), encoding="utf8")


if __name__ == "__main__":
    prepare(Path(sys.argv[1]))
    prepare_multiarith(Path(sys.argv[1]))
