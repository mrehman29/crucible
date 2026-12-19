"""Bundle one generated report with only the local files it links to.

A report folder such as ``report/<study>/latest`` keeps every content-addressed companion
chart ever written there, including charts of earlier reports (which may hold other runs'
aggregates, for example pooled private-seed results). Archiving the whole folder would
publish all of them. This tool instead parses the selected report's Markdown and packs:

* the report file itself;
* the evidence files of this generation only: the inventory (paths and full SHA-256) of
  the canonical evidence payload in the report's own ``fact_check.md`` section. The payload
  is bound to the report: its SHA-256 is the report's final generation-marker line, its
  ``report_body_sha256`` is the digest of the report bytes before that line, and the
  section must be byte-for-byte the rendering of the payload. Each file must be a regular
  file inside the report folder (no symlinks, no ``..``, no absolute paths) matching its
  digest. A local link that is
  not in the inventory (a retained chart of an earlier generation, the shared
  ``fact_check.md``, another report, a file named in study caveats) refuses the bundle;
  there is no way to add other files;
* ``FACT_CHECK.md``: only this report's own section of the folder's ``fact_check.md``, and
  only if that section names the SHA-256 of the exact report bytes read (same generation)
  and verifies as above;
* ``MANIFEST.json``: the report path, template, and the evidence format, requested scope,
  run id and inputs fingerprint taken only from the verified payload, and every file's
  SHA-256.

The binding is unkeyed: it detects partial or inconsistent edits, not a consistent rewrite
of report, payload, marker and section together; the pinned digests of a captured review
copy are what protect a reviewed generation.

Nothing else from the folder is included. The archive is written once and never replaces
an existing entry (a dangling symlink included). ``--out`` and ``--capture-review`` take the
name of a new entry in an existing folder (create it first with ``mkdir -p``); a trailing
slash, ``.`` or ``..`` is refused. The archive's hard link to its final name is the commit:
a failure before it publishes nothing, a cleanup problem after it is a warning on stderr.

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
import errno
import gzip
import hashlib
import io
import json
import os
import re
import shlex
import stat
import sys
import tarfile
import tempfile
from collections.abc import Callable
from contextlib import suppress
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import unquote

from crucible.security import PathContainmentError, read_regular_bytes, resolve_contained_path
from crucible.service import ServiceContext
from crucible.service import report_evidence as evidence
from markdown_it import MarkdownIt

_SHA256 = re.compile(r"[0-9a-f]{64}")
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
# First line of a template's fact-check section, written by the report generator.
_DIGEST_LINE = re.compile(r"\AReport file: `([^`\n]+)` sha256 `([0-9a-f]{64})`\n")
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


def _read_regular_inside(folder: Path, relative: str) -> bytes:
    try:
        _regular_file_inside(folder, relative)
        # Open the lexical path: resolving again would hide a swapped final symlink.
        return read_regular_bytes(folder / relative)
    except (OSError, ValueError) as exc:
        raise BundleError(f"cannot capture regular file {relative!r}: {exc}") from exc


def _utf8(data: bytes, name: str) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise BundleError(f"{name} is not UTF-8 Markdown") from exc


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


def _verified_section(
    body: str, template: str, report_parts: tuple[str, ...], report_bytes: bytes
) -> tuple[dict[str, Any], dict[str, str]]:
    """Verify one template section against the exact report bytes.

    The section must name the report's SHA-256 (same generation), hold the canonical
    evidence payload whose SHA-256 is the report's generation marker and whose body digest
    is that of the report bytes before the marker, and equal its rendering from that
    payload byte for byte (so no visible row, inventory line or extra content can differ).
    Returns the payload and the inventory ``{path: sha256}``.
    """
    report_name = report_parts[-1]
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
    try:
        payload = evidence.verify_section(body, report_name=report_name, report_bytes=report_bytes)
    except evidence.EvidenceError as exc:
        raise BundleError(
            f"the {template!r} report and its fact check do not verify ({exc}); a report "
            "from an older Crucible has no evidence payload: regenerate the report, then "
            "bundle it"
        ) from exc
    if (
        payload["template"] != template
        or payload["study"] != report_parts[0]
        or payload["output"] != report_parts[1]
    ):
        raise BundleError(
            f"the {template!r} evidence payload describes {payload['study']}/"
            f"{payload['output']}/{payload['report']}, not this report"
        )
    inventory: dict[str, str] = {}
    for item in payload["inventory"]:
        path = item["path"]
        if PurePosixPath(path).name.lower() in _RESERVED or path.lower() == report_name.lower():
            raise BundleError(f"evidence path {path!r} collides with a bundle metadata name")
        inventory[path] = item["sha256"]
    return payload, inventory


def _fact_section(
    folder: Path, template: str, report_parts: tuple[str, ...], report_bytes: bytes
) -> tuple[str, dict[str, Any], dict[str, str]]:
    """This template's fact-check section, verified to belong to ``report_bytes``.

    ``fact_check.md`` is read once. Other templates' sections are ignored; this template
    must have exactly one section, verified by ``_verified_section``.
    """
    try:
        fact_bytes = _read_regular_inside(folder, "fact_check.md")
    except BundleError as exc:
        raise BundleError("the report folder has no regular fact_check.md") from exc
    sections = re.split(r"(?m)^## ([^\n]+)\n", _utf8(fact_bytes, "fact_check.md"))
    bodies = [
        (
            sections[index + 1][1:-1]
            if sections[index + 1].endswith("\n\n")
            else sections[index + 1][1:]
        )
        for index in range(1, len(sections) - 1, 2)
        if sections[index] == template
    ]
    if not bodies:
        raise BundleError(f"fact_check.md has no section for template {template!r}")
    if len(bodies) > 1:
        raise BundleError(f"fact_check.md has more than one section for template {template!r}")
    payload, inventory = _verified_section(bodies[0], template, report_parts, report_bytes)
    return f"# Fact Check\n\n## {template}\n\n{bodies[0]}", payload, inventory


def _directory_form(link: str) -> bool:
    """A link written as a directory (or with empty/dot segments) that would normalize
    onto a file path: ``charts/x.png/``, ``charts//x.png``, ``charts/./x.png``. A single
    leading ``./`` is the only dot segment allowed."""
    parts = link.split("/")
    if len(parts) > 1 and parts[0] in {"", "."}:
        # An absolute link ("/etc/x") or one leading "./": not a directory form by itself
        # (an absolute link is refused as outside the inventory).
        parts = parts[1:]
    return any(part in {"", "."} for part in parts)


def _check_links(markdown: str, inventory: dict[str, str]) -> None:
    """The report's local links must equal this generation's evidence inventory."""
    # Only this generation's inventory is evidence. Any other local link (a chart retained
    # from an earlier, possibly private-seed generation, the shared fact_check.md, another
    # report, or a file named in study-authored caveats) is refused, never copied.
    links = local_links(markdown)
    for link in links:
        # Before any normalization: PurePosixPath("charts/x.png/") is "charts/x.png".
        if _directory_form(link):
            raise BundleError(
                f"the report links {link!r}, a directory-form path; link evidence files by "
                "their exact name"
            )
    linked = {PurePosixPath(link).as_posix(): link for link in links}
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


def _manifest(
    report_parts: tuple[str, ...], template: str, files: dict[str, bytes], payload: dict[str, Any]
) -> bytes:
    """MANIFEST.json for ``files`` (which hold the report, FACT_CHECK.md and evidence)."""
    # Provenance comes only from the evidence payload verified against these exact report
    # bytes, never from summary.json (which may describe a newer analysis) or from the
    # visible fact table.
    manifest = {
        "report": "/".join(report_parts),
        "template": template,
        "evidence_format": payload["format"],
        "requested_scope": payload["requested_scope"],
        "run_id": payload["run_id"],
        "inputs_fingerprint": payload["inputs_fingerprint"],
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
    selected = report_path.absolute()
    try:
        if "\0" in report:
            raise BundleError("selected report path is invalid")
        if ".." in selected.parts:
            raise BundleError("selected report path contains traversal")
        current = Path(selected.anchor)
        below_root = False
        for part in selected.parts[1:]:
            current = current / part
            info = current.lstat()
            if stat.S_ISLNK(info.st_mode):
                target = current.resolve(strict=True)
                if below_root or (target != reports_dir and target not in reports_dir.parents):
                    raise BundleError(f"selected report path {report!r} is a symlink")
            if current.resolve(strict=True) == reports_dir:
                below_root = True
        relative = report_path.resolve().relative_to(reports_dir)
    except BundleError:
        raise
    except FileNotFoundError as exc:
        raise BundleError(f"selected report input {report_path.name!r} does not exist") from exc
    except PermissionError as exc:
        raise BundleError("selected report input cannot be accessed") from exc
    except NotADirectoryError as exc:
        raise BundleError("selected report component is not a directory") from exc
    except (OSError, RuntimeError) as exc:
        problem = (
            "contains a link loop"
            if isinstance(exc, RuntimeError)
            or (isinstance(exc, OSError) and exc.errno == errno.ELOOP)
            else "cannot be resolved"
        )
        raise BundleError(f"selected report input {problem}") from exc
    except ValueError as exc:
        raise BundleError(f"{report} is not inside the reports folder {reports_dir}") from exc
    if report_path.suffix != ".md" or len(relative.parts) != 3:
        raise BundleError("select a generated report: report/<study>/<run>/<template>.md")
    folder = reports_dir.joinpath(*relative.parts[:-1])
    # Read once: the links are parsed from exactly the bytes that are bundled.
    report_name = relative.parts[-1]
    report_bytes = _read_regular_inside(folder, report_name)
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
    template = Path(report_name).stem
    files: dict[str, bytes] = {report_name: report_bytes}
    # Same-generation and evidence checks first: nothing is collected for a report whose
    # body, marker, payload or visible fact check do not verify.
    fact, payload, inventory = _fact_section(folder, template, relative.parts, report_bytes)
    _check_links(markdown, inventory)
    for path, digest in sorted(inventory.items()):
        data = _read_regular_inside(folder, path)
        if hashlib.sha256(data).hexdigest() != digest:
            raise BundleError(f"evidence file {path!r} does not match its inventory digest")
        files[path] = data
    files["FACT_CHECK.md"] = fact.encode("utf-8")
    files["MANIFEST.json"] = _manifest(relative.parts, template, files, payload)
    return _archive_root(relative.parts, template), files


_SAFE_PART = re.compile(r"\A[A-Za-z0-9._-]+\Z")


def _destination(raw: str | Path, flag: str) -> Path:
    """The path a new archive or review folder is created at, from the supplied string.

    The final name is kept as given (a symlink there is never followed: any existing entry
    is refused by the caller); only the parent is resolved, and it must already exist. A
    directory-form name (trailing slash, ``.`` or ``..``) is refused before ``Path`` would
    silently drop the slash.
    """
    text = os.fspath(raw)
    name = text.rsplit("/", 1)[-1]
    if not text or text.endswith("/") or name in {"", ".", ".."}:
        noun = "archive" if flag == "--out" else "review folder"
        raise BundleError(f"{flag} {text!r} names a directory; give the name of a new {noun}")
    path = Path(text)
    parent = path.parent
    try:
        resolved = parent.resolve(strict=True)
    except PermissionError as exc:
        raise BundleError(
            f"cannot access the folder for {flag} ({exc.strerror or exc}); "
            "choose an accessible writable folder"
        ) from exc
    except RuntimeError as exc:
        raise BundleError(
            f"the folder for {flag} contains a link loop; choose a different parent"
        ) from exc
    except OSError:
        resolved = None
    if resolved is None or not resolved.is_dir():
        raise BundleError(
            f"the folder for {flag} {text!r} does not exist; create it first: "
            f"mkdir -p {shlex.quote(str(parent))}"
        )
    return resolved / path.name


def _exists(path: Path) -> bool:
    """Whether any entry (a dangling symlink included) has this name."""
    try:
        os.lstat(path)
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise BundleError(f"cannot inspect {path} ({exc.strerror or exc})") from exc
    return True


def capture_review(root: Path, report: str, review_dir: str | Path) -> tuple[Path, str, str]:
    """Write the exact bytes that would be bundled to a new review folder; return it, the
    report's SHA-256 and the SHA-256 of the folder's MANIFEST.json.

    The report is read once and the whole generation is verified (as for a bundle) before
    anything is written. ``review_dir`` must not exist and its parent must; every file is
    created exclusively (never replacing one) and read-only. If writing fails, the files
    written so far and the folder are removed, and the error says which paths could not be
    removed (if any). Review that folder, then bundle it with ``--review`` and both digests:
    later writes to ``report/<study>/latest`` or to the review folder cannot change what is
    bundled.
    """
    _, files = _collect(root, report, None)
    manifest = json.loads(files["MANIFEST.json"])
    digest = str(manifest["files"][f"{manifest['template']}.md"])
    manifest_digest = hashlib.sha256(files["MANIFEST.json"]).hexdigest()
    target_dir = _destination(review_dir, "--capture-review")
    try:
        target_dir.mkdir()  # never follows or replaces an existing entry
    except FileExistsError as exc:
        raise BundleError(f"{target_dir} already exists; choose a new review folder") from exc
    except OSError as exc:
        raise BundleError(
            f"cannot create {target_dir} ({exc.strerror or exc}); choose a writable folder"
        ) from exc
    created: list[Path] = [target_dir]
    try:
        for name in sorted(files):
            target = target_dir / name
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
        # Only what this call created is removed (files first, then folders). The original
        # error is kept; any path that could not be removed is named.
        leftovers: list[str] = []
        for path in reversed(created):
            try:
                if path.is_dir() and not path.is_symlink():
                    path.rmdir()
                else:
                    path.unlink()
            except FileNotFoundError:
                continue
            except OSError as cleanup:
                leftovers.append(f"{path} ({cleanup.strerror or cleanup})")
        if leftovers:
            detail = (
                "these paths could not be removed: "
                + "; ".join(leftovers)
                + "; remove them, or choose a new review folder, before capturing again"
            )
        else:
            detail = "nothing was kept, capture again"
        if isinstance(exc, OSError):
            raise BundleError(f"capture into {target_dir} failed ({exc}); {detail}") from exc
        if leftovers:
            exc.add_note(f"capture into {target_dir} was interrupted; {detail}")
        raise
    return target_dir, digest, manifest_digest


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
        manifest_bytes = _read_regular_inside(folder, "MANIFEST.json")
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
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
        raise BundleError(f"{review_dir} has no valid MANIFEST.json") from exc
    if (
        not isinstance(listed, dict)
        or not isinstance(template, str)
        or len(report_parts) != 3
        or not all(_SAFE_PART.match(part) for part in report_parts)
        or report_parts[-1] != f"{template}.md"
    ):
        raise BundleError(f"{review_dir} has an invalid MANIFEST.json")
    report_name = f"{template}.md"
    present: set[str] = set()

    def walk_error(exc: OSError) -> None:
        raise BundleError("cannot walk review folder") from exc

    for current, dirs, names in os.walk(folder, followlinks=False, onerror=walk_error):
        for name in dirs + names:
            entry = Path(current) / name
            try:
                mode = os.lstat(entry).st_mode
            except OSError as exc:
                raise BundleError("cannot inspect review folder entry") from exc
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
        data = _read_regular_inside(folder, name)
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
    fact = _utf8(files["FACT_CHECK.md"], "FACT_CHECK.md")
    if not fact.startswith(prefix):
        raise BundleError("the review folder's FACT_CHECK.md is not bound to its report")
    # The same verification as a capture: digest line, canonical payload, marker, body
    # digest and an exact rendering (so FACT_CHECK.md holds this one section only).
    payload, inventory = _verified_section(
        fact[len(prefix) :], template, report_parts, report_bytes
    )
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
    if _manifest(report_parts, template, files, payload) != manifest_bytes:
        raise BundleError("the review folder's MANIFEST.json was not written by this tool")
    files["MANIFEST.json"] = manifest_bytes
    return _archive_root(report_parts, template), files


def _require_digest(value: str, flag: str = "--expected-report-sha256") -> None:
    if not isinstance(value, str) or not _SHA256.fullmatch(value.strip().lower()):
        raise BundleError(f"{flag} must be a 64-character hex SHA-256")


def _stderr_warning(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def create_bundle(
    root: Path,
    report: str,
    out: str | Path,
    *,
    expected_report_sha256: str,
    warn: Callable[[str], None] = _stderr_warning,
) -> Path:
    _require_digest(expected_report_sha256)
    archive_root, files = collect(root, report, expected_report_sha256=expected_report_sha256)
    return _write_archive(archive_root, files, out, warn=warn)


def create_bundle_from_review(
    review_dir: Path,
    out: str | Path,
    *,
    expected_report_sha256: str,
    expected_manifest_sha256: str,
    warn: Callable[[str], None] = _stderr_warning,
) -> Path:
    """Bundle exactly the bytes of a captured, reviewed folder (see ``capture_review``)."""
    _require_digest(expected_report_sha256)
    _require_digest(expected_manifest_sha256, "--expected-manifest-sha256")
    archive_root, files = collect_review(
        review_dir,
        expected_report_sha256=expected_report_sha256,
        expected_manifest_sha256=expected_manifest_sha256,
    )
    return _write_archive(archive_root, files, out, warn=warn)


def _remove_temporary(tmp: Path) -> str | None:
    """Remove the temporary archive; describe it when it cannot be removed."""
    try:
        tmp.unlink(missing_ok=True)
    except OSError as exc:
        return f"the temporary file {tmp} could not be removed ({exc.strerror or exc}); delete it"
    return None


def _write_archive(
    archive_root: str,
    files: dict[str, bytes],
    out: str | Path,
    *,
    warn: Callable[[str], None] = _stderr_warning,
) -> Path:
    """Create the archive at ``out`` exactly once (never replacing or following an entry).

    The commit point is the hard link of the fully written, fsynced temporary file to the
    supplied final name: before it, a failure keeps its own error (plus any temporary file
    that could not be removed) and nothing is published; after it, the archive exists and
    a later problem (folder sync, temporary-file cleanup) is only a warning. Publishing the
    name is atomic, but this is not a power-loss durability guarantee.
    """
    dest = _destination(out, "--out")
    if _exists(dest):
        raise BundleError(f"{dest} already exists; choose another --out")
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
    try:
        fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=f".{dest.name}.", suffix=".tmp")
    except OSError as exc:
        raise BundleError(
            f"cannot write in {dest.parent} ({exc.strerror or exc}); choose a writable folder"
        ) from exc
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(buffer.getvalue())
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(tmp, dest)  # the commit: fails instead of replacing any existing entry
        except FileExistsError as exc:
            raise BundleError(f"{dest} already exists; choose another --out") from exc
    except BaseException as exc:
        leftover = _remove_temporary(tmp)
        if isinstance(exc, BundleError):
            if leftover:
                raise BundleError(f"{exc}; {leftover}") from exc
            raise
        if isinstance(exc, OSError):
            message = f"could not create {dest} ({exc}); no archive was published"
            raise BundleError(f"{message}; {leftover}" if leftover else message) from exc
        if leftover:
            exc.add_note(leftover)
        raise
    # Committed: the archive exists at its final name. Nothing below may turn that into a
    # failure.
    try:
        directory = os.open(dest.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    except OSError as exc:
        with suppress(Exception):
            warn(f"{dest} was created, but its folder could not be synced ({exc.strerror or exc})")
    leftover = _remove_temporary(tmp)
    if leftover:
        with suppress(Exception):
            warn(f"{dest} was created; {leftover}")
    return dest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--report", help="report/<study>/<run>/<template>.md")
    source.add_argument(
        "--review", type=Path, help="a review folder written by --capture-review (bundle it)"
    )
    # Raw strings (not Path): a trailing slash must be seen before Path drops it.
    parser.add_argument(
        "--capture-review",
        metavar="DIR",
        help="with --report: write the exact bundle contents to this new folder (its parent "
        "must exist) for review and print the report's SHA-256",
    )
    parser.add_argument(
        "--out", help="archive to create (.tgz); its folder must exist and the name must be new"
    )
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
    out = args.out or ""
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
