# Contract gaps found while designing the Console (WP0)

Every field, endpoint, event or state that a frame shows but `PLAN.md` (A5.1, A5.2, A5.4, A5.5, A5.7) does not define yet.
Each gap has a proposed contract change for WP1. The coordinator accepts or rejects each one (with a reason) before WP1 freezes the OpenAPI schema.

Rules used:
- Nothing on a frame is backed by data that no API provides. Where a frame needed such data, it is listed here and the frame says "(proposed)".
- Secrets: the API returns env-var **names** and an `is_set` boolean, never values (A5.7). Private seeds: only hashes (A5.4).
- Field names follow existing contracts (`snake_case`, same names as the result record where they overlap).

Severity: **blocker** = a frame cannot be built without it; **should** = the frame works with a degraded fallback; **nice** = polish.

## Summary

| ID | Gap | Frames | Severity |
|---|---|---|---|
| G01 | Model write endpoints (create, update, dry-run validate) | S04, S03, ST13 | blocker |
| G02 | Validation error shape (errors and warnings with field paths) | S04, S07, S08, ST13, ST14 | blocker |
| G03 | Model check result schema (5 named checks) and last-check fields in `/api/models` | S02, S03, S07 | blocker |
| G04 | `/api/env` host shape: named hosts, mode, versions, loaded models, GPU, lock holder | S01, S05, S09, ST05, sidebar | blocker |
| G05 | Env-var status: `{name, is_set, used_by}` without values | S05, S07, S09 | should |
| G06 | Study write endpoints: create from template, save study.yaml | S06, S07, S08 | blocker |
| G07 | Run preflight endpoint and check result schema | S09, ST07 | blocker |
| G08 | Run state machine and run list fields | S01, S10, ST10–ST12, ST15 | blocker |
| G09 | SSE event types and payloads | S10, ST10–ST12 | blocker |
| G10 | Operator prompt continue endpoint | ST10 | blocker |
| G11 | Per-cell progress matrix, ETA and live speed in run status | S10 | blocker |
| G12 | Error counts by type (run and analysis) | S10, S11, S13 | should |
| G13 | Engine history per host and fairness drift | S01, S05, S09, S13 | should |
| G14 | Analysis payload shape (scores, CIs, paired diffs, p, p_holm, verdicts, hypotheses) | S11–S14, S18, S19 | blocker |
| G15 | Efficiency block: peak VRAM, offload layers, tokens per correct | S03, S14, S18 | should |
| G16 | Chart list and export endpoint | S11, S12, S14, S18 | blocker |
| G17 | Reports: templates list, generate, fact-check table | S19 | blocker |
| G18 | Results query: tag filters, run id, result filter, paging | S11, S12, S15–S17 | should |
| G19 | Output record shape for the inspector (trace, diff, tests, needles) | S15–S17, ST08 | blocker |
| G20 | Model "used in" reverse lookup | S02, S03 | nice |
| G21 | Thinking-mode skip log | S07, S10 | nice |
| G22 | Study size limits (2–8 models) | S07, S12 | should |
| G23 | Private-seed hashing format and masked content flag | S10, ST09 | should |
| G24 | Service health endpoint | ST06 | should |
| G25 | Run resume semantics | ST11, ST12 | should |
| G26 | Canonical suite score and pass threshold semantics | S11, S14, S17 | blocker |

Theme (light/dark) and the collapsed sidebar are UI-only and need no contract.

---

## G01 Model write endpoints (blocker)
**Needed by:** S04 Add model form (Validate, Save & check), S03 Edit and Duplicate, ST13.
**PLAN has:** `GET /api/models`, `/api/models/{id}/check`. No create or update.
**Proposed:**
- `POST /api/models?dry_run=true` body = ModelSpec (A5.1) → `200 {valid: true, yaml: "<rendered>"}` or `422 ValidationErrors` (G02). Nothing is written.
- `POST /api/models` → writes `models/<id>.yaml`; `409` if the file exists.
- `PUT /api/models/{id}` → overwrites; `id` in body must equal the path.
- `GET /api/models/{id}` returns the full ModelSpec plus `yaml` (raw text, for the preview).
- The server validates with the same pydantic model as the CLI (`crucible models check`).

## G02 Validation error shape (blocker)
**Needed by:** S04, S07/S08 (Validate, Review & validate), ST13, ST14.
**PLAN has:** `/api/studies/{name}/validate` with no response shape.
**Proposed:** one shape for every validate and write endpoint:
```json
{"valid": false,
 "errors":   [{"path": "comparisons[1].b", "code": "unknown_label", "message": "M4 is not a model in this study (M1, M2, M3)"}],
 "warnings": [{"path": "seeds.public", "code": "few_seeds", "message": "Only 1 public seed; CIs will be wide. 3 recommended."}]}
```
`path` uses the YAML key path, so the form can focus the field. Errors block save, warnings do not.
- **S3 context validation (`C-04`):** For `suite_options.s3_longctx.lengths`, validate `max(lengths) + max_tokens_budget <= min(model.serving.ctx_len for model in study_models)`. Exceeding `ctx_len` raises error `s3_exceeds_ctx` (or an explicit overflow warning if `allow_overflow: true`).

## G03 Model check result schema (blocker)
**Needed by:** S03 Check card, S02 Last check column, S07 "Model check" column.
**Proposed:** `POST /api/models/{id}/check` →
```json
{"model_id": "...", "checked_at": "2026-12-12T09:28:03Z", "passed": true,
 "checks": [
  {"name": "endpoint_reachable", "status": "pass|fail|skip", "detail": "GET .../v1/models → 200 in 38 ms", "ms": 38},
  {"name": "model_loaded", "status": "pass", "detail": "...", "expected": "<server_model_key>", "found": "..."},
  {"name": "context_length", "status": "pass", "expected": 65536, "found": 65536},
  {"name": "thinking_toggle", "status": "pass", "on_reasoning_tokens": 212, "off_reasoning_tokens": 0},
  {"name": "fingerprint", "status": "pass", "expected_sha256": "...", "found_sha256": "...", "method": "backend|metadata|skip"}]}
```
`GET /api/models` adds per model: `last_check: {checked_at, passed, failed_checks: []}` or `null` ("never checked"), and `reachable` from the latest host check.
Open question for WP1: how the remote fingerprint is obtained (backend API vs. GGUF metadata vs. operator-entered). The frame shows "sha256 not set" when `artifact.sha256` is empty.

## G04 `/api/env` host shape (blocker)
**Needed by:** S01 Serving hosts, sidebar footer, S05, S09 preflight, ST05.
**PLAN has:** "`/api/env` (hosts, backends, versions)" with no shape and no host names. Model YAMLs only have `serving.endpoint`.
**Proposed:** an optional `hosts.yaml` (or a `hosts:` block in a config file) that names endpoints, plus a response:
```json
{"hosts": [{
  "name": "gpu-box", "endpoint": "http://192.168.1.40:1234/v1", "backend": "lmstudio",
  "mode": "verify_only|managed", "remote": true,
  "status": "up|offline|unknown", "latency_ms": 38, "checked_at": "...", "error": null,
  "backend_version": "LM Studio 0.4.2", "engine": "llama.cpp", "engine_version": "b6120", "cuda": "12.6",
  "gpu": {"name": "NVIDIA RTX 4090", "vram_gb": 24, "source": "operator|probe"},
  "models": [{"key": "qwen4-35b-a3b@ud-q5_k_xl", "loaded": true, "loaded_ctx": 65536}],
  "gpu_lock": {"held_by_run": "2026-12-12T09-30Z_private"} ,
  "api_key_env": null, "models_listed": 3}]}
```
Without names, the Console falls back to the endpoint host part (`192.168.1.40:1234`). `POST /api/env/check` re-checks all hosts (S05 "Re-check all").

## G05 Env-var status without values (should)
**Needed by:** S05 API keys card, S07 seeds `private_env`, S09 "Private seeds available".
**Proposed:** `GET /api/env` adds `env_vars: [{name: "CRUCIBLE_ENDPOINT_KEY", is_set: true, used_by: ["hosted-api"]}, {name: "CRUCIBLE_PRIVATE_SEEDS", is_set: true, used_by: ["quantduel.seeds.private_env"], count: 3}, {name: "CRUCIBLE_SEED_HMAC_KEY", is_set: true, used_by: ["quantduel.seeds.private_env"]}]`. Never the value. `count` (number of seeds) is optional and must not leak the seeds themselves.

## G06 Study write endpoints (blocker)
**Needed by:** S06 "Duplicate from the template", S07/S08 "Save study.yaml".
**PLAN has:** `GET /api/studies`, `/validate`; CLI `crucible study new`.
**Proposed:**
- `POST /api/studies {name, from: "_template" | "<existing study>"}` → copies the folder (same as `crucible study new`); `409` if it exists; name rule `^[a-z0-9_-]+$`.
- `GET /api/studies/{name}` → parsed StudySpec + `yaml`.
- `PUT /api/studies/{name}` → validates (G02), writes `study.yaml`, rejects on errors.
- `GET /api/studies` list rows add: `title`, model labels, suite count, `thinking_modes`, seed summary (public list, `private_env` set yes/no), comparison and hypothesis counts (`auto` = with a check), `valid`, `last_run: {run_id, status, finished_at}`.

## G07 Run preflight (blocker)
**Needed by:** S09 Preflight card, ST07.
**Proposed:** `POST /api/runs/preflight` with the same body as `POST /api/runs` →
```json
{"ok": false, "checked_at": "...",
 "checks": [{"name": "config_valid|private_seeds|endpoint_up|model_loaded|gpu_lock_free|engine_matches|context_fits",
             "status": "pass|fail|warn|skip|operator", "detail": "...", "host": "gpu-box"}],
 "operator_steps": [{"order": 1, "host": "gpu-box", "action": "load_model", "model_key": "qwen4-35b-a3b@q4_k_m", "ctx": 65536, "when": "before_start|before_model:M2"}],
 "estimate": {"tasks": 11448, "duration_s": 46800, "based_on_run": "2026-12-10T14-00Z_core"}}
```
`POST /api/runs` refuses to start (`409`) while any check is `fail`. `model_loaded` before launch is `fail` when the wrong model is loaded (blocking launch until loaded and re-checked); `operator` is used for mid-run model switches (`when: "before_model:<label>"`). `private_seeds` is `fail` if either the `private_env` var (`CRUCIBLE_PRIVATE_SEEDS`) or `CRUCIBLE_SEED_HMAC_KEY` is unset. `operator` and `warn` do not block. `engine_matches: warn` is the drift case.

## G08 Run state machine and run list (blocker)
**Needed by:** S01 Recent runs, S10 header, ST10–ST12, ST15.
**PLAN has:** `/api/runs/{id}` status, pause, resume, cancel; no states.
**Proposed states:** `queued → preflight → running ⇄ paused → done | cancelled | failed`, plus `waiting_operator` (sub-state of paused, set by an operator prompt) and `interrupted` (process stopped without a clean pause; becomes `running` on resume).
`GET /api/runs?study=&limit=` rows: `{run_id, study, seed_set, status, tasks_done, tasks_total, limit, started_at, finished_at, elapsed_s, eta_s}`.
Actions: `POST /api/runs/{id}/pause | resume | cancel`. Cancel is final; cancelled runs cannot be resumed (ST15 copy).

## G09 SSE event types (blocker)
**Needed by:** S10 Event log and live tiles, ST10–ST12.
**PLAN has:** "SSE: progress, per-task results, operator prompts".
**Proposed** `GET /api/runs/{id}/events`, each event `{type, ts, run_id, data}`:
- `progress`: `{model_label, thinking, suite, done, total, tasks_done, tasks_total, eta_s, tasks_per_hour}`
- `task_result`: `{task_id, model_label, thinking, suite, passed, score, error, latency_s, tok_per_s}` (subset of A5.4; private runs send the seed hash only)
- `operator_prompt`: `{prompt_id, host, action: "load_model", model_label, model_key, ctx, message}`
- `host_check`: `{host, status, latency_ms, loaded_model_key, fingerprint_ok}`
- `state`: `{from, to, reason}` (e.g. `paused → running`, reason `operator_continue`)
- `current_task`: `{task_id, model_label, thinking, suite, bucket, seed_hash|seed, elapsed_s, tokens, tok_per_s, ttft_s}`
Reconnect with `Last-Event-ID`.

## G10 Operator prompt continue (blocker)
**Needed by:** ST10 dialog "Continue" / "Pause run".
**Proposed:** `POST /api/runs/{id}/operator/{prompt_id}/continue` → server re-checks the host (fingerprint + `loaded_ctx`) and returns `200` (run resumes, `state` event) or `409 {checks: [...]}` (dialog stays open with the mismatch, see F01 branch "Fingerprint mismatch"). "Pause run" uses the existing pause action.

## G11 Progress matrix, ETA, live speed (blocker)
**Needed by:** S10 Progress by model × mode × suite, tiles.
**Proposed:** `GET /api/runs/{id}` includes `progress: [{model_label, thinking, suite, done, total, status: "done|running|queued"}]`, `tasks_done`, `tasks_total`, `elapsed_s`, `eta_s`, `tasks_per_hour`, `live: {tok_per_s, server_tok_per_s}`, `current_task` (as G09).

## G12 Error counts by type (should)
**Needed by:** S10 Errors so far, S11 Error breakdown, S13 H5 evidence.
**Proposed:** run status and analysis both carry `errors: {model_label: {timeout, parse_error, api_error, context_overflow, tool_loop_limit, total}}` (names from A5.4). Fallback: the Console aggregates `/api/results?error=...`, which is slow for 11k rows.

## G13 Engine history and fairness drift (should)
**Needed by:** S01 drift warning, S05 Engine history, S09 "Engine matches earlier runs", S13 "Fair" badge.
**Proposed:** `GET /api/env` host adds `engine_history: [{run_id, engine, engine_version, backend_version}]` (from `env` in A5.4 records). Analysis comparisons add `fairness: {speed_comparable: bool, reason: "same engine b6098" | "engine drift b6098 vs b6120"}`; with `same_engine_required: true` and `speed_comparable: false` the speed numbers are withheld, not hidden silently.

## G14 Analysis payload (blocker)
**Needed by:** S11, S12, S13, S14, S18, S19.
**PLAN has:** `/api/analysis/{study}` with no shape.
**Proposed** (shape used to compute the sample data in `design/tools/sample_data.py`):
```json
{"study": "quantduel", "run_id": "...", "seed_set": "public", "ci_method": "bootstrap_95",
 "models": {"M1": {"model_id": "...", "display_name": "...", "tags": {...}}},
 "modes": {"on": {"M1": {"crucible": {"score": 68.5, "ci": [66.2, 70.8]},
                         "suites": {"s1_coding": {"n": 120, "passed": 51, "score": 42.5, "ci": [33.7, 51.3]}}}}},
 "comparisons": {"C1": {"a": "M1", "b": "M3", "question": "...",
                        "rows": {"crucible_score": {"diff": 0.2, "ci": [-2.1, 2.5], "p": 0.873, "p_holm": 1.0, "verdict": "no_significant_difference"}}}},
 "hypotheses": {"H1": {"text": "...", "has_check": true, "verdict": "supported|rejected|inconclusive|text_only", "values": {...}, "evidence": [{"label": "...", "ref": "comparisons.C1.rows.crucible_score"}]}},
 "thinking_effect": {"M1": {"s4_reasoning": 15.1}},
 "errors": {...}, "efficiency": {...}, "charts": [...]}
```
Verdict rule shown in the UI: `inconclusive` when the point estimate meets the expectation but the CI crosses it (H1). Holm correction is applied per comparison across its rows (S13 footnote).

## G15 Efficiency block (should)
**Needed by:** S03 Efficiency card, S14 VRAM chart, S18.
**PLAN has:** `tok_per_s`, `ttft_s`, `server_stats` per record. No memory or offload fields.
**Proposed:** S6 records put `peak_vram_gb`, `offload_layers`, `gpu_layers_total` in `meta`; analysis returns `efficiency: {M1: {gen_tok_per_s, ttft_s, peak_vram_gb, offload_layers, tokens_per_correct, runs: 90, engine_label: "LM Studio 0.4.2 · llama.cpp b6098", fits_vram: true}}`. `tokens_per_correct` = (completion + reasoning tokens) ÷ passed tasks over graded suites.

## G16 Charts list and export (blocker)
**Needed by:** chart headers on S11, S12, S14, S18 (PNG / SVG / 1080² buttons), S14 "Export all".
**Proposed:** analysis returns `charts: [{id: "score_ci", title, subtitle, footnote, kinds: ["png","svg"]}]`; files at `GET /api/analysis/{study}/charts/{chart_id}.{png|svg}?size=1080&theme=light|dark`; `GET /api/analysis/{study}/charts.zip`. Charts are rendered by the analysis engine (A8), so the Console and the report use the same files.

## G17 Reports (blocker)
**Needed by:** S19.
**PLAN has:** `/api/reports/{study}`, CLI `crucible report`.
**Proposed:**
- `GET /api/reports/templates` → `[{id: "readme_section|blog|social|comparison", title, format: "md"}]`.
- `POST /api/reports/{study} {template, run_id, include: ["leaderboard","comparisons","hypotheses","efficiency","errors"]}` → `{path: "report/<study>/<run_id>/<file>.md", markdown, charts: [...], fact_check: [...]}`.
- `fact_check: [{claim, source_path: "comparisons.C2.rows.s3_longctx", value, status: "match|mismatch|wording", suggestion}]`. Export (`GET /api/reports/{study}/{file}`) is refused while any row is `mismatch` or unacknowledged `wording`.

## G18 Results query (should)
**Needed by:** S11 filters, S12, S15–S17 record lists.
**PLAN has:** `/api/results` by study, model, suite, thinking, seed set.
**Proposed:** add `run_id`, `tag.<key>=<value>` (repeatable, e.g. `tag.family=qwen4`), `passed=true|false`, `error=<type>`, `bucket=32768` (S3 length), `cursor`/`limit` paging, and `total` in the response. Results for private seeds return `seed: "<hash>"` and `content_masked: true` (G23).

## G19 Output record shape for the inspector (blocker)
**Needed by:** S15 trace, S16 diff and tests, S17 needles, ST08.
**PLAN has:** `/api/outputs/{ref}` and `output_ref` in A5.4; no shape.
**Proposed:** output JSON carries common fields `{messages, reasoning, final_answer, grade: {score, passed, reason, rules: [{text, passed}]}}` plus a suite-specific `detail` block, typed by suite:
- `s2_tools`: `turns: [{role, content?, tool_calls?: [{name, arguments}], tool_results?: [{name, content}]}]`, `turn_limit`.
- `s1_coding`: `repo`, `patches: [{file, unified_diff, added, removed}]`, `tests: {passed, failed, total, output}`, `turns`, `tool_calls_summary`.
- `s3_longctx`: `length_bucket`, `needles: [{id, depth, token_offset, expected, answer, match: "exact|numeric|mismatch"}]`, `excerpt: {needle_id, line_start, lines: []}`.
- overflow: `{prompt_tokens, max_tokens, loaded_ctx}` (ST08).
Masked (private seed): `/api/outputs/{ref}` returns `403 {masked: true}`; the Console never renders private content.

## G20 "Used in" reverse lookup (nice)
**Needed by:** S02 Used in column, S03 Used in card.
**Proposed:** `GET /api/models/{id}` adds `used_in: [{study, label, last_score?: {crucible, ci, run_id, thinking}}]`. Fallback: Console scans `/api/studies`.

## G21 Thinking-mode skip log (nice)
**Needed by:** S07 section 4, S10.
**Proposed:** validate response and run status include `skipped_modes: [{model_label, mode, reason: "supports_thinking=false"}]`.

## G22 Study size limits (should)
**Needed by:** S07 "3 of 8 slots used", S12 banner.
**Proposed:** validator rule: 2 ≤ models ≤ 8 (chart palette has 8 series; error `too_many_models` above 8). Accept or set another limit; the layout is designed and tested for 2–8.

## G23 Private-seed hashing (should)
**Needed by:** S10 current task, ST09.
**Proposed (`C-01` keyed HMAC):** `seed` for private runs MUST use a keyed HMAC so small integer seeds cannot be brute-forced: `HMAC-SHA256(key, study + ":" + seed)` where `key` comes from `CRUCIBLE_SEED_HMAC_KEY` (never committed, logged, or returned by the API). Internally, the full HMAC hex digest is used for deduplication/resume (`seed_key`), while public `Result.seed` / SSE / UI display only a masked token `#<first4>…<last2>`; `content_masked: true` is set and prompts/answers are never served for private seeds until published.

## G24 Service health (should)
**Needed by:** ST06 service offline.
**Proposed:** `GET /api/health → {status: "ok", version: "0.1.0", started_at}`; the Console polls every 10 s when it fails (after the app has loaded; cold load with service down is a browser error). Version also shows in the sidebar footer.

## G25 Run resume semantics (should)
**Needed by:** ST11, ST12.
**Proposed:** resume skips tasks with a result record already in `results/<study>/raw/<run_id>`, restarts the unfinished task, and refuses (`409`) if the loaded model fingerprint or engine version differs from the interrupted session unless `force=true` (then the run is labelled with drift, G13).

## G26 Suite score and pass threshold semantics (blocker)
**Needed by:** S11, S14, S17 (`C-03`).
**Proposed:** Canonical suite score = `100 × mean(task.score)` across graded tasks in the suite (where `Grade.score` is in `[0.0, 1.0]`), and `passed = (score == 1.0)` (unless a suite explicitly defines a pass threshold). Bootstrap 95% CIs and hypothesis checks operate on `task.score` (and Crucible Score is the weighted mean of quality-suite scores). Both `score` (0–100) and `passed / n` are returned in `/api/analysis/{study}`.
