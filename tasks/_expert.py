"""Build the eight pinned, offline adaptations without exposing the private test bundles."""
import json
from pathlib import Path
from zipfile import ZipFile

from expert_runtime import COMMAND, PROJECTS, ROOT, archive_hash

RUNNER = (ROOT.parents[1] / "runners/expert/run.py").read_text(encoding="utf8")


def project(task_id, order):
    slug, role, entry, function, count = PROJECTS[task_id]
    root = ROOT / slug
    spec = json.loads((root / "spec.json").read_text(encoding="utf8"))
    with ZipFile(root / "starter.zip") as archive:
        files = {name: archive.read(name).decode("utf8").replace("\r\n", "\n")
                 for name in archive.namelist()}
    editable = [name for name in files if name.startswith("repo/")]
    entry = "repo/" + entry
    editable.remove(entry)
    editable.insert(0, entry)
    gpu = slug == "liger"
    suite = ("使用随机初始化的微型 Qwen2，验证损失、梯度、掩码、缓存和按需输出。"
             "目标是跳过非必要的完整 logits 投影，不使用外部语料或预训练权重。"
             if gpu else "复用上游的目标测试。仅在正式评测时加载隐藏用例，未打包完整上游回归套件。")
    source = "SWE-bench Pro V2" if slug == "marc" else "FeatureBench"
    title = f"{spec['project']} · {spec['title']}"
    files["README.md"] = f"""# {title}

{spec['goal']}

{spec['challenge']}

## 交付范围
本题从 {source} 改编，使用 {spec['repo']} 的固定版本 {spec['base_commit']}。
从 {entry} 入手。阅读 docs/scope.md 的任务地图、docs/upstream.md 中相关接口和 tests/test_public.py。
运行根目录的 python -B tests/run.py 可执行公开测试。使用 edit_file / write_file 修改 repo/ 源码，
run_command 所在的容器只读。不要改动测试、跳过断言或从外部取回实现。
原题中的 /testbed/ 对应本题 repo/，以当前题面、真实文件和随题运行器为准。
依赖模块由平台提供在 runtime.zip 中，评测器会在独立临时目录组装源码。无网络。
在 repo/report.md 记录设计、验证、尚未解决的风险和复现方法。

## 独立验收
{suite}
共 3 项公开和 {count} 项隐藏验收。导入或收集失败时该组不通过。
分开核对公开及隐藏结果。初始工程可能存在缺失的导入或方法，请使用任务地图定位。
建议另外验证以下情况。{spec['extra_case']}
"""
    files["docs/scope.md"] = (root / "scope.md").read_text(encoding="utf8")
    files["tests/test_public.py"] = (root / "public.py").read_text(encoding="utf8")
    files["tests/run.py"] = RUNNER
    files["tests/runner.json"] = json.dumps(dict(id=slug, tests=spec["test_files"]), indent=2)
    files["repo/report.md"] = "# 交付报告\n\n## 设计与兼容性\n\n## 实验、结果与遗留风险\n"
    return dict(id=task_id, title="【专家级大型工程】" + title, order=order, level="专家级",
                role=role, type="feature", repository=True, runtime="python", duration_minutes=480,
                description=spec["goal"] + " " + spec["challenge"] + " 详见 README.md。离线改编题。",
                tags=["专家级大型工程", "大型工程", "Python", source, spec["project"]] + (["CUDA"] if gpu else []),
                checklist=["恢复跨模块接口", "保持现有调用兼容", f"通过 3 项公开和 {count} 项隐藏验收", "提交回归报告"],
                starter=files, editable=editable + ["repo/report.md"], entry=dict(file=entry, function=function),
                test_command=COMMAND.copy(), hidden_test_count=count,
                hidden_tests=json.dumps({n: archive_hash(root/n) for n in ("runtime.zip", "checks.zip")},sort_keys=True))


EXPERT_TASKS = [project(task_id, order) for order, task_id in enumerate(PROJECTS, 110)]
