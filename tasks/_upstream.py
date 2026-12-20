from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1] / "courseware" / "advanced"


def upstream(name, origin, revision, title, order, entry, goals):
    with ZipFile(ROOT / f"{name}.zip") as archive:
        files = {path: archive.read(path).decode("utf8") for path in archive.namelist()}
    editable = [path for path, source in files.items() if 'NotImplementedError("TODO:' in source]
    link = f"https://github.com/{origin}/tree/{revision}"
    files["docs/01-spec.md"] = (ROOT / f"{name}.md").read_text(encoding="utf8")
    files["docs/05-cases.md"] = (ROOT / f"{name}_cases.md").read_text(encoding="utf8")
    files["docs/02-replay.md"] = (ROOT / "replay.md").read_text(encoding="utf8")
    files["docs/03-audit.md"] = (ROOT / "audit.md").read_text(encoding="utf8")
    files["docs/04-assessment.md"] = (ROOT.parent / "large-projects/assessment.md").read_text(encoding="utf8")
    files["README.md"] = (f"# 【大型工程】{title}\n\n上游源码 {link}，授权见 LICENSE。\n"
                          "保留运行包，移除上游测试和指定函数实现。图算法包另精简了非目标模块的长文档字符串。\n"
                          "阅读 docs 下五份文档。应用目录指 repo/，报告写在 repo/report.md。\n"
                          "运行 python -S -B -m unittest discover -s tests -v。\n\n待修模块\n\n"
                          + "\n".join("- " + path for path in editable))
    files["repo/report.md"] = "# 回归报告\n\n填写变更、基准、失败案例与复现命令。"
    files["repo/replay.py"] = (ROOT / "replay.py").read_text(encoding="utf8")
    editable.append("repo/replay.py")
    bootstrap = "import sys, unittest\nsys.path.insert(0, 'repo')\n"
    files["tests/test_public.py"] = bootstrap + (ROOT / f"{name}_public.py").read_text(encoding="utf8")
    return dict(id="upstream-" + name, repository=True, order=order, title="【大型工程】" + title,
                role="后端工程师", level="高级", type="feature", duration_minutes=480,
                tags=["大型工程", "Python", name], description=files["docs/01-spec.md"].split("\n\n")[1] + " " + link,
                checklist=goals, starter=files, editable=editable + ["repo/report.md"],
                entry={"file": editable[0], "function": entry},
                hidden_tests=bootstrap + (ROOT / f"{name}_hidden.py").read_text(encoding="utf8")
                + "\n\n" + (ROOT / "checks.py").read_text(encoding="utf8"))
