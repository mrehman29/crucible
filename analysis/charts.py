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
from matplotlib.figure import Figure

CHART_IDS = (
    "suite_scores",
    "tradeoff_frontier",
    "comparisons",
    "speed",
    "thinking_effect",
    "reliability",
)


def _summary(results_dir: Path, study: str) -> dict[str, Any]:
    path = results_dir / study / "analysis" / "summary.json"
    if not path.is_file():
        raise FileNotFoundError(f"Analysis summary not found for {study!r}")
    loaded = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        raise ValueError("analysis summary must be an object")
    return loaded


def _figure(summary: dict[str, Any], chart_id: str, *, social: bool = False) -> Figure:
    fig, ax = plt.subplots(figsize=(10.8, 10.8) if social else (16, 9), dpi=100)
    fig.patch.set_facecolor("white")
    if chart_id == "suite_scores":
        rows = summary.get("leaderboard", [])
        labels = [str(row["label"]) for row in rows]
        values = [row["score"] or 0 for row in rows]
        if not labels:
            raise ValueError("chart is not applicable: no leaderboard data")
        ax.bar(labels, values, color="#315c8c")
        ax.set_ylabel("Crucible Score")
        ax.set_ylim(0, 100)
    elif chart_id == "tradeoff_frontier":
        rows = [
            row
            for row in summary.get("leaderboard", [])
            if row.get("efficiency", {}).get("peak_vram_gb") is not None
        ]
        if not rows:
            raise ValueError("chart is not applicable: no memory telemetry")
        ax.scatter(
            [row["efficiency"]["peak_vram_gb"] for row in rows], [row["score"] for row in rows]
        )
        for row in rows:
            ax.annotate(str(row["label"]), (row["efficiency"]["peak_vram_gb"], row["score"]))
        ax.set_xlabel("Peak VRAM (GB)")
        ax.set_ylabel("Crucible Score")
    elif chart_id == "comparisons":
        rows = summary.get("comparisons", [])
        if not rows:
            raise ValueError("chart is not applicable: no comparisons")
        ax.axvline(0, color="#888888", linewidth=1)
        ax.errorbar([row["diff"] or 0 for row in rows], range(len(rows)), fmt="o", color="#315c8c")
        ax.set_yticks(range(len(rows)), [str(row["id"]) for row in rows])
        ax.set_xlabel("Paired score difference")
    elif chart_id == "speed":
        rows = [
            row
            for row in summary.get("leaderboard", [])
            if row.get("efficiency", {}).get("gen_tok_per_s") is not None
        ]
        if not rows:
            raise ValueError("chart is not applicable: no throughput telemetry")
        ax.bar(
            [str(row["label"]) for row in rows],
            [row["efficiency"]["gen_tok_per_s"] for row in rows],
            color="#438a72",
        )
        ax.set_ylabel("Generation tok/s")
    elif chart_id == "thinking_effect":
        rows = {
            label: value
            for label, value in summary.get("thinking_effect", {}).items()
            if value.get("score_delta") is not None
        }
        if not rows:
            raise ValueError("chart is not applicable: no thinking-mode pairs")
        ax.bar(
            list(rows), [value.get("score_delta", 0) for value in rows.values()], color="#9b5b3f"
        )
        ax.set_ylabel("Thinking score delta")
    else:
        rows = [row for row in summary.get("leaderboard", []) if row.get("pass_rate") is not None]
        if not rows:
            raise ValueError("chart is not applicable: no reliability data")
        ax.bar(
            [str(row["label"]) for row in rows],
            [row["pass_rate"] for row in rows],
            color="#735b9b",
        )
        ax.set_ylabel("Pass rate")
        ax.set_ylim(0, 1)
    ax.set_title(chart_id.replace("_", " ").title())
    ax.grid(axis="y", alpha=0.2)
    fig.tight_layout()
    return fig


def render_chart(
    *, study: str, chart_id: str, ext: str, results_dir: Path, social: bool = False, **_: Any
) -> bytes:
    """Render one chart in the requested HTTP format."""
    summary = _summary(results_dir, study)
    fig: Figure | None = None
    try:
        fig = _figure(summary, chart_id, social=social)
        output = io.BytesIO()
        fig.savefig(output, format=ext, metadata={"Creator": "Crucible"})
        return output.getvalue()
    except Exception:
        # _figure can reject an inapplicable chart after creating its axes.
        plt.close("all")
        raise
    finally:
        if fig is not None:
            plt.close(fig)


def render_all(*, study: str, results_dir: Path) -> list[str]:
    """Persist applicable chart variants and return chart IDs in stable order."""
    chart_dir = results_dir / study / "analysis" / "charts"
    chart_dir.mkdir(parents=True, exist_ok=True)
    applicable: list[str] = []
    for chart_id in CHART_IDS:
        try:
            for ext in ("png", "svg"):
                (chart_dir / f"{chart_id}.{ext}").write_bytes(
                    render_chart(study=study, chart_id=chart_id, ext=ext, results_dir=results_dir)
                )
            (chart_dir / f"{chart_id}_1080.png").write_bytes(
                render_chart(
                    study=study, chart_id=chart_id, ext="png", results_dir=results_dir, social=True
                )
            )
        except (FileNotFoundError, ValueError):
            continue
        applicable.append(chart_id)
    (chart_dir / "manifest.json").write_text(
        json.dumps({"charts": applicable}, indent=2) + "\n", encoding="utf-8"
    )
    return applicable


for _chart_id in CHART_IDS:
    register_chart(_chart_id)(
        lambda *, study, ext, results_dir, _id=_chart_id, **kwargs: render_chart(
            study=study, chart_id=_id, ext=ext, results_dir=results_dir, **kwargs
        )
    )


__all__ = ["CHART_IDS", "render_all", "render_chart"]
