"""Small sandbox abstraction used by local suite tests."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class SandboxResult:
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool = False
    infra_error: str | None = None


class TrustedLocal:
    def run(
        self,
        argv: list[str],
        *,
        work_dir: Path,
        ro_mounts: dict[Path, Path] | None = None,
        timeout_s: float = 60,
        cpu: int = 2,
        mem_mb: int = 1024,
    ) -> SandboxResult:
        try:
            command = list(argv)
            proc = subprocess.run(
                command, cwd=work_dir, capture_output=True, text=True, timeout=timeout_s
            )
        except subprocess.TimeoutExpired as exc:
            return SandboxResult(-1, str(exc.stdout or ""), str(exc.stderr or ""), True)
        return SandboxResult(proc.returncode, proc.stdout, proc.stderr)


class BwrapSandbox(TrustedLocal):
    """The production adapter is intentionally conservative when bwrap is absent."""

    @staticmethod
    def available() -> bool:
        try:
            proc = subprocess.run(
                [
                    "bwrap",
                    "--unshare-all",
                    "python3",
                    "-I",
                    "-c",
                    "import sys; assert sys.version_info >= (3, 11)",
                ],
                capture_output=True,
                timeout=5,
            )
            return proc.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def run(
        self,
        argv: list[str],
        *,
        work_dir: Path,
        ro_mounts: dict[Path, Path] | None = None,
        timeout_s: float = 60,
        cpu: int = 2,
        mem_mb: int = 1024,
    ) -> SandboxResult:
        command = [
            "bwrap",
            "--die-with-parent",
            "--unshare-all",
            "--unshare-net",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--tmpfs",
            "/tmp",
            "--bind",
            str(work_dir),
            "/workspace",
            "--chdir",
            "/workspace",
        ]
        for source, target in (ro_mounts or {}).items():
            command.extend(["--ro-bind", str(source), str(target)])
        command.extend(argv)
        return super().run(
            command,
            work_dir=work_dir,
            timeout_s=timeout_s,
            cpu=cpu,
            mem_mb=mem_mb,
        )


class DockerSandbox(TrustedLocal):
    image = "python:3.12-slim"

    def run(
        self,
        argv: list[str],
        *,
        work_dir: Path,
        ro_mounts: dict[Path, Path] | None = None,
        timeout_s: float = 60,
        cpu: int = 2,
        mem_mb: int = 1024,
    ) -> SandboxResult:
        command = [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--user",
            "65532:65532",
            "--memory",
            f"{mem_mb}m",
            "--cpus",
            str(cpu),
            "--tmpfs",
            "/tmp:rw,noexec,nosuid,size=64m",
            "--mount",
            f"type=bind,src={work_dir},dst=/workspace,rw",
            "-w",
            "/workspace",
            self.image,
        ]
        for source, target in (ro_mounts or {}).items():
            command[command.index(self.image) : command.index(self.image)] = [
                "--mount",
                f"type=bind,src={source},dst={target},readonly",
            ]
        command.extend(argv)
        return super().run(
            command,
            work_dir=work_dir,
            timeout_s=timeout_s,
            cpu=cpu,
            mem_mb=mem_mb,
        )


def preflight(kind: str = "auto") -> str:
    if kind == "bwrap" and not BwrapSandbox.available():
        raise RuntimeError("bwrap unavailable; install bwrap or choose docker")
    if kind == "auto":
        return "bwrap" if BwrapSandbox.available() else "docker"
    return kind
