"""Canonical report evidence shared by the report generator and the report bundler.

A generated report is ``body + "\\n" + marker line``, where the marker line is
``<!-- crucible-generation-sha256: <hex> -->\\n`` and ``<hex>`` is the SHA-256 of the
canonical evidence payload. The payload is strict JSON (one deterministic serialization)
stored verbatim in a fenced ``json crucible-evidence`` block of the template's section in
``fact_check.md``. It records the provenance, the SHA-256 of the exact body bytes, the
template-source digests, the caveat binding, every checked fact row and the evidence
inventory. The visible section (digest line, inventory and fact table) is a rendering of
that payload, so a verifier recomputes it byte for byte instead of trusting any line.

This binding is unkeyed: whoever can write the report folder can rewrite the body,
payload, marker and sidecar consistently. It detects a report or sidecar changed on its
own (or left from another generation), not a full self-consistent rewrite; external pins
on a captured copy protect it afterwards.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any

EVIDENCE_FORMAT = "crucible-report-evidence/1"

# First line of each template's fact-check section: the SHA-256 of the whole report file.
REPORT_DIGEST_LABEL = "Report file:"
EVIDENCE_LABEL = "Evidence files:"
PAYLOAD_LABEL = "Evidence payload (canonical JSON; the report's generation marker is its SHA-256):"
PAYLOAD_FENCE = "```json crucible-evidence"

MARKER_PREFIX = "<!-- crucible-generation-sha256: "
MARKER_SUFFIX = " -->"
# The marker is the report's single final line, after exactly one delimiter newline. The
# body is every byte before that delimiter, unchanged (no whitespace normalization).
_REPORT_TAIL = re.compile(rb"\n<!-- crucible-generation-sha256: ([0-9a-f]{64}) -->\n\Z")

SHA256 = re.compile(r"[0-9a-f]{64}")
# Run ids and analysis versions: the run-id grammar, matched in full (no trailing newline).
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_STUDY = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*")
_TEMPLATE = re.compile(r"[a-z0-9_]+")
_TEMPLATE_SOURCE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._/-]*\.j2")
CHART_PATH = re.compile(r"charts/[A-Za-z0-9_-]+-([0-9a-f]{16})\.png")
FACT_STATUSES = frozenset({"match", "applied", "omitted", "authored", "wording"})
CAVEAT_STATUSES = frozenset({"absent", "applied", "omitted"})
_PAYLOAD_KEYS = frozenset(
    {
        "format",
        "study",
        "template",
        "report",
        "output",
        "requested_scope",
        "run_id",
        "inputs_fingerprint",
        "analysis_version",
        "report_body_sha256",
        "template_sources",
        "caveats",
        "facts",
        "inventory",
    }
)
_FACT_KEYS = frozenset({"claim", "source", "value", "expected", "status"})
_CAVEAT_KEYS = frozenset({"source_sha256", "bound_inputs_fingerprint", "status"})


class EvidenceError(ValueError):
    """Evidence that does not follow the canonical grammar or schema."""


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_bytes(payload: Any) -> bytes:
    """The one serialization: sorted keys, no spaces, ASCII, no NaN/Infinity, no fallback.

    Raises TypeError or ValueError for a value that is not plain finite JSON.
    """
    require_plain_json(payload)
    try:
        return json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
        ).encode("ascii")
    except (ValueError, TypeError, RecursionError) as exc:
        raise EvidenceError("evidence payload is not valid canonical JSON") from exc


def require_plain_json(value: Any) -> None:
    """Bounded iterative validation; never coerce Python containers or keys."""
    pending = [(value, 0)]
    while pending:
        item, depth = pending.pop()
        if depth > 100:
            raise EvidenceError("evidence payload exceeds the JSON depth limit")
        if type(item) is dict:
            if not all(type(key) is str for key in item):
                raise EvidenceError("evidence payload is not plain JSON")
            pending.extend((child, depth + 1) for child in item.values())
        elif type(item) is list:
            pending.extend((child, depth + 1) for child in item)
        elif type(item) is float:
            if not math.isfinite(item):
                raise EvidenceError("evidence payload is not finite JSON")
        elif item is not None and type(item) not in (str, int, bool):
            raise EvidenceError("evidence payload is not plain JSON")


def json_equal(left: Any, right: Any) -> bool:
    """JSON numbers compare numerically, but booleans are not numbers."""
    require_plain_json(left)
    require_plain_json(right)
    pending = [(left, right)]
    while pending:
        a, b = pending.pop()
        if type(a) in (int, float) and type(b) in (int, float):
            if a != b:
                return False
        elif type(a) is not type(b):
            return False
        elif type(a) is dict:
            if a.keys() != b.keys():
                return False
            pending.extend((a[key], b[key]) for key in a)
        elif type(a) is list:
            if len(a) != len(b):
                return False
            pending.extend(zip(a, b, strict=True))
        elif a != b:
            return False
    return True


def _reject_constant(token: str) -> Any:
    raise EvidenceError(f"evidence payload contains the non-JSON constant {token}")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise EvidenceError(f"evidence payload repeats the key {key!r}")
        result[key] = value
    return result


def parse_payload(raw: bytes) -> dict[str, Any]:
    """Parse and validate stored payload bytes; they must be exactly the canonical form."""
    try:
        text = raw.decode("ascii")
        payload = json.loads(
            text, parse_constant=_reject_constant, object_pairs_hook=_unique_object
        )
    except EvidenceError:
        raise
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise EvidenceError("evidence payload is not valid canonical JSON") from exc
    try:
        canonical = canonical_bytes(payload)
    except (TypeError, ValueError) as exc:  # pragma: no cover - parsed JSON is serializable
        raise EvidenceError("evidence payload is not valid canonical JSON") from exc
    if canonical != raw:
        raise EvidenceError("evidence payload is not in canonical form")
    validate_payload(payload)
    checked: dict[str, Any] = payload
    return checked


def _is_hex(value: Any) -> bool:
    return isinstance(value, str) and SHA256.fullmatch(value) is not None


def is_identifier(value: Any) -> bool:
    return isinstance(value, str) and IDENTIFIER.fullmatch(value) is not None


def scope_problem(scope: Any) -> str | None:
    """Why ``scope`` is not a recorded requested scope (None when it is one)."""
    if not isinstance(scope, dict):
        return "it is not an object"
    if scope == {"kind": "pooled"}:
        return None
    if set(scope) == {"kind", "run_id"} and scope.get("kind") == "run":
        return None if is_identifier(scope["run_id"]) else "its run_id is not a valid run id"
    return "it is neither {kind: pooled} nor {kind: run, run_id}"


def validate_payload(payload: Any) -> None:
    """Schema and internal consistency of a parsed payload (raises EvidenceError)."""

    def fail(reason: str) -> None:
        raise EvidenceError(f"evidence payload {reason}")

    require_plain_json(payload)
    if not isinstance(payload, dict) or set(payload) != _PAYLOAD_KEYS:
        fail("does not have exactly the required fields")
    if payload["format"] != EVIDENCE_FORMAT:
        fail(f"has an unknown format {payload['format']!r}")
    study, template = payload["study"], payload["template"]
    if not isinstance(study, str) or not _STUDY.fullmatch(study) or study in {".", ".."}:
        fail("names an invalid study")
    if not isinstance(template, str) or not _TEMPLATE.fullmatch(template):
        fail("names an invalid template")
    if payload["report"] != f"{template}.md":
        fail("names a report file that is not its template's")
    output = payload["output"]
    if not (output == "latest" or is_identifier(output)):
        fail("names an invalid report folder")
    scope, run_id = payload["requested_scope"], payload["run_id"]
    if scope is not None and scope_problem(scope) is not None:
        fail("records an invalid requested scope")
    if run_id is not None and not is_identifier(run_id):
        fail("records an invalid run id")
    if isinstance(scope, dict) and scope.get("kind") == "run":
        if run_id != scope["run_id"] or output != scope["run_id"]:
            fail("records contradictory run-scope identities")
    elif output != "latest":
        fail("records a run report folder for a pooled or unrecorded scope")
    if not _is_hex(payload["inputs_fingerprint"]):
        fail("records no valid inputs fingerprint")
    version = payload["analysis_version"]
    if version is not None and not is_identifier(version):
        fail("records an invalid analysis version")
    if not _is_hex(payload["report_body_sha256"]):
        fail("records no valid report body digest")
    sources = payload["template_sources"]
    if (
        not isinstance(sources, dict)
        or f"{template}.md.j2" not in sources
        or not all(
            isinstance(name, str) and _TEMPLATE_SOURCE.fullmatch(name) and _is_hex(digest)
            for name, digest in sources.items()
        )
    ):
        fail("records invalid template-source digests")
    caveats = payload["caveats"]
    if caveats is not None:
        if not isinstance(caveats, dict) or set(caveats) != _CAVEAT_KEYS:
            fail("records an invalid caveat binding")
        status, source, bound = (
            caveats["status"],
            caveats["source_sha256"],
            caveats["bound_inputs_fingerprint"],
        )
        if not isinstance(status, str) or status not in CAVEAT_STATUSES:
            fail("records an invalid caveat status")
        if (source is None) != (status == "absent") or (source is not None and not _is_hex(source)):
            fail("records an invalid caveat source digest")
        if bound is not None and not _is_hex(bound):
            fail("records an invalid caveat binding")
        if status == "applied" and bound != payload["inputs_fingerprint"]:
            fail("applies caveats bound to another analysis")
        if status == "absent" and bound is not None:
            fail("records a binding for absent caveats")
    facts = payload["facts"]
    if not isinstance(facts, list):
        fail("records no fact rows")
    for row in facts:
        if (
            not isinstance(row, dict)
            or set(row) != _FACT_KEYS
            or not isinstance(row["claim"], str)
            or not isinstance(row["source"], str)
            or not isinstance(row["status"], str)
            or row["status"] not in FACT_STATUSES
        ):
            fail("has an invalid or unchecked fact row")
        if (
            row["status"] == "match"
            and row["expected"] is not None
            and not json_equal(row["value"], row["expected"])
        ):
            fail(
                "has a matching fact row whose value differs from expected and "
                "disagrees with its provenance"
            )
    # Complete provenance: the producer checks the fingerprint (and a non-null run id) in
    # every section, and every provenance row must agree with the payload's own fields.
    provenance = {
        "/inputs_fingerprint": payload["inputs_fingerprint"],
        "/run_id": run_id,
        "/analysis_version": version,
    }
    seen: set[str] = set()
    for row in facts:
        if row["source"] in provenance:
            if row["status"] != "match" or row["value"] != provenance[row["source"]]:
                fail(f"has a {row['source']} row that disagrees with its provenance")
            seen.add(row["source"])
    if "/inputs_fingerprint" not in seen or (run_id is not None and "/run_id" not in seen):
        fail("lacks a checked provenance row")
    inventory = payload["inventory"]
    if not isinstance(inventory, list):
        fail("records no evidence inventory")
    folded: list[str] = []
    for item in inventory:
        if not isinstance(item, dict) or set(item) != {"path", "sha256"}:
            fail("has an invalid inventory entry")
        path, digest = item["path"], item["sha256"]
        match = CHART_PATH.fullmatch(path) if isinstance(path, str) else None
        if match is None or not _is_hex(digest) or match.group(1) != digest[:16]:
            fail(f"has an inventory entry {path!r} that is not a generated chart")
        folded.append(path.casefold())
    if folded != sorted(set(folded)):
        fail("has a duplicated or unsorted evidence inventory")


def table_cell(value: Any) -> str:
    """Display form of a fact-check value inside one Markdown table cell.

    Newlines become ``<br>`` and pipes are escaped so a multi-line value stays inside its
    row. Display only: the payload keeps the exact value.
    """
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    return text.replace("|", "\\|").replace("\n", "<br>")


def render_section(
    report_name: str, report_sha256: str, raw: bytes, payload: dict[str, Any]
) -> str:
    """The template's fact-check section, rendered from the payload (and nothing else)."""
    lines = [
        f"{REPORT_DIGEST_LABEL} `{report_name}` sha256 `{report_sha256}`",
        PAYLOAD_LABEL,
        PAYLOAD_FENCE,
        raw.decode("ascii"),
        "```",
        f"{EVIDENCE_LABEL} {len(payload['inventory'])}",
        *(f"- `{item['path']}` sha256 `{item['sha256']}`" for item in payload["inventory"]),
        "",
        "| Claim | Source | Value | Status |",
        "|---|---|---:|---|",
        *(
            f"| {table_cell(row['claim'])} | `{table_cell(row['source'])}` | "
            f"{table_cell(row['value'])} | {table_cell(row['status'])} |"
            for row in payload["facts"]
        ),
    ]
    return "\n".join(lines) + "\n"


_SECTION_PAYLOAD = re.compile(
    r"\AReport file: `[^`\n]+` sha256 `[0-9a-f]{64}`\n"
    + re.escape(PAYLOAD_LABEL)
    + r"\n"
    + re.escape(PAYLOAD_FENCE)
    + r"\n([^\n]*)\n```\n"
)


def section_payload(section: str) -> bytes:
    """The stored payload bytes of a section (its first fenced evidence block)."""
    match = _SECTION_PAYLOAD.match(section)
    if match is None:
        raise EvidenceError("the fact-check section has no evidence payload block")
    try:
        return match.group(1).encode("ascii")
    except UnicodeEncodeError as exc:
        raise EvidenceError("evidence payload is not valid canonical JSON") from exc


def join_report(body: bytes, marker_hex: str) -> bytes:
    if MARKER_PREFIX.encode() in body:
        raise EvidenceError("the report body contains generation-marker text")
    return body + b"\n" + f"{MARKER_PREFIX}{marker_hex}{MARKER_SUFFIX}\n".encode("ascii")


def split_report(report: bytes) -> tuple[bytes, str]:
    """``(body, marker hex)`` of a report; exactly one marker, as its final line."""
    match = _REPORT_TAIL.search(report)
    if match is None:
        raise EvidenceError("the report does not end with exactly one generation marker line")
    body = report[: match.start()]
    if MARKER_PREFIX.encode() in body:
        raise EvidenceError("the report has more than one generation marker")
    return body, match.group(1).decode("ascii")


def verify_section(section: str, *, report_name: str, report_bytes: bytes) -> dict[str, Any]:
    """Verify a template's section against the exact report bytes; return its payload.

    Checks, in order: the canonical payload; the report's marker is the payload's SHA-256;
    the report body (the bytes before the marker) has the payload's body digest; and the
    whole section equals its rendering from the payload with this report's digest.
    """
    raw = section_payload(section)
    payload = parse_payload(raw)
    if payload["report"] != report_name:
        raise EvidenceError("the evidence payload describes another report file")
    body, marker = split_report(report_bytes)
    if marker != sha256_hex(raw):
        raise EvidenceError("the report's generation marker does not match the evidence payload")
    if sha256_hex(body) != payload["report_body_sha256"]:
        raise EvidenceError("the report body does not match the evidence payload")
    expected = render_section(report_name, sha256_hex(report_bytes), raw, payload)
    if section != expected:
        raise EvidenceError(
            "the fact-check section is not the rendering of its evidence payload (edited, "
            "duplicated or extra content)"
        )
    return payload
