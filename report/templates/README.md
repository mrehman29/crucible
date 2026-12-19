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
mkdir -p review  # the parent folder must exist; the capture folder itself must not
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
and each chart) and the provenance (evidence format, requested scope, run id, inputs
fingerprint) taken from the verified evidence payload,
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
report file generated with it (`Report file: \`summary.md\` sha256 \`…\``), followed by that
generation's **evidence payload**: one line of canonical JSON in a fenced
`` ```json crucible-evidence `` block (sorted keys, no spaces, ASCII only, no `NaN` or
`Infinity`). The payload records the format (`crucible-report-evidence/1`), study, template,
report file and report folder, the requested scope (or `null` for an analysis that does not
record one), run id, the summary's `inputs_fingerprint` and `analysis_version`, the SHA-256
of every template source the render read (native includes too), the study caveat file's
SHA-256 and binding status, every fact-check row (claim, pointer, exact value, expected
value, status) and the evidence inventory. Literal numbers from bound caveats are copied into
an authored fact row and therefore into the payload; review those values before sharing. Source
text is otherwise represented only by digests: no prompt, caveat or template text and no
private-seed content is copied into it. It also
records `report_body_sha256`, the SHA-256 of the report body.

Every report ends with one line, written after the fact and wording checks:
`<!-- crucible-generation-sha256: <64 hex> -->`, the SHA-256 of the payload bytes. The byte
grammar is exact: `report = body + "\n" + marker line + "\n"`; the body is every byte before
that delimiter newline, without stripping or normalization, and must not itself contain
marker text. The payload has no time stamp or nonce and never includes the report digest
(there is no digest cycle), so the same evidence gives byte-identical reports. The visible
section (digest line, payload block, inventory and table) is a rendering of the payload and
must equal it byte for byte; the table is display text, the payload keeps the exact values.

The bundler reads the report and `fact_check.md` once each. On all three paths (`--report`,
`--capture-review` and `--review`) it requires exactly one section for the template, the
section's report digest to match the report bytes it read, the payload to parse strictly
(non-finite numbers, duplicate keys and non-canonical bytes are refused), the marker to be
the payload's SHA-256, `report_body_sha256` to be the SHA-256 of the body it read, the
payload's study, folder and template to name this report, and the visible section to be the
payload's rendering. Only then does it collect anything; otherwise no archive or review
folder is written. So a report whose prose or table cell was edited after generation is
refused even when the sidecar digest was updated to match it, and an edited, duplicated or
extra row in the visible section is refused too. `MANIFEST.json` takes its provenance
(evidence format, requested scope, run id, inputs fingerprint) only from that verified
payload. Whatever a template displays, the generator checks the summary's
`/inputs_fingerprint` in every section, and `/run_id` when the summary records one (a pooled
analysis with no source run id has no run-id row and the manifest says `null`; a one-run
pooled analysis records that source run id while its requested scope remains all runs
pooled); the payload must hold those
checked rows and they must equal its own fields. Reports from an older Crucible have no
payload (or no marker): regenerate them (`uv run crucible report …`) before bundling.

**What the binding does not do.** It is unkeyed: it detects a partial or inconsistent change
(an edited report, a stale or edited section, a mismatched marker), not a deliberate,
consistent rewrite of the body, payload, marker and section together, which anyone who can
write the files can produce. Authenticity comes from the captured review copy and its pinned
digests, not from the sidecar.

For both direct report and captured-review inputs, selected lexical components beneath
the reports/review root cannot be symlinks. Ancestor symlinks above the permitted root
may resolve to that root; this is not a guarantee against replacement of ancestor directories.

A summary without a valid inputs fingerprint, or with a malformed `analysis_version`,
`requested_scope` or `run_id`, cannot be reported: HTTP 409 with the `crucible analyze …
--force` command to re-run, before anything is rendered or written. A fact that cannot be
serialized as finite JSON also stops generation with 409 before any write.

The inventory lists the companion files the generation wrote and linked: `Evidence files:
<n>` and one `` - `charts/<id>-<hash>.png` sha256 `<full digest>` `` row per file (`Evidence
files: 0` for templates without charts), rendered from the payload. Inventory paths must be
generated charts (`charts/<id>-<16 hex>.png` whose hex starts the listed digest), sorted, and
paths that differ only in case are refused. The
set of the report's local links must equal the inventory: an inventory entry the report does
not link is refused (the sidecar is a mutable file), and every local link must name an
inventory file, or the bundle is refused and no archive is written. A link written as a
directory (`charts/x.png/`, `charts//x.png`, `charts/./x.png`) is refused before any
normalization. The bundle contains only
inventory files, each checked to be a regular, non-symlinked file inside the report folder
with that full digest. That
covers a link (for example in study-authored caveats) to a chart retained from an earlier
generation, to the shared `fact_check.md`, to another report, or to `FACT_CHECK.md` /
`MANIFEST.json`. An inventory that repeats a path, escapes the folder, names bundle metadata
or the report itself, or whose visible count differs from its payload is refused too. Only generated charts can be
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
taken after the shared analysis lock and never by the analyzer), so two templates generated
at once keep both sections. Publication is **serialized, not atomic**: companion charts, the
report and the `fact_check.md` section are separate file replacements. A generation
interrupted between them can leave the new report beside the previous generation's section
(or new charts no report links yet). The bundler refuses such a folder (the digests and
marker do not match) until the report is generated again; nothing needs to be deleted by hand.

Report folders are live output and Git ignores everything under `report/` except
`report/templates/`; nothing generated there is ever committed. A reviewed release is
copied to `docs/publications/` instead (see below).

**Output paths.** `--out` and `--capture-review` name a new file or folder whose parent
folder must already exist; the tool never creates parent folders (create one first with
`mkdir -p <folder>`). A path ending in `/`, or a final name of `.` or `..`, is refused, and
an existing name (a file, folder, symlink, dangling symlink, FIFO or socket) is never
replaced. The archive is written to a temporary file in the same folder and linked into
place; that link is the commit. If anything fails before it, no archive is published and the
tool names any temporary file it could not remove. A cleanup problem after the archive is in
place is reported as a warning on stderr and the command still succeeds. A failed capture
removes what it wrote, or lists the paths it could not remove.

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

## Input identity boundary

Report summaries, cached summaries, chart summaries, previews and ZIP inputs use
single regular-file descriptor captures. Unsafe replaceable caches recompute; unsafe report
inputs refuse with typed errors. Templates and native include/import/extends sources
are captured once per name; only a genuinely missing source is TemplateNotFound.
Links beneath the template root are refused; root ancestors may be links.
No new summary/template size limit is imposed. Existing caveat/sidecar limits remain.
Before analysis writes any artifact, occupied nonregular, nonsymlink summary/Markdown/
chart-manifest destinations and all 27 reserved chart variant names are refused with 409.
This applies even to names whose chart is inapplicable. Remove or rename the named entry
under the configured results directory first, then run the scope-preserving recovery
command. Parent analysis/chart entries must be directories.
Missing destinations and symlinks retain atomic entry replacement, never target writes.
Report publication instead refuses selected output/sidecar/chart-parent and planned
content-addressed chart links or special entries before its first write; it does not
replace report-evidence symlinks. Existing chart equality uses one captured descriptor.
Missing chart summaries, malformed captured inputs and inapplicable renderings have
distinct errors. Chart/ZIP study names are validated before recovery text or filenames.
Manifestless ZIPs skip incidental nonregular/link entries without following them.

Selected external report aliases into descendants are refused. A configured report
root link or ancestor alias to the root or its ancestors is permitted, but linked
study/run/leaf components below it are not. These checks do not make mutable-parent
races safe or serialized multi-file publication atomic.
