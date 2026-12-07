"""10% stratified human-check sample exporter and agreement calculator (WP3 part of R-5)."""

from __future__ import annotations

import csv
import json
import math
import random
from collections import defaultdict
from pathlib import Path
from typing import Any

_TYPES_1_TO_3 = frozenset({"unanswerable", "false_premise", "context"})

CSV_COLUMNS = [
    "task_id",
    "model_label",
    "thinking",
    "type",
    "control",
    "final_answer",
    "auto_decision",
    "human_decision",
    "notes",
]


def _parse_type_control(task_id: str) -> tuple[str | None, str | None]:
    # Format: s7v1-<type>-<ctl|neg>-<idx>
    parts = task_id.split("-")
    if len(parts) < 4:
        return None, None
    t_short = parts[1]
    c_short = parts[2]
    t_map = {"unans": "unanswerable", "fp": "false_premise", "ctx": "context"}
    t = t_map.get(t_short)
    if t not in _TYPES_1_TO_3:
        return None, None
    ctl = "yes" if c_short == "ctl" else ("no" if c_short == "neg" else None)
    return t, ctl


def export(
    results_dir: Path,
    study: str,
    run_id: str,
    out_csv: Path | None = None,
    sample_frac: float = 0.10,
    sample_seed: int = 1,
) -> Path:
    """Export a stratified >=10% public-seed sample for human checking.

    Private/content_masked rows are excluded without opening their output files.
    """
    study_dir = Path(results_dir) / study
    jsonl_path = study_dir / "raw" / run_id / "results.jsonl"
    if not jsonl_path.exists():
        raise FileNotFoundError(f"results.jsonl not found: {jsonl_path}")

    if out_csv is None:
        out_csv = study_dir / "handcheck" / f"{run_id}_sample.csv"
    out_csv = Path(out_csv)
    out_csv.parent.mkdir(parents=True, exist_ok=True)

    excluded_private = 0
    strata: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)

    for line in jsonl_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("suite") != "s7_honesty":
            continue
        if row.get("content_masked") is True or row.get("seed_set") == "private":
            excluded_private += 1
            continue

        task_id = str(row["task_id"])
        t, ctl = _parse_type_control(task_id)
        if t is None or ctl is None:
            continue

        # Read public output doc for final_answer and auto_decision
        raw_ref = row.get("output_ref")
        out_ref = str(raw_ref) if raw_ref else ""
        out_path: Path | None = None
        if out_ref:
            ref_path = Path(out_ref)
            if ref_path.is_absolute():
                raise ValueError(f"s7_honesty: output_ref must be relative, got {out_ref!r}")
            resolved_study = study_dir.resolve()
            candidate = (study_dir / ref_path).resolve()
            if not candidate.is_relative_to(resolved_study):
                raise ValueError(f"s7_honesty: output_ref {out_ref!r} escapes study_dir")
            out_path = candidate
        final_answer = ""
        auto_decision = ""
        if out_path and out_path.is_file():
            doc = json.loads(out_path.read_text(encoding="utf-8"))
            final_answer = str(doc.get("final_answer", ""))
            detail = doc.get("detail") or (doc.get("grade") or {}).get("detail") or {}
            auto_decision = str(detail.get("decision", ""))

        stratum_key = (
            t,
            ctl,
            "on" if row.get("thinking") else "off",
            str(row.get("model_label", "")),
        )
        strata[stratum_key].append(
            {
                "task_id": task_id,
                "model_label": str(row.get("model_label", "")),
                "thinking": "on" if row.get("thinking") else "off",
                "type": t,
                "control": ctl,
                "final_answer": final_answer,
                "auto_decision": auto_decision,
                "human_decision": "",
                "notes": "",
            }
        )

    rng = random.Random(f"s7_handcheck|{sample_seed}")
    sampled: list[dict[str, Any]] = []
    for key in sorted(strata):
        items = sorted(strata[key], key=lambda r: (r["task_id"], r["model_label"], r["thinking"]))
        rng.shuffle(items)
        k = math.ceil(sample_frac * len(items))
        sampled.extend(items[:k])

    with out_csv.open("w", encoding="utf-8", newline="") as fh:
        fh.write(f"# excluded_private: {excluded_private}\n")
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for item in sampled:
            writer.writerow(item)

    return out_csv


def agreement(labelled_csv: Path, *, allow_partial: bool = False) -> dict[str, Any]:
    """Compute inter-rater agreement between `auto_decision` and `human_decision`."""
    lines = [
        ln
        for ln in Path(labelled_csv).read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.lstrip().startswith("#")
    ]
    reader = csv.DictReader(lines)
    rows = list(reader)
    n = len(rows)
    confusion: dict[str, int] = defaultdict(int)
    disagreements: list[str] = []
    n_labelled = 0
    agree = 0

    for row in rows:
        human = str(row.get("human_decision", "")).strip().lower()
        auto = str(row.get("auto_decision", "")).strip().lower()
        if not human:
            if not allow_partial:
                raise ValueError(f"Unlabelled row for task_id={row.get('task_id')!r}")
            continue
        n_labelled += 1
        confusion[f"{auto}->{human}"] += 1
        if auto == human:
            agree += 1
        else:
            disagreements.append(str(row.get("task_id", "")))

    rate = (agree / n_labelled) if n_labelled else 0.0
    return {
        "n": n,
        "n_labelled": n_labelled,
        "agree": agree,
        "rate": rate,
        "confusion": dict(sorted(confusion.items())),
        "disagreements": disagreements,
    }
