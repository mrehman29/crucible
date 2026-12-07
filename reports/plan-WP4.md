# WP4 Canonical Plan: Analysis and Reporting Engine

## 1. Goal and package boundary

WP4 delivers a reusable, study-driven analysis and reporting package that a developer can implement in one pass after WP1. It turns frozen `Result` JSONL records into statistically honest analysis artifacts, registered charts, hypothesis verdicts, and generic Markdown reports:

```text
crucible analyze --study studies/<name>
    -> results/<study>/analysis/{summary.json,hypotheses.md,leaderboard.md,surprises.md,charts/*}

crucible report --study studies/<name> [--template <id>]
    -> report/<study>/<run_id>/<file>.md
```

The implementation must work unchanged for the synthetic `_ci_smoke` study and for QuantDuel-shaped data. Models, study labels, comparisons, hypotheses, suite names, score weights, tags, hardware labels, and publication wording are inputs from YAML/results, never branches in Python. WP4 owns only generic analysis and the generic template layer. QuantDuel prose, final numbers, README polish, social posts, launch assets, and release work remain WP6/coordinator work.

No model under test may be used during development or CI. Use synthetic JSONL and the mock backend only. Do not commit private seeds, secrets, model weights, or generated private outputs. Do not commit or merge from this worktree.

## 2. Frozen inputs and non-goals

### Frozen contracts

Treat these as read-only contracts unless the contract owner explicitly approves a change:

- `crucible/schema.py`: `Task`, `Completion`, `Grade`, `Result`, `ModelSpec`, `StudySpec`, error literals, score range, private-seed fields, and suite protocols.
- `crucible/api/openapi.json`: checked-in Console contract.
- `crucible/api/schemas.py` and the `Suite` protocol are also frozen; WP4 must not edit them.
- `studies/_ci_smoke/study.yaml` and `studies/quantduel/study.yaml`: WP1 study inputs.
- Existing route paths and CLI option names.
- `Result.score` is the task score in `[0, 1]`; canonical suite score is `100 * mean(task.score)`. `passed` is not a substitute for score and errors are reported separately.

### Explicit non-goals

- No changes to frozen result/schema fields to make analysis easier.
- No suite-specific or model-specific prompt logic.
- No LLM judge or model calls in analysis/reporting.
- No WP5 Console implementation.
- No WP6 run, final QuantDuel article, launch kit, or social copy.
- No optional cross-study `--all` implementation unless the developer also specifies and tests merge rules, environment compatibility, and labels. It may be left as a documented future extension.

Coordinator-approved shared-file exceptions are limited to the `pyproject.toml` packaging/tooling edits listed below and minimal, non-contract-breaking delegation wiring in `crucible/registry.py`, `crucible/service/analysis.py`, `crucible/service/reports.py`, and `crucible/cli.py`. No other frozen contract or shared-file redesign is implied.

## 3. Owned paths and allowed integration edits

### WP4-owned implementation paths

Create and own:

```text
analysis/
├── __init__.py          # public analyze_study entry point
├── load.py              # deterministic JSONL discovery, Result validation, joins
├── stats.py             # aggregates, CIs, tests, hypotheses, efficiency
└── charts.py            # registered chart factories/renderers

report/templates/
├── README.md             # template contract and supported variables
├── summary.md.j2         # concise generic study summary
├── leaderboard.md.j2     # score/CI and efficiency tables
├── hypotheses.md.j2      # hypothesis evidence and verdicts
├── limitations.md.j2     # generic limitations section
└── blog.md.j2            # generic question/method/findings structure
```

Exact template filenames may vary only if `GET /api/reports/templates` exposes the resulting IDs and filenames. Keep the repository's singular `report/` root: `ServiceContext.resolved_reports_dir()` resolves to `root/report`, and generated reports must remain under `report/<study>/<run_id>/`.

The template resolver first uses `ctx.root_dir / "report" / "templates"` when that directory exists. If it is absent, it falls back to the repository/package `report/templates/` directory shipped with Crucible. This fallback is required for isolated `tmp_path` service contexts and installed-package execution. `summary.md.j2` must retain the WP1-compatible heading `# Crucible Report: {{ study.name }}` (or an equivalent rendered heading containing `Crucible Report: <study>`).

Add tests in the existing test layout, preferably `tests/test_analysis.py`, `tests/test_analysis_stats.py`, `tests/test_analysis_charts.py`, and `tests/test_reports.py`, plus deterministic fixtures under a test-only fixture directory. Do not add study-specific implementation fixtures to production code.

### Integration files

The developer may make the smallest compatible edits to:

- `crucible/service/analysis.py`: invoke `analysis.analyze_study`, persist/read artifacts, preserve service context and route behavior, and return `stub: false`.
- `crucible/service/reports.py`: enumerate generic templates, load `summary.json` and `study.yaml`, apply the fact-check validator, render and fact-check before atomic publication, and use the template-directory fallback above.
- `crucible/cli.py`: retain `--study`, optional `--run-id`, and `--template`; add `--ack-wording` to `crucible report`; update stale stub help; and exit non-zero with a clear message when `crucible analyze` finds no raw JSONL/results.
- `crucible/api/schemas.py`: do not edit; the existing permissive response fields are sufficient.
- `crucible/api/openapi.json`: do not edit; the approved WP4 path requires no OpenAPI change. Keep a schema-drift test.
- `crucible/registry.py`: the one approved registry exception is minimal plugin loading that imports `analysis.charts`, without changing the registry contract.
- `pyproject.toml`: the one approved packaging/tooling exception. Add runtime dependencies `matplotlib` and `jinja2`; use Python stdlib `math`, `random`, and `statistics` for WP4 statistics (do not add direct `numpy` or `scipy` dependencies). Change wheel packages to `["crucible", "analysis"]`, add `analysis` to Ruff `src`, and add `analysis` to mypy `packages`.

Do not modify routes unless a concrete bug prevents the already-frozen endpoints from serving the implementation. Preserve:

- `GET /api/analysis/{study}`
- `GET /api/analysis/{study}/charts/{chart_id}.{ext}`
- `GET /api/analysis/{study}/charts.zip`
- `GET /api/reports/templates`
- `POST /api/reports/{study}`
- `GET /api/reports/{study}/{file:path}`

## 4. Design by specification section

### 4.1 A8 analysis loading (`analysis/load.py`)

1. Resolve the study through the existing study loader and model loader. Read `study.yaml` for labels, model IDs, suite list/options, thinking modes, score weights, comparisons, hypotheses, and fairness.
2. Discover `results/<study>/raw/**/*.jsonl` deterministically, with a requested `run_id` filter when provided. Never read arbitrary paths supplied by a user without the existing containment validation.
3. Parse one JSON object per line and validate each record with the frozen `Result` contract. Define a strict policy: malformed JSON, schema-invalid records, duplicate task keys, and records from another study are reported as analysis errors and prevent publication of a misleading complete summary. If an explicit skip policy is selected, skipped counts and source locations must be visible in `summary.json`; never silently bias the result.
4. Use a stable observation key containing at least run, suite, task, model, thinking, seed-set, and seed key. For private records, never serialize the private seed or HMAC key; retain only the already-masked/frozen representation and safe counts.
5. Join study label -> model ID -> model metadata and result `model_tags`. Use tag values generically for grouping and annotations. Missing model records, unknown labels, missing suites, and unsupported thinking modes become explicit warnings/errors.
6. Preserve telemetry as missing when it is absent. Do not convert absent `tok_per_s`, TTFT, VRAM, or offload data into measured zeroes.
7. Return a deterministic in-memory dataset plus metadata: source files, run IDs, seed sets, hardware/backend/engine versions, errors, and privacy state.

### 4.2 A8 statistics (`analysis/stats.py`)

Implement these layers using task-level scores, stable ordering, and a documented fixed RNG seed:

1. Per `(model label, thinking mode, suite)` count, mean score, 95% bootstrap CI, pass rate, error counts, and seed/task coverage. Use 10,000 resamples. Stratify/resample by task as required by the A8 brief, and test the no-data/singleton cases explicitly.
2. Quality-suite Crucible Score as the configured weighted mean of quality-suite scores. Use the default quality suite set from Part A when `score_weights: default`; keep S6 efficiency out of the quality score and report it separately. Do not average rounded intermediate values.
3. Pair comparison records from `study.yaml`, with label validation. Pair the same task across A and B and compatible thinking mode/seed context. Return score difference and paired bootstrap CI. Missing pairs and ambiguous duplicates are explicit, not silently aligned by file order.
4. Run McNemar on paired pass/fail outcomes. Define the pass/fail input consistently with the frozen canonical rule (`score == 1.0`) and test partial scores and errors separately.
5. Apply Holm correction over the declared comparison x suite family using deterministic ordering. Return raw `p`, `p_holm`, family membership, and the test sample size.
6. Refuse speed comparisons when `fairness.same_engine_required` is true and `env.engine`, `engine_version`, or `backend_version` differs. Return a machine-readable fairness reason and a human-readable explanation. Matching environments remain comparable; missing environment identity is not silently treated as matching.
7. Report efficiency: generation tok/s, TTFT, tokens per correct answer, peak VRAM, offload layers, and available server telemetry. Apply the frozen-record missingness rule: exclude a record from speed aggregates when `error is not None` or `tok_per_s <= 0`; never treat the `Result` default `tok_per_s: 0.0` as measured throughput. Prefer valid `server_stats` values when present; missing `server_stats["peak_vram_gb"]` or `server_stats["offload_layers"]` is `None`, never `0.0`. Apply the same absent-versus-measured distinction to TTFT and latency, and explain exclusions.
8. Compute thinking on/off effects for quality, latency, and structured-output/format failure rates, with paired or clearly labeled unpaired sample sizes.
9. Report all frozen error types (`timeout`, `parse_error`, `api_error`, `context_overflow`, `tool_loop_limit`) separately from wrong answers. Include error-only and mixed runs without crashing.

### 4.3 A8 automatic hypotheses

For every `StudySpec.hypotheses` entry:

- With a `check`, compute the configured metric without knowing its study-specific label. Initial required metrics are `crucible_score` and `gen_tok_per_s`. Coordinator ruling: `HypothesisCheckSpec.expect` accepts bare comparison operators (`>=`, `<=`, `>`, `<`) as `A - B <op> 0.0`, operator-plus-number (`<op><num>`) as `A - B <op> <num>`, and `ratio<op><num>` as `A / B <op> <num>` when `B > 0`; a non-positive ratio denominator is inconclusive. Reject empty, malformed, equality-only, signed, missing ratio thresholds, or unknown operators as a study validation error.
- When `thinking_modes` contains multiple modes, use only modes present for both compared labels, retain mode in the stable task/seed pairing key, and pool the common-mode task observations for the reported metric. Do not pair `on` with `off`. Report per-mode evidence in addition to the pooled evidence. If no common mode exists, or fairness refuses a speed metric, return `inconclusive` with the reason rather than a fabricated ratio.
- Return the original ID/text, metric, compared labels, observed values, threshold, uncertainty/evidence, and one of the frozen verdict values `supported`, `rejected`, `inconclusive`, or `text_only`. Use `rejected` for a checked hypothesis whose evidence fails its threshold; use `inconclusive` when the CI crosses the threshold or data are insufficient.
- A checked hypothesis must not be called “better” when CIs overlap and the paired test is not significant.
- Without a `check`, emit `text_only`/manual verdict with no invented evidence. This covers qualitative entries without adding hard-coded IDs.
- Unit-test constructed data for every verdict, including threshold boundary, CI crossing, missing metric, missing pair, and ratio denominator zero.

### 4.4 A8 output artifacts and API payload

Persist a complete analysis generation under `results/<study>/analysis/`:

- `summary.json`: canonical machine-readable object used by the service, charts, and reports.
- `hypotheses.md`: all checked and manual hypotheses, evidence, uncertainty, and contradictions.
- `leaderboard.md`: model/mode scores, CIs, counts, efficiency, and separate error rates.
- `surprises.md`: deterministic 5–10 individual successes/failures selected from result detail/output references, or an explicit “insufficient data” section. Never expose private content.
- `charts/`: generated chart files and metadata/captions.

The service response must retain the current required top-level keys: `study`, `run_id`, `total_results`, `models`, `modes`, `comparisons`, `hypotheses`, `thinking_effect`, `errors`, `efficiency`, and `charts`. `analysis.analyze_study` and `crucible/service/analysis.py` must return `"stub": false` for successful WP4 analysis. This uses the existing permissive `AnalysisResponse` field and requires no `api/schemas.py` or `openapi.json` change.

### 4.5 A8 charts (`analysis/charts.py`)

Register generic chart renderers through the existing chart registry. The default renderer set includes:

- tradeoff frontier: peak memory x-axis, Crucible Score y-axis, one point per model x thinking mode, Pareto front highlighted;
- grouped suite bars for all models;
- paired differences with CIs for each configured comparison and suite;
- generation tok/s and TTFT with tag-driven annotations;
- thinking score gain versus latency cost;
- long-context accuracy by length bucket;
- JSON/schema failure rate;
- calibration/reliability diagram;
- arbitrary tag-group charts, using tag keys from input rather than a fixed model/study list.

Render 1600x900 PNG and SVG and 1080x1080 variants where a chart is applicable. Use a consistent palette and deterministic sort/order. Every caption or adjacent metadata states `n`, seed set(s), hardware, backend, and engine version; mask private seed values. Empty or inapplicable charts should produce a controlled “not applicable” result or be omitted with a reason, never a misleading zero chart.

`crucible/registry.py` must import `analysis.charts` during normal plugin loading, before any chart lookup. `get_chart_bytes` must pass the full service context needed by a renderer, including `results_dir`, `studies_dir`, and `models_dir`, while retaining the existing route and PNG/SVG extension contract. Renderers may read the persisted `summary.json` and study/model configuration through that context; they must not depend on a prior `get_analysis()` call.

`charts.zip` must be deterministic and include each applicable chart's 1600x900 PNG, SVG, and 1080x1080 social PNG. Name the social variant `<chart_id>_1080.png`; keep the existing HTTP chart route limited to `png` and `svg`, and expose the social variant through the persisted chart directory and ZIP. Inapplicable charts are skipped and recorded in a deterministic `manifest.json`/manifest entry with the reason. A renderer crash for applicable data, or a run that produces zero chart files, raises `ServiceError(..., status_code=500)` rather than being swallowed or returned as an empty successful archive.

### 4.6 A9 generic templates only

Templates are generic Jinja-style or equivalent files under `report/templates/`, including `blog.md.j2` with the generic structure question -> method -> findings -> surprises -> limitations. They consume `summary.json`, `study.yaml`, analysis artifacts, and a controlled template context. They must not calculate headline statistics independently or contain model/study labels.

At minimum support generic templates for a summary/README section, leaderboard, hypotheses, and limitations, or explicitly document a smaller supported set and ensure the API advertises exactly that set. The rendered content must include:

- study title/question and run/environment metadata;
- model labels and scores with CIs;
- comparison and hypothesis findings, including negative/inconclusive findings;
- errors and efficiency separately from quality;
- limitations based on available environment/sample-size metadata;
- links to charts and raw output references where safe;
- a fact-check table with `claim`, `source`, `value`, and `status`.

No final QuantDuel prose is authored in WP4. The generic mechanism only makes the later WP6 write-up traceable.

### 4.7 Fact-check and report export

For every numeric or material claim generated by a template, create a fact-check row mapping claim -> analysis source path/key -> exact value -> status. Templates must emit numeric claims through the renderer's fact helper, which records the `summary.json` JSON pointer and value alongside the rendered text; the validator rejects untracked generated numeric claims. Concrete validation rules are:

- A numeric claim's recorded value is compared exactly (using the canonical serialized numeric value, not a rounded display string) with the referenced value in `summary.json`: equal is `match`, unequal or missing is `mismatch`.
- Comparative wording such as `better`, `wins`, `outperforms`, `faster`, or equivalent comparative claims is `wording` when the referenced comparison CIs overlap, `p_holm >= 0.05`, or fairness was refused. It is `match` only when the analysis evidence supports the wording. Wording remains visible in the fact-check table and requires `ack_wording=True` to export.
- `fact_check.md` is generated beside the selected report as the human-readable claim/source/value/status table, while the existing `ReportResponse.fact_check` returns the same rows. This requires no response-schema change.

Before writing a report:

- block on any `mismatch`;
- block on any unacknowledged `wording` row;
- allow export only with explicit `ack_wording` for wording rows;
- block on missing/incomplete analysis artifacts or unknown template;
- validate run IDs and preserve existing path containment checks;
- render to memory, validate fact checks, then atomically replace the final file.

Generated path remains `report/<study>/<run_id>/<filename>`, including the existing `latest` behavior when no run ID is given. `GET /api/reports/templates` is the source of truth for available IDs/filenames.

## 5. Acceptance tests mapped to requirements

### Analysis and CLI

1. Generate synthetic schema-valid JSONL for `_ci_smoke` and a second QuantDuel-shaped fixture with different labels/tags/suites; run the same `analysis.analyze_study` code and `crucible analyze` command against both. Assert no source/config change, no model-name branch, required artifacts, and response keys.
2. Run `_ci_smoke` end to end in CI through analysis and report. Assert `summary.json`, Markdown files, charts (or documented inapplicable charts), and a successful generic report.
3. Validate each per-model/mode/suite mean, task count, pass rate, 10,000-resample 95% CI, quality weighting, S6 exclusion, and separate efficiency values against hand-computed fixtures.
4. Test deterministic bootstrap output, stable ordering, repeated analysis, and byte-stable JSON/Markdown/chart metadata. Permit only documented renderer metadata differences; preferably remove timestamps from content.
5. Test paired score differences, missing/duplicate pair handling, McNemar discordant counts, p-values, Holm adjustment across comparison x suite, and CI overlap language.
6. Test matching and mismatching engine/backend/version fairness; assert speed comparison refusal includes the reason and does not affect quality comparisons.
7. Test the complete `expect` grammar (`>=`, `<=`, `>`, `<`, and each `ratio` form), malformed thresholds, `crucible_score`, `gen_tok_per_s`, supported/rejected/inconclusive thresholds, no-check `text_only`, pooled/common-mode and per-mode evidence, fairness-refused speed hypotheses, and all missing/zero-denominator edge cases.
8. Test each frozen error type, error-only data, mixed errors, malformed JSONL, invalid Result records, empty raw directory, absent run, and incomplete models/suites. Assert controlled failure or explicit documented warning, never silent bias. Assert `crucible analyze` exits non-zero and prints a clear missing-raw-data message when no usable raw JSONL exists.
9. Test private records: no seed/key/content leakage in `summary.json`, Markdown, chart captions, filenames, exceptions, or ZIP; preserve existing output masking behavior.
10. Test every chart family with representative synthetic data, partial data, empty data, arbitrary tag keys, PNG/SVG/1080 output dimensions, registry lookup before analysis, full context arguments, caption metadata, deterministic manifest entries, ZIP contents, renderer crash -> HTTP 500, and zero produced charts -> HTTP 500.
11. Test CLI error exit codes and useful messages for missing study, missing raw data, analysis failure, and chart failure. Test optional `--run-id` selection without changing the default behavior.

### Reports and templates

12. Assert `GET /api/reports/templates` lists exactly the supported generic templates and each advertised template renders both fixtures.
13. Assert CLI and API report generation consume persisted `summary.json` and study YAML rather than recomputing hard-coded aggregate values.
14. Assert every generated numeric claim has a fact-check row with exact source/value and `match` status; verify source paths are meaningful and stable.
15. Assert numeric fact helpers produce `match` against exact `summary.json` values and `mismatch` for changed/missing values. Assert comparative wording becomes `wording` for overlapping CIs, `p_holm >= 0.05`, or refused fairness; report generation returns controlled conflict until retry with CLI `--ack-wording` or API `ack_wording=true`, then succeeds. Verify `fact_check.md` matches `ReportResponse.fact_check`.
16. Test missing analysis artifact, unknown template, invalid run ID, missing study, empty analysis, malformed summary, and path traversal. Assert no out-of-root file is read/written.
17. Test interrupted/failed render leaves the previous complete report intact or no output, never a partial final file. Re-running the same report is safe and deterministic.
18. Test that the existing API response models and checked-in OpenAPI remain synchronized and unchanged. In particular, assert that `stub: false` serializes through the existing response model without a schema diff; no additive API change is in scope.
19. Assert generic limitations appear in generated report output. Do not test final publication prose or launch assets in WP4; those belong to WP6.

### Existing regression suite

Run the full WP1 test suite after WP4 tests, including schema, config, API, CLI, security/path containment, result validation, registry, and `_ci_smoke` end-to-end tests. Run formatting/lint/type checks required by the repository. No test may start a real model or require a private environment variable.

## 6. Interruption, retry, and failure behavior

- Analysis is read-only over raw JSONL and idempotent over its output directory.
- Write each generated artifact to a temporary sibling, fsync/close as appropriate, then atomically publish the complete set. A failed run must not leave a new `summary.json` claiming success alongside old charts.
- Re-running analysis with identical inputs replaces the prior generated set deterministically. Do not change bootstrap samples on retry.
- Use a process-stable fixed RNG seed and fixed resample count; never use wall-clock time or Python hash order in statistics or content.
- Do not silently continue past malformed records, ambiguous duplicates, incompatible environments, or missing required metadata. Return structured errors/warnings and a non-zero CLI/API failure where publication would be misleading.
- Chart renderer errors identify study/chart/format. ZIP generation reports failures and does not silently return an empty archive.
- Report generation renders and fact-checks before atomic write. Existing valid output survives a failed retry.
- Private-seed failures and exception messages never expose private values, HMAC keys, full private seed keys, or private output content.
- A report generated without `--run-id` uses the service's existing `latest` output convention; explicit run selection remains validated with `validate_run_id`.

## 7. Determinism, reusability, and security checks

- Sort source files, runs, models, suites, thinking modes, task keys, comparisons, hypotheses, chart IDs, and template rows explicitly.
- Pair only on stable keys; reject ambiguous duplicates rather than relying on JSONL order.
- Fix bootstrap RNG configuration and document it in code/docs; never use model names, study labels, or study-specific IDs in control flow.
- Derive tags, grouping dimensions, chart annotations, weights, comparisons, hypothesis text, and report claims from inputs.
- Ensure a hypothetical third study with different labels, suite options, tags, and weights requires no Python changes. `_ci_smoke` is the mandatory proof, not a special case.
- Keep private seed masking from WP1 intact in all derived artifacts and APIs.
- Never commit secrets, private seeds, model weights, or output content from private runs.

## 8. Contract gaps and integration decisions

These are known WP1 gaps to resolve by implementation without assuming a contract change:

1. `crucible/service/analysis.py` currently optionally imports top-level `analysis`, otherwise returns a stub aggregate. WP4 must provide the importable `analyze_study` entry point and replace the fallback behavior while preserving `ServiceContext` directory arguments.
2. The fallback groups by result `model_label` but indexes comparisons by study labels. The real loader must validate and resolve `StudySpec.models` labels consistently.
3. The fallback has no per-suite/mode data, CIs, paired tests, McNemar, Holm, fairness, hypothesis evidence, thinking effects, rich efficiency, or artifact persistence. These are WP4 responsibilities, not schema changes.
4. `AnalysisResponse` is permissive but defaults `stub=true`; WP4 is explicitly required to return `stub: false` without changing `api/schemas.py` or `openapi.json`.
5. `crucible/registry.py` does not currently import `analysis.charts`, so chart lookup can occur before registration. Add only the approved import. `get_chart_bytes` must receive the full context, and `get_charts_zip` must include PNG/SVG/1080 social files, manifest skips, and return HTTP 500 via `ServiceError` for applicable renderer crashes or zero output.
6. `crucible/service/reports.py` currently hard-codes one summary template and calculates a minimal table. It must enumerate the actual generic templates including `blog`, use the repo/package fallback when a temporary root has no templates, consume persisted analysis, apply exact numeric/comparative fact-check rules, generate `fact_check.md`, and block before write.
7. Existing report path containment and atomic-write helpers must remain the security boundary. Do not introduce a second `reports/` root; use the existing singular `report/` root and user-requested `report/templates/`.
8. Existing API nested dictionaries are intentionally permissive. `api/schemas.py`, `openapi.json`, and `Suite` are frozen and must remain untouched; the approved `stub: false` response fits the current schema.
9. `pyproject.toml` is an approved shared-file exception only for `matplotlib`/`jinja2`, stdlib statistics choice, wheel/Ruff/mypy inclusion of `analysis`; do not expand the dependency or tooling change.

## 9. Order of work inside WP4

1. Apply the approved `pyproject.toml` packaging/tooling edits and create the package/template skeleton, including `blog.md.j2`; do not edit frozen schema/API files.
2. Add synthetic fixtures for both studies, partial/missing pairs, all errors, mismatched engines, private records, malformed input, and hypothesis verdict cases.
3. Implement `analysis/load.py` and its validation/privacy/deterministic-order tests, including the exact telemetry-null rules.
4. Implement `analysis/stats.py` from canonical scores through CIs, paired tests, Holm, fairness, efficiency, thinking effects, errors, exact `expect` parsing, multi-mode pairing, and hypotheses; keep each layer unit-tested.
5. Implement and register `analysis/charts.py`; import it from normal registry plugin loading; test full context, every chart family, manifest skips, crash/zero-output 500s, ZIP variants, and output naming.
6. Implement atomic analysis artifact persistence and the public `analyze_study` result shape with `stub: false`.
7. Replace the WP1 analysis service fallback and verify API behavior without changing frozen routes or `api/schemas.py`/`openapi.json`.
8. Add generic templates and a renderer that consumes `summary.json`, resolves the package fallback, preserves the legacy summary heading, and applies exact fact-check extraction, mismatch/wording gates, `fact_check.md`, and limitations.
9. Integrate `crucible/service/reports.py` and `crucible/cli.py`, including template listing, `--ack-wording`, missing-raw-data non-zero exit, path containment, and atomic retries.
10. Run the `_ci_smoke` end-to-end analysis/report test and check generated paths/content for private leakage.
11. Run API/OpenAPI compatibility checks, the full WP1 regression suite, lint/type checks, and repeat the determinism/reusability test.
12. Hand off only generic artifacts and implementation notes. Leave final study-specific write-up, launch kit, and publication decisions to WP6.

## 10. Definition of done

WP4 is complete when a clean checkout can run the same generic code against `_ci_smoke` and QuantDuel-shaped synthetic data, produce the required analysis artifacts and charts, generate a fact-checked generic report, pass all tests above, preserve frozen contracts and private-data rules, and demonstrate that a new study/model configuration requires no analysis/reporting code change.
