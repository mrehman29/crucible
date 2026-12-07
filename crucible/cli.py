"""Typer CLI for Crucible, delegating all business logic to `crucible/service/`."""

from __future__ import annotations

import json
import signal
from pathlib import Path
from typing import Any, Literal

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from crucible.api.app import create_app
from crucible.backends.base import BackendError
from crucible.config import load_model_spec
from crucible.mock_backend import MockBackendConfig, create_mock_app
from crucible.registry import get_backend
from crucible.runner import DriftError, RunConfig, RunLockError, execute_run, generate_run_id
from crucible.service import ServiceContext, ServiceError
from crucible.service import analysis as svc_analysis
from crucible.service import models as svc_models
from crucible.service import reports as svc_reports
from crucible.service import results as svc_results
from crucible.service import studies as svc_studies
from crucible.service.worker import append_run_event

app = typer.Typer(name="crucible", help="Reproducible, contamination-resistant LLM eval harness.")
models_app = typer.Typer(help="Manage and check model specifications.")
study_app = typer.Typer(help="Create and validate studies.")
app.add_typer(models_app, name="models")
app.add_typer(study_app, name="study")

console = Console()


def _ctx(root: Path | None = None) -> ServiceContext:
    return ServiceContext(root_dir=root or Path.cwd())


def _study_name_from_arg(study_arg: str) -> str:
    p = Path(study_arg)
    if p.name == "study.yaml":
        return p.parent.name
    return p.name


@models_app.command("list")
def models_list() -> None:
    """List all registered model YAML specs."""
    items = svc_models.list_models(_ctx())
    table = Table(title="Crucible Models")
    table.add_column("ID")
    table.add_column("Display Name")
    table.add_column("Backend")
    table.add_column("Ctx")
    table.add_column("Thinking")
    for item in items:
        if "error" in item:
            table.add_row(item["id"], f"[red]{item['error']}[/red]", "-", "-", "-")
        else:
            srv = item["serving"]
            rsn = item["reasoning"]
            table.add_row(
                item["id"],
                item["display_name"],
                srv["backend"],
                str(srv["ctx_len"]),
                str(rsn["supports_thinking"]),
            )
    console.print(table)


@models_app.command("show")
def models_show(model_id: str) -> None:
    """Show model spec YAML and usage."""
    try:
        data = svc_models.get_model(_ctx(), model_id)
    except ServiceError as exc:
        console.print(f"[red]{exc.message}[/red]")
        raise typer.Exit(code=1) from exc
    console.print(data["yaml"])


@models_app.command("check")
def models_check(model_id: str) -> None:
    """Validate YAML, ping endpoint, check loaded model, context, and thinking toggle."""
    try:
        res = svc_models.check_model(_ctx(), model_id)
    except ServiceError as exc:
        console.print(f"[red]{exc.message}[/red]")
        raise typer.Exit(code=1) from exc

    for chk in res["checks"]:
        status = chk["status"]
        color = "green" if status == "pass" else ("yellow" if status == "warn" else "red")
        console.print(f"[{color}]{status.upper()}[/{color}] {chk['name']}: {chk['detail']}")

    if not res["passed"]:
        raise typer.Exit(code=1)


@study_app.command("new")
def study_new(
    name: str,
    from_study: str = typer.Option("_template", "--from", help="Template study to copy"),
) -> None:
    """Create a new study directory from `studies/_template`."""
    try:
        svc_studies.create_study(_ctx(), name, from_study=from_study)
    except ServiceError as exc:
        console.print(f"[red]{exc.message}[/red]")
        raise typer.Exit(code=1) from exc
    console.print(f"Created studies/{name}/study.yaml")


@study_app.command("validate")
def study_validate(study: str) -> None:
    """Validate a study configuration (`studies/<name>` or `<name>`)."""
    name = _study_name_from_arg(study)
    try:
        res = svc_studies.validate_study(_ctx(), name)
    except ServiceError as exc:
        console.print(f"[red]{exc.message}[/red]")
        raise typer.Exit(code=1) from exc

    for warn in res.get("warnings", []):
        console.print(f"[yellow]WARN[/yellow] {warn['path']} [{warn['code']}]: {warn['message']}")
    for err in res.get("errors", []):
        console.print(f"[red]ERR[/red] {err['path']} [{err['code']}]: {err['message']}")

    if not res["valid"]:
        raise typer.Exit(code=1)
    console.print(f"[green]Study {name!r} is valid.[/green]")


@app.command("serve")
def serve_model(model_id: str) -> None:
    """Prepare/serve a model via its configured backend."""
    ctx = _ctx()
    path = ctx.resolved_models_dir() / f"{model_id}.yaml"
    if not path.exists():
        console.print(f"[red]Model {model_id!r} not found at {path}[/red]")
        raise typer.Exit(code=1)
    spec = load_model_spec(path)
    backend = get_backend(spec.serving.backend)
    backend.prepare(spec)
    info = backend.verify(spec)
    console.print(f"Serving {info.model_key} (ctx={info.loaded_ctx}, remote={info.remote})")


@app.command("run")
def run_study(
    study: str = typer.Option(..., "--study", help="Study path or name (e.g. studies/_ci_smoke)"),
    models: str | None = typer.Option(None, "--models", help="Comma-separated model labels"),
    suite: str | None = typer.Option(None, "--suite", help="Single suite name to run"),
    limit: int | None = typer.Option(None, "--limit", help="Max tasks per seed"),
    seed_set: Literal["public", "private"] = typer.Option("public", "--seed-set"),
    run_id: str | None = typer.Option(None, "--run-id"),
    resume: str | None = typer.Option(None, "--resume", help="Existing run_id to resume"),
    force: bool = typer.Option(False, "--force", help="Force resume even on fingerprint drift"),
) -> None:
    """Execute or resume a study evaluation run."""
    ctx = _ctx()
    study_name = _study_name_from_arg(study)
    study_dir = ctx.resolved_studies_dir() / study_name
    effective_run_id = resume or run_id or generate_run_id("core")
    model_labels = [m.strip() for m in models.split(",") if m.strip()] if models else None
    suites_list = [suite] if suite else None
    run_dir = ctx.resolved_results_dir() / study_name / "runs" / effective_run_id

    cfg = RunConfig(
        study_dir=study_dir,
        models_dir=ctx.resolved_models_dir(),
        results_dir=ctx.resolved_results_dir(),
        run_id=effective_run_id,
        model_labels=model_labels,
        suites=suites_list,
        limit=limit,
        seed_set=seed_set,
        force_resume=force,
    )

    def _cli_on_event(ev_type: str, data: dict[str, Any]) -> None:
        append_run_event(run_dir, ev_type, data)

    previous_sigterm = signal.getsignal(signal.SIGTERM)

    def _on_sigterm(_signum: int, _frame: Any) -> None:
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _on_sigterm)
    try:
        try:
            summary = execute_run(cfg, on_event=_cli_on_event)
        except (RunLockError, DriftError, BackendError, ValueError, FileNotFoundError) as exc:
            console.print(f"[red]{exc}[/red]")
            raise typer.Exit(code=1) from exc
    finally:
        signal.signal(signal.SIGTERM, previous_sigterm)

    console.print(
        f"Run [bold]{summary.run_id}[/bold] finished with status={summary.status} "
        f"({summary.tasks_done}/{summary.tasks_total} tasks) -> {summary.jsonl_path}"
    )
    if summary.status == "failed":
        raise typer.Exit(code=1)


@app.command("validate")
def validate_results(path: Path) -> None:
    """Validate result JSONL records and output_ref files under `results/<study>/raw/<run_id>`."""
    try:
        res = svc_results.validate_run_results(path)
    except ServiceError as exc:
        console.print(f"[red]{exc.message}[/red]")
        raise typer.Exit(code=1) from exc

    for warn in res.get("warnings", []):
        console.print(f"[yellow]WARN[/yellow] {warn}")
    console.print(f"Validated {res['records']}/{res['lines']} record(s) (valid={res['valid']})")
    if not res["valid"]:
        raise typer.Exit(code=1)


@app.command("analyze")
def analyze_study(
    study: str = typer.Option(..., "--study", help="Study path or name"),
    run_id: str | None = typer.Option(None, "--run-id"),
    force: bool = typer.Option(False, "--force", help="Recompute even when cached inputs match"),
) -> None:
    """Run deterministic analysis on validated study results."""
    name = _study_name_from_arg(study)
    try:
        out = svc_analysis.get_analysis(_ctx(), name, run_id=run_id, force=force)
    except ServiceError as exc:
        console.print(f"[red]{exc.message}[/red]")
        raise typer.Exit(code=1) from exc
    console.print_json(json.dumps(out))


@app.command("report")
def report_study(
    study: str = typer.Option(..., "--study", help="Study path or name"),
    run_id: str | None = typer.Option(None, "--run-id"),
    template: str = typer.Option("summary", "--template"),
    ack_wording: bool = typer.Option(False, "--ack-wording"),
) -> None:
    """Generate a study report under `report/<study>/<run_id>/`."""
    name = _study_name_from_arg(study)
    try:
        out = svc_reports.generate_report(
            _ctx(), name, template=template, run_id=run_id, ack_wording=ack_wording
        )
    except ServiceError as exc:
        console.print(f"[red]{exc.message}[/red]")
        raise typer.Exit(code=1) from exc
    console.print(f"Generated report: {out['path']}")


@app.command("ui")
def start_ui(
    port: int = typer.Option(7860, "--port"),
    host: str = typer.Option("127.0.0.1", "--host"),
    allow_remote: bool = typer.Option(
        False, "--allow-remote", help="Allow binding to a non-loopback address"
    ),
) -> None:
    """Start the Crucible Service API & Console UI server."""
    if host not in {"127.0.0.1", "localhost", "::1"} and not allow_remote:
        console.print(
            f"[red]Refusing to bind non-loopback host {host!r} without --allow-remote[/red]"
        )
        raise typer.Exit(code=1)
    allowed = ["127.0.0.1", "localhost", "::1", "[::1]"]
    if host == "0.0.0.0":
        console.print(
            "[yellow]Warning: binding 0.0.0.0 disables host filtering; "
            "use a trusted network.[/yellow]"
        )
    if allow_remote and host != "0.0.0.0":
        allowed.append(host)
    fastapi_app = create_app(_ctx(), allowed_hosts=["*"] if host == "0.0.0.0" else allowed)
    uvicorn.run(fastapi_app, host=host, port=port)


@app.command("mock-server")
def start_mock_server(
    port: int = typer.Option(8091, "--port"),
    host: str = typer.Option("127.0.0.1", "--host"),
    model_id: str = typer.Option("mock-model-a", "--model-id"),
) -> None:
    """Start the standalone mock OpenAI-compatible backend server."""
    mock_app = create_mock_app(MockBackendConfig(model_id=model_id))
    uvicorn.run(mock_app, host=host, port=port)


def main() -> None:
    """CLI entrypoint."""
    app()


if __name__ == "__main__":
    main()
