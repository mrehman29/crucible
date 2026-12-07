"""Environment, host discovery, env-var status, and GPU lock inspection."""

from __future__ import annotations

import fcntl
import os
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from crucible.config import load_hosts_config, load_model_spec, load_study_spec
from crucible.runner import host_lock_path
from crucible.schema import Result
from crucible.service import ServiceContext


def _collect_env_vars(ctx: ServiceContext) -> list[dict[str, Any]]:
    usage: dict[str, list[str]] = {}

    # Seed HMAC key
    usage.setdefault("CRUCIBLE_SEED_HMAC_KEY", [])

    models_dir = ctx.resolved_models_dir()
    if models_dir.exists():
        for path in sorted(models_dir.glob("*.yaml")):
            try:
                m = load_model_spec(path)
                if m.serving.api_key_env:
                    usage.setdefault(m.serving.api_key_env, []).append(f"model:{m.id}")
            except Exception:
                continue

    studies_dir = ctx.resolved_studies_dir()
    if studies_dir.exists():
        for s_dir in sorted(studies_dir.iterdir()):
            if not s_dir.is_dir() or s_dir.name == "_template":
                continue
            try:
                s = load_study_spec(s_dir, models_dir=models_dir, strict_suites=False)
                if s.seeds.private_env:
                    usage.setdefault(s.seeds.private_env, []).append(f"study:{s.name}")
            except Exception:
                continue

    out: list[dict[str, Any]] = []
    for name in sorted(usage):
        raw = os.environ.get(name, "")
        entry: dict[str, Any] = {
            "name": name,
            "is_set": bool(raw),
            "used_by": usage[name],
        }
        if name == "CRUCIBLE_PRIVATE_SEEDS" or any(u.startswith("study:") for u in usage[name]):
            count = len([p for p in raw.replace(",", " ").split() if p.strip()]) if raw else 0
            entry["count"] = count
        out.append(entry)
    return out


def _collect_engine_history(ctx: ServiceContext) -> dict[str, list[str]]:
    history: dict[str, set[str]] = {}
    results_dir = ctx.resolved_results_dir()
    if not results_dir.exists():
        return {}
    for jsonl in results_dir.glob("*/raw/*/results.jsonl"):
        try:
            for line in jsonl.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                rec = Result.model_validate_json(line)
                host = str(rec.env.get("host", "unknown"))
                eng = str(rec.env.get("engine", ""))
                ver = str(rec.env.get("engine_version", ""))
                label = f"{eng} {ver}".strip()
                if label:
                    history.setdefault(host, set()).add(label)
        except Exception:
            continue
    return {k: sorted(v) for k, v in history.items()}


def _probe_host(
    endpoint: str,
    *,
    api_key_env: str | None = None,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    url = f"{endpoint.rstrip('/')}/models"
    headers: dict[str, str] = {}
    if api_key_env:
        val = os.environ.get(api_key_env, "")
        if val:
            headers["Authorization"] = f"Bearer {val}"
    t0 = time.monotonic()
    try:
        with httpx.Client(timeout=5.0, transport=transport) as client:
            resp = client.get(url, headers=headers)
            latency_ms = round((time.monotonic() - t0) * 1000, 1)
            if resp.status_code < 400:
                data = resp.json()
                models = [
                    str(m.get("id", "")) for m in (data.get("data") or []) if isinstance(m, dict)
                ]
                return {"status": "up", "latency_ms": latency_ms, "models": models}
            return {
                "status": "error",
                "latency_ms": latency_ms,
                "models": [],
                "http_status": resp.status_code,
            }
    except httpx.HTTPError as exc:
        return {"status": "down", "latency_ms": None, "models": [], "error": str(exc)}


def probe_gpu_lock(ctx: ServiceContext) -> dict[str, bool]:
    """Probe `CRUCIBLE_GPU_LOCK` via non-blocking `fcntl.flock` (never exposes path)."""
    lock_path = ctx.resolved_gpu_lock_path()
    if lock_path is None:
        return {"configured": False, "locked": False}
    if not lock_path.exists():
        return {"configured": True, "locked": False}
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return {"configured": True, "locked": True}
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return {"configured": True, "locked": False}
    finally:
        os.close(fd)


def probe_host_lock(ctx: ServiceContext, endpoint: str) -> bool:
    """Return whether the exclusive serving-host lock is currently held."""
    lock_path = host_lock_path(ctx.resolved_results_dir(), endpoint)
    if not lock_path.exists():
        return False
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


def get_env_status(
    ctx: ServiceContext,
    *,
    probe: bool = False,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    """Return discovered hosts, env-var status (never values), and GPU lock state."""
    hosts_map: dict[str, dict[str, Any]] = {}
    for entry in load_hosts_config(ctx.resolved_hosts_file()):
        ep = str(entry.get("endpoint", "")).rstrip("/")
        if ep:
            hosts_map[ep] = {
                "name": entry.get("name", urlparse(ep).hostname or ep),
                "endpoint": ep,
                "backend": entry.get("backend", "openai_compat"),
                "remote": bool(entry.get("remote", True)),
                "api_key_env": entry.get("api_key_env"),
                "models": [],
                "status": "unknown",
                "latency_ms": None,
            }

    models_dir = ctx.resolved_models_dir()
    if models_dir.exists():
        for path in sorted(models_dir.glob("*.yaml")):
            try:
                m = load_model_spec(path)
                ep = m.serving.endpoint.rstrip("/")
                host_entry = hosts_map.setdefault(
                    ep,
                    {
                        "name": urlparse(ep).hostname or ep,
                        "endpoint": ep,
                        "backend": m.serving.backend,
                        "remote": urlparse(ep).hostname not in {"127.0.0.1", "localhost", "::1"},
                        "api_key_env": m.serving.api_key_env,
                        "models": [],
                        "status": "unknown",
                        "latency_ms": None,
                    },
                )
                host_entry.setdefault("configured_models", []).append(m.id)
            except Exception:
                continue

    history = _collect_engine_history(ctx)
    hosts_list: list[dict[str, Any]] = []
    for ep, info in hosts_map.items():
        if probe:
            probed = _probe_host(ep, api_key_env=info.get("api_key_env"), transport=transport)
            info["status"] = probed["status"]
            info["latency_ms"] = probed["latency_ms"]
            info["models"] = probed["models"]
        info["engine_history"] = history.get(ep, [])
        hosts_list.append(info)

    return {
        "hosts": hosts_list,
        "env_vars": _collect_env_vars(ctx),
        "gpu_lock": probe_gpu_lock(ctx),
    }
