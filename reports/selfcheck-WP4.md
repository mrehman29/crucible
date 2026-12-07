# WP4 Self-Check

Commit under review: `7783dcd`

## Verification

- `TMPDIR=/home/mrehman/.tmp uv run --extra dev pytest -q`: PASS, 80 tests.
- `TMPDIR=/home/mrehman/.tmp uv run --extra dev pytest -q tests/test_ci_smoke_e2e.py`: PASS, 2 tests.
- `TMPDIR=/home/mrehman/.tmp uv run --extra dev ruff check .`: PASS.
- `TMPDIR=/home/mrehman/.tmp uv run --extra dev mypy`: PASS.
- `TMPDIR=/home/mrehman/.tmp uv run --extra dev python -m crucible.api.export_openapi --check`: PASS; frozen OpenAPI unchanged.

The `_ci_smoke` mock-backend run, analysis, chart persistence, and summary report were exercised without a model under test.

## Reviewer Checklist

1. **Interruption and retry:** Analysis and report outputs use atomic per-file replacement and deterministic recomputation. A complete-set transaction and interrupted multi-file publication are not fully proven by the current tests.
2. **Idempotency:** Re-running `_ci_smoke` analysis/report succeeds and replaces the same paths. Byte-for-byte chart determinism and recovery after an interruption are not fully proven.
3. **Docs equal code:** The canonical plan records the coordinator ruling for `expect` parsing. Template IDs and filenames are documented in `report/templates/README.md` and exposed by the report service.
4. **Run the docs:** The commands listed in the verification section above were executed literally, with the OpenAPI module invocation matching the repository's documented command.
5. **No overclaims:** Reports use persisted summary values and label missing telemetry as unavailable. This self-check calls out incomplete transaction and statistical coverage rather than claiming full acceptance coverage.
6. **Concurrency:** Existing WP1 service/path tests cover shared service behavior. Analysis is read-only over raw results, but concurrent analysis/report publication and concurrent ZIP reads have not had dedicated stress tests.
7. **Failure modes fail closed:** Missing raw JSONL, invalid run IDs, malformed records, unknown templates, missing summaries, chart failures, and empty chart archives return controlled errors. A crash between separate artifact replacements needs further integration coverage.
8. **Contract compliance:** Frozen schema, API schema, OpenAPI, and Suite protocol were not edited. `stub: false` is emitted through the existing permissive response model.
9. **Leakage:** Private seeds are removed from derived records and seed keys are excluded from output. No model weights, secrets, private seeds, or private output content were added. Dedicated ZIP/private-record regression tests remain a follow-up gap.
10. **Determinism:** Bootstrap uses a fixed RNG seed and fixed resample count; source, record, model, suite, and template ordering is sorted. Matplotlib output metadata and all chart families have not been exhaustively byte-compared across processes.
11. **Grader soundness:** WP4 consumes frozen `Result` scores and does not grade completions. Grader correctness is therefore outside this package; WP1 grader tests remain green.
12. **Originality:** WP4 adds no benchmark tasks or prompts and uses only generic analysis/reporting logic. The required external 10% benchmark-item spot-check is not applicable to these paths.
13. **Reusability:** No model names or study labels are used in control flow. The `_ci_smoke` end-to-end test passes, and the loader is driven by `StudySpec` labels, suites, weights, comparisons, and hypotheses.
14. **WP5 design match:** n/a; WP4 does not modify the Console.

## Scope and Residual Risk

The implementation is restricted to the approved WP4 paths plus the approved integration files and the coordinator-approved plan clarification. The broad plan acceptance matrix includes additional chart-family, fairness, hypothesis-evidence, and private-record edge-case tests that are not all represented in the current repository test suite; those remain reviewer/tester verification items.
