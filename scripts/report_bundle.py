"""Bundle one generated report with only the local files it links to.

A report folder such as ``report/<study>/latest`` keeps every content-addressed companion
chart ever written there, including charts of earlier reports (which may hold other runs'
aggregates, for example pooled private-seed results). Archiving the whole folder would
publish all of them. This tool instead parses the selected report's Markdown and packs:

* the report file itself;
* the evidence files of this generation only: the inventory (paths and full SHA-256) that
  the generator wrote into the report's own ``fact_check.md`` section, bound to the report
  by that section's report digest. Each must be a regular file inside the report folder
  (no symlinks, no ``..``, no absolute paths) matching its digest. A local link that is
  not in the inventory (a retained chart of an earlier generation, the shared
  ``fact_check.md``, another report, a file named in study caveats) refuses the bundle;
  there is no way to add other files;
* ``FACT_CHECK.md``: only this report's own section of the folder's ``fact_check.md``, and
  only if that section names the SHA-256 of the exact report bytes read (same generation);
* ``MANIFEST.json``: the report path, template, the run id and inputs fingerprint as this
  report's fact check states them (null when it states neither), and every file's SHA-256.

Nothing else from the folder is included. The archive is written once and never replaces
an existing file.

The publisher bundles the generation they reviewed, never whatever ``latest`` holds later.
First capture it: ``--capture-review DIR`` reads the report once, verifies the whole
generation, writes exactly the bundle contents to the new folder ``DIR`` (no-overwrite,
read-only files) and prints two digests of that captured copy: the report's SHA-256 and
the SHA-256 of its ``MANIFEST.json``, which lists the digest of every file in the folder
(report, ``FACT_CHECK.md`` and charts) and the provenance. Record both, review the files in
``DIR``, then bundle that folder with ``--review DIR --expected-report-sha256 <report digest>
--expected-manifest-sha256 <manifest digest>``. The manifest bytes are checked against the
pinned digest before anything in the folder is trusted, so any change to any captured file
(including the fact check and the provenance it states) is refused, and a report replaced at
``latest`` after the capture cannot reach the archive. If a capture fails, the files it
wrote are removed; if it was killed, delete ``DIR`` and capture again (a partial folder is
always refused by ``--review``).

Usage (from the repository root, after ``crucible report``)::

    uv run python scripts/report_bundle.py --report report/<study>/latest/summary.md \
        --capture-review review/<study>-summary
    # record both printed digests, review the files in review/<study>-summary, then:
    uv run python scripts/report_bundle.py --review review/<study>-summary \
        --expected-report-sha256 <report digest> \
        --expected-manifest-sha256 <manifest digest> --out <study>-report.tgz

``--report R --expected-report-sha256 D --out X`` bundles straight from the report folder
and refuses any report whose SHA-256 is not ``D``. It pins the report bytes only (the fact
check is re-verified against them but not pinned), so it is not the reviewed workflow; take
``D`` only from a captured copy you reviewed, never by hashing ``latest`` after reviewing it.
"""

from __future__ import annotations

import argparse
import contextlib
import gzip
import hashlib
import io
import json
import os
import re
import stat
import sys
import tarfile
import tempfile
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

from crucible.security import PathContainmentError, resolve_contained_path
from crucible.service import ServiceContext
from markdown_it import MarkdownIt

_SHA256 = re.compile(r"[0-9a-f]{64}")
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_FINGERPRINT_ROW = re.compile(
    r"^\| [^|]* \| `/inputs_fingerprint` \| ([0-9a-f]{64}) \| match \|$", re.M
)
_RUN_ROW = re.compile(r"^\| [^|]* \| `/run_id` \| ([A-Za-z0-9._-]+) \| match \|$", re.M)
# First line of a template's fact-check section, written by the report generator.
_DIGEST_LINE = re.compile(r"\AReport file: `([^`\n]+)` sha256 `([0-9a-f]{64})`\n")
# The generation's evidence inventory, directly after the digest line.
_EVIDENCE_HEAD = re.compile(r"Evidence files: ([0-9]+)\n")
_EVIDENCE_ROW = re.compile(r"- `([^`\n]+)` sha256 `([0-9a-f]{64})`\n")
# The only evidence the generator writes: content-addressed companion charts.
_CHART_PATH = re.compile(r"\Acharts/[A-Za-z0-9_-]+-([0-9a-f]{16})\.png\Z")
# Archive metadata names (and the shared sidecar): never evidence. Compared case-insensitively
# so a case-folding file system cannot alias them either.
_RESERVED = {"fact_check.md", "manifest.json"}


class BundleError(ValueError):
    """The selected report cannot be bundled safely."""


def _regular_file_inside(folder: Path, relative: str) -> Path:
    """``folder/relative`` as a regular, non-symlinked file that stays inside ``folder``."""
    parts = PurePosixPath(relative).parts
    if not parts or PurePosixPath(relative).is_absolute() or ".." in parts:
        raise BundleError(f"link {relative!r} does not stay inside the report folder")
    try:
        target = resolve_contained_path(folder, relative)
    except PathContainmentError as exc:
        raise BundleError(f"link {relative!r} resolves outside the report folder") from exc
    current = folder
    for part in parts:
        current = current / part
        try:
            mode = os.lstat(current).st_mode
        except FileNotFoundError as exc:
            raise BundleError(f"linked file {relative!r} does not exist") from exc
        if stat.S_ISLNK(mode):
            raise BundleError(f"linked path {relative!r} is a symlink")
    if not stat.S_ISREG(os.lstat(target).st_mode):
        raise BundleError(f"linked path {relative!r} is not a regular file")
    return target


_HTML_SPACE = " \t\n\r\f"


def _srcset_urls(value: str) -> list[str]:
    """Candidate URLs of a ``srcset``/``imagesrcset`` value (WHATWG candidate parsing).

    A URL runs to the next ASCII whitespace (space, tab, newline, CR, form feed); trailing
    commas end the candidate. Otherwise descriptors are skipped up to the next comma outside
    parentheses. A ``data:`` URL therefore stays whole (its commas are not separators), and
    every URL-shaped token is returned, so the link rules check it (fail closed).
    """
    urls: list[str] = []
    index, size = 0, len(value)
    while True:
        while index < size and (value[index] in _HTML_SPACE or value[index] == ","):
            index += 1
        if index >= size:
            return urls
        start = index
        while index < size and value[index] not in _HTML_SPACE:
            index += 1
        url = value[start:index]
        if url.endswith(","):
            url = url.rstrip(",")
        else:
            depth = 0
            while index < size:
                char = value[index]
                index += 1
                if char == "(":
                    depth += 1
                elif char == ")" and depth:
                    depth -= 1
                elif char == "," and not depth:
                    break
        if url:
            urls.append(url)


class _HtmlReferences(HTMLParser):
    """URL-valued attributes of raw HTML tags.

    Checked as links: ``href``, ``xlink:href``, ``src``, ``poster``, ``data``, ``action``,
    ``formaction``, ``background``, ``cite``, ``longdesc``, ``usemap``, ``ping`` (a
    space-separated list) and ``srcset``/``imagesrcset`` candidates. This finds references
    for the bundle's link rules; it is not an HTML sanitizer: CSS ``url()`` (in ``style``
    attributes or elements), ``<meta http-equiv="refresh">`` targets and scripts are not
    inspected. Such references can only dangle; the bundle still holds inventory files only.
    """

    _ATTRIBUTES = {
        "href",
        "xlink:href",
        "src",
        "poster",
        "data",
        "action",
        "formaction",
        "background",
        "cite",
        "longdesc",
        "usemap",
    }
    _SRCSET = {"srcset", "imagesrcset"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.targets: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if value is None:
                continue
            if name in self._SRCSET:
                self.targets.extend(_srcset_urls(value))
            elif name == "ping":
                self.targets.extend(value.split())
            elif name in self._ATTRIBUTES:
                self.targets.append(value.strip(_HTML_SPACE))

    handle_startendtag = handle_starttag


def _html_targets(html: str) -> list[str]:
    parser = _HtmlReferences()
    parser.feed(html)
    parser.close()
    return parser.targets


def _link_targets(markdown: str) -> list[str]:
    """Destinations of every Markdown link and image node and raw HTML reference.

    Parsed with markdown-it (installed with ``rich``), so inline and reference-style links
    and images are resolved, and code spans and fenced or indented code are not links. Raw
    HTML (block and inline tokens, which Markdown passes through unescaped, for example from
    study caveats) is read with ``html.parser`` for its ``href``/``src``-style attributes.
    """
    targets: list[str] = []
    for token in MarkdownIt("commonmark").enable("table").parse(markdown):
        if token.type == "html_block":
            targets.extend(_html_targets(token.content))
        for child in token.children or []:
            if child.type == "link_open":
                targets.append(str(child.attrGet("href") or ""))
            elif child.type == "image":
                targets.append(str(child.attrGet("src") or ""))
            elif child.type == "html_inline":
                targets.extend(_html_targets(child.content))
    return targets


def local_links(markdown: str) -> list[str]:
    """Relative link targets in ``markdown`` (external URLs and in-page anchors skipped)."""
    found: list[str] = []
    for target in _link_targets(markdown):
        if not target or target.startswith(("#", "//")) or _SCHEME.match(target):
            continue
        target = unquote(target.split("#", 1)[0].split("?", 1)[0])
        if target and target not in found:
            found.append(target)
    return found


def _inventory(body: str, start: int, template: str, report_name: str) -> dict[str, str]:
    """``{path: sha256}`` from the evidence inventory at ``body[start:]`` (after the digest)."""
    head = _EVIDENCE_HEAD.match(body, start)
    if head is None:
        raise BundleError(
            f"the {template!r} fact check lists no evidence inventory (generated by an older "
            "Crucible); regenerate the report, then bundle it"
        )
    inventory: dict[str, str] = {}
    folded: set[str] = set()
    cursor = head.end()
    for _ in range(int(head.group(1))):
        row = _EVIDENCE_ROW.match(body, cursor)
        if row is None:
            raise BundleError(f"the {template!r} evidence inventory is malformed")
        cursor = row.end()
        path, digest = row.group(1), row.group(2)
        pure = PurePosixPath(path)
        if pure.as_posix() != path or pure.is_absolute() or ".." in pure.parts:
            raise BundleError(f"evidence path {path!r} is not a plain relative path")
        if pure.name.lower() in _RESERVED or path.lower() == report_name.lower():
            raise BundleError(f"evidence path {path!r} collides with a bundle metadata name")
        chart = _CHART_PATH.match(path)
        if chart is None:
            raise BundleError(
                f"evidence path {path!r} is not a generated chart (charts/<id>-<16 hex>.png)"
            )
        if chart.group(1) != digest[:16]:
            raise BundleError(f"evidence path {path!r} does not match its listed digest")
        # Case-folded: two names that differ only in case would collide when the archive is
        # extracted on a case-insensitive file system.
        if path.casefold() in folded:
            raise BundleError(f"evidence path {path!r} is listed twice")
        folded.add(path.casefold())
        inventory[path] = digest
    if _EVIDENCE_ROW.match(body, cursor):
        raise BundleError(f"the {template!r} evidence inventory lists more files than it counts")
    return inventory


def _fact_section(
    folder: Path, template: str, report_name: str, report_bytes: bytes
) -> tuple[str, dict[str, str]]:
    """This template's fact-check section, verified to belong to ``report_bytes``.

    ``fact_check.md`` is read once. The generator writes the report first and then its
    section, whose first line names the report's SHA-256. A section from another generation
    (an interrupted or concurrent regeneration, or an older pooled report) names a different
    digest, or none, and is refused, so its values never reach the bundle.
    """
    try:
        fact_path = _regular_file_inside(folder, "fact_check.md")
    except BundleError as exc:
        raise BundleError("the report folder has no regular fact_check.md") from exc
    sections = re.split(r"(?m)^## ([^\n]+)\n", fact_path.read_bytes().decode("utf-8"))
    for index in range(1, len(sections) - 1, 2):
        if sections[index] != template:
            continue
        body = sections[index + 1].strip() + "\n"
        binding = _DIGEST_LINE.match(body)
        if binding is None:
            raise BundleError(
                f"the {template!r} fact check records no report digest (generated by an older "
                "Crucible); regenerate the report, then bundle it"
            )
        if (
            binding.group(1) != report_name
            or binding.group(2) != hashlib.sha256(report_bytes).hexdigest()
        ):
            raise BundleError(
                f"the {template!r} fact check belongs to a different generation of "
                f"{report_name} (its report digest does not match); regenerate the report, "
                "then bundle it"
            )
        return f"# Fact Check\n\n## {template}\n\n{body}", _inventory(
            body, binding.end(), template, report_name
        )
    raise BundleError(f"fact_check.md has no section for template {template!r}")


def _check_links(markdown: str, inventory: dict[str, str]) -> None:
    """The report's local links must equal this generation's evidence inventory."""
    # Only this generation's inventory is evidence. Any other local link (a chart retained
    # from an earlier, possibly private-seed generation, the shared fact_check.md, another
    # report, or a file named in study-authored caveats) is refused, never copied.
    linked = {PurePosixPath(link).as_posix(): link for link in local_links(markdown)}
    for path, link in linked.items():
        if path not in inventory:
            raise BundleError(
                f"the report links {link!r}, which is not in this generation's evidence "
                "inventory; only files the generator wrote and listed can be bundled"
            )
    # Exact equality, not a subset: the sidecar is a mutable file, so an entry the report
    # never links (for example a retained chart of an earlier, private-seed generation added
    # next to a still-valid report digest) is refused instead of shipped.
    unlinked = sorted(set(inventory) - set(linked))
    if unlinked:
        raise BundleError(
            f"the evidence inventory lists {unlinked[0]!r}, which the report does not link; "
            "the inventory must equal the report's local links"
        )


def _manifest(report_parts: tuple[str, ...], template: str, files: dict[str, bytes]) -> bytes:
    """MANIFEST.json for ``files`` (which hold the report, FACT_CHECK.md and evidence)."""
    # Provenance comes only from the fact check verified to belong to these exact report
    # bytes, never from summary.json, which may describe a newer analysis.
    fact = files["FACT_CHECK.md"].decode("utf-8")
    fingerprint = _FINGERPRINT_ROW.search(fact)
    run_id = _RUN_ROW.search(fact)
    manifest = {
        "report": "/".join(report_parts),
        "template": template,
        "run_id": run_id.group(1) if run_id else None,
        "inputs_fingerprint": fingerprint.group(1) if fingerprint else None,
        "files": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())},
    }
    return (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()


def _archive_root(report_parts: tuple[str, ...], template: str) -> str:
    return f"{report_parts[0]}-{report_parts[1]}-{template}"


def collect(
    root: Path, report: str, *, expected_report_sha256: str
) -> tuple[str, dict[str, bytes]]:
    """Return the archive folder name and ``{archive path: bytes}`` for the selected report."""
    return _collect(root, report, expected_report_sha256)


def _collect(
    root: Path, report: str, expected_report_sha256: str | None
) -> tuple[str, dict[str, bytes]]:
    """``collect``; with ``expected_report_sha256=None`` (review capture only) the report
    is taken as read, and the caller records the digest of exactly those bytes."""
    reports_dir = ServiceContext(root_dir=root).resolved_reports_dir().resolve()
    report_path = Path(report)
    if not report_path.is_absolute():
        report_path = root / report_path
    try:
        relative = report_path.resolve().relative_to(reports_dir)
    except ValueError as exc:
        raise BundleError(f"{report} is not inside the reports folder {reports_dir}") from exc
    if report_path.suffix != ".md" or len(relative.parts) < 3:
        raise BundleError("select a generated report: report/<study>/<run>/<template>.md")
    folder = reports_dir.joinpath(*relative.parts[:-1])
    report_file = _regular_file_inside(folder, relative.parts[-1])
    # Read once: the links are parsed from exactly the bytes that are bundled.
    report_bytes = report_file.read_bytes()
    try:
        markdown = report_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise BundleError(f"{report} is not UTF-8 Markdown") from exc
    # The reviewed generation, not whatever now sits at this path: another writer may have
    # completed a different (for example pooled private-seed) report there since review.
    if (
        expected_report_sha256 is not None
        and hashlib.sha256(report_bytes).hexdigest() != expected_report_sha256.strip().lower()
    ):
        raise BundleError(
            f"{report} is not the reviewed report (its SHA-256 differs from "
            "--expected-report-sha256); capture a review copy, review it and bundle that copy"
        )
    template = report_file.stem
    files: dict[str, bytes] = {report_file.name: report_bytes}
    # Same-generation check first: nothing is collected for a mismatched report/fact pair.
    fact, inventory = _fact_section(folder, template, report_file.name, report_bytes)
    _check_links(markdown, inventory)
    for path, digest in sorted(inventory.items()):
        data = _regular_file_inside(folder, path).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise BundleError(f"evidence file {path!r} does not match its inventory digest")
        files[path] = data
    files["FACT_CHECK.md"] = fact.encode("utf-8")
    files["MANIFEST.json"] = _manifest(relative.parts, template, files)
    return _archive_root(relative.parts, template), files


_SAFE_PART = re.compile(r"\A[A-Za-z0-9._-]+\Z")


def capture_review(root: Path, report: str, review_dir: Path) -> tuple[Path, str, str]:
    """Write the exact bytes that would be bundled to a new review folder; return it, the
    report's SHA-256 and the SHA-256 of the folder's MANIFEST.json.

    The report is read once and the whole generation is verified (as for a bundle) before
    anything is written. ``review_dir`` must not exist; every file is created exclusively
    (never replacing one) and read-only. If writing fails, the files written so far and the
    folder are removed, so a failed capture leaves nothing behind. Review that folder, then
    bundle it with ``--review`` and both digests: later writes to ``report/<study>/latest``
    or to the review folder cannot change what is bundled.
    """
    _, files = _collect(root, report, None)
    manifest = json.loads(files["MANIFEST.json"])
    digest = str(manifest["files"][f"{manifest['template']}.md"])
    manifest_digest = hashlib.sha256(files["MANIFEST.json"]).hexdigest()
    review_dir = review_dir.absolute()
    review_dir.parent.mkdir(parents=True, exist_ok=True)
    try:
        review_dir.mkdir()
    except FileExistsError as exc:
        raise BundleError(f"{review_dir} already exists; choose a new review folder") from exc
    created: list[Path] = [review_dir]
    try:
        for name in sorted(files):
            target = review_dir / name
            if not target.parent.exists():
                target.parent.mkdir()
                created.append(target.parent)
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(target, flags, 0o444)
            created.append(target)
            with os.fdopen(fd, "wb") as handle:
                handle.write(files[name])
                handle.flush()
                os.fsync(handle.fileno())
    except BaseException as exc:
        # Only what this call created is removed (files first, then folders).
        for path in reversed(created):
            with contextlib.suppress(OSError):
                if path.is_dir() and not path.is_symlink():
                    path.rmdir()
                else:
                    path.unlink()
        if isinstance(exc, OSError):
            raise BundleError(
                f"capture into {review_dir} failed ({exc}); nothing was kept, capture again"
            ) from exc
        raise
    return review_dir, digest, manifest_digest


def collect_review(
    review_dir: Path, *, expected_report_sha256: str, expected_manifest_sha256: str
) -> tuple[str, dict[str, bytes]]:
    """Return the archive folder name and files of a captured review folder, re-verified.

    MANIFEST.json must have ``expected_manifest_sha256`` (checked first, before anything it
    lists is trusted); since it records every file's digest, that pins the whole captured
    copy, the fact check and its provenance included. The folder must then hold exactly the
    files it lists (regular, not symlinked, with those digests), the report must have
    ``expected_report_sha256``, FACT_CHECK.md must be bound to that report, its inventory
    must equal the report's local links, and the manifest must be the one the bundler would
    write for those files.
    """
    folder = review_dir.absolute()
    if folder.is_symlink() or not folder.is_dir():
        raise BundleError(f"{review_dir} is not a review folder")
    try:
        manifest_bytes = _regular_file_inside(folder, "MANIFEST.json").read_bytes()
    except BundleError as exc:
        raise BundleError(f"{review_dir} has no MANIFEST.json") from exc
    if hashlib.sha256(manifest_bytes).hexdigest() != expected_manifest_sha256.strip().lower():
        raise BundleError(
            "the review folder's MANIFEST.json is not the captured one (its SHA-256 differs "
            "from --expected-manifest-sha256); a file in the folder was changed after capture"
        )
    try:
        manifest = json.loads(manifest_bytes)
        listed = manifest["files"]
        template = manifest["template"]
        report_parts = tuple(str(manifest["report"]).split("/"))
    except (ValueError, KeyError, TypeError) as exc:
        raise BundleError(f"{review_dir} has no valid MANIFEST.json") from exc
    if (
        not isinstance(listed, dict)
        or not isinstance(template, str)
        or len(report_parts) < 3
        or not all(_SAFE_PART.match(part) for part in report_parts)
        or report_parts[-1] != f"{template}.md"
    ):
        raise BundleError(f"{review_dir} has an invalid MANIFEST.json")
    report_name = f"{template}.md"
    present: set[str] = set()
    for current, dirs, names in os.walk(folder, followlinks=False):
        for name in dirs + names:
            entry = Path(current) / name
            mode = os.lstat(entry).st_mode
            relative = entry.relative_to(folder).as_posix()
            if stat.S_ISLNK(mode):
                raise BundleError(f"review folder entry {relative!r} is a symlink")
            if stat.S_ISREG(mode):
                present.add(relative)
            elif not stat.S_ISDIR(mode):
                raise BundleError(f"review folder entry {relative!r} is not a regular file")
    if present != set(listed) | {"MANIFEST.json"}:
        extra = sorted(present ^ (set(listed) | {"MANIFEST.json"}))
        raise BundleError(f"the review folder does not match its manifest: {extra[0]!r}")
    files: dict[str, bytes] = {}
    for name, digest in sorted(listed.items()):
        data = _regular_file_inside(folder, name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise BundleError(f"review file {name!r} does not match its manifest digest")
        files[name] = data
    if report_name not in files or "FACT_CHECK.md" not in files:
        raise BundleError("the review folder lacks the report or FACT_CHECK.md")
    report_bytes = files[report_name]
    if hashlib.sha256(report_bytes).hexdigest() != expected_report_sha256.strip().lower():
        raise BundleError(
            "the review folder's report is not the reviewed report (its SHA-256 differs "
            "from --expected-report-sha256)"
        )
    prefix = f"# Fact Check\n\n## {template}\n\n"
    fact = files["FACT_CHECK.md"].decode("utf-8")
    binding = _DIGEST_LINE.match(fact[len(prefix) :]) if fact.startswith(prefix) else None
    if (
        binding is None
        or binding.group(1) != report_name
        or binding.group(2) != hashlib.sha256(report_bytes).hexdigest()
    ):
        raise BundleError("the review folder's FACT_CHECK.md is not bound to its report")
    body = fact[len(prefix) :]
    inventory = _inventory(body, binding.end(), template, report_name)
    try:
        markdown = report_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise BundleError("the review folder's report is not UTF-8 Markdown") from exc
    _check_links(markdown, inventory)
    if set(listed) != {report_name, "FACT_CHECK.md", *inventory}:
        raise BundleError("the review folder holds files outside this generation's evidence")
    for path, digest in inventory.items():
        if hashlib.sha256(files[path]).hexdigest() != digest:
            raise BundleError(f"evidence file {path!r} does not match its inventory digest")
    if _manifest(report_parts, template, files) != manifest_bytes:
        raise BundleError("the review folder's MANIFEST.json was not written by this tool")
    files["MANIFEST.json"] = manifest_bytes
    return _archive_root(report_parts, template), files


def _require_digest(value: str, flag: str = "--expected-report-sha256") -> None:
    if not isinstance(value, str) or not _SHA256.fullmatch(value.strip().lower()):
        raise BundleError(f"{flag} must be a 64-character hex SHA-256")


def create_bundle(root: Path, report: str, out: Path, *, expected_report_sha256: str) -> Path:
    _require_digest(expected_report_sha256)
    archive_root, files = collect(root, report, expected_report_sha256=expected_report_sha256)
    return _write_archive(archive_root, files, out)


def create_bundle_from_review(
    review_dir: Path, out: Path, *, expected_report_sha256: str, expected_manifest_sha256: str
) -> Path:
    """Bundle exactly the bytes of a captured, reviewed folder (see ``capture_review``)."""
    _require_digest(expected_report_sha256)
    _require_digest(expected_manifest_sha256, "--expected-manifest-sha256")
    archive_root, files = collect_review(
        review_dir,
        expected_report_sha256=expected_report_sha256,
        expected_manifest_sha256=expected_manifest_sha256,
    )
    return _write_archive(archive_root, files, out)


def _write_archive(archive_root: str, files: dict[str, bytes], out: Path) -> Path:
    buffer = io.BytesIO()
    # Deterministic archive: fixed order, times and ownership, read-only file modes, and a
    # gzip header with mtime 0 and no file name (tarfile's own "w:gz" stamps the time).
    with (
        gzip.GzipFile(filename="", mode="wb", fileobj=buffer, mtime=0) as compressed,
        tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as archive,
    ):
        for name in sorted(files):
            info = tarfile.TarInfo(f"{archive_root}/{name}")
            info.size = len(files[name])
            info.mode = 0o444
            info.mtime = 0
            archive.addfile(info, io.BytesIO(files[name]))
    out = out.resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=out.parent, prefix=f".{out.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(buffer.getvalue())
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(tmp, out)  # fails instead of replacing an existing file
        except FileExistsError as exc:
            raise BundleError(f"{out} already exists; choose another --out") from exc
    finally:
        tmp.unlink(missing_ok=True)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--report", help="report/<study>/<run>/<template>.md")
    source.add_argument(
        "--review", type=Path, help="a review folder written by --capture-review (bundle it)"
    )
    parser.add_argument(
        "--capture-review",
        type=Path,
        metavar="DIR",
        help="with --report: write the exact bundle contents to this new folder for review "
        "and print the report's SHA-256",
    )
    parser.add_argument("--out", type=Path, help="archive to create (.tgz)")
    parser.add_argument(
        "--expected-report-sha256",
        help="SHA-256 printed by --capture-review for the copy you reviewed; a different "
        "report is refused",
    )
    parser.add_argument(
        "--expected-manifest-sha256",
        help="with --review: the MANIFEST.json SHA-256 printed by --capture-review; any file "
        "changed in the review folder after capture is refused",
    )
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    args = parser.parse_args(argv)
    if args.capture_review is not None:
        if (
            args.report is None
            or args.out is not None
            or args.expected_report_sha256
            or args.expected_manifest_sha256
        ):
            parser.error("--capture-review takes only --report (and --root)")
    elif args.out is None or not args.expected_report_sha256:
        parser.error("bundling needs --out and --expected-report-sha256")
    elif args.review is not None and not args.expected_manifest_sha256:
        parser.error("--review needs --expected-manifest-sha256 (printed by --capture-review)")
    elif args.review is None and args.expected_manifest_sha256:
        parser.error("--expected-manifest-sha256 applies only to --review")
    out = Path(args.out) if args.out is not None else Path()
    try:
        if args.capture_review is not None:
            folder, digest, manifest_digest = capture_review(
                args.root.resolve(), args.report, args.capture_review
            )
            print(f"review folder: {folder}")
            print(f"report sha256: {digest}")
            print(f"manifest sha256: {manifest_digest}")
            return 0
        if args.review is not None:
            path = create_bundle_from_review(
                args.review,
                out,
                expected_report_sha256=args.expected_report_sha256,
                expected_manifest_sha256=args.expected_manifest_sha256,
            )
        else:
            path = create_bundle(
                args.root.resolve(),
                args.report,
                out,
                expected_report_sha256=args.expected_report_sha256,
            )
    except BundleError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
