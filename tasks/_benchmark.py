"""Offline policy projects. Only data crosses the scoring boundary."""
from pathlib import Path

ROOT = Path(__file__).with_name("benchmarks")


def project(slug, title, role, order, seeds):
    def read(name):
        return (ROOT / name).read_text(encoding="utf8")

    spec = read(slug + ".md")
    method = {
        "factor": "先按单个信号排序，再加入换仓惩罚。对比高换手日的成本与净收益，检查是否引用未来数据。",
        "retrieval": "先做相关性排序，再逐项加入时效折扣、来源去重和单位上下文成本收益，比较证据覆盖率。",
        "stock": "从固定补货点开始，分别加入提前期需求和临期库存。用逐日流水核对库存守恒及缺货损失。",
        "scheduler": "对照先到先服务和最早截止期策略，再增加等待时间补偿，按租户检查尾部延迟与公平性。",
    }[slug]
    guide = f"""## 数据来源与获取
训练数据由随题只读文件 lab/scenario.py 的 replay(policy, seed) 按种子生成，无需下载或联网。
app/train.py 调用 app/search.py 的 optimize 搜索策略，默认用 0–11 开发，用 12–17 独立验证。
可以先在训练入口打印 replay(policy, 0)，再用 lab.engine.evaluate 对多组种子汇总。正式评分使用另留的种子。

## 参考方法与验收
{method}
选 CPU 即可回放；GPU Worker 也能运行，默认模拟器使用 Python，未调用 CUDA。
训练机会为 8 次，每次 15 分钟。将 policy.json 和 metrics.json 写入 TRAIN_OUTPUT_DIR。
独立 benchmark_score 按平均效用的 70% 和最差场景效用的 30% 计算，目标至少 75 分。
"""
    engine = read("engine.py")
    simulator = read(slug + ".py")
    starter = {
        "README.md": "# " + title + "\n\n" + guide + "\n" + spec + "\n" + read("protocol.md"),
        "app/__init__.py": "", "lab/__init__.py": "",
        "lab/engine.py": engine, "lab/scenario.py": simulator,
        "tests/test_contract.py": read("contract.py"),
    }
    detail = ROOT / f"{slug}_engineering.md"
    large_project = detail.is_file()
    if large_project:
        starter.update({
            "docs/01-requirements.md": spec,
            "docs/02-assessment.md": read("protocol.md"),
            "docs/03-engineering.md": detail.read_text(encoding="utf8"),
        })
        starter["README.md"] += (
            "\n## 扩展工程文档（必读）\n\n"
            "- docs/01-requirements.md：业务需求、输入输出与指标定义。\n"
            "- docs/02-assessment.md：运行、数据隔离及评分契约。\n"
            "- docs/03-engineering.md：子系统设计、验收场景与交付要求。\n"
        )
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
    return dict(id="lab-" + slug, order=order, title=("【大型工程】" + title if large_project else title), role=role, level="高级",
                type="algorithm", duration_minutes=420, tags=["Python", "Benchmark", slug] + (["大型工程"] if large_project else []),
                description=spec.split("\n\n")[0] + " 用 lab/scenario.py 生成离线场景，参考 README.md 的对照实验，将独立评分提升至 75 分。" + (" 完整需求见 docs/ 下三份文档。" if large_project else " 完整需求见 README.md。") + "交卷前必须对最终版本运行训练。",
                checklist=["复现基线并核对业务指标", "按场景隔离调参与验证", "完成策略搜索和压力测试",
                           "提交消融报告与失败案例", "导出策略并完成独立复评"],
                starter=starter, editable=editable, entry={"file": "app/train.py", "function": "train"},
                hidden_tests=read("checks.py"), training_evaluator=evaluator,
                training=dict(module="app.train", backends=["cpu", "gpu"], max_seconds=900, max_runs=8),
                training_target=dict(metric="benchmark_score", direction="max", threshold=75))
