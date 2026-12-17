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
To share a report with working chart links, generate it locally, capture the exact
generation into a new review folder, review that folder, and bundle it:

```bash
uv run crucible report --study studies/<study> --template summary
uv run python scripts/report_bundle.py --report report/<study>/latest/summary.md \
  --capture-review review/<study>-summary
# prints the report's sha256; review the files in review/<study>-summary, then:
uv run python scripts/report_bundle.py --review review/<study>-summary \
  --expected-report-sha256 <printed digest> --out <study>-report.tgz
```

The capture reads the report once, verifies the whole generation (as below) and writes
exactly the files the archive will hold to a folder that must not exist yet, each created
exclusively and read-only, so what you review is what is shipped. Do not review
`latest/summary.md` and hash it afterwards: another writer (for example a pooled analysis
that includes private-seed runs) can complete a different, internally consistent report at
that path between your review and the hash. Bundling the review folder re-verifies it in
full (exact file set, digests, the report digest you pass, the fact-check binding, the
inventory and the manifest) and refuses any change. `--report ... --expected-report-sha256`
still bundles straight from the report folder, refusing any other report; take its digest
only from a captured copy you reviewed.

Do not archive the whole report folder. Because charts are never overwritten, the folder
keeps the companion charts of every earlier report generated there, and those can show
other runs' aggregates (for example a pooled analysis that included private-seed runs).
`scripts/report_bundle.py` packs only the selected report, the evidence files its own
generation listed (see below), its own section of `fact_check.md` and a `MANIFEST.json` of
SHA-256 digests. It never replaces an existing archive.

Each template's section of `fact_check.md` starts with the name and SHA-256 of the exact
report file generated with it (`Report file: \`summary.md\` sha256 \`…\``). The bundler reads
the report and `fact_check.md` once each and requires that digest to match the report bytes
it read before it collects anything; the manifest's run id and inputs fingerprint come only
from that verified section. A missing or different digest (an interrupted or concurrent
regeneration, where a new report sits beside the previous report's section) is refused and
no archive is written. Reports generated by an older Crucible have no digest line:
regenerate them (`uv run crucible report …`) before bundling.

Right after the digest line, the section lists the generation's evidence inventory:
`Evidence files: <n>` and one `` - `charts/<id>-<hash>.png` sha256 `<full digest>` `` row
per companion file that generation wrote and linked (`Evidence files: 0` for templates
without charts). Because the inventory sits in the digest-bound section, it belongs to the
exact report bytes. Inventory paths must be generated charts (`charts/<id>-<16 hex>.png`
whose hex starts the listed digest), and paths that differ only in case are refused. The
set of the report's local links must equal the inventory: an inventory entry the report does
not link is refused (the sidecar is a mutable file), and every local link must name an
inventory file, or the bundle is refused and no archive is written. The bundle contains only
inventory files, each checked to be a regular, non-symlinked file inside the report folder
with that full digest. That
covers a link (for example in study-authored caveats) to a chart retained from an earlier
generation, to the shared `fact_check.md`, to another report, or to `FACT_CHECK.md` /
`MANIFEST.json`. An inventory that repeats a path, escapes the folder, names bundle metadata
or the report itself, or miscounts its rows is refused too. Only generated charts can be
listed: there is no way to register other evidence files, so link supporting material by
URL instead of shipping it in the bundle. Links are found with a CommonMark parser (inline
and reference-style links and images; code spans and code blocks are ignored). Raw HTML,
which Markdown and study caveats pass through, is read with Python's HTML parser: local
`href`, `src` and `srcset`/`imagesrcset` candidates (parsed per the HTML candidate grammar:
any HTML whitespace separates descriptors, and a `data:` URL stays whole) count as links
under the same rule. This is a reference check, not an HTML sanitizer: CSS `url()` and
scripts are not inspected. The archive is
deterministic (sorted members, zero timestamps).

Report writers publish one at a time per study (a separate exclusive publication lock,
taken after the shared analysis lock and never by the analyzer). Writing companion charts,
the report and the `fact_check.md` update therefore happens as one step, and two templates
generated at once keep both sections.

Report folders are live output and Git ignores them (except `report/templates/`). The
reviewed QuantDuel release files already in Git stay tracked, and updates to them show in
`git status`. New outputs such as new runs, new chart sidecars or `blog.md` are not
staged by `git add .`; add a reviewed release file explicitly with `git add -f <path>`.

A companion file that already exists with different bytes blocks generation with HTTP 409
instead of being overwritten: inspect or move that file; do not delete evidence that an
earlier report links to. There is no Markdown-only generation mode yet (follow-up
FU-REPORT-MARKDOWN-ONLY); a template other than `summary` writes no companion charts.
