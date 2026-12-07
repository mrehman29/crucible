"""Standalone standard-library host memory sampler."""

from __future__ import annotations

import argparse
import contextlib
import json
import platform
import signal
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any


def _run(argv: list[str]) -> tuple[int, str]:
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=10)
        return proc.returncode, proc.stdout
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def sample(runner: Callable[[list[str]], tuple[int, str]] = _run) -> dict[str, Any]:
    code, output = runner(
        [
            "nvidia-smi",
            "--query-gpu=index,memory.used,memory.total",
            "--format=csv,noheader,nounits",
        ]
    )
    gpu = []
    if code == 0:
        for line in output.splitlines():
            fields = [part.strip() for part in line.split(",")]
            if len(fields) >= 3:
                with contextlib.suppress(ValueError):
                    gpu.append(
                        {
                            "index": int(fields[0]),
                            "used_mb": float(fields[1]),
                            "total_mb": float(fields[2]),
                        }
                    )
    return {
        "kind": "sample",
        "t": time.time(),
        "gpu": gpu,
        "sys_used_mb": _system_memory(),
        "source": "nvidia-smi" if gpu else "unavailable",
    }


def _system_memory() -> float | None:
    try:
        values = {
            line.split(":", 1)[0]: int(line.split()[1])
            for line in Path("/proc/meminfo").read_text().splitlines()
            if ":" in line
        }
        return (values["MemTotal"] - values["MemAvailable"]) / 1024
    except (OSError, KeyError, ValueError):
        return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--ctx", type=int, required=True)
    parser.add_argument("--interval-ms", type=int, default=200)
    parser.add_argument("--duration", type=float, default=0)
    parser.add_argument("--gguf", type=Path)
    args = parser.parse_args()
    stop = False

    def handle(_signum: int, _frame: Any) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, handle)
    signal.signal(signal.SIGTERM, handle)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    started = time.time()
    samples = 0
    with args.out.open("w") as stream:
        header = {
            "kind": "header",
            "sampler_version": "1",
            "host": platform.node(),
            "platform": platform.platform(),
            "label": args.label,
            "ctx": args.ctx,
            "interval_ms": args.interval_ms,
            "gguf_size_bytes": args.gguf.stat().st_size
            if args.gguf and args.gguf.exists()
            else None,
            "started_at": started,
        }
        stream.write(json.dumps(header) + "\n")
        stream.flush()
        while not stop and (not args.duration or time.time() - started < args.duration):
            stream.write(json.dumps(sample()) + "\n")
            stream.flush()
            samples += 1
            time.sleep(args.interval_ms / 1000)
        stream.write(json.dumps({"kind": "footer", "n": samples, "ended_at": time.time()}) + "\n")
        stream.flush()


if __name__ == "__main__":
    main()
