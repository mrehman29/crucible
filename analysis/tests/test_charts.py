"""WP4 registry, chart format, ZIP, and renderer failure coverage."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest
from crucible.registry import load_plugins
from crucible.service import ServiceContext, ServiceError
from crucible.service.analysis import get_chart_bytes, get_charts_zip
from PIL import Image

from analysis.charts import CHART_IDS, render_all

from .conftest import make_study


def _summary(root: Path) -> None:
    # Chart/ZIP delivery now requires a known study before naming it publicly (G3).
    study = root / "studies/fixture/study.yaml"
    study.parent.mkdir(parents=True)
    study.write_text(json.dumps(make_study().model_dump(mode="json")), encoding="utf-8")
    path = root / "results/fixture/analysis/summary.json"
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "leaderboard": [
                    {
                        "label": "A",
                        "score": 80,
                        "pass_rate": 0.8,
                        "efficiency": {"gen_tok_per_s": 10, "peak_vram_gb": 4},
                    }
                ],
                "comparisons": [],
                "thinking_effect": {},
                "reliability": [{"confidence": 0.8, "accuracy": 1.0, "n": 1}],
                "long_context": [{"model": "A", "length": 4096, "accuracy": 1.0, "n": 1}],
                "format_failures": [
                    {"model": "A", "parse_error_rate": 0.1, "s5_format_failure_rate": 0.2}
                ],
            }
        ),
        encoding="utf-8",
    )


def test_all_applicable_chart_formats_and_registry(tmp_path: Path) -> None:
    _summary(tmp_path)
    load_plugins(tmp_path)
    assert set(CHART_IDS) <= set(
        __import__("crucible.registry", fromlist=["list_charts"]).list_charts()
    )
    generated = render_all(study="fixture", results_dir=tmp_path / "results")
    assert "suite_scores" in generated
    assert (tmp_path / "results/fixture/analysis/charts/manifest.json").exists()
    png = (tmp_path / "results/fixture/analysis/charts/suite_scores.png").read_bytes()
    assert Image.open(io.BytesIO(png)).size == (1600, 900)
    social = (tmp_path / "results/fixture/analysis/charts/suite_scores_1080.png").read_bytes()
    assert Image.open(io.BytesIO(social)).size == (1080, 1080)
    data, media = get_chart_bytes(
        ServiceContext(root_dir=tmp_path), "fixture", "suite_scores", "svg"
    )
    assert data.startswith(b"<?xml") and media == "image/svg+xml"
    assert {"long_context", "format_failures", "reliability"} <= set(generated)


@pytest.mark.parametrize("chart_id", ["suite_scores", "tradeoff_frontier", "speed", "reliability"])
def test_chart_families_have_controlled_renderers(tmp_path: Path, chart_id: str) -> None:
    _summary(tmp_path)
    from analysis.charts import render_chart

    assert render_chart(
        study="fixture", chart_id=chart_id, ext="png", results_dir=tmp_path / "results"
    )


def test_zip_is_deterministic_and_empty_or_crashed_charts_fail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _summary(tmp_path)
    render_all(study="fixture", results_dir=tmp_path / "results")
    ctx = ServiceContext(root_dir=tmp_path)
    first = get_charts_zip(ctx, "fixture")
    second = get_charts_zip(ctx, "fixture")
    assert first == second
    with zipfile.ZipFile(io.BytesIO(first)) as archive:
        assert "manifest.json" in archive.namelist()
        manifest = json.loads(archive.read("manifest.json"))
        expected = {"manifest.json"}
        for item in manifest["charts"]:
            if item["status"] == "ok":
                expected.update(
                    {f"{item['id']}.png", f"{item['id']}.svg", f"{item['id']}_1080.png"}
                )
        assert set(archive.namelist()) == expected
    shutil_dir = tmp_path / "empty"
    shutil_dir.mkdir()
    known = shutil_dir / "studies/fixture/study.yaml"
    known.parent.mkdir(parents=True)
    known.write_bytes((tmp_path / "studies/fixture/study.yaml").read_bytes())
    with pytest.raises(ServiceError, match="charts are not available"):
        get_charts_zip(ServiceContext(root_dir=shutil_dir), "fixture")
    monkeypatch.setattr(
        "crucible.service.analysis.get_chart", lambda _: (_ for _ in ()).throw(KeyError("bad"))
    )
    with pytest.raises(ServiceError) as exc:
        get_chart_bytes(ctx, "fixture", "suite_scores", "png")
    assert exc.value.status_code == 404
    monkeypatch.setattr(
        "crucible.service.analysis.get_chart",
        lambda _: lambda **_: (_ for _ in ()).throw(RuntimeError("boom")),
    )
    with pytest.raises(ServiceError) as exc:
        get_chart_bytes(ctx, "fixture", "suite_scores", "png")
    assert exc.value.status_code == 500


def test_manifest_has_caption_and_chart_path_traversal_is_forbidden(tmp_path: Path) -> None:
    _summary(tmp_path)
    render_all(study="fixture", results_dir=tmp_path / "results")
    manifest = json.loads(
        (tmp_path / "results/fixture/analysis/charts/manifest.json").read_text(encoding="utf-8")
    )
    assert "n=" in manifest["caption"]
    assert all("status" in chart for chart in manifest["charts"])
    with pytest.raises(ServiceError) as exc:
        get_charts_zip(ServiceContext(root_dir=tmp_path), "../fixture")
    assert exc.value.status_code == 403
