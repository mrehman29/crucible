# WP4 Senior Review (agy)

- **Package:** WP4 — Analysis and Reporting Engine
- **Commit:** `4f9b2dd5a2528c4a56ef932c4ce9719d27caf996` (diff against `main` `62f445fd91858fd6fdfe5dacc7c9fd08fee14fc0`)
- **Reviewer:** Senior Reviewer 1 (`agy`)
- **Verdict:** **REQUEST CHANGES** (Blockers and should-fix items found)

## Verification Commands Run

- `uv run pytest`: PASS — `119 passed` (`tests/` + `analysis/tests/`)
- `uv run ruff check .`: PASS — `All checks passed!`
- `uv run mypy crucible analysis`: PASS — `Success: no issues found in 48 source files`
- `uv run python -m crucible.api.export_openapi --check`: PASS — `OpenAPI schema is up to date`
- `git diff main..HEAD -- crucible/schema.py crucible/api/openapi.json crucible/api/schemas.py`: empty (frozen contracts untouched)
- `grep` for model/study names (`qwen`, `quantduel`, `unsloth`) and `Co-authored-by` in production code: `CLEAN`

---

## 1. Spec A8: Analysis & Visualization

### Correctness

1. **BLOCKER — `analysis/stats.py:20-33, 53-77` (Unstratified bootstrap CI)**
   - **Problem:** `A8-analysis.md` (line 12) requires a 95% bootstrap CI with 10k resamples **stratified by task**. `bootstrap_ci(values)` resamples flat observation scores without grouping or stratifying by `task_id` (so tasks with multiple seeds are resampled at the row level rather than task level).
   - **Fix:** Group observations by `task_id` (or `(task_id, seed_set)` strata) before resampling, and compute the stratified/task-level bootstrap mean.

2. **BLOCKER — `analysis/stats.py:80-97, 286-320` (Missing per-suite comparisons, missing McNemar test, invalid p-value, silent duplicate overwrite)**
   - **Problem:**
     - `A8-analysis.md` (line 13) requires paired bootstrap on the same tasks, **McNemar for pass/fail**, and **Holm correction across the comparisons × suites in the study**. `analyze_dataset` pools all suites together into `len(study.comparisons)` entries instead of computing per-suite comparisons (`comparisons × suites`) and applying Holm across that full family.
     - `discordant` counts (`a_pass_b_fail`, `a_fail_b_pass`) are computed in `_paired`, but McNemar's p-value is never computed. Instead, lines 292-302 compute `2 * min(sum(x <= 0)/n, sum(x >= 0)/n)` on `diffs`, which yields `p = 0.0` even for `n = 2` when all diffs are positive.
     - `_paired` (`analysis/stats.py:84`) uses `by_key[key][label] = row`, silently overwriting duplicate keys instead of rejecting ambiguous duplicates (Plan 4.2.3).
   - **Fix:** Compute comparisons per `(comparison, suite)` plus optional overall summary, compute exact/chi-squared McNemar p-value from discordant pass/fail counts (`score == 1.0`), apply Holm correction across the `comparisons × suites` family, and raise `AnalysisError` on duplicate pairing keys.

3. **BLOCKER — `analysis/stats.py:171-215` (Hypothesis checks ignore CIs, fairness refusals, and common thinking modes)**
   - **Problem:**
     - `_hypotheses` compares point estimates (`values[0] / values[1]` or `values[0] - values[1]`) directly against `threshold` and immediately returns `"supported"` or `"rejected"`. It never checks whether the 95% CI crosses the threshold or overlaps zero (`inconclusive`), violating `A8-analysis.md` lines 15 & 31 and Plan 4.3.
     - `_hypotheses` does not check `_fairness` when `metric == "gen_tok_per_s"`; mismatched engines still produce `"supported"`/`"rejected"` instead of `"inconclusive"` with the fairness reason.
     - `_hypotheses` does not filter to common `thinking_modes` present in both compared labels or emit per-mode evidence alongside pooled evidence.
   - **Fix:** Evaluate hypothesis checks using paired/bootstrap CIs and fairness checks, return `"inconclusive"` when CIs cross the threshold or fairness fails, and restrict multi-mode checks to common thinking modes with per-mode evidence.

4. **BLOCKER — `analysis/charts.py:17-112` (Missing required chart families and missing captions)**
   - **Problem:**
     - `A8-analysis.md` (lines 18-26) and Plan 4.5 require: (a) `tradeoff_frontier` with one point per `model × thinking` and Pareto front highlighted (currently plots per-model without thinking split and no Pareto front); (b) `suite_scores` as grouped bars by suite (currently single bar of overall score); (c) `comparisons` per suite with CIs (currently pooled and `ax.errorbar` has no `xerr` CI); (d) `speed` with both `gen_tok_per_s` and `ttft_s` plus tag annotations (currently `gen_tok_per_s` only, no tags); (e) `thinking_effect` as score gain vs latency cost (currently `score_delta` bar only); (f) long-context accuracy vs length (S3); (g) JSON/schema failure rate (S5); (h) reliability/calibration diagram (S7); and (i) group-by-tag charts. Items (f)-(i) are completely absent.
     - `A8-analysis.md` (line 33) requires every chart caption to state `n`, seeds (masked if private), hardware, backend, and engine version. No chart includes a caption or metadata.
   - **Fix:** Implement the missing chart families, add CIs/Pareto front/tag annotations/thinking-mode splits to existing charts, and add deterministic caption/metadata generation to every chart and `manifest.json`.

5. **SHOULD-FIX — `analysis/stats.py:322-333` (`thinking_effect` missing latency and format-failure deltas)**
   - **Problem:** Plan 4.2.8 requires thinking on/off effects for quality, latency, and structured-output/format failure rates. `thinking_effect` only computes `score_delta` and `n`.
   - **Fix:** Add `latency_delta` and `format_failure_delta` (or `parse_error_delta`) with paired sample counts.

6. **SHOULD-FIX — `analysis/stats.py:356, 364-367` (`surprises.md` is a hardcoded stub)**
   - **Problem:** `analyze_dataset` unconditionally writes `"Insufficient data for deterministic surprise selection."` to `surprises.md` and `summary["surprises"]` instead of selecting 5–10 deterministic notable successes/failures with safe `output_ref` links when data exist (`A8-analysis.md` line 27, Plan 4.4).
   - **Fix:** Implement deterministic selection of 5–10 notable successes/failures (e.g., high/low score outliers or error cases) using safe `output_ref` references, falling back to the insufficient-data message only when `< 5` eligible records exist.

7. **SHOULD-FIX — `analysis/stats.py:377-390` (`leaderboard.md` omits error counts/rates)**
   - **Problem:** `A8-analysis.md` (line 32) requires reporting error rates separately from wrong answers. `leaderboard.md` has no error count/rate column.
   - **Fix:** Add an errors column to `_leaderboard_markdown` (and `report/templates/leaderboard.md.j2`).

8. **SHOULD-FIX — `analysis/load.py:161` (Missing suite / thinking-mode validation warnings)**
   - **Problem:** Plan 4.1.5 specifies explicit warnings/errors for missing suites and unsupported thinking modes; `warnings` is always `()` in `load_dataset`.
   - **Fix:** Emit structured warnings in `Dataset.warnings` when configured `study.suites` have zero records or records use thinking modes not declared in `study.thinking_modes`.

### Security (Private seed non-leakage, path containment, fail-open paths)

9. **BLOCKER — `crucible/service/analysis.py:61-63` and `analysis/charts.py:27-34` (Path traversal via `study`)**
   - **Problem:** `get_charts_zip` computes `ctx.resolved_results_dir() / study / "analysis" / "charts"` and `_summary` computes `results_dir / study / "analysis" / "summary.json"` without calling `resolve_contained_path`. A caller passing `study="../..."` can read files outside `results_dir`.
   - **Fix:** Validate `study` with `resolve_contained_path(results_dir, f"{study}/analysis/...")` (and raise `ServiceError(..., status_code=403)` on `PathContainmentError`).

10. **SHOULD-FIX — `crucible/service/analysis.py:28-32` (`PathContainmentError` mapped to HTTP 500 instead of 403)**
    - **Problem:** `load_dataset` calls `resolve_contained_path(resolved_studies, study_name)` (`analysis/load.py:70`), which raises `PathContainmentError(PermissionError)`. `get_analysis` catches `(OSError, ValueError, KeyError)` at line 31 and returns HTTP 500 instead of HTTP 403.
    - **Fix:** Catch `PathContainmentError` explicitly before `OSError` and raise `ServiceError("Invalid study path", status_code=403)`.

- **Private seed non-leakage:** `analysis/load.py:33-43` (`_safe_record`) strips `seed`, `meta.seed_key`, and `meta.private_seed`, and sets `private_seed_masked = True` when `seed_set == "private"`. `load_dataset` does not log raw line content on parse failure (`type(exc).__name__` only).

### Error handling & Concurrency / Atomic writes

11. **SHOULD-FIX — `analysis/stats.py:361-374` and `analysis/charts.py:140-156` (Non-atomic multi-file publish & non-atomic chart writes)**
    - **Problem:** `analyze_dataset` writes `summary.json` (with `charts: []`), then Markdown files, then runs `render_all` (which uses non-atomic `write_bytes`/`write_text`), then overwrites `summary.json` again. A failure during `render_all` leaves stale/incomplete `summary.json` and Markdown files on disk. Also, `render_all` writes `manifest.json` without recording skipped charts/reasons (Plan 4.5).
    - **Fix:** Render charts (using atomic writes) or stage the full artifact set before publishing `summary.json` with final `charts` metadata, and record skipped charts with reasons in `manifest.json`.

### Tests, Contract Compliance, Acceptance Criteria

- `analysis/tests/` has 39 passing tests, but `test_stats.py` and `test_charts.py` do not catch the missing McNemar p-value, per-suite comparisons, CI-crossing `inconclusive` verdict, missing chart families, or path traversal in `get_charts_zip`/`_summary`.
- Contract compliance: `crucible/schema.py`, `crucible/api/openapi.json`, `crucible/api/schemas.py`, and `Suite` are untouched; `stub: false` serializes cleanly.

---

## 2. Spec A9 (Templates Part): Generic Report Templates & Fact-Check Export

### Correctness & Fact-Check Validator

12. **BLOCKER — `crucible/service/reports.py:35-53, 103` (Fact-check validator and `fact` helper are stubs)**
    - **Problem:**
      - `fact=lambda *args: args` (`reports.py:103`) is a no-op and is not called by any template.
      - `_fact_rows(summary)` (`reports.py:35-53`) ignores the rendered report content and hardcodes `status: "match"` for `total_results` and leaderboard scores. It never validates numeric claims against `summary.json`, never rejects untracked numeric claims, and never detects comparative wording (`better`, `wins`, `outperforms`, `faster`, etc.) when CIs overlap, `p_holm >= 0.05`, or fairness was refused (Plan 4.7).
    - **Fix:** Implement a real `fact(label, pointer, value)` template helper that records claims during rendering, verify every recorded numeric value against the JSON pointer in `summary.json` (`match` vs `mismatch`), reject untracked numeric claims in rendered prose, and flag comparative wording as `wording` whenever supporting comparison evidence is inconclusive/non-significant/fairness-refused.

13. **SHOULD-FIX — `crucible/service/reports.py:76-80` (`generate_report` re-runs `get_analysis` instead of reading persisted `summary.json`)**
    - **Problem:** `generate_report` calls `get_analysis(ctx, study_dir.name, run_id=run_id)` instead of loading the persisted `results/<study>/analysis/summary.json`. Plan 4.6/4.7 and Acceptance Criterion 13 require report generation to consume persisted `summary.json` and fail closed (`409`/`404`) when analysis artifacts are missing or incomplete.
    - **Fix:** Read and validate `analysis_dir / "summary.json"` directly in `generate_report` (raising `ServiceError(..., status_code=409)` if missing/incomplete), rather than triggering a full re-analysis.

14. **SHOULD-FIX — `report/templates/*.md.j2` (Missing required template sections and fact helper usage)**
    - **Problem:** `summary.md.j2` and `blog.md.j2` omit comparison findings, hypothesis verdicts, separate error rates, chart links, and `fact(...)` calls; `leaderboard.md.j2` omits error counts/rates.
    - **Fix:** Update the generic templates to render comparisons, hypotheses, separate error rates, chart links, and numeric claims via `fact(...)`.

15. **NIT — `crucible/service/reports.py:92-97` (`include_file` omits `fact` and `analysis` context)**
    - **Problem:** `include_file` passes only `study=study_yaml, summary=summary` to `render(...)`, which would raise `UndefinedError` under `StrictUndefined` once `leaderboard.md.j2` or `limitations.md.j2` use `fact` or `analysis`.
    - **Fix:** Pass `analysis=summary` and `fact=...` to `include_file` renders.

### Security, Error handling, Concurrency / Atomic writes, Tests, Contracts

- Path containment in `generate_report` (`reports.py:107-111`) and `get_report` (`reports.py:138-140`) properly uses `resolve_contained_path` and returns 403 on `PathContainmentError`.
- `atomic_write_text` is used for the report file and `fact_check.md` (`reports.py:112, 121`), and `test_fact_check_mismatch_and_atomic_retry` verifies an interrupted write preserves the prior report. (Though `out_path` and `fact_check.md` are written in two calls, so a failure on the second leaves `out_path` updated without an updated `fact_check.md`.)
- `GET /api/reports/templates` returns all 5 templates (`summary`, `leaderboard`, `hypotheses`, `limitations`, `blog`), and `crucible report --ack-wording` is wired in `crucible/cli.py:247`.

---

## 3. PM_PLAYBOOK.md Section 9 Reviewer Checklist

1. **Interruption and retry:** **Partial.** Report generation renders to memory before `atomic_write_text` and preserves existing reports on write failure (`analysis/tests/test_reports.py:56-70`). Analysis writes `summary.json` twice around non-atomic chart writes (`analysis/stats.py:361-373`, `analysis/charts.py:143-154`), so an interrupted analysis run can leave inconsistent artifacts.
2. **Idempotency:** **Partial.** Re-running `analyze_dataset` and `generate_report` replaces the same output paths deterministically (`BOOTSTRAP_SEED = 7_421`, sorted keys, fixed ZIP timestamps `1980-01-01`).
3. **Docs equal code:** **Partial.** `report/templates/README.md` matches the 5 template IDs in `crucible/service/reports.py:17-23` and `fact` context variable, though `fact` is currently a no-op stub and `blog.md.j2`/`summary.md.j2` omit required sections.
4. **Run the docs:** **Pass (with scope note).** `uv run pytest`, `uv run ruff check .`, `uv run mypy crucible analysis`, and `uv run python -m crucible.api.export_openapi --check` were all executed and passed.
5. **No overclaims:** **Fail.** `_fact_rows` in `crucible/service/reports.py:35-53` hardcodes `"match"` and never detects `"wording"` overclaims when CIs overlap or `p_holm >= 0.05`.
6. **Concurrency:** **Fail (by inspection).** No lock guards concurrent `analyze_dataset` or `generate_report` calls writing to the same `analysis/` or `report/` directory, and `analyze_dataset` writes `summary.json` twice across `render_all`.
7. **Failure modes fail closed:** **Partial.** Missing raw JSONL, malformed JSONL, duplicate keys, unknown templates, and invalid `run_id` fail closed. However, `get_charts_zip` and `charts._summary` lack path containment, `get_analysis` maps `PathContainmentError` to 500 instead of 403, and `render_all` succeeds with 0 charts.
8. **Contract compliance:** **Pass.** `crucible/schema.py`, `crucible/api/openapi.json`, `crucible/api/schemas.py`, and `Suite` are unchanged; `openapi` check passes; `stub: false` fits `AnalysisResponse`.
9. **Leakage:** **Pass.** `analysis/load.py:33-43` strips `seed`, `meta.seed_key`, and `meta.private_seed`, and `test_loader_is_study_neutral_and_private_safe` verifies private seed non-leakage.
10. **Determinism:** **Pass (for implemented stats).** `BOOTSTRAP_SEED = 7_421`, `BOOTSTRAP_RESAMPLES = 10_000`, sorted records/groups/files, fixed ZIP timestamps.
11. **Grader soundness:** **n/a:** WP4 consumes frozen `Result` scores and does not grade completions.
12. **Originality:** **n/a:** WP4 adds no benchmark tasks or prompts.
13. **Reusability:** **Pass.** No model names, IDs, or study labels appear in `analysis/`, `crucible/`, or `report/templates/`; `_ci_smoke` e2e tests pass.
14. **(WP5) Design match:** **n/a:** WP4 does not modify the Console.

---

## 4. Summary of Findings

| Severity | Location | Problem | Fix |
|---|---|---|---|
| **blocker** | `analysis/stats.py:20-33, 53-77` | `bootstrap_ci` is not stratified by task (`A8-analysis.md:12`). | Stratify/cluster bootstrap resamples by `task_id`. |
| **blocker** | `analysis/stats.py:80-97, 286-320` | Comparisons not computed per suite, McNemar p-value missing, invalid p-value formula, duplicate keys silently overwritten. | Compute per `(comparison, suite)`, add McNemar test on discordant pairs, apply Holm over `comparisons × suites`, fail on duplicates. |
| **blocker** | `analysis/stats.py:171-215` | `_hypotheses` ignores CI threshold crossing (`inconclusive`), fairness refusals, and common thinking modes. | Incorporate CI checks, fairness refusal (`inconclusive`), and common-mode filtering with per-mode evidence. |
| **blocker** | `analysis/charts.py:17-112` | Missing S3/S5/S7/tag-group charts, missing CIs/Pareto/thinking-split/TTFT/latency-cost, and missing captions. | Implement all required A8 chart families and metadata captions. |
| **blocker** | `crucible/service/analysis.py:61-63`, `analysis/charts.py:27-34` | Path traversal on `study` parameter in `get_charts_zip` and `_summary`. | Validate `study` with `resolve_contained_path` and map `PathContainmentError` to 403. |
| **blocker** | `crucible/service/reports.py:35-53, 103` | Fact-check validator and `fact` helper are stubs; never validate rendered claims or comparative `wording`. | Implement `fact()` tracking, exact JSON-pointer value matching, untracked-number rejection, and comparative wording checks. |
| **should-fix** | `analysis/stats.py:322-333` | `thinking_effect` omits latency and format-failure deltas. | Add latency and parse/format-failure deltas with sample sizes. |
| **should-fix** | `analysis/stats.py:356, 364-367` | `surprises.md` is a hardcoded stub. | Deterministically select 5–10 notable successes/failures with safe `output_ref` links. |
| **should-fix** | `analysis/stats.py:377-390` | `leaderboard.md` omits error counts/rates. | Add error counts/rates column to leaderboard Markdown. |
| **should-fix** | `analysis/load.py:161` | Missing warnings for missing suites or unsupported thinking modes. | Populate `Dataset.warnings` for missing suites / undeclared modes. |
| **should-fix** | `crucible/service/analysis.py:28-32` | `PathContainmentError` in `get_analysis` returns HTTP 500 instead of 403. | Catch `PathContainmentError` and raise `ServiceError(..., status_code=403)`. |
| **should-fix** | `analysis/stats.py:361-374`, `analysis/charts.py:140-156` | Multi-file analysis writes are not atomic as a set; `manifest.json` omits skipped chart reasons. | Stage/atomic-write artifacts consistently and record skipped chart reasons in `manifest.json`. |
| **should-fix** | `crucible/service/reports.py:76-80` | `generate_report` re-runs `get_analysis` instead of reading persisted `summary.json`. | Load persisted `summary.json` and fail with 409 if missing/incomplete. |
| **should-fix** | `report/templates/*.md.j2` | Templates omit comparisons, hypotheses, errors, chart links, and `fact()` calls. | Update templates per Plan 4.6/4.7. |
| **nit** | `crucible/service/reports.py:92-97` | `include_file` omits `fact` and `analysis` in template context. | Pass `analysis=summary` and `fact=...` to `include_file` renders. |
