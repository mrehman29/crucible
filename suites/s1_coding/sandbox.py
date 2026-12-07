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
        except OSError as exc:
            return SandboxResult(-1, "", str(exc), infra_error=f"launch failed: {exc}")
        return SandboxResult(proc.returncode, proc.stdout, proc.stderr)


class BwrapSandbox(TrustedLocal):
    """The production adapter is intentionally conservative when bwrap is absent."""

    @staticmethod
    def available() -> bool:
        command = ["bwrap", "--unshare-all"]
        for path in ("/usr", "/bin", "/lib", "/lib64", "/usr/local"):
            if Path(path).exists():
                command.extend(["--ro-bind", path, path])
        command.extend(
            [
                "python3",
                "-I",
                "-c",
                "import sys; assert sys.version_info >= (3, 11)",
            ]
        )
        try:
            proc = subprocess.run(
                command,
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
        command = ["bwrap", "--die-with-parent", "--unshare-all", "--unshare-net"]
        for path in ("/usr", "/bin", "/lib", "/lib64", "/usr/local"):
            if Path(path).exists():
                command.extend(["--ro-bind", path, path])
        command.extend(
            [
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
        )
        for source, target in (ro_mounts or {}).items():
            command.extend(["--ro-bind", str(source), str(target)])
        command.extend(argv)
        result = super().run(
            command,
            work_dir=work_dir,
            timeout_s=timeout_s,
            cpu=cpu,
            mem_mb=mem_mb,
        )
        if result.infra_error is None and (
            result.exit_code in {126, 127} or "bwrap: execvp " in result.stderr
        ):
            return SandboxResult(
                result.exit_code,
                result.stdout,
                result.stderr,
                result.timed_out,
                infra_error="bwrap failed to launch the requested command",
            )
        return result


class DockerSandbox(TrustedLocal):
    image = "python:3.12-slim"

    def __init__(self, image: str | None = None) -> None:
        if image:
            self.image = image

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
            f"type=bind,src={work_dir},dst=/workspace",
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
        result = super().run(
            command,
            work_dir=work_dir,
            timeout_s=timeout_s,
            cpu=cpu,
            mem_mb=mem_mb,
        )
        if result.infra_error is None and result.exit_code in {125, 126, 127}:
            return SandboxResult(
                result.exit_code,
                result.stdout,
                result.stderr,
                result.timed_out,
                infra_error=f"docker failed to launch: exit {result.exit_code}",
            )
        return result


def preflight(kind: str = "auto") -> str:
    if kind == "bwrap" and not BwrapSandbox.available():
        raise RuntimeError("bwrap unavailable; install bwrap or choose docker")
    if kind == "auto":
        return "bwrap" if BwrapSandbox.available() else "docker"
    return kind
