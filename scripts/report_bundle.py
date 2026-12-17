"""Bundle one generated report with only the local files it links to.

A report folder such as ``report/<study>/latest`` keeps every content-addressed companion
chart ever written there, including charts of earlier reports (which may hold other runs'
aggregates, for example pooled private-seed results). Archiving the whole folder would
publish all of them. This tool instead parses the selected report's Markdown and packs:

* the report file itself;
* each local file it links to (Markdown links and images), which must be a regular file
  inside the report's own folder: no symlinks, no ``..`` escapes, no absolute paths, no
  missing targets, and a content-addressed ``<name>-<sha256 prefix>.<ext>`` must match its
  bytes;
* ``FACT_CHECK.md``: only this report's own section of the folder's ``fact_check.md``;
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

# Inline Markdown links and images: [text](target) or ![alt](target "title").
_LINK = re.compile(r"!?\[[^\]\n]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"\n]*\")?\s*\)")
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_HASHED = re.compile(r"-([0-9a-f]{16})\.[A-Za-z0-9]+$")
_FINGERPRINT_ROW = re.compile(
    r"^\| [^|]* \| `/inputs_fingerprint` \| ([0-9a-f]{64}) \| match \|$", re.M
)
_RUN_ROW = re.compile(r"^\| [^|]* \| `/run_id` \| ([A-Za-z0-9._-]+) \| match \|$", re.M)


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


def local_links(markdown: str) -> list[str]:
    """Relative link targets in ``markdown`` (external URLs and in-page anchors skipped)."""
    found: list[str] = []
    for match in _LINK.finditer(markdown):
        target = match.group(1)
        if target.startswith(("#", "//")) or _SCHEME.match(target):
            continue
        target = unquote(target.split("#", 1)[0].split("?", 1)[0])
        if target and target not in found:
            found.append(target)
    return found


def _fact_section(folder: Path, template: str) -> str:
    fact_path = folder / "fact_check.md"
    if not fact_path.is_file() or fact_path.is_symlink():
        raise BundleError("the report folder has no regular fact_check.md")
    sections = re.split(r"(?m)^## ([^\n]+)\n", fact_path.read_text(encoding="utf-8"))
    for index in range(1, len(sections) - 1, 2):
        if sections[index] == template:
            return f"# Fact Check\n\n## {template}\n\n{sections[index + 1].strip()}\n"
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
    for link in local_links(markdown):
        data = _regular_file_inside(folder, link).read_bytes()
        hashed = _HASHED.search(link)
        if hashed and hashlib.sha256(data).hexdigest()[:16] != hashed.group(1):
            raise BundleError(f"linked file {link!r} does not match its content hash")
        files[PurePosixPath(link).as_posix()] = data
    fact = _fact_section(folder, template)
    # Provenance comes only from the report's own fact check, never from summary.json,
    # which may already describe a newer analysis than this report.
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
    # Deterministic archive: fixed order, times and ownership; read-only file modes.
    with tarfile.open(fileobj=buffer, mode="w:gz", format=tarfile.PAX_FORMAT) as archive:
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
