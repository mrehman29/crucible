# WP1 Developer Self-Check (`reports/selfcheck-WP1.md`)

**Branch:** `feature/wp1_core_harness`
**Head commit:** `adbba7f` + D1/F-04 & D2 commit
**Worktree:** `/home/mrehman/agents/crucible_agent/worktrees/wp1`

---

## Round 5: Managed Resume and Launcher Safety

- `TMPDIR=/home/mrehman/.tmp .venv/bin/pytest -q` -> `71 passed, 1 warning in 15.78s`
- `TMPDIR=/home/mrehman/.tmp .venv/bin/ruff check .` -> `All checks passed!`
- `TMPDIR=/home/mrehman/.tmp .venv/bin/ruff format --check .` -> `57 files already formatted`
- `TMPDIR=/home/mrehman/.tmp .venv/bin/mypy crucible scripts` -> `Success: no issues found in 40 source files`
- `TMPDIR=/home/mrehman/.tmp .venv/bin/python -m crucible.api.export_openapi --check` -> `OpenAPI schema is up to date`
- Added API coverage for a managed llama.cpp run that pauses and resumes without a pre-prepare verification failure.
- Added API coverage showing managed artifact drift is detected after `prepare()` and persisted in `state.error` as a failed run.
- Managed llama.cpp and vLLM launchers now use a new backend protocol capability, reject an already-serving health endpoint, and start in a new session.
- Preflight now asks the backend whether its launcher is available, without backend-name special cases or private LM Studio methods.

---

## Round 6: Suite, Lifecycle, Service, and Contract Hardening

- `TMPDIR=/home/mrehman/.tmp .venv/bin/pytest -q` -> `76 passed, 1 warning in 20.09s`
- `TMPDIR=/home/mrehman/.tmp .venv/bin/ruff check .` -> `All checks passed!`
- `TMPDIR=/home/mrehman/.tmp .venv/bin/ruff format --check .` -> `58 files already formatted`
- `TMPDIR=/home/mrehman/.tmp .venv/bin/mypy crucible scripts` -> `Success: no issues found in 40 source files`
- `TMPDIR=/home/mrehman/.tmp .venv/bin/python -m crucible.api.export_openapi --check` -> `OpenAPI schema is up to date`
- B1: optional `ToolSuite.tool_executor`, `max_turns`, `chat_loop`, trace persistence, and `tool_loop_limit`; tests `test_runner_tool_loop_finishes_and_records_trace` and `test_runner_tool_loop_limit_is_recorded` (`schema.py`, `runner.py`, `client.py`).
- S1/F1: prepared backend teardown now covers verification/drift failure, pause early returns, and final cleanup; managed pid recording/reaping and SIGTERM cancellation are in `runner.py`, `cli.py`, and `service/worker.py`; test `test_managed_backend_is_torn_down_when_verify_fails`.
- S8/F2: service `getattr` defaults and documented backend optional hooks are in `service/runs.py` and `README.md`; test `test_readme_minimal_backend_preflight_defaults`.
- S2: `execute_run` persists and validates scope in `config.json`; CLI/API resume uses saved scope. S3: create rejects an existing run ID; test `test_create_existing_run_id_requires_resume`.
- S4/N4: endpoint host locks, fail-closed preflight, flock-based recovery, and non-destructive lock errors are in `runner.py`, `service/env.py`, `service/runs.py`, and `service/worker.py`.
- S5: SSE follows by default, uses persisted state for liveness, drains after worker shutdown, and requires a terminal state event before close (`api/routes_runs.py`).
- S6/N11: private seed keys are reconstructed from the planned output references; unresolved private records fail closed and planned task counts exclude stale records (`runner.py`).
- S7: typed error, masked-output, run-state, and SSE schemas plus response documentation are in `api/schemas.py` and API routes; the Round 6 contract-change gate and note are in `api/export_openapi.py` and `docs/contract-changes.md`.
- N2/N3/N7/N9/N10: CLI catches backend errors and handles SIGTERM, terminal runs are not revived except with force, production `testserver` is removed with a `0.0.0.0` warning, toggle keys are restricted, and timeout retries are not duplicated (`cli.py`, `runner.py`, `reasoning.py`, `client.py`).
- N1/N6/N8/N12: README and this self-check state best-effort backend fingerprints, in-memory model checks, stub-analysis limitations, and the remaining non-atomic fingerprint YAML rewrite honestly.

---

## Round 7: Result Identity and Round-6 Follow-Up Fixes

- `TMPDIR=/home/mrehman/.tmp .venv/bin/pytest -q` -> `78 passed, 1 warning in 22.88s`
- `TMPDIR=/home/mrehman/.tmp .venv/bin/ruff check .` -> `All checks passed!`
- `TMPDIR=/home/mrehman/.tmp .venv/bin/ruff format --check .` -> `58 files already formatted`
- `TMPDIR=/home/mrehman/.tmp .venv/bin/mypy crucible scripts` -> `Success: no issues found in 40 source files`
- `TMPDIR=/home/mrehman/.tmp .venv/bin/python -m crucible.api.export_openapi --check` -> `OpenAPI schema is up to date`
- Model-name integrity check -> `Model-name integrity check passed.`
- R2-B1: bound execution-loop `lbl`/`suite_name` variables in `crucible/runner.py`; `test_runner_preserves_model_and_suite_labels_and_graders` covers two models, two suites, result identity, and grader scores. Round 6's tests missed this regression because they did not assert cross-model/cross-suite result identity.
- R2-S1: managed backends write `backend.pid` immediately after `Popen`, runner tracks preparation before `prepare()`, reaping waits and escalates, and interrupted state is persisted (`backends/llamacpp.py`, `backends/vllm.py`, `runner.py`). Regression coverage remains `test_managed_backend_is_torn_down_when_verify_fails` plus managed drift/force recovery tests.
- R2-S2/G1: host lock paths are deduplicated before acquisition, host-lock failures have explicit messages, preflight has a separate `host_lock` check, and worker lock failures persist terminal `failed` state (`runner.py`, `service/runs.py`, `service/worker.py`). The managed pause/resume test exercises `CRUCIBLE_GPU_LOCK`.
- R2-S3: the OpenAPI gate uses `git merge-base origin/main HEAD`, fails closed when unresolved, requires the contract note to change in the same range, and CI test checkout uses `fetch-depth: 0` (`api/export_openapi.py`, `.github/workflows/ci.yml`).
- R2-S4/G4: tool executor and malformed-argument failures become tool messages; `expected_prompt_tokens` reaches `chat_loop`; `test_chat_loop_converts_tool_executor_exception_to_tool_message` covers this (`client.py`, `README.md`).
- R2-S5: early `config.json` writes were removed; configuration is written only after validation/planning inside the run lock (`runner.py`).
- R2-S6/G3: SSE termination uses current `state.json`, recognizes `interrupted`, and does not stop on historical paused events; managed pause/resume SSE asserts the final done event (`api/routes_runs.py`, `test_managed_run_can_pause_and_resume_without_precheck`).
- R2-S7/G2: validation loads `seed_index.json` when available and otherwise validates private records without requiring deduplication seed keys (`service/results.py`, `test_private_seeds_masked_in_results_and_outputs`).
- R2-S8: create-run 409 documents the preflight-or-error union, model/study validation responses use `ValidationResult`, and the generated OpenAPI matches runtime response shapes (`api/routes_runs.py`, `routes_models.py`, `routes_studies.py`, `api/openapi.json`).

---

## Round 8: Integrity and Lifecycle Narrow Fixes

- `TMPDIR=/home/mrehman/.tmp .venv/bin/pytest -q` -> `80 passed, 1 warning in 20.38s`
- `TMPDIR=/home/mrehman/.tmp .venv/bin/ruff check .` -> `All checks passed!`
- `TMPDIR=/home/mrehman/.tmp .venv/bin/ruff format --check .` -> `58 files already formatted`
- `TMPDIR=/home/mrehman/.tmp .venv/bin/mypy crucible scripts` -> `Success: no issues found in 40 source files`
- `TMPDIR=/home/mrehman/.tmp .venv/bin/python -m crucible.api.export_openapi --check` and `--check --contract-gate` -> `OpenAPI schema is up to date`
- Model-name integrity check -> `Model-name integrity check passed.`
- R3-S2: `client.py` now sends only `tool_error: ExceptionType`; the full exception is retained in `Completion.raw_response.tool_trace` and copied to the output document. `test_chat_loop_converts_tool_executor_exception_to_tool_message` asserts the secret-looking message is absent from subsequent prompt messages and present only in the inspector trace.
- R3-S1: `service/runs.py:resume_run` writes and emits `queued` before starting the worker; `test_managed_run_can_pause_and_resume_without_precheck` verifies the response is no longer stale `paused` and the follow stream reaches `done`.
- R3-N1: `service/worker.py` distinguishes run-lock conflicts from owned host-lock failures; `test_worker_does_not_clobber_state_on_run_lock_conflict` verifies a live-owner conflict leaves `state.json` untouched.
- R3-N2: `service/runs.py:get_run` converts a running state with a free run lock to `interrupted`; `test_get_run_reports_interrupted_when_running_lock_is_free` covers it.
- N23: `export_openapi --check` always performs schema drift checking; the merge-base contract gate is opt-in via `--contract-gate` or `CRUCIBLE_CONTRACT_BASE`, and CI passes `--contract-gate` with full history checkout (`api/export_openapi.py`, `.github/workflows/ci.yml`).
- N24: `docs/contract-changes.md` explicitly records the `/events` `follow` default change from `false` to `true`.

---

## Verification Summary (Commands & Real Output)

- `TMPDIR=/home/mrehman/.tmp uv run ruff check .` → `All checks passed!`
- `TMPDIR=/home/mrehman/.tmp uv run ruff format --check .` → `57 files already formatted`
- `TMPDIR=/home/mrehman/.tmp uv run mypy crucible scripts` → `Success: no issues found in 40 source files`
- `TMPDIR=/home/mrehman/.tmp uv run python -m crucible.api.export_openapi --check` → `OpenAPI schema is up to date (/home/mrehman/agents/crucible_agent/worktrees/wp1/crucible/api/openapi.json).`
- CI model-name grep check → `Model-name integrity check passed.`
- `TMPDIR=/home/mrehman/.tmp uv run pytest -v` → `69 passed, 1 warning in 18.44s` (includes `test_d1_resume_drift_check_returns_409_unless_forced` and `test_d2_managed_backend_preflight_and_run_launch`)
- `TMPDIR=/home/mrehman/.tmp uv run crucible models list` → listed all 5 models (`_mock-a`, `_mock-b`, and the 3 QuantDuel YAMLs)
- `TMPDIR=/home/mrehman/.tmp uv run crucible study validate studies/_ci_smoke` → `Study '_ci_smoke' is valid.` (with `few_seeds` warning for 2 seeds)
- `TMPDIR=/home/mrehman/.tmp uv run python scripts/hw_info.py` → returned valid JSON (`Linux`, `Python 3.11.16`, `ram_gb: 30.23`, `lms: null`, `llama-server: null`, `vllm: null`)
- **Unproven in this environment:**
  - **AC3 (real LM Studio endpoint):** No real LM Studio server or `lms` binary is installed/reachable in this sandbox (`lms: null`, no GPU). Remote/local LM Studio verification logic, `/api/v0/models` operational checks, and `lms --help` flag checks are covered against `MockServerThread` and `httpx.MockTransport` in `tests/test_backends.py`. Note (N11): real LM Studio servers that do not expose `free_vram_gb`, `offload_layers`, `jit_loading`, `auto_unload`, `parallel_requests`, or `loaded_context_length` on `/api/v0/models` will report `unqueryable` / `unverified_ctx` warnings rather than hard-failing.
  - **CI `secrets` (`gitleaks`) and `pip-audit`:** `gitleaks` is not installed in this sandbox; `pip-audit` is in dev dependencies and wired into `.github/workflows/ci.yml`.

---

## `PM_PLAYBOOK.md` §9 Checklist (1–14)

1. **Interruption and retry for every multi-step operation (runs, resume, state files, SSE reconnect):**
   - `crucible/runner.py`: atomic 3-step write order (`outputs/<run_id>/*.json` via `os.replace`, `results.jsonl` append + `flush()` + `os.fsync()`, `state.json` via `os.replace`). `recover_and_index_jsonl()` quarantines corrupt trailing JSONL lines to `results.jsonl.corrupt` and re-queues records with missing `output_ref`.
   - `crucible/client.py`: 3-attempt exponential backoff on HTTP 5xx/429/transport errors; no retry on `context_overflow` or 4xx schema errors.
   - `crucible/service/worker.py` & `crucible/api/routes_runs.py`: `recover_runs()` marks stale `running`/`preflight` runs from dead PIDs as `interrupted` on startup; `GET /api/runs/{id}/events` replays `events.jsonl` from `Last-Event-ID`.
   - Verified by `tests/test_runner_resume.py`, `tests/test_client.py`, `tests/test_service_worker.py`, `tests/test_api.py`.

2. **Idempotency: commands run twice or after a partial failure give the intended result:**
   - `execute_run()` indexes completed `(study, suite, task_id, seed_set, seed_key, model_id, thinking)` keys and skips completed records without overwriting.
   - `POST /api/models` and `POST /api/studies` return `409` on duplicate IDs instead of clobbering existing YAML files.
   - Verified by `tests/test_runner_resume.py::test_runner_resume_skips_completed_and_quarantines_corrupt_tail` and `tests/test_api.py::test_models_crud_dry_run_and_check`.

3. **Docs equal code: commands, paths, defaults and env precedence match exactly:**
   - `crucible/README.md` documents `crucible models list|show|check`, `crucible study new|validate`, `crucible run|validate|analyze|report|ui|mock-server`, `scripts/model_fingerprint.py`, `CRUCIBLE_MOCK_ENDPOINT`, `CRUCIBLE_ENDPOINT`, and default `127.0.0.1:7860` bind, matching `crucible/cli.py` and `models/*.yaml`.

4. **Run the docs: every changed documented command executed literally:**
   - Executed `uv run crucible models list`, `uv run crucible study validate studies/_ci_smoke`, and `uv run python scripts/hw_info.py` directly; executed `crucible models show`, `crucible study new`, `crucible models check`, `crucible run`, `crucible validate`, `crucible analyze`, and `crucible report` in `tests/test_cli.py` and `tests/test_ci_smoke_e2e.py`.

5. **No overclaims in docs or messages:**
   - `crucible/api/placeholder.html` states Console UI lands in WP5. `crucible/service/analysis.py` and `crucible/service/reports.py` mark stub outputs (`stub: True` / summary stub) when WP4 `analysis` is not installed. `studies/quantduel/` and QuantDuel `models/*.yaml` use `<VERIFY>` placeholders for unverified HF repos/files/keys/licenses.

6. **Concurrency: two runs, two UI tabs, CLI and UI at once; locks cover the shared state:**
   - `RunLock` (`crucible/runner.py`) acquires a non-blocking exclusive `fcntl.flock` on `results/<study>/runs/<run_id>/run.lock`; concurrent starts on the same `run_id` fail closed (`RunLockError` / HTTP `409`), while distinct `run_id`s are isolated. Verified by `tests/test_runner_resume.py::test_run_lock_fails_closed_on_second_writer`.

7. **Failure modes fail closed, with a message that gives the next step:**
   - Wrong/missing model or insufficient `loaded_ctx` in `LMStudioBackend.verify()` / `OpenAICompatBackend.verify()` raises `BackendError` with exact expected vs. found values and operator steps.
   - Missing `CRUCIBLE_SEED_HMAC_KEY` or private seed env var fails closed before execution with the missing variable name.
   - `context_overflow` is never truncated; recorded as `score=0.0, passed=False, error="context_overflow"`.

8. **Contract compliance: results, configs and API responses validate; no frozen contract edited:**
   - `crucible/schema.py`, `Suite` protocol, and `crucible/api/openapi.json` match `PLAN.md` §A5.1–A5.8.
   - `Result` JSONL round-trip verified in `tests/test_schema.py`; `export_openapi --check` passes with zero drift.

9. **Leakage: no hidden test, answer, golden trace, secret or private seed in prompts, logs, API or UI:**
   - `api_key_env` rejects literal secret prefixes (`sk-`, `hf_`, `ghp_`) and `/api/env` only returns `{name, is_set, used_by}`.
   - Private seeds are hashed via `HMAC-SHA256(CRUCIBLE_SEED_HMAC_KEY, f"{study}:{seed}")` (`#<first4>…<last2>` in `Result.seed`, `Result.sampling["seed"]`, and SSE events); `GET /api/outputs/{ref}` enforces `resolve_contained_path` (rejecting `..`, absolute paths, and symlink escapes) and returns `403 {"masked": true}` for private-seed outputs. Verified by `tests/test_runner_resume.py` and `tests/test_api.py`.

10. **Determinism: generators use only the passed seed:**
    - `SmokeMathSuite.generate(seed, n, options)` uses `random.Random(seed)` locally with no global RNG state.

11. **Grader soundness: correct, near-miss, wrong-format and empty-output cases tested; normalization doesn't accept wrong answers:**
    - `SmokeMathSuite.grade()` checks completion errors, missing integers, and exact integer match (`score == 1.0` iff `passed is True`, per G26). Tested in `tests/test_schema.py` and `tests/test_ci_smoke_e2e.py`.

12. **Originality: no copied benchmark items (spot-check 10%):**
    - n/a: WP1 only includes the minimal synthetic arithmetic smoke suite (`_smoke_math`); benchmark suites S1–S7 belong to WP2/WP3.

13. **Reusability: no model names, IDs or study labels in code; `_ci_smoke` still runs:**
    - `tests/test_security_integrity.py::test_no_model_names_or_study_labels_in_crucible_code` and the CI `test` job regex scan `crucible/` and `suites/` (excluding `README.md`) and pass with 0 violations.
    - `tests/test_ci_smoke_e2e.py` runs `_ci_smoke` end-to-end (`run -> validate -> analyze -> report`) and tests adding `_mock-c.yaml` with zero code changes.

14. **(WP5) Design match: screenshot comparison passes; every A6 row works end to end; accessibility check is clean:**
    - n/a: Console UI (`console/`) is WP5; WP1 serves `crucible/api/placeholder.html` until WP5 lands.
