# WP4 Self-Check

Commit under review: final repository `HEAD`

## Verification

- `TMPDIR=/home/mrehman/.tmp uv run --extra dev pytest -q`: PASS, 283 tests, including cache invalidation, force recomputation, report path validation, and real analyzed blog rendering regressions; 1 expected dependency deprecation warning.
- `uv run --extra dev ruff check .`: PASS.
- `uv run --extra dev ruff format --check .`: PASS.
- `uv run --extra dev mypy crucible analysis`: PASS.
- `uv run python -m crucible.api.export_openapi --check`: PASS; frozen OpenAPI unchanged.
- `uv build --wheel`: PASS; wheel contains `crucible/_report_templates` and excludes `analysis/tests`.

The implementation addresses the Round 5 review: summary cache fingerprints raw inputs, study/model YAML, and analysis version, verifies persisted charts, and supports forced recomputation; report validation precedes shared locking; plus the Round 4 analysis/reporting fixes.

The `_ci_smoke` mock-backend run, analysis, chart persistence, ZIP delivery, and all five report templates were exercised. A QuantDuel-shaped report fixture copied the checked-in study YAML and rendered all templates successfully with acknowledged comparative wording. The blog regression uses a real analyzed multi-model, multi-mode summary with charts, comparisons, hypotheses, errors, and surprises. Fact-emitted values are validated by their JSON pointers and excluded from the separate prose numeric scan, preventing numeric task IDs in fact-checked surprises from being misclassified as untracked claims. Reports preserve plain Markdown output while filtering study prose from numeric-claim scanning.

## Reviewer Checklist

1. **Interruption and retry:** Report interruption preserves the previous complete report. Analysis renders charts from the in-memory summary and publishes the final `summary.json`; the multi-artifact set is protected from concurrent analysis by a per-study lock, and readers use shared locks.
2. **Idempotency:** Re-running `_ci_smoke` analysis/report replaces stable paths and fact-check sections. Unchanged summaries reuse only when the input fingerprint and all manifest-approved chart files match; study/model/code changes, missing charts, and `--force` recompute. ZIP bytes are deterministic, include manifest-approved social variants, and stale skipped chart variants are removed.
3. **Docs equal code:** Template IDs and filenames are documented in `report/templates/README.md`, exposed by the service, and included in the wheel fallback.
4. **Run the docs:** The required pytest, ruff, format, mypy, and OpenAPI commands pass.
5. **No overclaims:** Hypothesis and comparison verdicts follow their clustered CIs and significance evidence, including ratio hypotheses. Reports block unsupported comparative wording unless acknowledged.
6. **Concurrency:** Analysis uses an exclusive per-study `fcntl.flock`; binary artifacts use unique, fsynced temporary files before replacement.
7. **Failure modes fail closed:** Missing raw JSONL, invalid run IDs, malformed records, unknown templates, persisted-summary run mismatches, missing summaries, chart failures, and empty chart archives return controlled errors.
8. **Contract compliance:** Frozen schema, API schema, OpenAPI, and Suite protocol were not edited. `stub: false` is emitted through the existing permissive response model.
9. **Leakage:** Private seeds are removed from derived records and seed keys are excluded from output; the loader test asserts the private value is absent. No model weights, secrets, private seeds, or private output content were added.
10. **Determinism:** Bootstrap uses a fixed RNG seed and fixed resample count; source, record, model, suite, and template ordering is sorted. ZIP bytes and repeated statistical output are tested; cross-process SVG metadata is not exhaustively compared.
11. **Grader soundness:** WP4 consumes frozen `Result` scores and does not grade completions. Grader correctness is therefore outside this package; WP1 grader tests remain green.
12. **Originality:** WP4 adds no benchmark tasks or prompts and uses only generic analysis/reporting logic. The required external 10% benchmark-item spot-check is not applicable to these paths.
13. **Reusability:** No model names or study labels are used in control flow. The `_ci_smoke` end-to-end test passes, and the loader is driven by `StudySpec` labels, suites, weights, comparisons, and hypotheses.
14. **WP5 design match:** n/a; WP4 does not modify the Console.

## Scope and Residual Risk

The implementation is restricted to the approved WP4 paths plus the approved integration files and the coordinator-approved plan clarification. Remaining reviewer focus should be the multi-file analysis transaction boundary, cross-process chart metadata, and live-process concurrency; these are called out rather than treated as passed by unit tests.
