"""Offline policy projects. Only data crosses the scoring boundary."""
from pathlib import Path

ROOT = Path(__file__).with_name("benchmarks")


def project(slug, title, role, order, seeds):
    def read(name):
        return (ROOT / name).read_text(encoding="utf8")

    spec = read(slug + ".md")
    engine = read("engine.py")
    simulator = read(slug + ".py")
    starter = {
        "README.md": "# " + title + "\n\n" + spec + "\n" + read("protocol.md"),
        "app/__init__.py": "", "lab/__init__.py": "",
        "lab/engine.py": engine, "lab/scenario.py": simulator,
        "tests/test_contract.py": read("contract.py"),
    }
    editable = ["app/train.py", "app/search.py", "app/validation.py", "app/report.md"]
    for name in editable:
        starter[name] = read(name.split("/")[-1])
    editable.append("app/audit.py")
    starter["app/audit.py"] = 'def reconcile(trace):\n    """独立重建业务指标，详见 README。"""\n    raise NotImplementedError\n'
    evaluator = engine + "\n" + simulator.replace("from .engine import predict", "") + f"""
import os
from pathlib import Path
path = Path(os.environ['TRAIN_MODEL_DIR']) / 'policy.json'
if path.is_symlink() or not path.is_file() or path.stat().st_size > 65536:
    raise ValueError('invalid policy file')
metrics = evaluate(json.loads(path.read_text(encoding='utf8')), {seeds!r}, replay)
(Path(os.environ['TRAIN_SCORE_DIR']) / 'verified_metrics.json').write_text(
    json.dumps(metrics, allow_nan=False), encoding='utf8')
"""
    return dict(id="lab-" + slug, order=order, title=title, role=role, level="高级",
                type="algorithm", duration_minutes=420, tags=["Python", "Benchmark", slug],
                description=spec.split("\n\n")[0] + " 完整需求见 README.md。交卷前必须对最终版本运行训练。",
                checklist=["复现基线并核对业务指标", "按场景隔离调参与验证", "完成策略搜索和压力测试",
                           "提交消融报告与失败案例", "导出策略并完成独立复评"],
                starter=starter, editable=editable, entry={"file": "app/train.py", "function": "train"},
                hidden_tests=read("checks.py"), training_evaluator=evaluator,
                training=dict(module="app.train", backends=["cpu", "gpu"], max_seconds=900, max_runs=8),
                training_target=dict(metric="benchmark_score", direction="max", threshold=75))
