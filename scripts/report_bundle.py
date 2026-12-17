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

Usage (from the repository root, after ``crucible report``)::

    uv run python scripts/report_bundle.py --report report/<study>/latest/summary.md \
        --out <study>-report.tgz
"""

from __future__ import annotations

import argparse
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
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

from crucible.security import PathContainmentError, resolve_contained_path
from crucible.service import ServiceContext
from markdown_it import MarkdownIt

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


def _link_targets(markdown: str) -> list[str]:
    """Destinations of every Markdown link and image node, in document order.

    Parsed with markdown-it (installed with ``rich``), so inline and reference-style links
    and images are resolved, and code spans and fenced or indented code are not links.
    """
    targets: list[str] = []
    for token in MarkdownIt("commonmark").enable("table").parse(markdown):
        for child in token.children or []:
            if child.type == "link_open":
                targets.append(str(child.attrGet("href") or ""))
            elif child.type == "image":
                targets.append(str(child.attrGet("src") or ""))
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


def collect(root: Path, report: str) -> tuple[str, dict[str, bytes]]:
    """Return the archive folder name and ``{archive path: bytes}`` for the selected report."""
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
    template = report_file.stem
    files: dict[str, bytes] = {report_file.name: report_bytes}
    # Same-generation check first: nothing is collected for a mismatched report/fact pair.
    fact, inventory = _fact_section(folder, template, report_file.name, report_bytes)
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
    for path, digest in sorted(inventory.items()):
        data = _regular_file_inside(folder, path).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise BundleError(f"evidence file {path!r} does not match its inventory digest")
        files[path] = data
    # Provenance comes only from the fact check verified above to belong to these exact
    # report bytes, never from summary.json, which may describe a newer analysis.
    fingerprint = _FINGERPRINT_ROW.search(fact)
    run_id = _RUN_ROW.search(fact)
    files["FACT_CHECK.md"] = fact.encode("utf-8")
    manifest = {
        "report": "/".join(relative.parts),
        "template": template,
        "run_id": run_id.group(1) if run_id else None,
        "inputs_fingerprint": fingerprint.group(1) if fingerprint else None,
        "files": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())},
    }
    files["MANIFEST.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    archive_root = f"{relative.parts[0]}-{relative.parts[1]}-{template}"
    return archive_root, files


def create_bundle(root: Path, report: str, out: Path) -> Path:
    archive_root, files = collect(root, report)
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
    parser.add_argument("--report", required=True, help="report/<study>/<run>/<template>.md")
    parser.add_argument("--out", required=True, type=Path, help="archive to create (.tgz)")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="repository root")
    args = parser.parse_args(argv)
    try:
        path = create_bundle(args.root.resolve(), args.report, args.out)
    except BundleError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
