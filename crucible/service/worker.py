"""Persistent background run worker and SSE event log manager."""

from __future__ import annotations

import fcntl
import json
import os
import signal
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from crucible.runner import (
    RunConfig,
    RunLock,
    RunLockError,
    atomic_write_json,
    execute_run,
    validate_run_id,
)
from crucible.service import ServiceContext

_EVENT_LOCKS_GUARD = threading.Lock()
_EVENT_LOCKS: dict[Path, threading.Lock] = {}
_LAST_EVENT_IDS: dict[Path, int] = {}


def _get_event_lock(events_path: Path) -> threading.Lock:
    resolved = events_path.resolve()
    with _EVENT_LOCKS_GUARD:
        lock = _EVENT_LOCKS.get(resolved)
        if lock is None:
            lock = threading.Lock()
            _EVENT_LOCKS[resolved] = lock
        return lock


def _is_pid_alive(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def find_run_dir(ctx: ServiceContext, run_id: str) -> Path | None:
    """Locate `results/<study>/runs/<run_id>` using validated direct path lookup."""
    try:
        validate_run_id(run_id)
    except ValueError:
        return None
    results_dir = ctx.resolved_results_dir()
    if not results_dir.exists():
        return None
    for study_dir in results_dir.iterdir():
        if not study_dir.is_dir():
            continue
        candidate = study_dir / "runs" / run_id
        if candidate.is_dir():
            return candidate
    return None


def _read_last_event_id(events_path: Path) -> int:
    if not events_path.exists():
        return 0
    size = events_path.stat().st_size
    if size == 0:
        return 0
    # Seek near the end for O(1) tail read while holding flock
    with events_path.open("rb") as fh:
        offset = max(0, size - 8192)
        fh.seek(offset)
        tail = fh.read().decode("utf-8", errors="replace")
    lines = [ln for ln in tail.splitlines() if ln.strip()]
    if offset > 0 and lines:
        lines = lines[1:]  # drop partial first line from mid-line seek
    for line in reversed(lines):
        try:
            ev = json.loads(line)
            return int(ev.get("id", 0))
        except Exception:
            continue
    # Fallback if tail had no parseable line
    last_id = 0
    for line in events_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            ev = json.loads(line)
            last_id = max(last_id, int(ev.get("id", 0)))
        except Exception:
            last_id += 1
    return last_id


def append_run_event(run_dir: Path, event_type: str, data: dict[str, Any]) -> dict[str, Any]:
    """Append a monotonically numbered event to `events.jsonl` safely across threads/processes."""
    events_path = run_dir / "events.jsonl"
    events_path.parent.mkdir(parents=True, exist_ok=True)
    lock_file = run_dir / "events.jsonl.lock"
    t_lock = _get_event_lock(events_path)

    with t_lock:
        lfd = os.open(str(lock_file), os.O_CREAT | os.O_RDWR, 0o644)
        try:
            fcntl.flock(lfd, fcntl.LOCK_EX)
            resolved = events_path.resolve()
            last_id = _read_last_event_id(events_path)
            next_id = last_id + 1
            record = {
                "id": next_id,
                "event": event_type,
                "data": data,
                "ts": datetime.now(UTC).isoformat(),
            }
            with events_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record) + "\n")
                fh.flush()
                os.fsync(fh.fileno())
            _LAST_EVENT_IDS[resolved] = next_id
            return record
        finally:
            fcntl.flock(lfd, fcntl.LOCK_UN)
            os.close(lfd)


def read_run_events(run_dir: Path, after_id: int = 0) -> list[dict[str, Any]]:
    """Read all persisted events with `id > after_id` for Last-Event-ID replay."""
    events_path = run_dir / "events.jsonl"
    if not events_path.exists():
        return []
    out: list[dict[str, Any]] = []
    for line in events_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            ev = json.loads(line)
            if int(ev.get("id", 0)) > after_id:
                out.append(ev)
        except Exception:
            continue
    return out


class _RunControl:
    def __init__(self) -> None:
        self.pause_requested = threading.Event()
        self.cancel_requested = threading.Event()
        self.operator_gate = threading.Event()
        self.operator_gate.set()
        self.thread: threading.Thread | None = None


class RunWorkerManager:
    """Manages active background run threads and startup recovery."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._controls: dict[str, _RunControl] = {}
        if threading.current_thread() is threading.main_thread():
            signal.signal(signal.SIGTERM, self._on_sigterm)

    def _on_sigterm(self, _signum: int, _frame: Any) -> None:
        with self._lock:
            for ctrl in self._controls.values():
                ctrl.cancel_requested.set()
                ctrl.operator_gate.set()

    def recover_runs(self, ctx: ServiceContext) -> list[str]:
        """Mark stale `running` / `preflight` / `queued` runs as `interrupted`."""
        results_dir = ctx.resolved_results_dir()
        if not results_dir.exists():
            return []
        recovered: list[str] = []
        for state_path in results_dir.glob("*/runs/*/state.json"):
            try:
                state = json.loads(state_path.read_text(encoding="utf-8"))
            except Exception:
                continue
            status = state.get("status")
            run_id = str(state.get("run_id", state_path.parent.name))
            if status in {"running", "preflight", "queued"}:
                is_active = False
                with self._lock:
                    ctrl = self._controls.get(run_id)
                    if ctrl is not None and ctrl.thread is not None and ctrl.thread.is_alive():
                        is_active = True
                lock_free = True
                try:
                    probe = RunLock(state_path.parent / "run.lock")
                    probe.acquire()
                    probe.release()
                except RunLockError:
                    lock_free = False
                if not is_active and lock_free:
                    state["status"] = "interrupted"
                    state["current_task"] = None
                    state["updated_at"] = datetime.now(UTC).isoformat()
                    atomic_write_json(state_path, state)
                    append_run_event(
                        state_path.parent,
                        "state",
                        {"status": "interrupted", "reason": "worker_restart"},
                    )
                    recovered.append(run_id)
        return recovered

    def start_run(self, ctx: ServiceContext, cfg: RunConfig) -> None:
        assert cfg.run_id is not None
        run_id = validate_run_id(cfg.run_id)
        with self._lock:
            existing = self._controls.get(run_id)
            if existing is not None and existing.thread is not None and existing.thread.is_alive():
                raise RuntimeError(f"Run {run_id!r} is already running in worker")
            ctrl = _RunControl()
            self._controls[run_id] = ctrl

            def _target() -> None:
                study_name = cfg.study_dir.name
                run_dir = cfg.results_dir / study_name / "runs" / run_id
                state_path = run_dir / "state.json"

                def _on_event(ev_type: str, data: dict[str, Any]) -> None:
                    append_run_event(run_dir, ev_type, data)

                try:
                    execute_run(
                        cfg,
                        should_pause=ctrl.pause_requested.is_set,
                        should_cancel=ctrl.cancel_requested.is_set,
                        on_event=_on_event,
                    )
                except RunLockError as exc:
                    error = str(exc)
                    append_run_event(run_dir, "error", {"message": error})
                    if not error.startswith("Host lock"):
                        append_run_event(run_dir, "warning", {"message": error})
                        return
                    if state_path.exists():
                        try:
                            cur = json.loads(state_path.read_text(encoding="utf-8"))
                        except Exception:
                            cur = {"study": study_name, "run_id": run_id}
                        cur["status"] = "failed"
                        cur["error"] = error
                        cur["current_task"] = None
                        cur["updated_at"] = datetime.now(UTC).isoformat()
                        atomic_write_json(state_path, cur)
                        append_run_event(run_dir, "state", {"status": "failed", "error": error})
                except Exception as exc:
                    append_run_event(run_dir, "error", {"message": str(exc)})
                    if state_path.exists():
                        try:
                            cur = json.loads(state_path.read_text(encoding="utf-8"))
                        except Exception:
                            cur = {"study": study_name, "run_id": run_id}
                        if cur.get("status") not in {"done", "cancelled", "failed"}:
                            cur["status"] = "failed"
                            cur["error"] = str(exc)
                            cur["current_task"] = None
                            cur["updated_at"] = datetime.now(UTC).isoformat()
                            atomic_write_json(state_path, cur)
                            append_run_event(
                                run_dir, "state", {"status": "failed", "error": str(exc)}
                            )

            thread = threading.Thread(target=_target, name=f"crucible-run-{run_id}", daemon=True)
            ctrl.thread = thread
            thread.start()

    def request_pause(self, run_id: str) -> bool:
        with self._lock:
            ctrl = self._controls.get(run_id)
            if ctrl is not None and ctrl.thread is not None and ctrl.thread.is_alive():
                ctrl.pause_requested.set()
                return True
            return False

    def request_cancel(self, run_id: str) -> bool:
        with self._lock:
            ctrl = self._controls.get(run_id)
            if ctrl is not None and ctrl.thread is not None and ctrl.thread.is_alive():
                ctrl.cancel_requested.set()
                ctrl.operator_gate.set()
                return True
            return False

    def wait_for_run(self, run_id: str, timeout: float = 10.0) -> None:
        with self._lock:
            ctrl = self._controls.get(run_id)
        if ctrl is not None and ctrl.thread is not None:
            ctrl.thread.join(timeout=timeout)

    def is_active(self, run_id: str) -> bool:
        with self._lock:
            ctrl = self._controls.get(run_id)
            return ctrl is not None and ctrl.thread is not None and ctrl.thread.is_alive()
