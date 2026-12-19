"""Package pinned upstream source and an unfinished extension as an exam."""

from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1] / "courseware" / "large-projects"


def project(slug, title, order, description, tags, checklist, entry, duration=420):
    root = ROOT / slug
    source = root / "starter"
    files = {
        path.relative_to(source).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(source.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
    }
    files["docs/04-assessment.md"] = (ROOT / "assessment.md").read_text(encoding="utf-8")
    docs = [text for path, text in files.items() if path.startswith("docs/")]
    if len(docs) < 3 or sum(len(re.findall(r"[\u4e00-\u9fff]", text)) for text in docs) < 4000:
        raise ValueError(f"{slug}: requires at least 4000 Chinese characters in docs")
    editable = [path for path in files if path.startswith("app/")]
    return dict(
        id=f"engineering-{slug}", order=order, title=f"【大型工程】{title}",
        role="后端工程师", level="高级", type="feature", duration_minutes=duration,
        description=description, tags=["Python", "大型工程", "开源项目", *tags],
        checklist=checklist, starter=files, editable=editable,
        entry={"file": entry[0], "function": entry[1]},
        hidden_tests=(root / "hidden.py").read_text(encoding="utf-8"),
    )
