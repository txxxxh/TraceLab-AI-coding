"""TraceLab 题库：自动扫描本包内所有模块，聚合各模块的 `TASK`。

每个题目模块只定义一个 `TASK` dict（schema 见各文件）。本包对外提供：

- `TASKS`：全部题目（完整 dict，含 `hidden_tests`，仅服务端评测用）。
- `get_task(task_id)`：按 id 取题，缺失抛 404。
- `public_task(task)`：脱敏副本，去掉 `hidden_tests`，供 API 返回前端。
- `recommend_tasks(role)`：纯规则岗位推荐（岗位匹配 + 题型偏好打分）。
"""
import importlib
import pkgutil

from fastapi import HTTPException

# 岗位 → 题型偏好权重（用于纯规则推荐；值越大越优先）
ROLE_TYPE_PREF = {
    "前端工程师": {"feature": 3, "bug-fix": 2, "algorithm": 1},
    "后端工程师": {"bug-fix": 3, "feature": 2, "algorithm": 1},
    "LLM 工程师": {"feature": 3, "bug-fix": 2, "algorithm": 1},
    "Research Scientist": {"algorithm": 3, "feature": 2, "bug-fix": 1},
    "AI 产品经理": {"feature": 3, "bug-fix": 2, "algorithm": 1},
}

_TASKS = []
for _mod in pkgutil.iter_modules(__path__):
    _m = importlib.import_module(f"{__name__}.{_mod.name}")
    if hasattr(_m, "EXPERT_TASKS"):
        _TASKS.extend(_m.EXPERT_TASKS)
    if hasattr(_m, "TASK"):
        _TASKS.append(_m.TASK)

# 按 order 字段排序（order 越小越靠前；缺省排最后）
TASKS = sorted(_TASKS, key=lambda t: t.get("order", 999))
TASK_BY_ID = {t["id"]: t for t in TASKS}


def get_task(task_id):
    """按 id 取题；题库中不存在时抛 404。"""
    task = TASK_BY_ID.get(task_id)
    if not task:
        raise HTTPException(404, "题库中不存在该题目")
    return task


def public_task(task):
    """可暴露给前端的题目副本，去除服务端评估材料。"""
    return {k: v for k, v in task.items() if k not in {"hidden_tests", "training_evaluator"}}


def recommend_tasks(role, task_list=None):
    """按岗位严格筛选，再按题型偏好排序。"""
    task_list = TASKS if task_list is None else task_list
    if not role:
        return [{"task": public_task(t), "score": 0, "reason": ""} for t in task_list]
    pref = ROLE_TYPE_PREF.get(role, {})
    scored = []
    for t in task_list:
        if t["role"] != role:
            continue
        score = 10
        score += pref.get(t["type"], 0)
        reason = "岗位匹配"
        scored.append((score, reason, t))
    scored.sort(key=lambda x: (-x[0], x[2]["id"]))
    return [{"task": public_task(t), "score": s, "reason": r} for s, r, t in scored]
