"""Results querying, output inspection, and JSONL validation use cases."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from crucible.runner import recover_and_index_jsonl, validate_run_id
from crucible.schema import Result
from crucible.security import PathContainmentError, resolve_contained_path
from crucible.service import ServiceContext, ServiceError
from crucible.service.studies import _resolve_study_dir


def _iter_all_results(
    ctx: ServiceContext,
    study: str | None = None,
    run_id: str | None = None,
) -> list[Result]:
    results_dir = ctx.resolved_results_dir()
    if study is not None:
        _resolve_study_dir(ctx.resolved_studies_dir(), study, field="study")
    if run_id is not None:
        try:
            validate_run_id(run_id)
        except ValueError as exc:
            raise ServiceError(str(exc), status_code=422) from exc
    if not results_dir.exists():
        return []
    pattern = f"{study or '*'}/raw/{run_id or '*'}/results.jsonl"
    items: list[Result] = []
    for jsonl_path in sorted(results_dir.glob(pattern)):
        for line in jsonl_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                items.append(Result.model_validate_json(line))
            except Exception:
                continue
    return items


def query_results(
    ctx: ServiceContext,
    *,
    study: str | None = None,
    run_id: str | None = None,
    suite: str | None = None,
    model: str | None = None,
    thinking: bool | None = None,
    seed_set: str | None = None,
    tag_filters: dict[str, str] | None = None,
    passed: bool | None = None,
    error: str | None = None,
    bucket: str | None = None,
    cursor: int = 0,
    limit: int = 100,
) -> dict[str, Any]:
    """Query JSONL results with filters and cursor pagination (G18)."""
    all_items = _iter_all_results(ctx, study=study, run_id=run_id)
    filtered: list[dict[str, Any]] = []
    for rec in all_items:
        if suite is not None and rec.suite != suite:
            continue
        if model is not None and rec.model_id != model and rec.model_label != model:
            continue
        if thinking is not None and rec.thinking != thinking:
            continue
        if seed_set is not None and rec.seed_set != seed_set:
            continue
        if passed is not None and rec.passed != passed:
            continue
        if error is not None and rec.error != error:
            continue
        if bucket is not None and str(rec.meta.get("bucket", "")) != bucket:
            continue
        if tag_filters:
            mismatch = any(str(rec.model_tags.get(k, "")) != str(v) for k, v in tag_filters.items())
            if mismatch:
                continue
        dumped = rec.model_dump()
        if isinstance(dumped.get("meta"), dict):
            dumped["meta"].pop("seed_key", None)
        filtered.append(dumped)

    total = len(filtered)
    start = max(0, cursor)
    end = start + max(1, min(limit, 1000))
    page = filtered[start:end]
    next_cursor = end if end < total else None
    return {"items": page, "total": total, "next_cursor": next_cursor}


def get_output(ctx: ServiceContext, ref: str) -> dict[str, Any]:
    """Load an output JSON file with strict path containment and private-seed masking (G19, G23)."""
    results_dir = ctx.resolved_results_dir()
    if not results_dir.exists():
        raise ServiceError("Output not found", status_code=404)

    # First enforce containment on `ref` against `results_dir`
    try:
        candidate = resolve_contained_path(results_dir, ref)
    except PathContainmentError as exc:
        raise ServiceError("Invalid output reference", status_code=403) from exc

    results_root = results_dir.resolve()
    rel_parts = candidate.relative_to(results_root).parts

    if len(rel_parts) == 4 and rel_parts[1] == "outputs" and candidate.suffix == ".json":
        pass
    elif ref.startswith("outputs/"):
        # Support `outputs/<run_id>/<file>.json` by searching `<study>/outputs/<run_id>/<file>.json`
        matches = [p for p in results_dir.glob("*") if p.is_dir()]
        found: Path | None = None
        for study_dir in matches:
            try:
                sub = resolve_contained_path(study_dir, ref)
                sub_parts = sub.relative_to(study_dir.resolve()).parts
                if (
                    len(sub_parts) == 3
                    and sub_parts[0] == "outputs"
                    and sub.suffix == ".json"
                    and sub.exists()
                    and sub.is_file()
                ):
                    found = sub
                    break
            except PathContainmentError:
                continue
        if found is None:
            raise ServiceError("Output not found", status_code=404)
        candidate = found
    else:
        raise ServiceError("Invalid output reference", status_code=403)

    if not candidate.exists() or not candidate.is_file():
        raise ServiceError("Output not found", status_code=404)

    try:
        data = json.loads(candidate.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ServiceError("Corrupt output file", status_code=500) from exc

    if data.get("seed_set") == "private" or data.get("content_masked") is True:
        raise ServiceError(
            "Private seed output is masked",
            status_code=403,
            detail={"masked": True},
        )
    return dict(data)


def validate_run_results(raw_run_dir: Path) -> dict[str, Any]:
    """Validate every JSONL line and `output_ref` under `results/<study>/raw/<run_id>`."""
    jsonl_path = raw_run_dir / "results.jsonl" if raw_run_dir.is_dir() else raw_run_dir
    if not jsonl_path.exists():
        raise ServiceError(f"Results file not found: {jsonl_path}", status_code=404)
    study_results_dir = jsonl_path.parent.parent.parent
    seed_index: dict[str, str] | None = None
    run_dir = study_results_dir / "runs" / jsonl_path.parent.name
    seed_index_path = run_dir / "seed_index.json"
    if seed_index_path.exists():
        try:
            loaded = json.loads(seed_index_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                seed_index = {str(k): str(v) for k, v in loaded.items()}
        except (OSError, json.JSONDecodeError):
            seed_index = None
    index, warnings = recover_and_index_jsonl(
        jsonl_path,
        study_results_dir,
        seed_index=seed_index,
        strict_private=False,
    )
    lines = [ln for ln in jsonl_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    valid = len(index) == len(lines) and len(warnings) == 0
    return {
        "valid": valid,
        "records": len(index),
        "lines": len(lines),
        "warnings": warnings,
    }
