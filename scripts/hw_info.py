"""Collect host hardware, OS, Python, and installed backend versions as JSON."""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
from typing import Any


def _run_cmd(cmd: list[str]) -> str | None:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=False)
        if proc.returncode == 0:
            return proc.stdout.strip()
    except Exception:
        pass
    return None


def _ram_gb() -> float | None:
    try:
        if hasattr(os, "sysconf") and "SC_PAGE_SIZE" in os.sysconf_names:
            pages = os.sysconf("SC_PHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            return round((pages * page_size) / (1024**3), 2)
    except Exception:
        pass
    return None


def _gpu_info() -> dict[str, Any]:
    if shutil.which("nvidia-smi"):
        out = _run_cmd(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,driver_version",
                "--format=csv,noheader",
            ]
        )
        if out:
            return {"vendor": "nvidia", "devices": [line.strip() for line in out.splitlines()]}
    if shutil.which("rocm-smi"):
        out = _run_cmd(["rocm-smi", "--showproductname"])
        if out:
            return {"vendor": "amd", "raw": out}
    if platform.system() == "Darwin":
        out = _run_cmd(["system_profiler", "SPDisplaysDataType"])
        if out:
            return {"vendor": "apple", "raw": out[:1000]}
    return {"vendor": "unknown"}


def _backend_versions() -> dict[str, str | None]:
    versions: dict[str, str | None] = {}
    for name, flag in (("lms", "--version"), ("llama-server", "--version"), ("vllm", "--version")):
        path = shutil.which(name)
        if path:
            versions[name] = _run_cmd([path, flag]) or "installed"
        else:
            versions[name] = None
    return versions


def collect_hw_info() -> dict[str, Any]:
    """Return hardware and software environment summary."""
    return {
        "os": platform.system(),
        "os_release": platform.release(),
        "arch": platform.machine(),
        "cpu_count": os.cpu_count(),
        "ram_gb": _ram_gb(),
        "python": sys.version.split()[0],
        "gpu": _gpu_info(),
        "backends": _backend_versions(),
    }


def main() -> int:
    print(json.dumps(collect_hw_info(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
