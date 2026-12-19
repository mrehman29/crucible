"""Generic Jinja report rendering with atomic fact-checked publication."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tempfile
from importlib import resources
from pathlib import Path
from typing import Any

from jinja2 import BaseLoader, Environment, StrictUndefined, TemplateNotFound
from jinja2.loaders import split_template_path

from crucible.config import load_raw_yaml
from crucible.runner import validate_run_id
from crucible.security import (
    PathContainmentError,
    analysis_recovery_command,
    first_occupying_entry,
    input_error_status,
    occupancy_from_error,
    occupancy_recovery,
    read_regular_bytes,
    regular_input_path,
    resolve_contained_path,
)
from crucible.service import ServiceContext, ServiceError
from crucible.service import report_evidence as evidence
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
            status = "match" if evidence.json_equal(expected, claim["value"]) else "mismatch"
        except (KeyError, IndexError, StopIteration, ValueError, TypeError, AttributeError):
            expected = None
            status = "mismatch"
        rows.append({**claim, "value": claim["value"], "expected": expected, "status": status})
    return rows


# Shared with the bundler: labels, the marker grammar and the canonical evidence payload.
REPORT_DIGEST_LABEL = evidence.REPORT_DIGEST_LABEL
EVIDENCE_LABEL = evidence.EVIDENCE_LABEL
GENERATION_MARKER_PREFIX = evidence.MARKER_PREFIX
# Last line of every generated report: the SHA-256 of its canonical evidence payload.
GENERATION_MARKER = re.compile(r"<!-- crucible-generation-sha256: ([0-9a-f]{64}) -->\n\Z")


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
        return read_regular_bytes(candidate, max_bytes=_STUDY_CAVEATS_MAX_BYTES).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ServiceError("Study caveats file is not valid UTF-8", status_code=422) from exc
    except (OSError, ValueError) as exc:
        raise ServiceError("Study caveats file cannot be captured safely", status_code=422) from exc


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
            try:
                existing = read_regular_bytes(path)
            except (OSError, ValueError) as exc:
                raise ServiceError(
                    f"Report chart {path.name} cannot be captured safely", status_code=409
                ) from exc
            if existing != data:
                raise ServiceError(
                    f"Report chart {path.name} already exists with different content",
                    status_code=409,
                ) from None
    finally:
        tmp.unlink(missing_ok=True)


def _preflight_report_destinations(
    root: Path, study: str, output: str, filename: str, charts: dict[str, bytes]
) -> Path:
    """Static report-entry checks before the first write; not multiwrite atomicity."""

    def refuse(name: str, *, link: bool = False) -> None:
        reason = " paths must not be symlinks;" if link else " is unavailable;"
        raise ServiceError(
            f"Report destination {name}{reason} remove or rename "
            "the occupying entry under the configured reports directory, then regenerate",
            status_code=403 if link and not name.endswith("/fact_check.md") else 409,
        )

    try:
        if not stat.S_ISDIR(root.stat().st_mode):
            refuse(".")
    except FileNotFoundError:
        pass
    except OSError:
        refuse(".")
    try:
        resolved_root = root.resolve()
    except OSError:
        refuse(".")
    folder = resolved_root / study / output
    entries = [
        (resolved_root / study, ".", True),
        (folder, ".", True),
        *([(folder / REPORT_CHART_DIR, REPORT_CHART_DIR, True)] if charts else []),
        (folder / filename, filename, False),
        (folder / "fact_check.md", "fact_check.md", False),
    ]
    entries.extend(
        (folder / REPORT_CHART_DIR / name, f"{REPORT_CHART_DIR}/{name}", False) for name in charts
    )
    for path, name, directory in entries:
        name = path.relative_to(resolved_root).as_posix()
        try:
            mode = path.lstat().st_mode
        except FileNotFoundError:
            continue
        except OSError:
            refuse(name)
        if stat.S_ISLNK(mode):
            refuse(name, link=True)
        if not (stat.S_ISDIR(mode) if directory else stat.S_ISREG(mode)):
            refuse(name)
    return folder / filename


# Display form of a fact-check value in one Markdown table cell (shared with the bundler).
_table_cell = evidence.table_cell


def _read_template_bytes(path: Path) -> bytes:
    """Read one template file. Called once per template name per generation."""
    return read_regular_bytes(path)


class _CapturedTemplates(BaseLoader):
    """Jinja loader over one template folder that reads each template once per generation.

    Every access (``include_file``, and native ``include``/``import``/``extends``) goes
    through ``get_source``: the first access reads the file's bytes, records their SHA-256
    and keeps the decoded text; later accesses reuse that text. What is compiled and what
    is hashed are therefore the same captured bytes, even if the file changes meanwhile.
    """

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.sources: dict[str, str] = {}
        self.digests: dict[str, str] = {}

    def get_source(self, environment: Environment, template: str) -> tuple[str, str | None, Any]:
        if ".." in template.split("/"):
            raise ServiceError(f"Unsafe or invalid report template {template!r}", status_code=422)
        normalized = "/".join(split_template_path(template))
        if normalized not in self.sources:
            try:
                path = regular_input_path(self.directory, normalized)
                data = _read_template_bytes(path)
                source = data.decode("utf-8")
            except FileNotFoundError as exc:
                raise TemplateNotFound(template) from exc
            except (OSError, ValueError, TemplateNotFound) as exc:
                raise ServiceError(
                    f"Unsafe or invalid report template {template!r}", status_code=422
                ) from exc
            self.sources[normalized] = source
            self.digests[normalized] = evidence.sha256_hex(data)
        return self.sources[normalized], None, lambda: True


def _validate_provenance(summary: dict[str, Any], study: str, request_run: str | None) -> None:
    """Refuse malformed producer provenance before anything reads, renders or writes it.

    Fingerprint: required lowercase SHA-256. ``analysis_version`` and ``requested_scope``
    may be absent (legacy analyses), but when present must be well formed. ``run_id`` may be
    absent or null. The recovery command uses only the validated request, never these values.
    """
    rerun = f"crucible analyze --study {study}"
    if request_run is not None:
        rerun += f" --run-id {request_run}"
    rerun += " --force"

    def refuse(problem: str) -> None:
        raise ServiceError(
            f"The persisted analysis {problem}, so a report cannot name the analysis it "
            f"describes; re-run `{rerun}` and regenerate the report",
            status_code=409,
        )

    fingerprint = summary.get("inputs_fingerprint")
    if not isinstance(fingerprint, str) or not evidence.SHA256.fullmatch(fingerprint):
        refuse("records no valid inputs fingerprint (a lowercase SHA-256)")
    if "analysis_version" in summary and not evidence.is_identifier(summary["analysis_version"]):
        refuse("records an invalid analysis version")
    if "requested_scope" in summary and evidence.scope_problem(summary["requested_scope"]):
        refuse("records an invalid requested scope")
    recorded_run = summary.get("run_id")
    if recorded_run is not None and not evidence.is_identifier(recorded_run):
        refuse("records an invalid run id")
    scope = summary.get("requested_scope")
    if isinstance(scope, dict) and scope.get("kind") == "run" and scope["run_id"] != recorded_run:
        refuse("records contradictory run identities")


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
    command = analysis_recovery_command(
        study_dir.name, effective_run if run_id is not None else None
    )

    def incomplete() -> ServiceError:
        return ServiceError(
            f"Analysis summary is incomplete; re-run `{command}` and regenerate the report",
            status_code=409,
        )

    try:
        occupying = first_occupying_entry(
            ctx.resolved_results_dir(), f"{study_dir.name}/analysis/summary.json"
        )
        if occupying is not None:
            raise ServiceError(occupancy_recovery(occupying, command), status_code=409)
        summary_path = regular_input_path(analysis_dir, "summary.json")
        summary = json.loads(read_regular_bytes(summary_path).decode("utf-8"))
        evidence.require_plain_json(summary)
    except (OSError, ValueError, RecursionError) as exc:
        occupying = occupancy_from_error(
            ctx.resolved_results_dir(), f"{study_dir.name}/analysis/summary.json", exc
        )
        if occupying is not None:
            raise ServiceError(occupancy_recovery(occupying, command), status_code=409) from exc
        raise incomplete() from exc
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
        raise incomplete()
    # Provenance shapes first: nothing below may hash, look up, render or write them unchecked.
    _validate_provenance(summary, study_dir.name, run_id and effective_run)
    if summary.get("study") != study_dir.name:
        raise ServiceError(
            f"The persisted analysis names a different study; re-run `{command}` "
            "and regenerate the report",
            status_code=409,
        )
    if run_id is not None and summary.get("run_id") != effective_run:
        raise ServiceError(
            "Requested run_id does not match persisted analysis; re-analyse with --run-id",
            status_code=409,
        )
    # The requested scope, when recorded, decides which reports this analysis may produce.
    # ``run_id`` is only the run that supplied the data: a pooled analysis of a study with
    # one run has it too, and that does not make the analysis run-scoped.
    scope = summary.get("requested_scope")
    if run_id is not None:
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
                f"{effective_run!r}; re-analyse with `crucible analyze --study "
                f"{study_dir.name} --run-id {effective_run} --force`",
                status_code=409,
            )
    elif scope is not None and scope.get("kind") == "run":
        raise ServiceError(
            f"The persisted analysis was requested for {_scope_text(scope)}, not all runs "
            f"pooled; re-analyse with `crucible analyze --study {study_dir.name} --force` "
            f"for a pooled report, or generate this run's report with `--run-id "
            f"{scope['run_id']}`",
            status_code=409,
        )
    from analysis import CURRENT_METHOD_VERSIONS

    # Commands that reproduce this report's scope: the validated request only.
    scope_args = f" --run-id {effective_run}" if run_id is not None else ""

    def report_command(name: str) -> str:
        return f"crucible report --study {study_dir.name} --template {name}{scope_args}"

    analyze_command = f"crucible analyze --study {study_dir.name}{scope_args} --force"
    if scope is None:
        scope_label = "an unrecorded scope"
    elif scope["kind"] == "pooled":
        scope_label = "all runs pooled"
    else:
        scope_label = f"run `{scope['run_id']}`"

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

    # One template folder per generation, every template read once (see _CapturedTemplates).
    loader = _CapturedTemplates(_template_dir(ctx))
    env = Environment(loader=loader, undefined=StrictUndefined, autoescape=False)
    env.filters["text"] = text
    # Text inside a Markdown table cell: pipes escaped and line breaks flattened, so a label
    # such as ``A|B`` cannot add a column. Display only; fact pointers keep the raw values.
    env.filters["cell"] = lambda value: text(_table_cell(value))

    caveats_rel = f"studies/{study_dir.name}/{STUDY_CAVEATS_FILENAME}"
    authored_numbers: list[str] = []
    caveat_rows: list[dict[str, Any]] = []
    caveats_read: list[str | None] = []
    # The caveat binding as this generation evaluated it (None: no template rendered them).
    caveat_state: dict[str, Any] = {}

    def study_caveats(after_limitations: bool = True) -> str:
        # Rendered only where a template asks for it, so its facts land in that
        # template's fact check and nowhere else. The file is also read (and validated)
        # only then, so a broken limitations.md cannot block a template without caveats.
        if not caveats_read:
            caveats_read.append(read_study_caveats(study_dir))
        caveats_source = caveats_read[0]
        if caveats_source is None:
            caveat_state.update(source_sha256=None, bound_inputs_fingerprint=None, status="absent")
            return ""
        bound, body = split_caveats_binding(caveats_source)
        current = summary.get("inputs_fingerprint")
        caveat_state.update(
            source_sha256=evidence.sha256_hex(caveats_source.encode("utf-8")),
            bound_inputs_fingerprint=bound,
            status="applied" if bound is not None and bound == current else "omitted",
        )
        if bound is None or bound != current:
            # Caveats describe one analysis snapshot; never apply them to other data. The
            # generic limitations and the rest of the report are still produced.
            # The requested scope (never the run that supplied the data).
            scope = scope_label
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

    def render(name: str, *, standalone: bool = True) -> str:
        # ``standalone`` is False when a template is included in another (the summary), so
        # a section the host report already carries (study caveats) is not repeated.
        loaded = env.get_template(f"{name}.md.j2")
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
    if scope is None:
        # A legacy analysis that predates recorded scopes (pooled requests only: a run-scoped
        # report was refused above). Say so instead of inferring a scope from its run id.
        raw_content = (
            text(
                "> **Scope not recorded.** This analysis does not record its requested scope, "
                "so this report cannot confirm that it describes all runs pooled; re-run "
                f"`{analyze_command}` to record it."
            )
            + "\n\n"
            + raw_content
        )
    content = raw_content.replace(prose_sentinel, "")
    # Producer-owned provenance, whatever the template displays: every section checks the
    # inputs fingerprint, and the run id when the summary records one. They are fact rows
    # of the evidence payload, which must hold them (and agree with them), so the payload,
    # its marker and the bundle manifest always name the exact analysis snapshot.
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
        numbers: set[str] = set()
        pending = [value]
        while pending:
            item = pending.pop()
            if isinstance(item, (int, float)) and not isinstance(item, bool):
                numbers.add(str(item))
            elif isinstance(item, dict):
                pending.extend(item.values())
            elif isinstance(item, list):
                pending.extend(item)
        return numbers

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
    # The canonical evidence payload, built and verified before anything is written. The
    # report is ``body + "\n" + marker`` and the marker is the payload's SHA-256, so the
    # payload binds the exact body bytes, and the sidecar section is its rendering.
    body = (content if content.endswith("\n") else content + "\n").encode("utf-8")
    payload = {
        "format": evidence.EVIDENCE_FORMAT,
        "study": study_dir.name,
        "template": template,
        "report": selected["filename"],
        "output": effective_run,
        "requested_scope": scope,
        "run_id": summary.get("run_id"),
        "inputs_fingerprint": summary["inputs_fingerprint"],
        "analysis_version": summary.get("analysis_version"),
        "report_body_sha256": evidence.sha256_hex(body),
        "template_sources": dict(sorted(loader.digests.items())),
        "caveats": dict(caveat_state) if caveat_state else None,
        "facts": [
            {key: row.get(key) for key in ("claim", "source", "value", "expected", "status")}
            for row in facts
        ],
        "inventory": [
            {"path": f"{REPORT_CHART_DIR}/{name}", "sha256": evidence.sha256_hex(data)}
            for name, data in sorted(linked_charts.items())
        ],
    }
    try:
        payload_raw = evidence.canonical_bytes(payload)
    except (TypeError, ValueError) as exc:
        raise ServiceError(
            "Report blocked: a checked fact is not finite JSON (for example NaN or Infinity "
            f"in summary.json), so its evidence cannot be recorded; re-run `{analyze_command}` "
            "and regenerate the report",
            status_code=409,
        ) from exc
    try:
        payload = evidence.parse_payload(payload_raw)
        report_bytes = evidence.join_report(body, evidence.sha256_hex(payload_raw))
    except evidence.EvidenceError as exc:
        raise ServiceError(f"Report blocked: {exc}", status_code=409) from exc
    from analysis._io import atomic_write_bytes, atomic_write_text

    # One publication at a time per study: charts, report and the shared fact_check.md
    # sidecar are written together, so a concurrent writer of another template cannot read
    # the old sidecar and drop this section (or the reverse).
    with publication_lock(ctx, study_dir.name):
        out_path = _preflight_report_destinations(
            ctx.resolved_reports_dir(),
            study_dir.name,
            effective_run,
            selected["filename"],
            linked_charts,
        )
        fact_path = out_path.parent / "fact_check.md"
        try:
            existing = read_regular_bytes(fact_path, max_bytes=16 * 1024 * 1024).decode("utf-8")
        except FileNotFoundError:
            existing = "# Fact Check\n"
        except (OSError, ValueError) as exc:
            raise ServiceError(
                "Report blocked: existing fact_check.md cannot be captured as regular UTF-8",
                status_code=409,
            ) from exc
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
        # Bound to the exact report bytes (the report does not contain the fact check, so
        # there is no circular digest); assemble and bound the sidecar before any output write.
        section = evidence.render_section(
            selected["filename"], evidence.sha256_hex(report_bytes), payload_raw, payload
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
        if len(fact_content.encode("utf-8")) > 16 * 1024 * 1024:
            raise ServiceError("Report blocked: fact_check.md exceeds 16 MiB", status_code=409)
        if linked_charts:
            for name, data in linked_charts.items():
                _write_once(chart_paths[name], data)
        atomic_write_bytes(out_path, report_bytes)
        atomic_write_text(fact_path, fact_content)
    return {
        "study": study_dir.name,
        "run_id": effective_run,
        "file": f"{effective_run}/{selected['filename']}",
        "path": str(out_path),
        "fact_check": facts,
        "content": report_bytes.decode("utf-8"),
    }


def get_report(ctx: ServiceContext, study: str, file_rel: str) -> str:
    try:
        study_dir = _resolve_study_dir(ctx.resolved_studies_dir(), study, field="study")
        root = ctx.resolved_reports_dir() / study_dir.name
        if root.is_symlink():
            raise ServiceError("Invalid or unavailable report file", status_code=403)
        if not root.exists():
            raise ServiceError(f"No reports found for study {study_dir.name!r}", status_code=404)
        target = regular_input_path(root, file_rel)
        return read_regular_bytes(target).decode("utf-8")
    except (OSError, ValueError) as exc:
        status = input_error_status(exc)
        raise ServiceError(
            "Report file not found" if status == 404 else "Invalid or unavailable report file",
            status_code=status,
        ) from exc
