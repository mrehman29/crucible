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
# prints "report sha256" and "manifest sha256" for that captured copy: record both now,
# then review the files in review/<study>-summary and bundle the same folder:
uv run python scripts/report_bundle.py --review review/<study>-summary \
  --expected-report-sha256 <report sha256> \
  --expected-manifest-sha256 <manifest sha256> --out <study>-report.tgz
```

The capture reads the report once, verifies the whole generation (as below) and writes
exactly the files the archive will hold to a folder that must not exist yet, each created
exclusively and read-only, so what you review is what is shipped. Do not review
`latest/summary.md` and hash it afterwards: another writer (for example a pooled analysis
that includes private-seed runs) can complete a different, internally consistent report at
that path between your review and the hash. Both digests describe the captured copy, and
both are required by `--review` (there is no fallback without the manifest digest).
`MANIFEST.json` lists the SHA-256 of every file in the folder (the report, `FACT_CHECK.md`
and each chart) and the provenance (run id, inputs fingerprint) read from the fact check,
so pinning its digest pins the whole captured copy. Bundling checks the manifest against
that digest first, before trusting anything it lists, then re-verifies the folder in full
(exact file set, file digests, the report digest, the fact-check binding, the inventory and
the manifest being the one the bundler would write). Any change made in the review folder
after capture is refused, including an edit to `FACT_CHECK.md` with a recomputed,
self-consistent manifest. If a capture fails, the files it wrote are removed; if it was
killed part-way, delete the folder and capture again (`--review` always refuses a partial
folder). `--report ... --expected-report-sha256` still bundles straight from the report
folder: it pins the report bytes only (the fact-check section is re-verified against the
report, not pinned), so it is not the reviewed workflow; take its digest only from a
captured copy you reviewed.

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
from that verified section. Whatever a template displays, the generator checks the summary's
`/inputs_fingerprint` in every section, and `/run_id` when the summary records one (a pooled
analysis with no run id gets no run-id row, so the manifest says `null`, never `None`); a
pointer the template already checks is not repeated. These rows are ordinary checked facts,
so the generation marker covers them. A summary without an inputs fingerprint cannot be
reported (409, with the `crucible analyze … --force` command to re-run), and the bundler
refuses a section that does not name exactly one checked fingerprint (an older generation or
an edited sidecar) or names two run ids. A missing or different digest (an interrupted or concurrent
regeneration, where a new report sits beside the previous report's section) is refused and
no archive is written. Reports generated by an older Crucible have no digest line:
regenerate them (`uv run crucible report …`) before bundling.

Two generations can render the same Markdown: a fact shown rounded (`1.001` and `1.002` both
shown as `1.00`), or evidence that lives only in the fact check (a caveat's binding, a fact's
status). So every report ends with one line written after the fact and wording checks,
`<!-- crucible-generation-sha256: <64 hex> -->`. It is the SHA-256 of a canonical JSON of
the evidence that generation checked: study, template and scope, the template sources, the
summary's `inputs_fingerprint`, `analysis_version` and `requested_scope`, every fact-check
row (pointer, exact value, expected value, status, caveat rows included), the study caveat
file's digest and the evidence inventory's full digests. It has no time stamp or nonce and
never includes the report digest, so the same evidence gives byte-identical reports. The
marker is part of the report bytes, so the section's report digest covers it: a section
left from a generation with other checked evidence names other bytes and is refused, even
when the visible text is identical. The bundler refuses a report without a marker
(generated before it was added): regenerate it, then bundle it. The Console preview hides
the line, as rendered Markdown does.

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
`href`, `xlink:href`, `src`, `poster`, `data`, `action`, `formaction`, `background`,
`cite`, `longdesc`, `usemap`, each URL of `ping`, and `srcset`/`imagesrcset` candidates
(parsed per the HTML candidate grammar: any HTML whitespace separates descriptors, and a
`data:` URL stays whole) count as links under the same rule. This is a reference check, not
an HTML sanitizer: CSS `url()` (in `style` attributes or elements), `<meta
http-equiv="refresh">` targets and scripts are not inspected. Such a reference can only
dangle in the bundle; it cannot add a file, because the archive holds inventory files
only. The archive is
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

## Publishing a reviewed generation

`report/<study>/<run>/` (including the default `latest`) is runtime output: every
`crucible report` may replace it, and Git ignores it. Nothing under `report/` except these
templates is tracked. A reviewed release lives outside the runtime root, in
`docs/publications/<study>/<generation>/`, with `<generation>` named after the analysis it
describes (QuantDuel: `analysis-<first 12 hex of the inputs fingerprint>`). Copy the
reviewed reports, their `fact_check.md` and the content-addressed `charts/` they link into
that new folder unchanged (relative chart links keep working), check that each report's
SHA-256 equals the digest its `fact_check.md` section records, and add the folder
explicitly. A later regeneration writes only to `report/`, so it can never modify a
published copy. To share one report as an archive, use the capture and bundle workflow
above on the runtime generation, not on the published folder.
