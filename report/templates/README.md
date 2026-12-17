# Generic report templates

Templates are Jinja files rendered from the persisted `summary.json` analysis
artifact. The supported IDs are `summary`, `leaderboard`, `hypotheses`,
`limitations`, and `blog`; their filenames are the matching `.md` name.

The context contains `study`, `summary`, `analysis`, and `fact` helpers. Templates
must display supplied values and must not calculate headline statistics or embed
study/model-specific logic. Numeric claims are recorded by the report renderer's
fact-check table before publication.

## Study-specific caveats

A study may add an optional `studies/<name>/limitations.md` next to its `study.yaml`
(it is not part of the study schema). The `limitations` template renders it under
"Study-specific caveats", so the caveats also appear wherever `limitations` is included
(`summary`, `blog`). The file is plain Markdown read as data, never as a Jinja template;
it must be a regular UTF-8 file inside the study folder (no symlinks, at most 64 KiB).

Caveats describe one analysis snapshot, so the file must start with front matter naming
that snapshot's `inputs_fingerprint` (from the analysed `summary.json`; it hashes the exact
raw result files, study and model specs and the analysis version):

```markdown
---
inputs_fingerprint: <64-hex sha256 from summary.json>
---
- Caveat text with {{fact:/pointer}} tokens…
```

The caveats render only when the report's analysis has exactly that fingerprint. For any
other analysis (another run, a partial or pooled scope, new raw data, a new analysis
version) or for a file without the binding, the section instead states that the
study-specific caveats were omitted and why; the generic limitations and the rest of the
report are still generated, and the fact check records the caveats as `omitted`. After
re-analysing the data the caveats describe, review the text and update the fingerprint.
Front matter allows only that one key; anything else is rejected (HTTP 422).

Write values that come from the analysis as pointer tokens so they are fact-checked like
any template fact: `{{fact:/hypotheses/H2/observed|.2f}}` renders the value rounded to two
decimals while the fact check compares the raw `summary.json` value. Allowed formats are
`d`, `f` and `%` with optional `,` grouping and up to two decimals. An unresolvable pointer
blocks the report. Numbers typed literally in the file (for example, values from an
exploratory check that `summary.json` does not hold) are listed in the fact check as
`authored` so readers can see which numbers are not pointer-checked. These pointer and
format checks apply whenever the caveats are bound to the report's analysis.

## Chart links

`summary` links each chart listed in `summary.json` through the `chart_link(id)` helper.
The renderer draws each linked chart from the same persisted summary and, once the fact
check passes, writes it next to the report as `charts/<id>-<sha256 prefix>.png`. The name
is the file's content hash and the file is created once, read-only, and never replaced, so
a report always points at the exact chart it was checked against: regenerating after the
analysis changes adds new files instead of rewriting the ones an earlier report links to.
Every link resolves in a freshly generated report folder.

The Console's **Export .md** downloads only the Markdown file, not its companion charts.
To share a report with working chart links, generate it locally and bundle that one report:

```bash
uv run crucible report --study studies/<study> --template summary
uv run python scripts/report_bundle.py --report report/<study>/latest/summary.md --out <study>-report.tgz
```

Do not archive the whole report folder. Because charts are never overwritten, the folder
keeps the companion charts of every earlier report generated there, and those can show
other runs' aggregates (for example a pooled analysis that included private-seed runs).
`scripts/report_bundle.py` parses the selected report and packs only that file, the local
files it links to, its own section of `fact_check.md` and a `MANIFEST.json` of SHA-256
digests. It refuses links that are symlinks, leave the report folder, are missing, or do not
match their content hash, and it never replaces an existing archive.

A companion file that already exists with different bytes blocks generation with HTTP 409
instead of being overwritten: inspect or move that file; do not delete evidence that an
earlier report links to. There is no Markdown-only generation mode yet (follow-up
FU-REPORT-MARKDOWN-ONLY); a template other than `summary` writes no companion charts.
