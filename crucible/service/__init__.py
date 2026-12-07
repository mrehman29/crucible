"""Crucible service layer shared by CLI and FastAPI."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class ServiceError(Exception):
    """Base error raised by service-layer use cases with HTTP status hint."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        detail: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.detail = detail or {"detail": message}


@dataclass
class ServiceContext:
    """Workspace paths and runtime metadata injected into service functions."""

    root_dir: Path = field(default_factory=Path.cwd)
    models_dir: Path | None = None
    studies_dir: Path | None = None
    results_dir: Path | None = None
    reports_dir: Path | None = None
    hosts_file: Path | None = None
    gpu_lock_path: Path | None = None
    started_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def resolved_gpu_lock_path(self) -> Path | None:
        if self.gpu_lock_path is not None:
            return self.gpu_lock_path
        env_val = os.environ.get("CRUCIBLE_GPU_LOCK", "").strip()
        return Path(env_val) if env_val else None

    def resolved_models_dir(self) -> Path:
        return self.models_dir if self.models_dir is not None else self.root_dir / "models"

    def resolved_studies_dir(self) -> Path:
        return self.studies_dir if self.studies_dir is not None else self.root_dir / "studies"

    def resolved_results_dir(self) -> Path:
        return self.results_dir if self.results_dir is not None else self.root_dir / "results"

    def resolved_reports_dir(self) -> Path:
        return self.reports_dir if self.reports_dir is not None else self.root_dir / "report"

    def resolved_hosts_file(self) -> Path:
        return self.hosts_file if self.hosts_file is not None else self.root_dir / "hosts.yaml"
