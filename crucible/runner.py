"""Core evaluation runner with single-writer locking, atomic writes, and crash recovery."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import signal
import subprocess
import time
import uuid
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from crucible import __version__ as crucible_version
from crucible import backends as _backends  # noqa: F401 - register built-in backends
from crucible import smoke_suite as _smoke_suite  # noqa: F401 - register _smoke_math
from crucible.backends.base import Backend, BackendError, LoadedInfo
from crucible.client import OpenAIClient, build_sampling_dict
from crucible.config import load_model_spec, load_study_spec
from crucible.registry import get_backend, get_suite, load_plugins
from crucible.schema import Grade, ModelSpec, Result, StudySpec, Task
from crucible.security import hash_private_seed

RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class DriftError(RuntimeError):
    """Raised when model/engine fingerprint drifts on resume without force=True."""


def validate_run_id(run_id: str) -> str:
    """Validate run_id against safe path-free identifier regex."""
    if not run_id or not RUN_ID_RE.match(run_id):
        raise ValueError(
            f"Invalid run_id {run_id!r}: must match ^[A-Za-z0-9][A-Za-z0-9._-]{{0,127}}$"
        )
    return run_id


class RunLockError(RuntimeError):
    """Raised when a run_id is already locked by another active writer."""


class HostLock:
    """Non-blocking host lock preventing two runs from sharing one serving host."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = RunLock(path)

    def acquire(self) -> None:
        try:
            self._lock.acquire()
        except RunLockError as exc:
            raise RunLockError(f"Host lock already held at {self.path}") from exc

    def release(self) -> None:
        self._lock.release()


def host_lock_path(results_dir: Path, endpoint: str) -> Path:
    """Return the stable lock path for an endpoint netloc or configured GPU lock."""
    configured = os.environ.get("CRUCIBLE_GPU_LOCK", "").strip()
    if configured:
        return Path(configured)
    from urllib.parse import urlparse

    netloc = urlparse(endpoint).netloc.lower()
    digest = hashlib.sha256(netloc.encode("utf-8")).hexdigest()[:24]
    return results_dir / ".host-locks" / f"{digest}.lock"


def reap_stale_backend_pid(run_dir: Path) -> None:
    """Terminate a child recorded by this harness when it survived a prior crash."""
    pid_path = run_dir / "backend.pid"
    if not pid_path.exists():
        return
    try:
        pid = int(pid_path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        pid_path.unlink(missing_ok=True)
        return
    try:
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().decode("utf-8", errors="replace")
    except OSError:
        pid_path.unlink(missing_ok=True)
        return
    if not any(token in cmdline for token in ("llama-server", "vllm")):
        pid_path.unlink(missing_ok=True)
        return
    with suppress(OSError):
        os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        if not Path(f"/proc/{pid}").exists():
            break
        time.sleep(0.05)
    if Path(f"/proc/{pid}").exists():
        with suppress(OSError):
            os.kill(pid, signal.SIGKILL)
    pid_path.unlink(missing_ok=True)


class RunLock:
    """Non-blocking exclusive fcntl.flock on ``run.lock``."""

    def __init__(self, lock_path: Path) -> None:
        self.lock_path = lock_path
        self._fd: int | None = None

    def acquire(self) -> None:
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(self.lock_path), os.O_CREAT | os.O_RDWR, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            holder = ""
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                holder = os.read(fd, 128).decode("utf-8", errors="replace").strip()
            except OSError:
                holder = ""
            os.close(fd)
            raise RunLockError(
                f"Run lock already held at {self.lock_path}"
                + (f" (pid={holder})" if holder else "")
            ) from exc
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, f"{os.getpid()}\n".encode())
        self._fd = fd

    def release(self) -> None:
        if self._fd is not None:
            try:
                fcntl.flock(self._fd, fcntl.LOCK_UN)
            finally:
                os.close(self._fd)
                self._fd = None

    def __enter__(self) -> RunLock:
        self.acquire()
        return self

    def __exit__(self, *args: Any) -> None:
        self.release()


def atomic_write_text(path: Path, text: str) -> None:
    """Atomically write text to ``path`` via sibling temp file + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(tmp_path, path)


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Atomically write binary data to ``path``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    tmp_path.write_bytes(data)
    os.replace(tmp_path, path)


def atomic_write_json(path: Path, data: Any) -> None:
    """Atomically write JSON to ``path``."""
    atomic_write_text(path, json.dumps(data, indent=2, sort_keys=False) + "\n")


def append_jsonl_fsync(path: Path, line: str) -> None:
    """Append one complete JSONL line with flush() and os.fsync()."""
    path.parent.mkdir(parents=True, exist_ok=True)
    needs_leading_newline = False
    if path.exists() and path.stat().st_size > 0:
        with path.open("rb") as rfh:
            rfh.seek(-1, os.SEEK_END)
            needs_leading_newline = rfh.read(1) != b"\n"
    with path.open("a", encoding="utf-8") as fh:
        if needs_leading_newline:
            fh.write("\n")
        fh.write(line.rstrip("\n") + "\n")
        fh.flush()
        os.fsync(fh.fileno())


TaskKey = tuple[str, str, str, str, str, str, bool]


def result_task_key(result: Result, seed_index: dict[str, str] | None = None) -> TaskKey:
    """Return canonical deduplication/resume key for a Result record."""
    if seed_index and result.output_ref in seed_index:
        seed_key = seed_index[result.output_ref]
    elif result.seed_set == "private":
        raise ValueError(f"Cannot resolve private seed for output {result.output_ref!r}")
    else:
        seed_key = str(result.meta.get("seed_key", result.seed))
    return (
        result.study,
        result.suite,
        result.task_id,
        result.seed_set,
        seed_key,
        result.model_id,
        result.thinking,
    )


def recover_and_index_jsonl(
    jsonl_path: Path,
    study_results_dir: Path,
    *,
    seed_index: dict[str, str] | None = None,
    strict_private: bool = True,
) -> tuple[dict[TaskKey, Result], list[str]]:
    """Load valid Result lines, quarantine corrupt trailing line, check output_ref."""
    warnings: list[str] = []
    if not jsonl_path.exists():
        return {}, warnings

    raw_bytes = jsonl_path.read_bytes()
    if not raw_bytes:
        return {}, warnings

    lines = raw_bytes.splitlines(keepends=True)
    valid_records: dict[TaskKey, Result] = {}
    valid_byte_end = 0

    for idx, raw_line in enumerate(lines):
        stripped = raw_line.strip()
        if not stripped:
            valid_byte_end += len(raw_line)
            continue
        try:
            rec = Result.model_validate_json(stripped)
        except Exception as exc:
            if idx == len(lines) - 1:
                corrupt_path = jsonl_path.with_name(f"{jsonl_path.name}.corrupt")
                ts = datetime.now(UTC).isoformat()
                with corrupt_path.open("a", encoding="utf-8") as cfh:
                    cfh.write(f"# quarantined at {ts} offset={valid_byte_end} error={exc}\n")
                    cfh.write(raw_line.decode("utf-8", errors="replace").rstrip("\n") + "\n")
                with jsonl_path.open("r+b") as jfh:
                    jfh.truncate(valid_byte_end)
                    jfh.flush()
                    os.fsync(jfh.fileno())
                warnings.append(
                    f"Quarantined corrupt trailing JSONL line at byte {valid_byte_end} "
                    f"to {corrupt_path.name}"
                )
                break
            warnings.append(f"Skipping invalid JSONL line {idx + 1}: {exc}")
            valid_byte_end += len(raw_line)
            continue

        valid_byte_end += len(raw_line)
        output_file = study_results_dir / rec.output_ref
        if not output_file.exists():
            warnings.append(
                f"Missing output_ref {rec.output_ref} for {rec.task_id}; will re-execute"
            )
            continue
        try:
            key = result_task_key(rec, seed_index=seed_index)
        except ValueError:
            if strict_private:
                raise
            key = (
                rec.study,
                rec.suite,
                rec.task_id,
                rec.seed_set,
                rec.output_ref,
                rec.model_id,
                rec.thinking,
            )
        valid_records[key] = rec

    return valid_records, warnings


def parse_private_seeds(study: StudySpec) -> list[int]:
    """Read private seeds from the configured environment variable."""
    env_name = study.seeds.private_env
    if not env_name:
        raise ValueError(f"Study {study.name!r} does not define seeds.private_env")
    raw = os.environ.get(env_name, "").strip()
    if not raw:
        raise ValueError(
            f"Private seed env var {env_name!r} is not set or empty for study {study.name!r}"
        )
    parts = [p.strip() for p in raw.replace(",", " ").split() if p.strip()]
    seeds: list[int] = []
    for idx, part in enumerate(parts, start=1):
        try:
            seeds.append(int(part))
        except ValueError as exc:
            raise ValueError(f"{env_name}: entry #{idx} is not an integer") from exc
    return seeds


def generate_run_id(tag: str = "run") -> str:
    """Generate a filesystem-safe UTC run_id."""
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H-%M-%SZ")
    return f"{stamp}_{tag}"


@dataclass
class RunConfig:
    """Parameters controlling a single Crucible evaluation run."""

    study_dir: Path
    models_dir: Path = Path("models")
    results_dir: Path = Path("results")
    run_id: str | None = None
    model_labels: list[str] | None = None
    suites: list[str] | None = None
    limit: int | None = None
    seed_set: Literal["public", "private"] = "public"
    verify_every: int = 25
    force_resume: bool = False
    client_retry_delays: tuple[float, ...] = (1.0, 2.0, 4.0)


@dataclass
class RunSummary:
    """Final summary returned by `execute_run`."""

    study: str
    run_id: str
    status: Literal["done", "paused", "cancelled", "failed"]
    tasks_done: int
    tasks_total: int
    errors_by_type: dict[str, int] = field(default_factory=dict)
    skipped_modes: list[dict[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    jsonl_path: Path = Path()


def _get_git_sha(cwd: Path | None = None) -> tuple[str, str | None]:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip(), None
    except Exception:
        pass
    return "", "git_sha unavailable (not a git checkout)"


def _build_env_dict(
    model: ModelSpec,
    backend: Backend,
    info: LoadedInfo,
    *,
    git_sha: str = "",
) -> dict[str, Any]:
    b_env = backend.env_info()
    return {
        "host": model.serving.endpoint,
        "gpu": info.gpu_info or "unknown",
        "backend": b_env.get("backend", model.serving.backend),
        "backend_version": info.backend_version or b_env.get("backend_version", ""),
        "engine": info.engine or b_env.get("engine", model.serving.engine),
        "engine_version": info.engine_version or b_env.get("engine_version", ""),
        "loaded_ctx": info.loaded_ctx,
        "artifact_sha256": info.fingerprint_sha256 or model.artifact.sha256 or "",
        "template_sha": str(model.tags.get("template_sha256", "")),
        "remote": info.remote,
        "crucible_version": crucible_version,
        "git_sha": git_sha,
        "offload_layers": info.offload_layers,
    }


def _is_remote_or_verify_only(backend: Backend, model: ModelSpec) -> bool:
    managed_fn = getattr(backend, "managed", None)
    if callable(managed_fn):
        return not bool(managed_fn(model))
    is_remote_fn = getattr(backend, "is_remote", None)
    if callable(is_remote_fn):
        return bool(is_remote_fn(model))
    return model.serving.backend in {"openai_compat", "ollama"}


def _build_progress_matrix(
    plan_items: list[tuple[str, ModelSpec, bool, str, Task, int, str, str]],
    existing_index: dict[TaskKey, Result],
    study_name: str,
    seed_set: str,
) -> dict[str, dict[str, dict[str, dict[str, int]]]]:
    matrix: dict[str, dict[str, dict[str, dict[str, int]]]] = {}
    for lbl, model, thinking, suite_name, task, _raw_seed, seed_key, _tags in plan_items:
        mode = "on" if thinking else "off"
        cell = (
            matrix.setdefault(lbl, {})
            .setdefault(mode, {})
            .setdefault(suite_name, {"done": 0, "total": 0, "errors": 0})
        )
        cell["total"] += 1
        t_key: TaskKey = (
            study_name,
            suite_name,
            task.task_id,
            seed_set,
            seed_key,
            model.id,
            thinking,
        )
        rec = existing_index.get(t_key)
        if rec is not None:
            cell["done"] += 1
            if rec.error is not None:
                cell["errors"] += 1
    return matrix


def _check_control_file(control_path: Path) -> str | None:
    if not control_path.exists():
        return None
    try:
        data = json.loads(control_path.read_text(encoding="utf-8"))
        action = data.get("action")
        control_path.unlink(missing_ok=True)
        if action in {"pause", "cancel"}:
            return str(action)
    except Exception:
        pass
    return None


def execute_run(
    cfg: RunConfig,
    *,
    should_pause: Callable[[], bool] | None = None,
    should_cancel: Callable[[], bool] | None = None,
    on_event: Callable[[str, dict[str, Any]], None] | None = None,
    backend_factory: Callable[[ModelSpec], Backend] | None = None,
) -> RunSummary:
    """Execute or resume a Crucible run with atomic persistence and locking."""
    load_plugins(cfg.models_dir.parent)
    study = load_study_spec(cfg.study_dir, models_dir=cfg.models_dir)
    run_id = validate_run_id(cfg.run_id) if cfg.run_id is not None else generate_run_id("core")

    study_results_dir = cfg.results_dir / study.name
    raw_dir = study_results_dir / "raw" / run_id
    outputs_dir = study_results_dir / "outputs" / run_id
    run_dir = study_results_dir / "runs" / run_id
    jsonl_path = raw_dir / "results.jsonl"
    state_path = run_dir / "state.json"
    seed_index_path = run_dir / "seed_index.json"
    control_path = run_dir / "control.json"
    lock_path = run_dir / "run.lock"

    config_path = run_dir / "config.json"
    requested_scope = {
        "models": cfg.model_labels,
        "suites": cfg.suites,
        "limit": cfg.limit,
        "seed_set": cfg.seed_set,
    }
    saved_scope: dict[str, Any] | None = None
    if config_path.exists():
        try:
            saved_doc = json.loads(config_path.read_text(encoding="utf-8"))
            saved_scope = {
                "models": saved_doc.get("models"),
                "suites": saved_doc.get("suites"),
                "limit": saved_doc.get("limit"),
                "seed_set": saved_doc.get("seed_set", "public"),
            }
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Invalid saved run config: {config_path}") from exc
    if saved_scope is not None:
        conflicts = [
            key
            for key, value in requested_scope.items()
            if value is not None and value != saved_scope.get(key)
        ]
        if conflicts and not cfg.force_resume:
            raise ValueError(f"Run scope conflicts with saved config: {', '.join(conflicts)}")
        if not conflicts or not cfg.force_resume:
            cfg.model_labels = saved_scope["models"]
            cfg.suites = saved_scope["suites"]
            cfg.limit = saved_scope["limit"]
            cfg.seed_set = saved_scope["seed_set"]
    prior_state_before_lock: dict[str, Any] = {}
    if state_path.exists():
        try:
            prior_state_before_lock = json.loads(state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            prior_state_before_lock = {}
    if prior_state_before_lock.get("status") == "cancelled" and not cfg.force_resume:
        raise ValueError(
            f"Run {run_id!r} is already {prior_state_before_lock.get('status')}; "
            "use force to override"
        )
    if (
        prior_state_before_lock.get("status") == "done"
        and not cfg.force_resume
        and int(prior_state_before_lock.get("tasks_done", 0))
        >= int(prior_state_before_lock.get("tasks_total", 0))
    ):
        return RunSummary(
            study=study.name,
            run_id=run_id,
            status="done",
            tasks_done=int(prior_state_before_lock.get("tasks_done", 0)),
            tasks_total=int(prior_state_before_lock.get("tasks_total", 0)),
            jsonl_path=jsonl_path,
        )

    git_sha, git_warn = _get_git_sha(cfg.models_dir.parent)

    selected_labels = cfg.model_labels or list(study.models.keys())
    for lbl in selected_labels:
        if lbl not in study.models:
            raise ValueError(f"Unknown model label {lbl!r} in study {study.name!r}")

    selected_suites = cfg.suites or list(study.suites)
    for s_name in selected_suites:
        if s_name not in study.suites:
            raise ValueError(f"Suite {s_name!r} is not configured in study {study.name!r}")

    if cfg.seed_set == "private":
        raw_seeds = parse_private_seeds(study)
        # Validate HMAC key up front before any model work
        hash_private_seed(study.name, raw_seeds[0])
    else:
        raw_seeds = list(study.seeds.public)

    models_by_label: dict[str, ModelSpec] = {
        lbl: load_model_spec(cfg.models_dir / f"{study.models[lbl]}.yaml")
        for lbl in selected_labels
    }

    # Build deterministic execution plan ordered model -> suite -> task
    skipped_modes: list[dict[str, str]] = []
    plan_items: list[tuple[str, ModelSpec, bool, str, Task, int, str, str]] = []

    for lbl in selected_labels:
        model = models_by_label[lbl]
        for mode in study.thinking_modes:
            thinking = mode == "on"
            if thinking and not model.reasoning.supports_thinking:
                skipped_modes.append(
                    {
                        "model_label": lbl,
                        "model_id": model.id,
                        "mode": mode,
                        "reason": "supports_thinking=false",
                    }
                )
                continue
            for suite_name in selected_suites:
                suite = get_suite(suite_name)
                options = dict(study.suite_options.get(suite_name, {}))
                n_default = int(options.get("n_tasks", 2))
                for raw_seed in raw_seeds:
                    tasks = suite.generate(raw_seed, n_default, options)
                    if cfg.limit is not None:
                        tasks = tasks[: cfg.limit]
                    if cfg.seed_set == "private":
                        seed_key, seed_display = hash_private_seed(study.name, raw_seed)
                        seed_file_tag = seed_key[:12]
                    else:
                        seed_key = str(raw_seed)
                        seed_display = str(raw_seed)
                        seed_file_tag = str(raw_seed)
                    for task in tasks:
                        plan_items.append(
                            (
                                lbl,
                                model,
                                thinking,
                                suite_name,
                                task,
                                raw_seed,
                                seed_key,
                                f"{seed_display}|{seed_file_tag}",
                            )
                        )

    tasks_total = len(plan_items)
    planned_keys: set[TaskKey] = {
        (
            study.name,
            suite_name,
            task.task_id,
            cfg.seed_set,
            seed_key,
            model.id,
            thinking,
        )
        for _lbl, model, thinking, suite_name, task, _raw_seed, seed_key, _tags in plan_items
    }
    client = OpenAIClient(retry_delays=cfg.client_retry_delays)
    errors_by_type: dict[str, int] = {}

    with RunLock(lock_path):
        reap_stale_backend_pid(run_dir)
        host_locks: list[HostLock] = []
        try:
            lock_paths = {
                host_lock_path(cfg.results_dir, m.serving.endpoint)
                for m in models_by_label.values()
            }
            for path in sorted(lock_paths):
                lock = HostLock(path)
                lock.acquire()
                host_locks.append(lock)
        except Exception:
            for lock in reversed(host_locks):
                lock.release()
            raise

        def _release_host_locks() -> None:
            while host_locks:
                host_locks.pop().release()

        atomic_write_json(
            config_path,
            {
                "study": study.name,
                "models": selected_labels if cfg.model_labels is not None else None,
                "suites": selected_suites if cfg.suites is not None else None,
                "limit": cfg.limit,
                "seed_set": cfg.seed_set,
            },
        )
        seed_index: dict[str, str] = {}
        if seed_index_path.exists():
            try:
                loaded_idx = json.loads(seed_index_path.read_text(encoding="utf-8"))
                if isinstance(loaded_idx, dict):
                    seed_index = {str(k): str(v) for k, v in loaded_idx.items()}
            except Exception:
                seed_index = {}

        if cfg.seed_set == "private":
            for (
                _lbl,
                model,
                thinking,
                _suite_name,
                task,
                _raw_seed,
                seed_key,
                seed_tags,
            ) in plan_items:
                _, seed_file_tag = seed_tags.split("|", 1)
                t_flag = "t1" if thinking else "t0"
                filename = f"{task.task_id}__{model.id}__{t_flag}__s{seed_file_tag}.json"
                seed_index[f"outputs/{run_id}/{filename}"] = seed_key
        existing_index, recovery_warnings = recover_and_index_jsonl(
            jsonl_path, study_results_dir, seed_index=seed_index
        )
        if git_warn:
            recovery_warnings.append(git_warn)

        prior_state: dict[str, Any] = {}
        if state_path.exists():
            try:
                prior_state = json.loads(state_path.read_text(encoding="utf-8"))
            except Exception:
                prior_state = {}
        model_fingerprints: dict[str, dict[str, Any]] = dict(
            prior_state.get("model_fingerprints") or {}
        )

        for rec in existing_index.values():
            if rec.error:
                errors_by_type[rec.error] = errors_by_type.get(rec.error, 0) + 1

        tasks_done = sum(1 for key in existing_index if key in planned_keys)
        started_at = time.monotonic()

        def _emit(event_type: str, data: dict[str, Any]) -> None:
            if on_event is not None:
                on_event(event_type, data)

        def _persist_state(
            status: str,
            current_task: dict[str, Any] | None = None,
            env_fp: dict[str, Any] | None = None,
            sub_state: str | None = None,
            prompt: dict[str, Any] | None = None,
            error: str | None = None,
        ) -> None:
            elapsed = max(0.0, time.monotonic() - started_at)
            progress = _build_progress_matrix(plan_items, existing_index, study.name, cfg.seed_set)
            state_payload: dict[str, Any] = {
                "study": study.name,
                "run_id": run_id,
                "status": status,
                "sub_state": sub_state,
                "prompt": prompt,
                "pid": os.getpid(),
                "seed_set": cfg.seed_set,
                "tasks_done": tasks_done,
                "tasks_total": tasks_total,
                "elapsed_s": round(elapsed, 3),
                "progress": progress,
                "errors": errors_by_type,
                "skipped_modes": skipped_modes,
                "current_task": current_task,
                "env_fingerprint": env_fp or {},
                "model_fingerprints": model_fingerprints,
                "updated_at": datetime.now(UTC).isoformat(),
            }
            if error is not None:
                state_payload["error"] = error
            atomic_write_json(state_path, state_payload)

        if should_cancel and should_cancel():
            _persist_state("cancelled")
            _emit(
                "state",
                {"status": "cancelled", "tasks_done": tasks_done, "tasks_total": tasks_total},
            )
            _release_host_locks()
            return RunSummary(
                study=study.name,
                run_id=run_id,
                status="cancelled",
                tasks_done=tasks_done,
                tasks_total=tasks_total,
                errors_by_type=errors_by_type,
                skipped_modes=skipped_modes,
                warnings=recovery_warnings,
                jsonl_path=jsonl_path,
            )

        if should_pause and should_pause():
            _persist_state("paused")
            _emit(
                "state", {"status": "paused", "tasks_done": tasks_done, "tasks_total": tasks_total}
            )
            _release_host_locks()
            return RunSummary(
                study=study.name,
                run_id=run_id,
                status="paused",
                tasks_done=tasks_done,
                tasks_total=tasks_total,
                errors_by_type=errors_by_type,
                skipped_modes=skipped_modes,
                warnings=recovery_warnings,
                jsonl_path=jsonl_path,
            )

        _persist_state("running")
        _emit("state", {"status": "running", "tasks_done": tasks_done, "tasks_total": tasks_total})

        active_model_id: str | None = None
        active_backend: Backend | None = None
        prepared_model: ModelSpec | None = None
        active_info: LoadedInfo | None = None
        tasks_since_verify = 0
        final_status: Literal["done", "paused", "cancelled", "failed"] = "done"
        final_sub_state: str | None = None
        final_prompt: dict[str, Any] | None = None

        try:
            for (
                lbl,
                model,
                thinking,
                suite_name,
                task,
                raw_seed,
                seed_key,
                seed_tags,
            ) in plan_items:
                ctrl_action = _check_control_file(control_path)
                if ctrl_action == "cancel" or (should_cancel and should_cancel()):
                    final_status = "cancelled"
                    break
                if ctrl_action == "pause" or (should_pause and should_pause()):
                    final_status = "paused"
                    break

                seed_display_raw, seed_file_tag = seed_tags.split("|", 1)
                seed_value: int | str = (
                    seed_display_raw if cfg.seed_set == "private" else int(seed_display_raw)
                )

                t_key: TaskKey = (
                    study.name,
                    suite_name,
                    task.task_id,
                    cfg.seed_set,
                    seed_key,
                    model.id,
                    thinking,
                )
                if t_key in existing_index:
                    continue

                if active_model_id != model.id:
                    if active_backend is not None and prepared_model is not None:
                        active_backend.teardown(prepared_model)
                        (run_dir / "backend.pid").unlink(missing_ok=True)
                        prepared_model = None
                    active_backend = (
                        backend_factory(model)
                        if backend_factory is not None
                        else get_backend(model.serving.backend)
                    )
                    active_backend._pid_path = run_dir / "backend.pid"  # type: ignore[union-attr]
                    prepared_model = model
                    active_backend.prepare(model)
                    proc = getattr(active_backend, "_proc", None)
                    if proc is not None and getattr(proc, "pid", None):
                        atomic_write_text(run_dir / "backend.pid", f"{proc.pid}\n")
                    try:
                        active_info = active_backend.verify(model)
                    except BackendError as exc:
                        if _is_remote_or_verify_only(active_backend, model):
                            steps_fn = getattr(active_backend, "operator_steps", None)
                            steps = (
                                steps_fn(model)
                                if callable(steps_fn)
                                else [
                                    f"Load {model.serving.server_model_key!r} at "
                                    f"{model.serving.endpoint} "
                                    f"(ctx_len={model.serving.ctx_len})."
                                ]
                            )
                            prompt_id = f"op-{uuid.uuid4().hex[:8]}"
                            final_status = "paused"
                            final_sub_state = "waiting_operator"
                            final_prompt = {
                                "prompt_id": prompt_id,
                                "model_label": lbl,
                                "model_id": model.id,
                                "server_model_key": model.serving.server_model_key,
                                "host": model.serving.endpoint,
                                "ctx_len": model.serving.ctx_len,
                                "reason": str(exc),
                                "steps": steps,
                            }
                            _emit("operator_prompt", final_prompt)
                            break
                        raise

                    # S2: per-model drift check on resume
                    current_fp = {
                        "server_model_key": active_info.model_key,
                        "engine": active_info.engine,
                        "engine_version": active_info.engine_version,
                        "artifact_sha256": active_info.fingerprint_sha256
                        or model.artifact.sha256
                        or "",
                        "loaded_ctx": active_info.loaded_ctx,
                    }
                    prev_fp = model_fingerprints.get(model.id)
                    if prev_fp and not cfg.force_resume:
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
                            raise DriftError(
                                f"Fingerprint drift for {model.id!r}: {'; '.join(drifts)}. "
                                "Pass --force / force=true to resume anyway."
                            )
                    model_fingerprints[model.id] = current_fp
                    active_model_id = model.id
                    tasks_since_verify = 0
                elif (
                    cfg.verify_every > 0
                    and tasks_since_verify >= cfg.verify_every
                    and active_backend is not None
                ):
                    try:
                        active_info = active_backend.verify(model)
                    except BackendError as exc:
                        if _is_remote_or_verify_only(active_backend, model):
                            steps_fn = getattr(active_backend, "operator_steps", None)
                            steps = (
                                steps_fn(model)
                                if callable(steps_fn)
                                else [
                                    f"Load {model.serving.server_model_key!r} at "
                                    f"{model.serving.endpoint} "
                                    f"(ctx_len={model.serving.ctx_len})."
                                ]
                            )
                            prompt_id = f"op-{uuid.uuid4().hex[:8]}"
                            final_status = "paused"
                            final_sub_state = "waiting_operator"
                            final_prompt = {
                                "prompt_id": prompt_id,
                                "model_label": lbl,
                                "model_id": model.id,
                                "server_model_key": model.serving.server_model_key,
                                "host": model.serving.endpoint,
                                "ctx_len": model.serving.ctx_len,
                                "reason": str(exc),
                                "steps": steps,
                            }
                            _emit("operator_prompt", final_prompt)
                            break
                        raise
                    tasks_since_verify = 0

                assert active_backend is not None and active_info is not None

                current_info = {
                    "model_label": lbl,
                    "model_id": model.id,
                    "suite": suite_name,
                    "task_id": task.task_id,
                    "seed": seed_value,
                    "thinking": thinking,
                }
                _persist_state("running", current_task=current_info)
                _emit("current_task", current_info)

                suite = get_suite(suite_name)
                msg_payload = suite.build_messages(task)
                messages = list(msg_payload.get("messages", []))
                tools = msg_payload.get("tools")
                response_format = msg_payload.get("response_format")
                tool_executor = getattr(suite, "tool_executor", lambda _task: None)(task)
                max_turns = int(msg_payload.get("max_turns", 8))

                sampling_sent = build_sampling_dict(model, thinking=thinking, seed=raw_seed)
                raw_expected = task.meta.get("expected_prompt_tokens")
                expected_prompt_tokens = int(raw_expected) if raw_expected is not None else None
                if callable(tool_executor):
                    completion = client.chat_loop(
                        model,
                        messages,
                        tools or [],
                        tool_executor,
                        max_turns=max_turns,
                        thinking=thinking,
                        seed=raw_seed,
                        response_format=response_format,
                        loaded_ctx=active_info.loaded_ctx,
                        expected_prompt_tokens=expected_prompt_tokens,
                    )
                else:
                    completion = client.complete(
                        model,
                        messages,
                        thinking=thinking,
                        seed=raw_seed,
                        tools=tools,
                        response_format=response_format,
                        loaded_ctx=active_info.loaded_ctx,
                        expected_prompt_tokens=expected_prompt_tokens,
                    )
                if cfg.seed_set == "private":
                    sampling_sent["seed"] = seed_value

                effective_error = completion.error
                if completion.error is not None:
                    grade = Grade(
                        score=0.0,
                        passed=False,
                        reason=f"error: {completion.error}",
                        rules=[],
                        detail={},
                    )
                    errors_by_type[completion.error] = errors_by_type.get(completion.error, 0) + 1
                else:
                    try:
                        grade = suite.grade(task, completion)
                    except Exception as exc:
                        effective_error = "parse_error"
                        grade = Grade(
                            score=0.0,
                            passed=False,
                            reason=f"grader exception: {type(exc).__name__}",
                            rules=[],
                            detail={"grader_exception": type(exc).__name__},
                        )
                        errors_by_type["parse_error"] = errors_by_type.get("parse_error", 0) + 1
                        _emit(
                            "warning",
                            {
                                "task_id": task.task_id,
                                "suite": suite_name,
                                "grader_exception": type(exc).__name__,
                            },
                        )

                # G26 / N3: canonical passed = (score == 1.0)
                canonical_passed = grade.score == 1.0
                if grade.passed != canonical_passed:
                    grade = grade.model_copy(update={"passed": canonical_passed})

                # Step 1: atomic output JSON write
                t_flag = "t1" if thinking else "t0"
                out_filename = f"{task.task_id}__{model.id}__{t_flag}__s{seed_file_tag}.json"
                rel_output_ref = f"outputs/{run_id}/{out_filename}"
                out_path = outputs_dir / out_filename
                output_doc = {
                    "task_id": task.task_id,
                    "suite": suite_name,
                    "model_id": model.id,
                    "thinking": thinking,
                    "seed_set": cfg.seed_set,
                    "seed": seed_value,
                    "messages": completion.messages,
                    "reasoning": completion.reasoning,
                    "reasoning_source": completion.reasoning_source,
                    "final_answer": completion.text,
                    "tool_calls": completion.tool_calls,
                    "tool_trace": (
                        (completion.raw_response or {}).get("tool_trace", [])
                        if callable(tool_executor)
                        else []
                    ),
                    "grade": grade.model_dump(),
                    "detail": grade.detail,
                    "error": completion.error,
                }
                atomic_write_json(out_path, output_doc)

                # Step 2: append JSONL + fsync (keep private seed_key out of public Result.meta)
                env_dict = _build_env_dict(model, active_backend, active_info, git_sha=git_sha)
                res_meta: dict[str, Any] = {}
                if task.bucket is not None:
                    res_meta["bucket"] = task.bucket
                if cfg.seed_set == "private":
                    seed_index[rel_output_ref] = seed_key
                    atomic_write_json(seed_index_path, seed_index)
                result = Result(
                    study=study.name,
                    run_id=run_id,
                    suite=suite_name,
                    task_id=task.task_id,
                    seed_set=cfg.seed_set,
                    seed=seed_value,
                    model_id=model.id,
                    model_label=lbl,
                    model_tags=dict(model.tags),
                    thinking=thinking,
                    sampling=sampling_sent,
                    score=grade.score,
                    passed=canonical_passed,
                    error=effective_error,
                    prompt_tokens=completion.prompt_tokens,
                    completion_tokens=completion.completion_tokens,
                    reasoning_tokens=completion.reasoning_tokens,
                    ttft_s=completion.ttft_s,
                    latency_s=completion.latency_s,
                    tok_per_s=completion.tok_per_s,
                    server_stats=completion.server_stats,
                    output_ref=rel_output_ref,
                    env=env_dict,
                    meta=res_meta,
                    content_masked=(cfg.seed_set == "private"),
                )
                append_jsonl_fsync(jsonl_path, result.model_dump_json())
                existing_index[t_key] = result
                tasks_done = sum(1 for key in existing_index if key in planned_keys)
                tasks_since_verify += 1

                # Step 3: atomic state.json update
                _persist_state("running", current_task=current_info, env_fp=env_dict)
                _emit(
                    "task_result",
                    {
                        "task_id": task.task_id,
                        "suite": suite_name,
                        "model_label": lbl,
                        "model_id": model.id,
                        "thinking": thinking,
                        "seed": seed_value,
                        "score": grade.score,
                        "passed": grade.passed,
                        "error": completion.error,
                        "tok_per_s": completion.tok_per_s,
                    },
                )
                _emit(
                    "progress",
                    {"tasks_done": tasks_done, "tasks_total": tasks_total},
                )
        except KeyboardInterrupt:
            _persist_state("interrupted", error="interrupted by signal")
            _emit(
                "state",
                {
                    "status": "interrupted",
                    "error": "interrupted by signal",
                    "tasks_done": tasks_done,
                    "tasks_total": tasks_total,
                },
            )
            raise
        except Exception as exc:
            final_status = "failed"
            _persist_state("failed", error=str(exc))
            _emit(
                "state",
                {
                    "status": "failed",
                    "error": str(exc),
                    "tasks_done": tasks_done,
                    "tasks_total": tasks_total,
                },
            )
            raise
        finally:
            if active_backend is not None and prepared_model is not None:
                with suppress(Exception):
                    active_backend.teardown(prepared_model)
                (run_dir / "backend.pid").unlink(missing_ok=True)
            _release_host_locks()

        _persist_state(
            final_status,
            current_task=None,
            sub_state=final_sub_state,
            prompt=final_prompt,
        )
        _emit(
            "state",
            {
                "status": final_status,
                "sub_state": final_sub_state,
                "tasks_done": tasks_done,
                "tasks_total": tasks_total,
            },
        )

        return RunSummary(
            study=study.name,
            run_id=run_id,
            status=final_status,
            tasks_done=tasks_done,
            tasks_total=tasks_total,
            errors_by_type=errors_by_type,
            skipped_modes=skipped_modes,
            warnings=recovery_warnings,
            jsonl_path=jsonl_path,
        )
