"""Build the local, offline course project snapshots. Never execute uploaded files."""

import hashlib
import json
from pathlib import Path
import re
import shutil
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "courseware"
SOURCES = {
    "trading": "DDPG_*",
    "acoustic": "* 20[0-9]*_副本",
    "campus": "Weiyang*/project submission version",
    "cinema": "web_final*",
    "theater": "25*/src",
    "database": "db_lab*",
    "platform": "OOP*/src",
    "retrieval": "软件工程*/attack_defense_bot_min_12_20",
}
SKIP = {
    "node_modules",
    "build",
    "__pycache__",
    "private_db",
    "figure_in_tex",
    "enhanced_training_results",
    "submission.json",
    "test_label_output.csv",
}
TEXT = set(".py .cpp .h .hpp .c .ini .cmake .ui .js .css .html .md .json .txt .sh .l .y .sql".split())
BLOBS = {".xlsx", ".pth", ".png", ".jpeg", ".jpg", ".jsonl"}


def clean(name, text, identifiers=()):
    text = re.sub(r"sk-[a-zA-Z0-9_-]{12,}", "", text)
    text = re.sub(r"https?://10\.\d+\.\d+\.\d+", "http://localhost", text)
    text = re.sub(r"/Users/[^/]+/Desktop/DDPG/", "./", text)
    text = re.sub(r"(?i)(?:[a-z]+:)?[/\\]Users[/\\][^/\\\s]+[/\\]", "./", text)
    text = re.sub(
        r'(?i)(\b(?:\w*API_KEY|\w*SECRET|\w*PASSWORD|\w*TOKEN|DB_ID|DATASET_ID)\s*=\s*)["\x27][^"\x27]+["\x27]',
        r'\1""',
        text,
    )
    if name == "kimi_client.py":
        text = re.sub(r'(API_KEY = _get_env_first\([^)]*?default=)"[^"]*"', r'\1""', text)
    if name == "index.html":
        text = re.sub(r'const (\w+) = "[A-Za-z0-9_-]{20,}";', r'const \1 = "";', text)
    text = re.sub(r"\b[\w.+-]+@[\w.-]+\.(?:cn|com|edu|org)\b", "redacted@example.org", text)
    for identifier in identifiers:
        text = text.replace(identifier, "student")
    return text


def package(key, source):
    identifiers = next((p.name.removesuffix("_副本").split() for p in (ROOT / "题目").glob(SOURCES["acoustic"])), [])
    assets = {}
    files = {}
    for p in sorted(source.rglob("*")):
        rel = p.relative_to(source)
        if not p.is_file() or p.is_symlink() or any(q in SKIP or q.startswith(".") for q in rel.parts):
            continue
        name = "repo/" + rel.as_posix()
        if p.suffix in BLOBS or p.name == "data.txt" and p.stat().st_size > 500000:
            with p.open("rb") as f:
                sha = hashlib.file_digest(f, "sha256").hexdigest()
            target = DEST / "assets" / sha
            if not target.exists():
                shutil.copyfile(p, target)
            assets[name] = [sha, p.stat().st_size]
        elif p.suffix in TEXT or p.name in ("License", "NOTICE"):
            try:
                text = p.read_text(encoding="utf-8-sig")
            except UnicodeDecodeError:
                text = p.read_text(encoding="gb18030")
            files[name] = clean(p.name, text, identifiers)
    with ZipFile(DEST / (key + ".zip"), "w", compression=ZIP_DEFLATED) as z:
        for path, text in files.items():
            z.writestr(path, text)
        z.writestr("assets.json", json.dumps(assets, ensure_ascii=False))
    print(key, len(files), len(assets), sum(map(len, files.values())))


if __name__ == "__main__":
    (DEST / "assets").mkdir(parents=True, exist_ok=True)
    for key, pattern in SOURCES.items():
        (source,) = (ROOT / "题目").glob(pattern)
        package(key, source)
