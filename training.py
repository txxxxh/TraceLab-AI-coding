"""Long-running exam training jobs, dispatched to separate CPU/GPU workers."""

import hmac
import json
import math
import os
import re
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field


class TrainingStart(BaseModel):
    ssh_node: str | None = Field(default=None, pattern=r"^ssh-[0-9a-f]{20}$")
    backend: str = Field(pattern=r"^(cpu|gpu)$")


class WorkerIdentity(BaseModel):
    worker_id: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    backend: str = Field(pattern=r"^(cpu|gpu)$")


class WorkerProgress(BaseModel):
    worker_id: str
    logs: str = Field(default="", max_length=8192)


class WorkerFinish(BaseModel):
    worker_id: str
    state: str = Field(pattern=r"^(completed|failed|cancelled|timeout)$")
    metrics: dict[str, float | int | str] = Field(default_factory=dict)
    evaluation: dict[str, float | int] = Field(default_factory=dict)
    error: str = Field(default="", max_length=1000)


def install_training_routes(app):
    # Imported after app.py has registered its core routes and database helpers.
    import app as core

    from ssh_pool import install_ssh_routes, is_node_id
    available_ssh = install_ssh_routes(app, core)

    artifact_root = core.DB_PATH.parent / "training_artifacts"
    artifact_root.mkdir(parents=True, exist_ok=True)
    max_artifact_bytes = max(1, int(os.getenv("TRAIN_MAX_ARTIFACT_MB", "100"))) * 1024 * 1024

    def worker_auth(request):
        token = os.getenv("TRAIN_WORKER_TOKEN", "").strip()
        if len(token) < 32:
            raise HTTPException(503, "训练 Worker 密钥尚未配置")
        supplied = request.headers.get("Authorization", "")
        expected = "Bearer " + token
        if not hmac.compare_digest(supplied, expected):
            raise HTTPException(401, "训练 Worker 鉴权失败")

    def reap_stale(conn):
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=150)).isoformat(timespec="seconds")
        conn.execute("""UPDATE training_jobs SET state='failed',finished_at=?,error='Worker 心跳超时'
            WHERE state='running' AND heartbeat_at<?""", (core.now(), cutoff))
        conn.execute("""UPDATE training_jobs SET state='failed',finished_at=?,error='SSH 节点已离线'
                        WHERE state='queued' AND worker_id LIKE 'ssh-%' AND created_at<?
                        AND NOT EXISTS (SELECT 1 FROM training_workers w
                          WHERE w.id=training_jobs.worker_id AND w.last_seen>=?)""",
                     (core.now(), cutoff, cutoff))
        queued = conn.execute("""SELECT id,session_id FROM training_jobs WHERE state='queued'""").fetchall()
        for job in queued:
            session = core.row_or_404(job["session_id"])
            if session["status"] != "active" or core.remaining_seconds(session) <= 0:
                conn.execute("UPDATE training_jobs SET state='cancelled',finished_at=? WHERE id=?",
                             (core.now(), job["id"]))

    def public_job(row):
        return {
            "id": row["id"], "session_id": row["session_id"], "backend": row["backend"],
            "state": row["state"], "created_at": row["created_at"],
            "started_at": row["started_at"], "finished_at": row["finished_at"],
            "revision": row["revision"], "logs": row["logs"],
            "ssh_alias": json.loads(row["config"]).get("ssh_alias"),
            "metrics": json.loads(row["metrics"]) if row["metrics"] else None,
            "evaluation": json.loads(row["evaluation"]) if row["evaluation"] else None,
            "target_passed": None if row["target_passed"] is None else bool(row["target_passed"]),
            "artifacts": json.loads(row["artifacts"]), "error": row["error"],
            "cancel_requested": bool(row["cancel_requested"]),
        }

    def get_job(conn, job_id):
        row = conn.execute("SELECT * FROM training_jobs WHERE id=?", (job_id,)).fetchone()
        if not row:
            raise HTTPException(404, "训练任务不存在")
        return row

    def claimed_job(conn, job_id, worker_id):
        row = get_job(conn, job_id)
        if row["state"] != "running" or row["worker_id"] != worker_id:
            raise HTTPException(409, "训练任务未由此 Worker 执行")
        return row

    def available_workers(conn, task):
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat(timespec="seconds")
        rows = conn.execute("SELECT id,backend FROM training_workers WHERE last_seen>=?", (cutoff,)).fetchall()
        regular = sorted({r["backend"] for r in rows if not is_node_id(r["id"])})
        ssh = available_ssh(task, {r["id"] for r in rows}) if task.get("training") else []
        return regular, ssh

    @app.get("/api/sessions/{sid}/training")
    def list_training(sid: str, request: Request):
        row, _ = core.authorize_session(request, sid, examiner_read=True)
        task = core.task_for(row["task_id"], row["task_version"])
        with core.db() as conn:
            reap_stale(conn)
            jobs = conn.execute("SELECT * FROM training_jobs WHERE session_id=? ORDER BY created_at DESC", (sid,)).fetchall()
            available, ssh = available_workers(conn, task)
        return {"config": task.get("training"), "available_backends": available, "ssh_nodes": ssh,
                "jobs": [public_job(job) for job in jobs]}

    @app.post("/api/sessions/{sid}/training")
    def start_training(sid: str, data: TrainingStart, request: Request):
        row, _ = core.authorize_session(request, sid)
        row = core.require_active(row)
        task = core.task_for(row["task_id"], row["task_version"])
        config = task.get("training")
        if not config or data.backend not in config["backends"]:
            raise HTTPException(422, "这道题未启用所选训练后端")
        files = json.loads(row["files"])
        module_file = config["module"].replace(".", "/") + ".py"
        if module_file not in files:
            raise HTTPException(422, f"请先创建训练入口 {module_file}")
        snapshot = json.dumps(files, ensure_ascii=False)
        if len(snapshot.encode()) > 2_000_000:
            raise HTTPException(413, "训练代码快照不能超过 2 MB")
        seconds = min(config["max_seconds"], core.remaining_seconds(row))
        if seconds < 1:
            raise HTTPException(409, "考试剩余时间不足以开始训练")
        with core.db() as conn:
            reap_stale(conn)
            available, ssh = available_workers(conn, task)
            target = next((n for n in ssh if n["id"] == data.ssh_node and n["backend"] == data.backend), None)
            if data.ssh_node and not target:
                raise HTTPException(503, "SSH 节点离线或不支持本题")
            if not target and data.backend not in available:
                raise HTTPException(503, "所选训练 Worker 当前离线")
            count = conn.execute("SELECT COUNT(*) AS count FROM training_jobs WHERE session_id=?", (sid,)).fetchone()["count"]
            if count >= config["max_runs"]:
                raise HTTPException(429, "训练次数已用完")
            active = conn.execute("""SELECT 1 FROM training_jobs WHERE session_id=?
                AND state IN ('queued','running')""", (sid,)).fetchone()
            if active:
                raise HTTPException(409, "已有训练任务正在排队或执行")
            job_id = str(uuid.uuid4())
            run_config = {**config, "max_seconds": seconds}
            if target:
                run_config["ssh_alias"] = target["alias"]
            inserted = conn.execute("""INSERT INTO training_jobs
                (id,session_id,backend,state,created_at,revision,snapshot,config,worker_id)
                VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
                (job_id, sid, data.backend, "queued", core.now(), row["revision"], snapshot,
                 json.dumps(run_config, ensure_ascii=False), data.ssh_node))
            if inserted.rowcount != 1:
                raise HTTPException(409, "已有训练任务正在排队或执行")
            core.event(conn, sid, "training_queued", {"job_id": job_id, "backend": data.backend,
                                                        "revision": row["revision"]})
            job = get_job(conn, job_id)
        return public_job(job)

    @app.post("/api/sessions/{sid}/training/{job_id}/cancel")
    def cancel_training(sid: str, job_id: str, request: Request):
        core.authorize_session(request, sid)
        with core.db() as conn:
            job = get_job(conn, job_id)
            if job["session_id"] != sid:
                raise HTTPException(404, "训练任务不存在")
            if job["state"] == "queued":
                conn.execute("UPDATE training_jobs SET state='cancelled',finished_at=? WHERE id=?",
                             (core.now(), job_id))
            elif job["state"] == "running":
                conn.execute("UPDATE training_jobs SET cancel_requested=1 WHERE id=?", (job_id,))
            else:
                return public_job(job)
            core.event(conn, sid, "training_cancel_requested", {"job_id": job_id})
            return public_job(get_job(conn, job_id))

    @app.get("/api/sessions/{sid}/training/{job_id}/artifacts/{name}")
    def download_artifact(sid: str, job_id: str, name: str, request: Request):
        core.authorize_session(request, sid, examiner_read=True)
        with core.db() as conn:
            job = get_job(conn, job_id)
        if job["session_id"] != sid or name not in json.loads(job["artifacts"]):
            raise HTTPException(404, "训练产物不存在")
        target = artifact_root / job_id / name
        if not target.is_file():
            raise HTTPException(404, "训练产物不存在")
        return FileResponse(target, filename=name, media_type="application/octet-stream")

    @app.post("/api/training/worker/heartbeat")
    def worker_heartbeat(identity: WorkerIdentity, request: Request):
        worker_auth(request)
        with core.db() as conn:
            conn.execute("""INSERT INTO training_workers(id,backend,last_seen) VALUES(?,?,?)
                ON CONFLICT(id) DO UPDATE SET backend=excluded.backend,last_seen=excluded.last_seen""",
                (identity.worker_id, identity.backend, core.now()))
            reap_stale(conn)
        return {"ok": True}

    @app.post("/api/training/worker/claim")
    def worker_claim(identity: WorkerIdentity, request: Request):
        worker_auth(request)
        with core.db() as conn:
            row = conn.execute("SELECT backend FROM training_workers WHERE id=?", (identity.worker_id,)).fetchone()
            if not row or row["backend"] != identity.backend:
                raise HTTPException(409, "请先登记 Worker 心跳")
            reap_stale(conn)
            busy = conn.execute("""SELECT 1 FROM training_jobs WHERE worker_id=?
                AND state='running'""", (identity.worker_id,)).fetchone()
            if busy:
                return {"job": None}
            for _ in range(3):
                candidate = conn.execute("""SELECT * FROM training_jobs WHERE backend=? AND state='queued'
                    AND (worker_id=? OR (worker_id IS NULL AND ?=1))
                    ORDER BY created_at,id LIMIT 1""",
                    (identity.backend, identity.worker_id, int(not is_node_id(identity.worker_id)))).fetchone()
                if not candidate:
                    return {"job": None}
                changed = conn.execute("""UPDATE training_jobs SET state='running',started_at=?,
                    heartbeat_at=?,worker_id=? WHERE id=? AND state='queued'""",
                    (core.now(), core.now(), identity.worker_id, candidate["id"]))
                if changed.rowcount == 1:
                    core.event(conn, candidate["session_id"], "training_started",
                               {"job_id": candidate["id"], "backend": identity.backend})
                    session = core.row_or_404(candidate["session_id"])
                    task = core.task_for(session["task_id"], session["task_version"])
                    return {"job": {"id": candidate["id"], "session_id": candidate["session_id"],
                                    "task_id": session["task_id"],
                                    "backend": candidate["backend"], "snapshot": json.loads(candidate["snapshot"]),
                                    "config": json.loads(candidate["config"]),
                                    "evaluator": task.get("training_evaluator"),
                                    "target": task.get("training_target")}}
        return {"job": None}

    @app.post("/api/training/worker/jobs/{job_id}/progress")
    def worker_progress(job_id: str, progress: WorkerProgress, request: Request):
        worker_auth(request)
        with core.db() as conn:
            job = claimed_job(conn, job_id, progress.worker_id)
            conn.execute("UPDATE training_workers SET last_seen=? WHERE id=?", (core.now(), progress.worker_id))
            log = (job["logs"] + progress.logs)[-100_000:]
            conn.execute("UPDATE training_jobs SET logs=?,heartbeat_at=? WHERE id=?",
                         (log, core.now(), job_id))
            session = core.row_or_404(job["session_id"])
            cancel = bool(job["cancel_requested"]) or session["status"] != "active" or core.remaining_seconds(session) <= 0
        return {"cancel": cancel}

    @app.post("/api/training/worker/jobs/{job_id}/artifacts/{name}")
    async def worker_artifact(job_id: str, name: str, request: Request):
        worker_auth(request)
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", name) or name in {".", ".."}:
            raise HTTPException(422, "无效的产物文件名")
        worker_id = request.headers.get("X-Worker-ID", "")
        with core.db() as conn:
            job = claimed_job(conn, job_id, worker_id)
            artifacts = json.loads(job["artifacts"])
            if name in artifacts or len(artifacts) >= 8:
                raise HTTPException(409, "产物已存在或数量超限")
        folder = artifact_root / job_id
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / name
        size = 0
        try:
            with target.open("xb") as stream:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > max_artifact_bytes:
                        raise HTTPException(413, "训练产物超过大小限制")
                    stream.write(chunk)
        except Exception:
            target.unlink(missing_ok=True)
            raise
        with core.db() as conn:
            claimed_job(conn, job_id, worker_id)
            artifacts.append(name)
            conn.execute("UPDATE training_jobs SET artifacts=?,heartbeat_at=? WHERE id=?",
                         (json.dumps(artifacts), core.now(), job_id))
        return {"ok": True, "bytes": size}

    @app.post("/api/training/worker/jobs/{job_id}/finish")
    def worker_finish(job_id: str, finish: WorkerFinish, request: Request):
        worker_auth(request)
        for metrics in (finish.metrics, finish.evaluation):
            if len(metrics) > 32 or any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,79}", key)
                                       for key in metrics):
                raise HTTPException(422, "指标数量或名称无效")
            if any((isinstance(value, float) and not math.isfinite(value))
                   or (isinstance(value, str) and len(value) > 200) for value in metrics.values()):
                raise HTTPException(422, "指标值无效")
        with core.db() as conn:
            job = get_job(conn, job_id)
            if job["worker_id"] != finish.worker_id:
                raise HTTPException(409, "训练任务未由此 Worker 执行")
            if job["state"] in {"completed", "failed", "cancelled", "timeout"}:
                return public_job(job)
            if job["state"] != "running":
                raise HTTPException(409, "训练任务尚未运行")
            state = "cancelled" if job["cancel_requested"] else finish.state
            session = core.row_or_404(job["session_id"])
            task = core.task_for(session["task_id"], session["task_version"])
            target = task.get("training_target")
            target_passed = None
            if state == "completed" and target and target["metric"] in finish.evaluation:
                value = finish.evaluation[target["metric"]]
                target_passed = int(value <= target["threshold"] if target["direction"] == "min"
                                    else value >= target["threshold"])
            conn.execute("""UPDATE training_jobs SET state=?,finished_at=?,heartbeat_at=?,
                metrics=?,evaluation=?,target_passed=?,error=? WHERE id=?""",
                (state, core.now(), core.now(), json.dumps(finish.metrics, ensure_ascii=False, allow_nan=False),
                 json.dumps(finish.evaluation, ensure_ascii=False, allow_nan=False), target_passed,
                 finish.error, job_id))
            core.event(conn, job["session_id"], "training_finished",
                       {"job_id": job_id, "state": state, "backend": job["backend"],
                        "target_passed": None if target_passed is None else bool(target_passed)})
            return public_job(get_job(conn, job_id))
