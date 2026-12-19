# ruff: noqa
# Source: f4d0e50:scripts/report_bundle.py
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
    for ancestor in selected.parents:
        if ancestor.resolve() == reports_dir:
            lexical = selected.relative_to(ancestor)
            current = ancestor
            for part in lexical.parts:
                current = current / part
                if current.is_symlink():
                    raise BundleError(f"selected report path {report!r} is a symlink")
            break
    try:
        relative = report_path.resolve().relative_to(reports_dir)
    except ValueError as exc:
        raise BundleError(f"{report} is not inside the reports folder {reports_dir}") from exc
    if report_path.suffix != ".md" or len(relative.parts) != 3:
        raise BundleError("select a generated report: report/<study>/<run>/<template>.md")
    folder = reports_dir.joinpath(*relative.parts[:-1])
    report_file = _regular_file_inside(folder, relative.parts[-1])
    # Read once: the links are parsed from exactly the bytes that are bundled.
    report_bytes = _read_regular_inside(folder, relative.parts[-1])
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
