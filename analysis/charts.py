"""Generic deterministic matplotlib chart factories."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from crucible.registry import register_chart
from crucible.security import (
    first_occupying_entry,
    input_error_status,
    occupancy_from_error,
    read_regular_bytes,
    regular_input_path,
    resolve_contained_path,
)
from matplotlib.figure import Figure

from ._io import atomic_write_bytes, atomic_write_text, preflight_artifact_destinations

CHART_IDS = (
    "suite_scores",
    "tradeoff_frontier",
    "comparisons",
    "speed",
    "thinking_effect",
    "reliability",
    "long_context",
    "format_failures",
    "tag_groups",
)
PALETTE = ("#165DFF", "#E35D6A", "#16A085", "#8E6BBE", "#F39C12", "#34495E")


class SummaryCaptureError(Exception):
    """An expected summary input failure, not a rendering failure."""

    def __init__(self, status_code: int, occupying_entry: str | None = None) -> None:
        self.status_code = status_code
        self.occupying_entry = occupying_entry
        super().__init__("Analysis summary is unavailable or invalid")


class ChartNotApplicableError(ValueError):
    """A valid summary lacks the data required for this chart."""


def _summary(results_dir: Path, study: str) -> dict[str, Any]:
    from crucible.service.report_evidence import require_plain_json

    try:
        directory = resolve_contained_path(results_dir, f"{study}/analysis")
        occupying = first_occupying_entry(results_dir, f"{study}/analysis/summary.json")
        if occupying is not None:
            raise SummaryCaptureError(409, occupying)
        path = regular_input_path(directory, "summary.json")
        loaded = json.loads(read_regular_bytes(path).decode("utf-8"))
        require_plain_json(loaded)
        if not isinstance(loaded, dict):
            raise ValueError("analysis summary must be an object")
    except (OSError, ValueError, RecursionError) as exc:
        occupying = occupancy_from_error(results_dir, f"{study}/analysis/summary.json", exc)
        raise SummaryCaptureError(
            409 if occupying is not None else input_error_status(exc), occupying
        ) from exc
    return loaded


def _caption(summary: dict[str, Any]) -> str:
    def display(value: Any) -> str:
        if isinstance(value, list):
            return ",".join(str(item) for item in value) or "unknown"
        return str(value or "unknown")

    return (
        f"n={summary.get('total_results', 0)}; seeds={display(summary.get('seed_sets'))}; "
        f"hardware={display(summary.get('hardware'))}; backend={display(summary.get('backend'))}; "
        f"engine={display(summary.get('engine_version'))}"
    )


def _figure(summary: dict[str, Any], chart_id: str, *, social: bool = False) -> Figure:
    fig, ax = plt.subplots(figsize=(10.8, 10.8) if social else (16, 9), dpi=100)
    labels = sorted(
        {str(row.get("label")) for row in summary.get("leaderboard", [])}
        | {str(row.get("model")) for row in summary.get("long_context", [])}
    )
    ax.set_prop_cycle(color=[PALETTE[index % len(PALETTE)] for index in range(len(labels))])
    if chart_id == "suite_scores":
        labels = [str(row["label"]) for row in summary.get("leaderboard", [])]
        suites = sorted({key.rsplit("|", 1)[-1] for key in summary.get("suite_stats", {})})
        if not labels:
            raise ChartNotApplicableError("chart is not applicable: no leaderboard data")
        if suites:
            width = 0.8 / len(suites)
            for i, suite in enumerate(suites):
                values = []
                for label in labels:
                    suite_values = [
                        value.get("score")
                        for key, value in summary.get("suite_stats", {}).items()
                        if key.startswith(f"{label}|")
                        and key.endswith(f"|{suite}")
                        and value.get("score") is not None
                    ]
                    values.append(sum(suite_values) / len(suite_values) if suite_values else 0)
                ax.bar(
                    [x + i * width for x in range(len(labels))], values, width=width, label=suite
                )
            ax.set_xticks(
                [x + width * max(0, len(suites) - 1) / 2 for x in range(len(labels))], labels
            )
            if any(not suite.startswith("_") for suite in suites):
                ax.legend()
        else:
            ax.bar(labels, [row.get("score") or 0 for row in summary["leaderboard"]])
        ax.set_ylabel("Crucible Score")
    elif chart_id == "tradeoff_frontier":
        rows = summary.get("tradeoff_points", []) or [
            row
            for row in summary.get("leaderboard", [])
            if row.get("efficiency", {}).get("peak_vram_gb") is not None
        ]
        if not rows:
            raise ChartNotApplicableError("chart is not applicable: no memory telemetry")
        x_values = [row["efficiency"]["peak_vram_gb"] for row in rows]
        y_values = [row.get("score") or 0 for row in rows]
        pareto = [
            index
            for index, row in enumerate(rows)
            if not any(
                other["efficiency"]["peak_vram_gb"] <= row["efficiency"]["peak_vram_gb"]
                and (other.get("score") or 0) >= (row.get("score") or 0)
                and (
                    other["efficiency"]["peak_vram_gb"] < row["efficiency"]["peak_vram_gb"]
                    or (other.get("score") or 0) > (row.get("score") or 0)
                )
                for other in rows
            )
        ]
        ax.scatter(x_values, y_values, label="all points")
        ax.scatter(
            [x_values[i] for i in pareto], [y_values[i] for i in pareto], label="Pareto front"
        )
        for row in rows:
            ax.annotate(
                str(row.get("label", "")),
                (row["efficiency"]["peak_vram_gb"], row.get("score") or 0),
            )
        ax.set_xlabel("Peak VRAM (GB)")
        ax.set_ylabel("Crucible Score")
        ax.legend()
    elif chart_id == "comparisons":
        rows = [
            row
            for row in summary.get("comparisons", [])
            if row.get("suite")
            and row.get("diff") is not None
            and all(value is not None for value in (row.get("ci") or []))
        ]
        if not rows:
            raise ChartNotApplicableError("chart is not applicable: no comparisons")
        x = [row.get("diff") or 0 for row in rows]
        lower = [max(0, x[i] - (row.get("ci") or [x[i], x[i]])[0]) for i, row in enumerate(rows)]
        upper = [max(0, (row.get("ci") or [x[i], x[i]])[1] - x[i]) for i, row in enumerate(rows)]
        ax.axvline(0, color="#888888")
        ax.errorbar(x, range(len(rows)), xerr=[lower, upper], fmt="o")
        ax.set_yticks(range(len(rows)), [f"{row['id']} / {row['suite']}" for row in rows])
        ax.set_xlabel("Paired score difference")
    elif chart_id == "speed":
        rows = [
            row
            for row in summary.get("leaderboard", [])
            if row.get("efficiency", {}).get("gen_tok_per_s") is not None
        ]
        if not rows:
            raise ChartNotApplicableError("chart is not applicable: no throughput telemetry")
        ax.bar(
            [str(row["label"]) for row in rows],
            [row["efficiency"]["gen_tok_per_s"] for row in rows],
        )
        for i, row in enumerate(rows):
            if row["efficiency"].get("ttft_s") is not None:
                ax.annotate(
                    f"ttft={row['efficiency']['ttft_s']:g}", (i, row["efficiency"]["gen_tok_per_s"])
                )
            tags = row.get("tags", {})
            tag_text = ", ".join(
                f"{key}={tags[key]}"
                for key in ("arch", "params_active")
                if tags.get(key) is not None
            )
            if tag_text:
                ax.annotate(
                    tag_text,
                    (i, row["efficiency"]["gen_tok_per_s"]),
                    xytext=(0, -18),
                    textcoords="offset points",
                    ha="center",
                )
        ax.set_ylabel("Generation tok/s; TTFT annotations")
    elif chart_id == "thinking_effect":
        rows = {
            label: value
            for label, value in summary.get("thinking_effect", {}).items()
            if value.get("score_delta") is not None and value.get("latency_delta") is not None
        }
        if not rows:
            raise ChartNotApplicableError("chart is not applicable: no thinking-mode pairs")
        ax.scatter(
            [value.get("latency_delta", 0) for value in rows.values()],
            [value.get("score_delta", 0) for value in rows.values()],
        )
        for label, value in rows.items():
            ax.annotate(label, (value.get("latency_delta", 0), value.get("score_delta", 0)))
        ax.set_xlabel("Latency cost (seconds)")
        ax.set_ylabel("Score gain")
    elif chart_id == "long_context":
        points = summary.get("long_context", [])
        if not points:
            raise ChartNotApplicableError("chart is not applicable: no long-context data")
        for model in sorted({str(point.get("model", "")) for point in points}):
            model_points = [point for point in points if point.get("model") == model]
            ax.plot(
                [point["length"] for point in model_points],
                [point["accuracy"] for point in model_points],
                marker="o",
                label=model,
            )
        if len({str(point.get("model", "")) for point in points}) > 1:
            ax.legend()
        ax.set_xlabel("Context length")
        ax.set_ylabel("Accuracy")
    elif chart_id == "format_failures":
        rows = summary.get("format_failures", [])
        if not rows:
            raise ChartNotApplicableError("chart is not applicable: no format data")
        labels = [row["model"] for row in rows]
        x = list(range(len(labels)))
        ax.bar(
            [value - 0.2 for value in x],
            [row["parse_error_rate"] or 0 for row in rows],
            width=0.4,
            label="parse_error",
        )
        ax.bar(
            [value + 0.2 for value in x],
            [row["s5_format_failure_rate"] or 0 for row in rows],
            width=0.4,
            label="S5 format failure",
        )
        ax.set_xticks(x, labels)
        ax.set_ylabel("Failure rate")
        ax.legend()
    elif chart_id == "tag_groups":
        groups = summary.get("tag_groups", {})
        if not groups:
            raise ChartNotApplicableError("chart is not applicable: no model tags")
        ax.bar(list(groups), list(groups.values()))
        ax.set_ylabel("Mean score")
    else:
        rows = summary.get("reliability", [])
        if not rows:
            raise ChartNotApplicableError("chart is not applicable: no reliability data")
        ax.plot([0, 1], [0, 1], "--", color="#888888")
        ax.scatter([row["confidence"] for row in rows], [row["accuracy"] for row in rows])
        ax.set_xlabel("Predicted probability")
        ax.set_ylabel("Observed accuracy")
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
    ax.set_title(chart_id.replace("_", " ").title())
    ax.text(0.01, -0.12, _caption(summary), transform=ax.transAxes, fontsize=8)
    ax.grid(axis="y", alpha=0.2)
    fig.tight_layout()
    return fig


def render_chart(
    *,
    study: str,
    chart_id: str,
    ext: str,
    results_dir: Path,
    social: bool = False,
    summary: dict[str, Any] | None = None,
    **_: Any,
) -> bytes:
    summary = summary if summary is not None else _summary(results_dir, study)
    fig: Figure | None = None
    try:
        fig = _figure(summary, chart_id, social=social)
        output = io.BytesIO()
        fig.savefig(output, format=ext, metadata={"Creator": "Crucible"})
        return output.getvalue()
    except Exception:
        # _figure can reject an inapplicable chart after creating its figure.
        plt.close("all")
        raise
    finally:
        if fig is not None:
            plt.close(fig)


def render_all(
    *, study: str, results_dir: Path, summary: dict[str, Any] | None = None
) -> list[str]:
    summary = summary if summary is not None else _summary(results_dir, study)
    chart_dir = resolve_contained_path(results_dir, f"{study}/analysis/charts")
    preflight_artifact_destinations(chart_dir.parent, study, None, results_dir=results_dir)
    chart_dir.mkdir(parents=True, exist_ok=True)
    applicable: list[str] = []
    skipped: list[dict[str, str]] = []
    for chart_id in CHART_IDS:
        try:
            for ext in ("png", "svg"):
                atomic_write_bytes(
                    chart_dir / f"{chart_id}.{ext}",
                    render_chart(
                        study=study,
                        chart_id=chart_id,
                        ext=ext,
                        results_dir=results_dir,
                        summary=summary,
                    ),
                )
            atomic_write_bytes(
                chart_dir / f"{chart_id}_1080.png",
                render_chart(
                    study=study,
                    chart_id=chart_id,
                    ext="png",
                    results_dir=results_dir,
                    social=True,
                    summary=summary,
                ),
            )
        except (FileNotFoundError, ValueError) as exc:
            for suffix in (".png", ".svg", "_1080.png"):
                (chart_dir / f"{chart_id}{suffix}").unlink(missing_ok=True)
            skipped.append({"id": chart_id, "status": "not_applicable", "reason": str(exc)})
            continue
        applicable.append(chart_id)
    caption = _caption(summary)
    atomic_write_text(
        chart_dir / "manifest.json",
        json.dumps(
            {
                "caption": caption,
                "charts": [{"id": item, "status": "ok", "caption": caption} for item in applicable]
                + skipped,
            },
            indent=2,
        )
        + "\n",
    )
    return applicable


for _chart_id in CHART_IDS:
    register_chart(_chart_id)(
        lambda *, study, ext, results_dir, _id=_chart_id, **kwargs: render_chart(
            study=study, chart_id=_id, ext=ext, results_dir=results_dir, **kwargs
        )
    )

__all__ = ["CHART_IDS", "render_all", "render_chart"]
