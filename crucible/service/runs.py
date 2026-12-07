"""Run preflight, lifecycle (create/pause/resume/cancel/operator), and status use cases."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import httpx

from crucible import backends as _backends  # noqa: F401
from crucible.backends.base import BackendError, auth_headers
from crucible.config import (
    load_model_spec,
    load_raw_yaml,
    load_study_spec,
    validate_study_data,
)
from crucible.registry import get_backend
from crucible.runner import (
    RunConfig,
    RunLock,
    RunLockError,
    atomic_write_json,
    generate_run_id,
    parse_private_seeds,
    validate_run_id,
)
from crucible.security import PathContainmentError, hash_private_seed, resolve_contained_path
from crucible.service import ServiceContext, ServiceError
from crucible.service.env import probe_gpu_lock, probe_host_lock
from crucible.service.studies import _resolve_study_dir
from crucible.service.worker import (
    RunWorkerManager,
    append_run_event,
    find_run_dir,
    read_run_events,
)


def preflight_run(
    ctx: ServiceContext,
    *,
    study: str,
    models: list[str] | None = None,
    suites: list[str] | None = None,
    limit: int | None = None,
    seed_set: Literal["public", "private"] = "public",
) -> dict[str, Any]:
    """Run G07 preflight checks and estimate task count."""
    study_dir = _resolve_study_dir(ctx.resolved_studies_dir(), study, field="study")
    study_file = study_dir / "study.yaml"
    if not study_file.exists():
        raise ServiceError(f"Study {study!r} not found", status_code=404)

    _, raw = load_raw_yaml(study_file)
    spec, validation = validate_study_data(
        raw,
        models_dir=ctx.resolved_models_dir(),
        expected_name=study_dir.name,
        strict_suites=True,
        file_label=str(study_file),
    )

    checks: list[dict[str, Any]] = []
    operator_steps: list[str] = []

    checks.append(
        {
            "name": "config_valid",
            "status": "pass" if validation.valid else "fail",
            "detail": (
                "Valid study & model configs"
                if validation.valid
                else "; ".join(e.message for e in validation.errors)
            ),
        }
    )

    if spec is None or not validation.valid:
        return {
            "ok": False,
            "checked_at": datetime.now(UTC).isoformat(),
            "checks": checks,
            "operator_steps": operator_steps,
            "estimate": {"tasks_total": 0, "estimated_minutes": 0.0},
        }

    selected_labels = models or list(spec.models.keys())
    selected_suites = suites or list(spec.suites)

    # Private seeds check
    if seed_set == "private":
        try:
            seeds = parse_private_seeds(spec)
            hash_private_seed(spec.name, seeds[0])
            checks.append(
                {
                    "name": "private_seeds",
                    "status": "pass",
                    "detail": f"{len(seeds)} private seed(s) available",
                }
            )
        except Exception as exc:
            checks.append({"name": "private_seeds", "status": "fail", "detail": str(exc)})
            seeds = []
    else:
        seeds = list(spec.seeds.public)
        checks.append(
            {
                "name": "private_seeds",
                "status": "pass",
                "detail": "public seed set selected",
            }
        )

    # GPU lock check (S12)
    gpu_status = probe_gpu_lock(ctx)
    if not gpu_status["configured"]:
        checks.append(
            {"name": "gpu_lock_free", "status": "pass", "detail": "GPU lock n/a (not configured)"}
        )
    else:
        checks.append(
            {
                "name": "gpu_lock_free",
                "status": "fail" if gpu_status["locked"] else "pass",
                "detail": "GPU lock active" if gpu_status["locked"] else "GPU lock free",
            }
        )

    # Endpoint / model / ctx checks (R2 + D2)
    endpoint_ok = True
    model_loaded_status = "pass"
    model_loaded_detail = "Expected model(s) loaded"
    ctx_status = "pass"
    ctx_detail = "Loaded context >= required ctx_len"
    engines: set[str] = set()
    detail_msgs: list[str] = []
    pending_models: list[str] = []
    managed_models: list[str] = []
    verified_any_ctx = False
    host_lock_ok = True
    host_lock_details: list[str] = []

    for idx, lbl in enumerate(selected_labels):
        if lbl not in spec.models:
            endpoint_ok = False
            detail_msgs.append(f"Unknown model label {lbl!r}")
            continue
        m_spec = load_model_spec(ctx.resolved_models_dir() / f"{spec.models[lbl]}.yaml")
        backend = get_backend(m_spec.serving.backend)
        if probe_host_lock(ctx, m_spec.serving.endpoint):
            host_lock_ok = False
            host_lock_details.append(f"{lbl}: host lock is held by another run")
            continue
        managed_fn = getattr(backend, "managed", lambda _model: False)
        is_managed = bool(managed_fn(m_spec))

        if is_managed:
            # D2: check launcher binary availability; model loading & ctx verified at prepare/verify
            try:
                launcher_fn = getattr(backend, "launcher_available", lambda _model: True)
                launcher_ok = bool(launcher_fn(m_spec))
            except BackendError as exc:
                launcher_ok = False
                detail_msgs.append(f"{lbl}: {exc}")
            if not launcher_ok:
                endpoint_ok = False
                model_loaded_status = "fail"
                if not any(msg.startswith(f"{lbl}:") for msg in detail_msgs):
                    detail_msgs.append(f"{lbl}: managed backend launcher is unavailable")
                continue
            managed_models.append(lbl)
            continue

        if idx > 0:
            # Check endpoint reachability only; operator will swap/load later on single-host runs
            probe_url = f"{m_spec.serving.endpoint.rstrip('/')}/models"
            try:
                with httpx.Client(timeout=10.0) as hclient:
                    resp = hclient.get(probe_url, headers=auth_headers(m_spec))
                    resp.raise_for_status()
            except httpx.HTTPError as exc:
                endpoint_ok = False
                detail_msgs.append(f"{lbl}: endpoint unreachable at {probe_url}: {exc}")
                continue

            pending_models.append(lbl)
            steps_fn = getattr(backend, "operator_steps", None)
            if callable(steps_fn):
                operator_steps.extend(steps_fn(m_spec))
            else:
                operator_steps.append(
                    f"Load {m_spec.serving.server_model_key!r} at {m_spec.serving.endpoint} "
                    f"(ctx_len={m_spec.serving.ctx_len}) when prompted."
                )
            continue

        try:
            info = backend.verify(m_spec)
            verified_any_ctx = True
            engines.add(f"{info.engine}:{info.engine_version}")
            if info.loaded_ctx is None:
                if ctx_status == "pass":
                    ctx_status = "warn"
                ctx_detail = f"{lbl}: unverified_ctx (endpoint did not report loaded context)"
            elif info.loaded_ctx < m_spec.serving.ctx_len:
                ctx_status = "fail"
                ctx_detail = f"{lbl}: loaded_ctx={info.loaded_ctx} < {m_spec.serving.ctx_len}"
                detail_msgs.append(ctx_detail)
        except BackendError as exc:
            endpoint_ok = False
            model_loaded_status = "fail"
            detail_msgs.append(f"{lbl}: {exc}")
            if hasattr(backend, "operator_steps"):
                operator_steps.extend(backend.operator_steps(m_spec))

    if model_loaded_status == "pass":
        if managed_models and not pending_models and not verified_any_ctx:
            model_loaded_detail = f"pending (managed): {', '.join(managed_models)}"
        elif pending_models or managed_models:
            parts: list[str] = []
            if managed_models:
                parts.append(f"pending (managed): {', '.join(managed_models)}")
            if pending_models:
                parts.append(f"pending operator load: {', '.join(pending_models)}")
            model_loaded_detail = "; ".join(parts)
    else:
        model_loaded_detail = "; ".join(detail_msgs)

    if not verified_any_ctx and managed_models and model_loaded_status == "pass":
        ctx_status = "pass"
        ctx_detail = "skipped (enforced after managed prepare/verify)"

    checks.append(
        {
            "name": "endpoint_up",
            "status": "pass" if endpoint_ok else "fail",
            "detail": "All model endpoints reachable" if endpoint_ok else "; ".join(detail_msgs),
        }
    )
    checks.append(
        {
            "name": "host_lock",
            "status": "pass" if host_lock_ok else "fail",
            "detail": "Serving host locks are available"
            if host_lock_ok
            else "; ".join(host_lock_details),
        }
    )
    checks.append(
        {
            "name": "model_loaded",
            "status": model_loaded_status,
            "detail": model_loaded_detail,
        }
    )
    checks.append(
        {
            "name": "engine_matches",
            "status": (
                "warn" if (spec.fairness.same_engine_required and len(engines) > 1) else "pass"
            ),
            "detail": f"Engines: {sorted(engines) or ['unknown']}",
        }
    )
    checks.append(
        {
            "name": "context_fits",
            "status": ctx_status if model_loaded_status != "fail" else "fail",
            "detail": ctx_detail if model_loaded_status != "fail" else "; ".join(detail_msgs),
        }
    )

    # Task estimate
    tasks_total = 0
    for lbl in selected_labels:
        if lbl not in spec.models:
            continue
        m_spec = load_model_spec(ctx.resolved_models_dir() / f"{spec.models[lbl]}.yaml")
        for mode in spec.thinking_modes:
            if mode == "on" and not m_spec.reasoning.supports_thinking:
                continue
            for s_name in selected_suites:
                opts = spec.suite_options.get(s_name, {})
                n_per_seed = int(opts.get("n_tasks", 2))
                if limit is not None:
                    n_per_seed = min(n_per_seed, limit)
                tasks_total += n_per_seed * len(seeds)

    ok = all(c["status"] != "fail" for c in checks)
    return {
        "ok": ok,
        "checked_at": datetime.now(UTC).isoformat(),
        "checks": checks,
        "operator_steps": operator_steps,
        "estimate": {
            "tasks_total": tasks_total,
            "estimated_minutes": round(tasks_total * 0.05, 1),
        },
    }


def list_runs(ctx: ServiceContext) -> list[dict[str, Any]]:
    """List all runs sorted by updated_at descending."""
    results_dir = ctx.resolved_results_dir()
    if not results_dir.exists():
        return []
    runs: list[dict[str, Any]] = []
    for state_path in results_dir.glob("*/runs/*/state.json"):
        try:
            runs.append(json.loads(state_path.read_text(encoding="utf-8")))
        except Exception:
            continue
    runs.sort(key=lambda r: str(r.get("updated_at", "")), reverse=True)
    return runs


def get_run(ctx: ServiceContext, run_id: str) -> dict[str, Any]:
    """Return run state, progress metrics, and current task (G09)."""
    run_dir = find_run_dir(ctx, run_id)
    if run_dir is None or not (run_dir / "state.json").exists():
        raise ServiceError(f"Run {run_id!r} not found", status_code=404)
    state_path = run_dir / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    if state.get("status") == "running" and not _is_external_lock_held(run_dir):
        state["status"] = "interrupted"
        state["updated_at"] = datetime.now(UTC).isoformat()
        state["current_task"] = None
        atomic_write_json(state_path, state)
        append_run_event(run_dir, "state", {"status": "interrupted", "reason": "run lock free"})
    tasks_done = int(state.get("tasks_done", 0))
    tasks_total = int(state.get("tasks_total", 0))
    elapsed_s = float(state.get("elapsed_s", 0.0))
    rate_per_s = tasks_done / elapsed_s if elapsed_s > 0 and tasks_done > 0 else 0.0
    remaining = max(0, tasks_total - tasks_done)
    eta_s = round(remaining / rate_per_s, 1) if rate_per_s > 0 else None
    tasks_per_hour = round(rate_per_s * 3600.0, 1) if rate_per_s > 0 else 0.0

    state.setdefault("progress", {})
    state.setdefault("sub_state", None)
    state.setdefault("prompt", None)
    state["eta_s"] = eta_s
    state["tasks_per_hour"] = tasks_per_hour
    state["live"] = state.get("status") in {"queued", "preflight", "running"}
    return dict(state)


def create_run(
    ctx: ServiceContext,
    worker: RunWorkerManager,
    *,
    study: str,
    models: list[str] | None = None,
    suites: list[str] | None = None,
    limit: int | None = None,
    seed_set: Literal["public", "private"] = "public",
    run_id: str | None = None,
) -> dict[str, Any]:
    """Preflight and launch a background run (G07, G08, B2)."""
    study_dir = _resolve_study_dir(ctx.resolved_studies_dir(), study, field="study")
    if not (study_dir / "study.yaml").exists():
        raise ServiceError(f"Study {study!r} not found", status_code=404)

    try:
        rid = validate_run_id(run_id) if run_id is not None else generate_run_id("core")
    except ValueError as exc:
        raise ServiceError(str(exc), status_code=422) from exc

    try:
        run_dir = resolve_contained_path(ctx.resolved_results_dir(), f"{study_dir.name}/runs/{rid}")
    except PathContainmentError as exc:
        raise ServiceError("Invalid run path", status_code=403) from exc

    raw_dir = ctx.resolved_results_dir() / study_dir.name / "raw" / rid
    if run_dir.exists() or raw_dir.exists():
        raise ServiceError(f"Run {rid!r} already exists; resume it instead", status_code=409)

    # Reserve the run directory before probing so concurrent creates cannot both win.
    try:
        run_dir.mkdir(parents=True, exist_ok=False)
    except FileExistsError as exc:
        raise ServiceError(
            f"Run {rid!r} already exists; resume it instead", status_code=409
        ) from exc

    # Persist preflight state while running G07 preflight (S15)
    lock_path = run_dir / "run.lock"
    probe_lock = RunLock(lock_path)
    try:
        probe_lock.acquire()
        probe_lock.release()
    except RunLockError as exc:
        raise ServiceError(str(exc), status_code=409) from exc

    atomic_write_json(
        run_dir / "state.json",
        {
            "study": study_dir.name,
            "run_id": rid,
            "status": "preflight",
            "sub_state": None,
            "prompt": None,
            "seed_set": seed_set,
            "tasks_done": 0,
            "tasks_total": 0,
            "elapsed_s": 0.0,
            "progress": {},
            "errors": {},
            "skipped_modes": [],
            "current_task": None,
            "updated_at": datetime.now(UTC).isoformat(),
        },
    )
    append_run_event(run_dir, "state", {"status": "preflight"})

    pf = preflight_run(
        ctx,
        study=study_dir.name,
        models=models,
        suites=suites,
        limit=limit,
        seed_set=seed_set,
    )
    if not pf["ok"]:
        atomic_write_json(
            run_dir / "state.json",
            {
                "study": study_dir.name,
                "run_id": rid,
                "status": "failed",
                "sub_state": None,
                "prompt": None,
                "seed_set": seed_set,
                "tasks_done": 0,
                "tasks_total": 0,
                "elapsed_s": 0.0,
                "progress": {},
                "errors": {},
                "skipped_modes": [],
                "current_task": None,
                "error": "Preflight failed",
                "updated_at": datetime.now(UTC).isoformat(),
            },
        )
        raise ServiceError("Preflight failed", status_code=409, detail=pf)

    run_config_doc = {
        "study": study_dir.name,
        "models": models,
        "suites": suites,
        "limit": limit,
        "seed_set": seed_set,
    }
    atomic_write_json(run_dir / "config.json", run_config_doc)
    atomic_write_json(
        run_dir / "state.json",
        {
            "study": study_dir.name,
            "run_id": rid,
            "status": "queued",
            "sub_state": None,
            "prompt": None,
            "seed_set": seed_set,
            "tasks_done": 0,
            "tasks_total": pf["estimate"]["tasks_total"],
            "elapsed_s": 0.0,
            "progress": {},
            "errors": {},
            "skipped_modes": [],
            "current_task": None,
            "updated_at": datetime.now(UTC).isoformat(),
        },
    )
    append_run_event(run_dir, "state", {"status": "queued"})

    cfg = RunConfig(
        study_dir=study_dir,
        models_dir=ctx.resolved_models_dir(),
        results_dir=ctx.resolved_results_dir(),
        run_id=rid,
        model_labels=models,
        suites=suites,
        limit=limit,
        seed_set=seed_set,
    )
    try:
        worker.start_run(ctx, cfg)
    except (RunLockError, RuntimeError) as exc:
        raise ServiceError(str(exc), status_code=409) from exc
    return get_run(ctx, rid)


def _is_external_lock_held(run_dir: Path) -> bool:
    lock_path = run_dir / "run.lock"
    if not lock_path.exists():
        return False
    probe = RunLock(lock_path)
    try:
        probe.acquire()
        probe.release()
        return False
    except RunLockError:
        return True


def pause_run(ctx: ServiceContext, worker: RunWorkerManager, run_id: str) -> dict[str, Any]:
    """Request cooperative pause of a running or queued run (local worker or external process)."""
    run_dir = find_run_dir(ctx, run_id)
    if run_dir is None:
        raise ServiceError(f"Run {run_id!r} not found", status_code=404)

    signaled = worker.request_pause(run_id)
    if signaled:
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            current = get_run(ctx, run_id)
            if current.get("status") != "queued":
                return current
            if not worker.is_active(run_id):
                break
            time.sleep(0.01)

    if not signaled and _is_external_lock_held(run_dir):
        # S1: signal external CLI/UI process via control.json instead of racing on state.json
        atomic_write_json(run_dir / "control.json", {"action": "pause"})
        return get_run(ctx, run_id)

    state_path = run_dir / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    if state.get("status") in {"done", "cancelled"}:
        if signaled:
            return get_run(ctx, run_id)
        raise ServiceError(f"Cannot pause run in status {state.get('status')}", status_code=409)
    if not signaled or state.get("status") == "queued":
        state["status"] = "paused"
        state["updated_at"] = datetime.now(UTC).isoformat()
        atomic_write_json(state_path, state)
        append_run_event(run_dir, "state", {"status": "paused"})
    return get_run(ctx, run_id)


def resume_run(
    ctx: ServiceContext,
    worker: RunWorkerManager,
    run_id: str,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Resume a paused or interrupted run (drift check runs inside execute_run)."""
    run_dir = find_run_dir(ctx, run_id)
    if run_dir is None:
        raise ServiceError(f"Run {run_id!r} not found", status_code=404)
    state = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
    if state.get("status") in {"done", "cancelled"}:
        raise ServiceError(f"Run {run_id!r} is already {state.get('status')}", status_code=409)
    if worker.is_active(run_id) or _is_external_lock_held(run_dir):
        raise ServiceError(f"Run {run_id!r} is already running", status_code=409)

    cfg_path = run_dir / "config.json"
    saved_cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
    study = str(saved_cfg.get("study") or state.get("study"))
    models = saved_cfg.get("models")
    suites = saved_cfg.get("suites")
    limit = saved_cfg.get("limit")
    seed_set = saved_cfg.get("seed_set", "public")

    # D1 / F-04: synchronous drift pre-check scoped ONLY to the next uncompleted model
    prior_fps = state.get("model_fingerprints") or {}
    if prior_fps and not force:
        study_spec = load_study_spec(
            ctx.resolved_studies_dir() / study,
            models_dir=ctx.resolved_models_dir(),
        )
        labels = models or list(study_spec.models.keys())
        progress = state.get("progress") or {}
        prompt = state.get("prompt") or {}

        next_model_id: str | None = None
        if prompt.get("model_id"):
            next_model_id = str(prompt["model_id"])
        else:
            for lbl in labels:
                lbl_prog = progress.get(lbl) or {}
                has_remaining = any(
                    int(cell.get("done", 0)) < int(cell.get("total", 0))
                    for mode_map in lbl_prog.values()
                    if isinstance(mode_map, dict)
                    for cell in mode_map.values()
                    if isinstance(cell, dict)
                )
                if has_remaining or not lbl_prog:
                    next_model_id = study_spec.models[lbl]
                    break

        if next_model_id and next_model_id in prior_fps:
            prev_fp = prior_fps[next_model_id]
            m_spec = load_model_spec(ctx.resolved_models_dir() / f"{next_model_id}.yaml")
            backend = get_backend(m_spec.serving.backend)
            managed_fn = getattr(backend, "managed", lambda _model: False)
            if not bool(managed_fn(m_spec)):
                try:
                    info = backend.verify(m_spec)
                except BackendError as exc:
                    raise ServiceError(
                        f"Resume verification failed: {exc}", status_code=409
                    ) from exc
                current_fp = {
                    "server_model_key": info.model_key,
                    "engine": info.engine,
                    "engine_version": info.engine_version,
                    "artifact_sha256": info.fingerprint_sha256 or m_spec.artifact.sha256 or "",
                    "loaded_ctx": info.loaded_ctx,
                }
                drifts = [
                    f"{k}: {prev_fp.get(k)!r} -> {current_fp.get(k)!r}"
                    for k in (
                        "server_model_key",
                        "engine",
                        "engine_version",
                        "artifact_sha256",
                        "loaded_ctx",
                    )
                    if prev_fp.get(k) != current_fp.get(k)
                ]
                if drifts:
                    raise ServiceError(
                        f"Fingerprint drift for {m_spec.id!r} ({'; '.join(drifts)}); "
                        "pass force=true to resume",
                        status_code=409,
                    )

    cfg = RunConfig(
        study_dir=ctx.resolved_studies_dir() / study,
        models_dir=ctx.resolved_models_dir(),
        results_dir=ctx.resolved_results_dir(),
        run_id=run_id,
        model_labels=models,
        suites=suites,
        limit=limit,
        seed_set=seed_set,
        force_resume=force,
    )
    state["status"] = "queued"
    state.pop("error", None)
    state["updated_at"] = datetime.now(UTC).isoformat()
    atomic_write_json(run_dir / "state.json", state)
    append_run_event(run_dir, "state", {"status": "queued"})
    worker.start_run(ctx, cfg)
    return get_run(ctx, run_id)


def cancel_run(ctx: ServiceContext, worker: RunWorkerManager, run_id: str) -> dict[str, Any]:
    """Cancel a run (local worker or external process via control.json)."""
    run_dir = find_run_dir(ctx, run_id)
    if run_dir is None:
        raise ServiceError(f"Run {run_id!r} not found", status_code=404)
    signaled = worker.request_cancel(run_id)
    if not signaled and _is_external_lock_held(run_dir):
        atomic_write_json(run_dir / "control.json", {"action": "cancel"})
        return get_run(ctx, run_id)
    if not signaled:
        state_path = run_dir / "state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if state.get("status") == "done":
            raise ServiceError("Cannot cancel a completed run", status_code=409)
        state["status"] = "cancelled"
        state["current_task"] = None
        state["updated_at"] = datetime.now(UTC).isoformat()
        atomic_write_json(state_path, state)
        append_run_event(run_dir, "state", {"status": "cancelled"})
    return get_run(ctx, run_id)


def continue_operator(
    ctx: ServiceContext,
    worker: RunWorkerManager,
    run_id: str,
    prompt_id: str,
) -> dict[str, Any]:
    """Re-verify host after operator prompt (409 on mismatch, 200 resumes without force) (B3)."""
    run_dir = find_run_dir(ctx, run_id)
    if run_dir is None:
        raise ServiceError(f"Run {run_id!r} not found", status_code=404)
    state_path = run_dir / "state.json"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    if state.get("status") not in {"paused", "waiting_operator", "interrupted"} or (
        state.get("sub_state") != "waiting_operator" and state.get("status") != "waiting_operator"
    ):
        raise ServiceError(
            f"Run {run_id!r} is not waiting for operator (status={state.get('status')})",
            status_code=409,
        )

    prompt = state.get("prompt") or {}
    if prompt.get("prompt_id") != prompt_id:
        raise ServiceError(f"Operator prompt {prompt_id!r} not found", status_code=404)

    model_id = str(prompt.get("model_id", ""))
    if not model_id:
        raise ServiceError("Operator prompt missing model_id", status_code=409)
    m_spec = load_model_spec(ctx.resolved_models_dir() / f"{model_id}.yaml")
    backend = get_backend(m_spec.serving.backend)
    try:
        info = backend.verify(m_spec)
    except BackendError as exc:
        append_run_event(
            run_dir,
            "host_check",
            {"prompt_id": prompt_id, "status": "fail", "detail": str(exc)},
        )
        raise ServiceError(f"Operator host check failed: {exc}", status_code=409) from exc

    append_run_event(
        run_dir,
        "host_check",
        {
            "prompt_id": prompt_id,
            "status": "ok",
            "model_key": info.model_key,
            "loaded_ctx": info.loaded_ctx,
        },
    )
    return resume_run(ctx, worker, run_id, force=False)


def get_run_events(ctx: ServiceContext, run_id: str, after_id: int = 0) -> list[dict[str, Any]]:
    """Return persisted SSE events with `id > after_id`."""
    run_dir = find_run_dir(ctx, run_id)
    if run_dir is None:
        raise ServiceError(f"Run {run_id!r} not found", status_code=404)
    return read_run_events(run_dir, after_id=after_id)
