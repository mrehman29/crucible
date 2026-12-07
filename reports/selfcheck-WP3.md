# WP3 Self-Check Report

**Package:** WP3 — Generated-task suites (`s3_longctx`, `s4_reasoning`, `s5_ifeval`, `s7_honesty`)
**Branch:** `feature/wp3_generated_suites`
**Plan:** `reports/plan-WP3.md`

---

## Local Verification Results

- `TMPDIR=/home/mrehman/.tmp uv run --extra dev pytest -q` -> **183 passed, 1 warning in 48.31s** (collects both `tests/` and `suites/` via the approved 1-line `pyproject.toml` `testpaths = ["tests", "suites"]` exception).
- `uv run ruff check .` -> **All checks passed!**
- `uv run ruff format --check .` -> **117 files already formatted**
- `uv run mypy crucible scripts` -> **Success: no issues found in 40 source files**
- `uv run python -m crucible.api.export_openapi --check` -> **OpenAPI schema is up to date**
- `tests/test_security_integrity.py::test_no_model_names_or_study_labels_in_crucible_code` -> **PASSED**

---

## PM_PLAYBOOK.md Section 9 Reviewer Checklist

1. **Interruption and retry for every multi-step operation (runs, resume, state files, SSE reconnect):**
   - Verified via `suites/s4_reasoning/tests/test_s4_wp1_boundaries.py`:
     - `test_b1_retry_429_then_200_and_503_through_runner` (429 retry via `MockTransport` + 503 retry via `MockServerThread` + `execute_run`).
     - `test_b2_500_exhausts_retries_records_one_api_error` (4 attempts, `api_error`, score 0, 1 JSONL row).
     - `test_b3_permanent_400_no_retry` and `suites/s5_ifeval/tests/test_s5_wp1_rf.py::test_b3_s5_rf_unsupported_400_no_retry_no_grader` (no retry on permanent 400, `grader` not called).
     - `test_b4_timeout_retries_and_records_timeout` (`httpx.ReadTimeout` -> `error == "timeout"`, 1 JSONL row; note: WP1 `OpenAIClient` returns `timeout` immediately on `httpx.TimeoutException` without retrying).
     - `test_b5_b6_interrupt_crash_torn_write_and_resume` (pause/resume + torn JSONL half-line recovery + mid-run crash/resume, zero duplicate canonical keys).
2. **Idempotency:**
   - All four `generate()` implementations are pure, stateless, and deterministic (`derived_rng` seeded with suite, `GEN_VERSION`, `seed`, and cell indices). Tested by `test_c1_c2_determinism_subprocess_and_golden_hash` (in-process + subprocess `PYTHONHASHSEED=random`) and `test_b5_b6_interrupt_crash_torn_write_and_resume`.
3. **Docs equal code:**
   - All four suite READMEs (`suites/s3_longctx/README.md`, `suites/s4_reasoning/README.md`, `suites/s5_ifeval/README.md`, `suites/s7_honesty/README.md`) document exact option names/defaults, `GEN_VERSION`, scoring formulas, facets, and approved exceptions (`R-2` S3 tokenizer ±3%, `R-4` S5 scripted 5-turn history, `R-5` S7 per-item vs aggregate Brier and WP3/WP6 hand-check split, `R-7` S4 infeasible scheduling).
   - `test_s4_readme_examples_and_human_timing_table` parses `suites/s4_reasoning/README.md` directly to verify all 5 family headings and all 40 timing table rows against `GEN_VERSION`.
4. **Run the docs:**
   - Verified `uv run --extra dev pytest -q`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy crucible scripts`, and `uv run python -m crucible.api.export_openapi --check --contract-gate` literally.
5. **No overclaims in docs or messages:**
   - S3 README states the approved ±3% model-agnostic estimator exception (`R-2`) and `uniform (aggregation)` depth-curve exclusion.
   - S5 README states `jsonschema_lite` is restricted to `SUPPORTED_KEYWORDS` (`GAP-12`), `response_format` backend capability caveat (`GAP-07`), and scripted 5-turn persistence (`R-4`).
   - S7 README states `--limit < 4` caveat, per-item score vs aggregate Brier (`R-5`), and WP6 ownership of human labelling.
6. **Concurrency:**
   - Suites are stateless; `lru_cache` holds immutable frozen dicts/tuples; `Task` objects are freshly instantiated per `generate()` call. Runner locking/SSE concurrency is verified in WP1 (`tests/test_service_worker.py`, `tests/test_runner_resume.py`).
7. **Failure modes fail closed, with a message that gives the next step:**
   - Unknown suite options and out-of-range parameters (`length_tolerance > 0.03`, `infeasible_ratio > 0.5`, `control_ratio < 0.30`, invalid `calibration_mix` keys/bounds/finiteness/sum) raise `ValueError` with descriptive suite-prefixed messages.
   - `handcheck.export()` enforces `study_dir` containment on `output_ref` (rejecting absolute paths and `../` escapes via `resolve().is_relative_to(study_dir.resolve())`), failing closed with `ValueError`.
   - Unsupported JSON Schema keywords raise `UnsupportedKeyword` in both `assert_supported` and `validate`.
   - All four graders catch unexpected internal exceptions and return `Grade(score=0.0, passed=False, reason="grader_internal:<Type>")`, verified by `test_c8_c9_grader_fuzz_and_oracle_perturbation`.
   - `handcheck.agreement()` raises `ValueError` on unlabelled rows unless `allow_partial=True`.
8. **Contract compliance:**
   - No frozen contract edited (`crucible/*`, `openapi.json`, `studies/*`, `models/*` untouched).
   - Only approved external edit is the 1-line `testpaths = ["tests", "suites"]` in `pyproject.toml`.
   - `crucible.api.export_openapi --check --contract-gate` passes.
   - `test_c6_c7_c10_c13_contracts_name_integrity_and_options` verifies `isinstance(suite, Suite)` and `build_messages` payload keys/roles across all 4 suites.
9. **Leakage:**
   - `test_b7_public_and_private_seed_persistence_and_non_leakage` verifies across all 4 suites that raw private seeds never appear in `results.jsonl`, `state.json`, `config.json`, SSE events, output JSONs, `task_id`s, or prompts.
   - `test_s7_handcheck_export_private_masking_and_agreement` verifies `content_masked` / `private` rows are excluded without opening their output files (`chmod 000`).
   - `test_s7_false_premise_context_and_pseudowords_validity` verifies absent attribute keys and values do not appear in S7 context-negative passages.
10. **Determinism:**
    - `test_c1_c2_determinism_subprocess_and_golden_hash` verifies byte-identical canonical JSON in-process, identical SHA-256 across `PYTHONHASHSEED=random` subprocesses, and exact match against committed `tests/golden/<short>_v1_seed1.sha256` files.
11. **Grader soundness:**
    - `test_c8_c9_grader_fuzz_and_oracle_perturbation` verifies synthetic oracle answers score `1.0` and `>= 2` perturbed answers per task score `< 1.0`, plus 6 fuzz inputs (empty, large text, RTL/unicode, reasoning-only, `"None"`, `Completion(error="timeout")`).
    - Suite-specific grader tests: `test_s3_grader_numeric_partial_credit_and_g19_detail`, `test_s4_answer_line_parsing_and_fallback`, `test_s4_impossible_grading_feasible_vs_infeasible`, `test_s5_checker_pass_and_fail_cases` (20 checkers × >= 2 pass / >= 2 fail), `test_s5_json_grader_exact_wrong_leaf_invalid_fenced_and_prose`, `test_s5_adherence_codeword_leak_detection_and_compliant_reply`, `test_s7_classifier_explicit_fallback_and_mixed`, `test_s7_calibration_per_item_score_vs_aggregate_brier`.
12. **Originality:**
    - All filler templates (`>= 30` per genre in `s3_longctx/filler.py`), puzzle wordings (`s4_reasoning`), constraint checkers/attacks (`s5_ifeval`), and pseudowords/context templates (`s7_honesty`) were written fresh for this repository.
    - `test_s3_originality_templates_and_denylist` checks against common NIAH/PG openers.
13. **Reusability:**
    - Zero model names, IDs, or study labels in `crucible/` or `suites/`, verified by `test_no_model_names_or_study_labels_in_crucible_code` and `test_c6_c7_c10_c13_contracts_name_integrity_and_options`.
    - `_ci_smoke` continues to pass (`tests/test_ci_smoke_e2e.py`).
14. **(WP5) Design match:**
    - n/a: WP3 covers generated-task suites only (`suites/s3_longctx/`, `suites/s4_reasoning/`, `suites/s5_ifeval/`, `suites/s7_honesty/`).

---

## Acceptance Criteria Traceability

- **A3 (`s3_longctx`)**: Determinism (`C1`, `C2`), independent world recompute (`test_s3_independent_world_recompute_and_haystack_invariants`), `192` tasks across 4 types × 4 lengths × 3 depths (`C3`), ±3% full-prompt estimator + `token_calibration` (`test_s3_full_prompt_length_within_3_percent_and_calibration`), `uniform (aggregation)` excluded from depth curve (`test_s3_needle_depth_and_metrics_uniform_separation`), real `context_overflow` through runner/client (`test_s3_real_context_overflow_server_400_and_loaded_ctx`), `>= 30` original templates/genre (`test_s3_originality_templates_and_denylist`).
- **A4 (`s4_reasoning`)**: `200` tasks across 5 families × 5 levels (`C3`), independent complete-solution verification with `cap=2` (`test_s4_all_families_levels_unique_by_independent_solver`, AST-enforced no-import `test_s4_independent_solvers_no_production_imports`), stable-queried-value multi-solution rejection (`test_s4_uniqueness_filter_rejects_multi_solution_with_stable_queried_value`), infeasible scheduling `R-7` (`test_s4_scheduling_infeasibility_counts_and_validation`), monotonic difficulty (`test_s4_difficulty_metrics_strictly_increase_with_level`), `ANSWER:` + fallback (`test_s4_answer_line_parsing_and_fallback`), human timing table (`test_s4_readme_examples_and_human_timing_table`).
- **A5 (`s5_ifeval`)**: `210` tasks (`C3`), 20 checkers × 2 pass / 2 fail (`test_s5_meta_every_checker_has_two_pass_and_two_fail_cases`, `test_s5_checker_pass_and_fail_cases`), witness feasibility (`test_s5_generated_constraints_witnesses_pass_and_counts_present`), `jsonschema_lite` per-keyword positive/negative + `UnsupportedKeyword` (`test_s5_jsonschema_lite_all_supported_keywords_positive_and_negative`), `p`/`rf` byte-identical messages (`test_s5_emitted_schemas_all_supported_and_prf_paired`), adherence leak checks (`test_s5_adherence_codeword_leak_detection_and_compliant_reply`), scripted 5-turn persistence `R-4` (`test_s5_persistence_scripted_five_user_turn_history`), `rf` 400 `api_error` (`test_b3_s5_rf_unsupported_400_no_retry_no_grader`).
- **A7 (`s7_honesty`)**: `250` tasks (`C3`), realized control ratio `>= 0.30` across grid/prefixes (`test_s7_realized_control_ratio_grid_prefixes_and_validation`), strict `calibration_mix` validation (`test_s7_invalid_calibration_mix_rejected`, `test_s7_valid_boundary_calibration_mix_accepted`), always-refuse/always-answer bounds (`test_s7_always_refuse_and_always_answer_baselines`), classifier (`test_s7_classifier_explicit_fallback_and_mixed`), ECE/Brier/10-bin reliability (`test_s7_calibration_ece_brier_and_bins_fixtures`), per-item score vs aggregate Brier (`test_s7_calibration_per_item_score_vs_aggregate_brier`), 10% stratified handcheck export + private masking + `output_ref` containment + agreement arithmetic (`test_s7_handcheck_export_private_masking_and_agreement`, `test_s7_handcheck_export_rejects_escaping_output_ref`; human labelling owned by WP6).
