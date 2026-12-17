"""Generic Jinja report rendering with atomic fact-checked publication."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from importlib import resources
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from crucible.config import load_raw_yaml
from crucible.runner import validate_run_id
from crucible.security import PathContainmentError, resolve_contained_path
from crucible.service import ServiceContext, ServiceError
from crucible.service.analysis import analysis_lock, publication_lock
from crucible.service.studies import _resolve_study_dir

_TEMPLATES = (
    {"id": "summary", "name": "Study Summary (Markdown)", "filename": "summary.md"},
    {"id": "leaderboard", "name": "Leaderboard (Markdown)", "filename": "leaderboard.md"},
    {"id": "hypotheses", "name": "Hypotheses (Markdown)", "filename": "hypotheses.md"},
    {"id": "limitations", "name": "Limitations (Markdown)", "filename": "limitations.md"},
    {"id": "blog", "name": "Generic Blog (Markdown)", "filename": "blog.md"},
)


def list_templates() -> list[dict[str, str]]:
    return [dict(item) for item in _TEMPLATES]


def _template_dir(ctx: ServiceContext) -> Path:
    local = ctx.root_dir / "report" / "templates"
    if local.is_dir():
        return local
    packaged = resources.files("crucible").joinpath("_report_templates")
    if packaged.is_dir():
        return Path(str(packaged))
    return Path(__file__).resolve().parents[2] / "report" / "templates"


def _pointer(summary: dict[str, Any], pointer: str) -> Any:
    current: Any = summary
    for part in pointer.strip("/").split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(current, list):
            if part.isdigit():
                current = current[int(part)]
            else:
                current = next(
                    item for item in current if item.get("label", item.get("id")) == part
                )
        else:
            current = current[part]
    return current


def _fact_rows(
    summary: dict[str, Any], claims: list[dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    claims = claims or []
    rows: list[dict[str, Any]] = []
    for claim in claims:
        try:
            expected = _pointer(summary, claim["source"])
            status = "match" if expected == claim["value"] else "mismatch"
        except (KeyError, IndexError, StopIteration, ValueError, TypeError, AttributeError):
            expected = None
            status = "mismatch"
        rows.append({**claim, "value": claim["value"], "expected": expected, "status": status})
    return rows


# First line of each template's fact-check section: the SHA-256 of that generation's report.
REPORT_DIGEST_LABEL = "Report file:"
EVIDENCE_LABEL = "Evidence files:"

# Last line of every generated report: a digest of the checked evidence behind it.
GENERATION_MARKER_PREFIX = "<!-- crucible-generation-sha256: "
GENERATION_MARKER = re.compile(r"<!-- crucible-generation-sha256: ([0-9a-f]{64}) -->\n\Z")


def _generation_marker(
    *,
    study: str,
    template: str,
    scope: str,
    summary: dict[str, Any],
    facts: list[dict[str, Any]],
    caveat_source: str | None,
    template_sources: dict[str, str],
    charts: dict[str, bytes],
) -> str:
    """Return the report's last line: a SHA-256 of the evidence this generation checked.

    Rounded display can render two different checked generations as the same Markdown
    (``1.001`` and ``1.002`` both shown as ``1.00``), and a caveat's binding lives only in
    the fact check. The marker is part of the report bytes, so the fact-check section's
    report digest covers it: a section left from another generation names other bytes and
    the bundle refuses it. Deterministic (no time, no nonce) and never includes the report
    digest itself, so there is no cycle. Fact rows hold pointer values from summary.json and
    caveat source text, which never contain private seeds.
    """
    evidence = {
        "study": study,
        "template": template,
        "scope": scope,
        "template_sources": dict(sorted(template_sources.items())),
        "inputs_fingerprint": summary.get("inputs_fingerprint"),
        "analysis_version": summary.get("analysis_version"),
        "requested_scope": summary.get("requested_scope"),
        "facts": [
            {key: row.get(key) for key in ("claim", "source", "value", "expected", "status")}
            for row in facts
        ],
        "caveat_source_sha256": (
            None
            if caveat_source is None
            else hashlib.sha256(caveat_source.encode("utf-8")).hexdigest()
        ),
        "charts": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(charts.items())},
    }
    canonical = json.dumps(
        evidence, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    ).encode("utf-8")
    return f"{GENERATION_MARKER_PREFIX}{hashlib.sha256(canonical).hexdigest()} -->\n"


# Optional study-authored caveats, kept next to study.yaml but outside its frozen schema.
STUDY_CAVEATS_FILENAME = "limitations.md"
_STUDY_CAVEATS_MAX_BYTES = 64 * 1024
# ``{{fact:/json/pointer}}`` or ``{{fact:/json/pointer|.2f}}``: a value read from summary.json
# and recorded in the fact check like any template fact. Only simple numeric specs are allowed.
_CAVEAT_FACT = re.compile(r"\{\{\s*fact:(/[^\s{}|]+)(?:\|(,?(?:\.[0-9]{1,2})?[fd%]))?\s*\}\}")
# A leading minus (ASCII or U+2212) or plus belongs to the number, so the fact check lists
# -0.86 as the author wrote it; a hyphen between two numbers ("2-3") is not a sign.
_NUMBER = re.compile(
    r"(?<![A-Za-z0-9,.])[-\u2212+]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?"
)
# Front matter binding the caveats to one persisted analysis snapshot. The only key is the
# analysis ``inputs_fingerprint`` (sha256 over the exact raw sources, study and model specs
# and analysis version), so a different run, scope or engine version never matches.
_BINDING_LINE = re.compile(r"^([a-z_]+):[ \t]*(\S*)[ \t]*$")
_FINGERPRINT = re.compile(r"^[0-9a-f]{64}$")
_BINDING_KEYS = {"inputs_fingerprint"}
# Companion chart files written next to a generated report that links charts.
REPORT_CHART_DIR = "charts"
_CHART_ID = re.compile(r"[a-z0-9_]+")


def split_caveats_binding(source: str) -> tuple[str | None, str]:
    """Split optional ``---`` front matter from the caveats body.

    Returns the bound ``inputs_fingerprint`` (None when the file declares no binding) and
    the Markdown body. Malformed front matter is an authoring error (HTTP 422).
    """
    text = source.removeprefix("\ufeff").replace("\r\n", "\n")
    if not text.startswith("---\n"):
        return None, text
    end = text.find("\n---", 3)
    if end < 0 or text[end + 4 : end + 5] not in {"", "\n"}:
        raise ServiceError("Study caveats front matter is not closed by ---", status_code=422)
    meta: dict[str, str] = {}
    for line in text[4:end].split("\n"):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = _BINDING_LINE.match(line)
        if match is None or match.group(1) not in _BINDING_KEYS or match.group(1) in meta:
            raise ServiceError(
                "Study caveats front matter allows only one 'inputs_fingerprint: <sha256>' line",
                status_code=422,
            )
        meta[match.group(1)] = match.group(2)
    fingerprint = meta.get("inputs_fingerprint")
    if fingerprint is not None and not _FINGERPRINT.match(fingerprint):
        raise ServiceError(
            "Study caveats inputs_fingerprint must be a lowercase sha256 hex digest",
            status_code=422,
        )
    return fingerprint, text[end + 5 :]


def read_study_caveats(study_dir: Path) -> str | None:
    """Return the study's optional caveats Markdown, or None when the study has none.

    The file is plain Markdown, never a Jinja template: it is read as data, must be a
    regular UTF-8 file inside the study folder (no symlinks) and is size-capped.
    """
    candidate = study_dir / STUDY_CAVEATS_FILENAME
    if not candidate.exists() and not candidate.is_symlink():
        return None
    if candidate.is_symlink():
        raise ServiceError("Study caveats file must not be a symlink", status_code=422)
    try:
        path = resolve_contained_path(study_dir, STUDY_CAVEATS_FILENAME)
    except PathContainmentError as exc:
        raise ServiceError("Invalid study caveats path", status_code=403) from exc
    if not path.is_file():
        raise ServiceError("Study caveats path is not a regular file", status_code=422)
    if path.stat().st_size > _STUDY_CAVEATS_MAX_BYTES:
        raise ServiceError("Study caveats file is too large", status_code=422)
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ServiceError("Study caveats file is not valid UTF-8", status_code=422) from exc


_FACT_TOKEN_START = re.compile(r"\{\{\s*fact:")


def _render_caveats(
    source: str,
    summary: dict[str, Any],
    fact: Any,
    text: Any,
    sentinel: str,
) -> tuple[str, list[str]]:
    """Render caveat Markdown: pointer tokens become checked facts, the rest stays prose.

    Returns the rendered block and the literal numbers written by the study author, which
    the fact check lists as study-authored rather than silently passing them.
    """
    source = source.replace(sentinel[0], "").strip()
    parts: list[str] = []
    authored: list[str] = []
    pos = 0

    def literal(chunk: str) -> None:
        # A malformed token starts with "{{", optional whitespace, then "fact:". The two
        # substrings occurring separately (for example "{{" in a code sample and "fact:" in
        # prose) are ordinary Markdown.
        if _FACT_TOKEN_START.search(chunk):
            raise ServiceError("Malformed {{fact:...}} token in study caveats", status_code=422)
        authored.extend(_NUMBER.findall(chunk))
        if chunk:
            parts.append(text(chunk))

    for match in _CAVEAT_FACT.finditer(source):
        literal(source[pos : match.start()])
        pointer, spec = match.group(1), match.group(2)
        try:
            value = _pointer(summary, pointer)
        except (KeyError, IndexError, StopIteration, ValueError, TypeError, AttributeError):
            value = None  # recorded below; the fact check then reports a mismatch
        display: str | None = None
        if spec and value is not None:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ServiceError(
                    f"Study caveat format {spec!r} needs a numeric value at {pointer}",
                    status_code=422,
                )
            try:
                display = format(value, spec)
            except ValueError as exc:
                raise ServiceError(
                    f"Study caveat format {spec!r} does not fit the value at {pointer}",
                    status_code=422,
                ) from exc
        parts.append(fact(f"Study caveat {pointer}", pointer, value, display))
        pos = match.end()
    literal(source[pos:])
    return "".join(parts), authored


def _write_once(path: Path, data: bytes) -> None:
    """Create ``path`` with ``data`` exactly once (read-only); never replace a file.

    Chart files are content-addressed, so an existing file with the same name must hold
    the same bytes; anything else is refused rather than overwritten.
    """
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o444)
        try:
            os.link(tmp, path)  # atomic and never replaces an existing entry
        except FileExistsError:
            if path.is_symlink() or not path.is_file() or path.read_bytes() != data:
                raise ServiceError(
                    f"Report chart {path.name} already exists with different content",
                    status_code=409,
                ) from None
    finally:
        tmp.unlink(missing_ok=True)


def _table_cell(value: Any) -> str:
    """Display form of a fact-check value inside one Markdown table cell.

    Only the rendered table changes: newlines become ``<br>`` and pipes are escaped so a
    multi-line value (such as the surprises block) stays inside its row. The fact check
    itself compares the original JSON value, never this display string.
    """
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    return text.replace("|", "\\|").replace("\n", "<br>")


def _scope_text(scope: Any) -> str:
    if isinstance(scope, dict) and scope.get("kind") == "pooled":
        return "all runs pooled"
    if isinstance(scope, dict) and scope.get("kind") == "run":
        return f"run {scope.get('run_id')!r}"
    return "an unrecognized scope"


def generate_report(
    ctx: ServiceContext,
    study: str,
    *,
    template: str = "summary",
    run_id: str | None = None,
    ack_wording: bool = False,
) -> dict[str, Any]:
    selected = next((item for item in _TEMPLATES if item["id"] == template), None)
    if selected is None:
        raise ServiceError(f"Unknown report template {template!r}", status_code=422)
    study_dir = _resolve_study_dir(ctx.resolved_studies_dir(), study, field="study")
    with analysis_lock(ctx, study_dir.name, exclusive=False):
        return _generate_report(
            ctx, study, template=template, run_id=run_id, ack_wording=ack_wording
        )


def _generate_report(
    ctx: ServiceContext,
    study: str,
    *,
    template: str = "summary",
    run_id: str | None = None,
    ack_wording: bool = False,
) -> dict[str, Any]:
    """Render a selected generic template only after analysis and fact checks pass."""
    selected = next((item for item in _TEMPLATES if item["id"] == template), None)
    if selected is None:
        raise ServiceError(f"Unknown report template {template!r}", status_code=422)
    study_dir = _resolve_study_dir(ctx.resolved_studies_dir(), study, field="study")
    if run_id is not None:
        try:
            effective_run = validate_run_id(run_id)
        except ValueError as exc:
            raise ServiceError(str(exc), status_code=422) from exc
    else:
        effective_run = "latest"
    try:
        analysis_dir = resolve_contained_path(
            ctx.resolved_results_dir(), f"{study_dir.name}/analysis"
        )
    except PathContainmentError as exc:
        raise ServiceError("Invalid analysis path", status_code=403) from exc
    summary_path = analysis_dir / "summary.json"
    if not summary_path.is_file():
        raise ServiceError("Analysis summary is incomplete", status_code=409)
    try:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ServiceError("Analysis summary is incomplete", status_code=409) from exc
    required = {
        "study",
        "run_id",
        "stub",
        "total_results",
        "leaderboard",
        "comparisons",
        "hypotheses",
        "charts",
    }
    if not isinstance(summary, dict) or not required <= set(summary) or summary.get("stub"):
        raise ServiceError("Analysis summary is incomplete", status_code=409)
    if run_id is not None and summary.get("run_id") != effective_run:
        raise ServiceError(
            "Requested run_id does not match persisted analysis; re-analyse with --run-id",
            status_code=409,
        )
    if run_id is not None:
        # The run id above is the run that supplied the data: a pooled analysis of a study
        # with one run has it too. A run-scoped export also needs the analysis to have been
        # requested for that run (checked before any caveat bound to it is applied).
        scope = summary.get("requested_scope")
        if scope is None:
            raise ServiceError(
                "The persisted analysis does not record its requested scope (it predates "
                f"this Crucible); re-analyse with `crucible analyze --study {study_dir.name} "
                f"--run-id {effective_run} --force` before a run-scoped report",
                status_code=409,
            )
        if scope != {"kind": "run", "run_id": effective_run}:
            raise ServiceError(
                f"The persisted analysis was requested for {_scope_text(scope)}, not run "
                f"{effective_run!r}; re-analyse with --run-id {effective_run}",
                status_code=409,
            )
    from analysis import CURRENT_METHOD_VERSIONS

    # Commands that reproduce this analysis's scope: the requested scope when recorded,
    # else the run the data came from is only a hint (a one-run pooled analysis has one too).
    recorded_scope = summary.get("requested_scope")
    if isinstance(recorded_scope, dict) and recorded_scope.get("kind") == "run":
        scope_args = f" --run-id {recorded_scope.get('run_id')}"
    elif run_id is not None:
        scope_args = f" --run-id {effective_run}"
    else:
        scope_args = ""

    def report_command(name: str) -> str:
        return f"crucible report --study {study_dir.name} --template {name}{scope_args}"

    analyze_command = f"crucible analyze --study {study_dir.name}{scope_args} --force"
    # Validate producer provenance before StrictUndefined templates or caveats read it.
    if not isinstance(summary.get("inputs_fingerprint"), str):
        raise ServiceError(
            "This analysis records no inputs fingerprint, so a report cannot name the "
            f"analysis it describes; re-run `{analyze_command}` and regenerate the report",
            status_code=409,
        )

    # Describe the current inference method only for an analysis that records it.
    method_current = summary.get("analysis_version") in CURRENT_METHOD_VERSIONS
    _, study_yaml = load_raw_yaml(study_dir / "study.yaml")
    claims: list[dict[str, Any]] = []
    wording_terms = re.compile(r"\b(better|wins|outperforms|faster)\b", re.I)

    def fact(claim: str, pointer: str, value: Any, display: str | None = None) -> Any:
        claims.append({"claim": claim, "source": pointer, "value": value})
        # Fact values are checked by pointer; do not scan digits inside their
        # rendered representation as separate prose claims (for example, a
        # numeric task id in the fact-checked surprises block). ``display`` only
        # changes how the checked value is shown (for example, rounded).
        shown = value if display is None else display
        return f"{prose_sentinel}{shown}{prose_sentinel}"

    prose_sentinel = "\x1eSTUDY_PROSE\x1e"

    def text(value: Any) -> str:
        return f"{prose_sentinel}{value}{prose_sentinel}"

    env = Environment(
        loader=FileSystemLoader(_template_dir(ctx)), undefined=StrictUndefined, autoescape=False
    )
    env.filters["text"] = text
    # Text inside a Markdown table cell: pipes escaped and line breaks flattened, so a label
    # such as ``A|B`` cannot add a column. Display only; fact pointers keep the raw values.
    env.filters["cell"] = lambda value: text(_table_cell(value))

    caveats_rel = f"studies/{study_dir.name}/{STUDY_CAVEATS_FILENAME}"
    authored_numbers: list[str] = []
    caveat_rows: list[dict[str, Any]] = []
    caveats_read: list[str | None] = []

    def study_caveats(after_limitations: bool = True) -> str:
        # Rendered only where a template asks for it, so its facts land in that
        # template's fact check and nowhere else. The file is also read (and validated)
        # only then, so a broken limitations.md cannot block a template without caveats.
        if not caveats_read:
            caveats_read.append(read_study_caveats(study_dir))
        caveats_source = caveats_read[0]
        if caveats_source is None:
            return ""
        bound, body = split_caveats_binding(caveats_source)
        current = summary.get("inputs_fingerprint")
        if bound is None or bound != current:
            # Caveats describe one analysis snapshot; never apply them to other data. The
            # generic limitations and the rest of the report are still produced.
            scope = (
                f"run `{summary['run_id']}`"
                if summary.get("run_id") is not None
                else "all runs pooled"
            )
            if bound is None:
                reason = "they are not bound to an analysis snapshot"
                note = (
                    f"The study-specific caveats in `{caveats_rel}` are omitted because they "
                    "do not name the analysis snapshot they describe (no `inputs_fingerprint` "
                    "front matter)."
                )
            else:
                reason = "they describe a different analysis snapshot"
                note = (
                    f"The study-specific caveats in `{caveats_rel}` are omitted because they "
                    f"describe the analysis snapshot with inputs fingerprint `{bound}`, while "
                    f"this report's analysis ({scope}) has inputs fingerprint "
                    f"`{current if current is not None else 'unknown'}`."
                )
            caveat_rows.append(
                {
                    "claim": "Study-specific caveats",
                    "source": caveats_rel,
                    "value": f"omitted: {reason}",
                    "status": "omitted",
                }
            )
            tail = (
                " The generic limitations above still apply to this report."
                if after_limitations
                else " For the generic limitations, generate the limitations template for "
                f"the same analysis: `{report_command('limitations')}`."
            )
            return text(note + tail)
        rendered, numbers = _render_caveats(body, summary, fact, text, prose_sentinel)
        authored_numbers.extend(numbers)
        caveat_rows.append(
            {
                "claim": "Study-specific caveats",
                "source": caveats_rel,
                "value": f"applied: bound to inputs fingerprint {bound}",
                "status": "applied",
            }
        )
        return rendered

    # Companion PNGs, keyed by their content-addressed file name.
    linked_charts: dict[str, bytes] = {}
    listed_charts = {str(item) for item in summary.get("charts", [])}

    def chart_link(chart_id: Any) -> str:
        # Each linked chart is rendered here from this same persisted summary and named by
        # its content hash, so the link pins the exact evidence this report was checked
        # against: a later report never rewrites the file an earlier report points to.
        chart = str(chart_id)
        if chart not in listed_charts or not _CHART_ID.fullmatch(chart):
            raise ServiceError(f"Unknown chart {chart!r} in analysis summary", status_code=409)
        from analysis.charts import render_chart

        try:
            data = render_chart(
                study=study_dir.name,
                chart_id=chart,
                ext="png",
                results_dir=ctx.resolved_results_dir(),
                summary=summary,
            )
        except (FileNotFoundError, ValueError, KeyError) as exc:
            raise ServiceError(
                f"Chart {chart!r} could not be rendered from the analysis summary",
                status_code=409,
            ) from exc
        name = f"{chart}-{hashlib.sha256(data).hexdigest()[:16]}.png"
        linked_charts[name] = data
        return f"{REPORT_CHART_DIR}/{name}"

    template_sources: dict[str, str] = {}

    def render(name: str, *, standalone: bool = True) -> str:
        # ``standalone`` is False when a template is included in another (the summary), so
        # a section the host report already carries (study caveats) is not repeated.
        loaded = env.get_template(f"{name}.md.j2")
        source = env.loader.get_source(env, f"{name}.md.j2")[0] if env.loader else ""
        template_sources[f"{name}.md.j2"] = hashlib.sha256(source.encode("utf-8")).hexdigest()
        return loaded.render(
            standalone=standalone,
            study=study_yaml,
            summary=summary,
            analysis=summary,
            fact=fact,
            include_file=include_file,
            text=text,
            study_caveats=study_caveats,
            chart_link=chart_link,
            method_current=method_current,
            analyze_command=analyze_command,
        )

    def include_file(identifier: str) -> str:
        if identifier in {"leaderboard", "limitations", "hypotheses"}:
            return render(identifier, standalone=False)
        return ""

    raw_content = render(template)
    content = raw_content.replace(prose_sentinel, "")
    # Producer-owned provenance, whatever the template displays: every section checks the
    # inputs fingerprint, and the run id when the summary records one, so the bundle
    # manifest (built from these checked rows) always names the exact analysis snapshot.
    # They are fact rows, so the generation marker covers them.
    checked = {claim["source"] for claim in claims}
    if "/inputs_fingerprint" not in checked:
        claims.append(
            {
                "claim": "Inputs fingerprint (report provenance)",
                "source": "/inputs_fingerprint",
                "value": summary["inputs_fingerprint"],
            }
        )
    if summary.get("run_id") is not None and "/run_id" not in checked:
        claims.append(
            {
                "claim": "Run id (report provenance)",
                "source": "/run_id",
                "value": summary["run_id"],
            }
        )
    facts = _fact_rows(summary, claims)
    facts.extend(caveat_rows)
    if authored_numbers:
        facts.append(
            {
                "claim": "Study-authored caveat numbers (not in summary.json)",
                "source": caveats_rel,
                "value": ", ".join(dict.fromkeys(authored_numbers)),
                "status": "authored",
            }
        )
    prose_stripped = re.sub(
        re.escape(prose_sentinel) + r".*?" + re.escape(prose_sentinel), "", raw_content, flags=re.S
    )
    if wording_terms.search(content):
        facts.append(
            {"claim": "Comparative wording", "source": "", "value": "", "status": "wording"}
        )

    def numeric_values(value: Any) -> set[str]:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return {str(value)}
        if isinstance(value, dict):
            return set().union(*(numeric_values(item) for item in value.values()))
        if isinstance(value, list):
            return set().union(*(numeric_values(item) for item in value))
        return set()

    tracked_numbers = numeric_values(summary)
    untracked = [
        token
        for token in re.findall(r"(?<![A-Za-z])[0-9]+(?:\.[0-9]+)?", prose_stripped)
        if token not in tracked_numbers and token not in {"0", "1", "95"}
    ]
    if untracked:
        facts.append(
            {
                "claim": "Untracked numeric claim",
                "source": "",
                "value": untracked[0],
                "status": "mismatch",
            }
        )
    if any(row["status"] == "mismatch" for row in facts):
        raise ServiceError("Report blocked: fact_check mismatch", status_code=409)
    if any(row["status"] == "wording" for row in facts) and not ack_wording:
        raise ServiceError("Report blocked: unacknowledged wording issue", status_code=409)
    # Appended after every check above, so it is never read as a prose claim.
    content = (content if content.endswith("\n") else content + "\n") + _generation_marker(
        study=study_dir.name,
        template=template,
        scope=effective_run,
        summary=summary,
        facts=facts,
        caveat_source=caveats_read[0] if caveats_read else None,
        template_sources=template_sources,
        charts=linked_charts,
    )
    try:
        out_path = resolve_contained_path(
            ctx.resolved_reports_dir(), f"{study_dir.name}/{effective_run}/{selected['filename']}"
        )
    except PathContainmentError as exc:
        raise ServiceError("Invalid report output path", status_code=403) from exc
    from analysis._io import atomic_write_bytes, atomic_write_text

    # One publication at a time per study: charts, report and the shared fact_check.md
    # sidecar are written together, so a concurrent writer of another template cannot read
    # the old sidecar and drop this section (or the reverse).
    with publication_lock(ctx, study_dir.name):
        if linked_charts:
            # Confine the folder and every destination to this report's own folder (out_path
            # was already validated against the reports root) before any write: a `charts` or
            # chart-file symlink leading anywhere else, a sibling report included, is refused.
            report_dir = out_path.parent
            # First, before anything is resolved: no symlink at the chart folder or at any chart
            # file, even one pointing at an identical file inside the folder. Resolution would
            # hide the link, and the shareable bundle refuses linked paths, so a report written
            # through one could never be bundled.
            lexical_dir = report_dir / REPORT_CHART_DIR
            if lexical_dir.is_symlink() or any(
                (lexical_dir / name).is_symlink() for name in linked_charts
            ):
                raise ServiceError("Report chart paths must not be symlinks", status_code=403)
            try:
                chart_dir = resolve_contained_path(report_dir, REPORT_CHART_DIR)
                chart_paths = {
                    name: resolve_contained_path(report_dir, f"{REPORT_CHART_DIR}/{name}")
                    for name in linked_charts
                }
                if not all(path.parent == chart_dir for path in chart_paths.values()):
                    raise PathContainmentError("Chart file resolves outside the chart folder")
            except PathContainmentError as exc:
                raise ServiceError("Invalid report chart path", status_code=403) from exc
            chart_dir.mkdir(parents=True, exist_ok=True)
            for name, data in linked_charts.items():
                _write_once(chart_paths[name], data)
        report_bytes = (content if content.endswith("\n") else content + "\n").encode("utf-8")
        atomic_write_bytes(out_path, report_bytes)
        fact_path = out_path.parent / "fact_check.md"
        existing = fact_path.read_text(encoding="utf-8") if fact_path.exists() else "# Fact Check\n"
        # Bind this section to the exact report bytes just written (the report does not contain
        # the fact check, so there is no circular digest). A section left from an earlier or
        # interrupted generation then names a different digest, and the bundle refuses it.
        section = (
            f"{REPORT_DIGEST_LABEL} `{out_path.name}` "
            f"sha256 `{hashlib.sha256(report_bytes).hexdigest()}`\n"
        )
        # The evidence inventory: exactly the companion files this generation wrote and
        # linked, with full digests. The bundle packs these files and nothing else.
        section += f"{EVIDENCE_LABEL} {len(linked_charts)}\n"
        section += "".join(
            f"- `{REPORT_CHART_DIR}/{name}` sha256 `{hashlib.sha256(data).hexdigest()}`\n"
            for name, data in sorted(linked_charts.items())
        )
        section += "\n"
        section += "| Claim | Source | Value | Status |\n|---|---|---:|---|\n"
        section += (
            "\n".join(
                f"| {_table_cell(row['claim'])} | `{_table_cell(row['source'])}` | "
                f"{_table_cell(row['value'])} | {_table_cell(row['status'])} |"
                for row in facts
            )
            + "\n"
        )
        sections = re.split(r"(?m)^## ([^\n]+)\n", existing)
        section_map = {
            sections[index]: sections[index + 1].strip()
            for index in range(1, len(sections) - 1, 2)
            if sections[index] != template
        }
        section_map[template] = section.strip()
        fact_content = (
            "# Fact Check\n\n"
            + "\n\n".join(f"## {item}\n\n{section_map[item]}" for item in sorted(section_map))
            + "\n"
        )
        atomic_write_text(fact_path, fact_content)
    return {
        "study": study_dir.name,
        "run_id": effective_run,
        "file": f"{effective_run}/{selected['filename']}",
        "path": str(out_path),
        "fact_check": facts,
        "content": content,
    }


def get_report(ctx: ServiceContext, study: str, file_rel: str) -> str:
    study_dir = _resolve_study_dir(ctx.resolved_studies_dir(), study, field="study")
    root = ctx.resolved_reports_dir() / study_dir.name
    if not root.exists():
        raise ServiceError(f"No reports found for study {study_dir.name!r}", status_code=404)
    try:
        target = resolve_contained_path(root, file_rel)
    except PathContainmentError as exc:
        raise ServiceError("Invalid report path", status_code=403) from exc
    if not target.is_file():
        raise ServiceError("Report file not found", status_code=404)
    return target.read_text(encoding="utf-8")
