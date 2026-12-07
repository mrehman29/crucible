# Crucible Console: screen spec (WP0)

For each screen: purpose, data shown (A5.7 resource, A5.1/A5.2/A5.4 fields), actions and the API call each makes, validation rules, and states.
Calls marked **(Gnn)** need the contract change of that number in `contract-gaps.md`. Frames and node ids: `coverage.md`. Figma: https://www.figma.com/design/BT0TjvDMIuOU4LnHK11Awe

## Shared rules

- **Shell:** sidebar (Home; SETUP: Models, Hosts & backends, Studies; RUN: Run launcher, Run monitor; ANALYZE: Results, Comparisons, Charts, Output inspector, Efficiency, Reports) plus top bar (breadcrumb, jump search `/`, bind address lock `127.0.0.1:7860`, theme toggle). Counts in the sidebar come from the list endpoints. Sidebar footer: primary host status from `/api/env` (G04) and `crucible` version (G24).
- **Widths:** designed at 1440; at 1024 the sidebar collapses to icons (labels as tooltips), filter rows wrap, two-column card rows stack where a table would be clipped (S10 at 1024).
- **Theme:** light and dark from the Color collection modes; charts use the same 8-series palette in both (3:1 against both canvases).
- **Status:** always icon + word (Status badge component), never color alone. Focus: 2 px canvas gap + 2 px focus ring on every interactive component.
- **Numbers:** Crucible Score and suite scores 0–100 with one decimal; 95% CI in brackets or as `lo–hi`; differences signed (`+0.2`, `−5.0`); p values to 3 decimals. Differences whose CI includes 0, or whose Holm-adjusted p ≥ 0.05, are labelled "no significant difference" / "n.s.".
- **Secrets:** env-var names only (`CRUCIBLE_ENDPOINT_KEY`, `CRUCIBLE_PRIVATE_SEEDS`, `CRUCIBLE_SEED_HMAC_KEY`) with "Set / Not set" (G05). Private seeds show as hashes (G23); private prompts and answers are never rendered (ST09).
- **No study-specific logic:** labels, suites, comparisons and hypotheses are all read from the study; tables and charts take 2–8 models (S12).
- **States for every screen:** see `ST16 State matrix`. Loading uses skeletons (ST03); fetch errors use the danger banner + error message with Retry (ST04); service offline replaces the app (ST06).

---

## S01 Home (`/`)
**Purpose:** what is running, what is broken, where to go next.
**Data:** studies (`GET /api/studies`: name, model count, suites, comparisons, valid); models count (`GET /api/models`); runs (`GET /api/runs?limit=10`, G08: run_id, study, seed_set, status, tasks_done/total, limit); hosts (`GET /api/env`, G04: name, backend, remote, loaded model, status, `api_key_env`); warnings derived from `/api/env` + latest preflight (engine drift G13, host offline, wrong model loaded G07).
**Actions:** New run → `/runs/new`; View hosts → `/hosts`; Retry (host) → `POST /api/env/check` (G04); row click → `/runs/:id`, `/studies/:name/edit`.
**States:** first run (ST02), loading (ST03 pattern), backend offline (ST05 banner in warnings), wrong model loaded (Banner Warning in warnings card), service offline (ST06).

## S02 Models · Registry (`/models`)
**Purpose:** all model builds in `models/*.yaml`, filterable by tag.
**Data:** `GET /api/models`: `id`, `display_name`, `tags.*` (A5.1), `serving.backend`, `serving.ctx_len`, `reasoning.toggle`, `used_in` (G20), `last_check` (G03), reachability.
**Actions:** tag filter chips (client-side on `tags`; key list = union of tag keys); Check all → `POST /api/models/{id}/check` per model; Add model → `/models/new`; row → `/models/:id`.
**States:** empty (ST01), loading, error, "sha256 not set" (warning badge), Unreachable (danger badge), never checked (neutral).

## S03 Models · Detail & check (`/models/:id`)
**Purpose:** everything in one model YAML, plus the Check.
**Data:** `GET /api/models/{id}` (all A5.1 fields; `endpoint` shows the raw value and what it resolves to); Check result (G03: 5 named checks with detail); `used_in` (G20) with last Crucible Score from `/api/analysis/{study}`; efficiency summary (G15).
**Actions:** Run check → `POST /api/models/{id}/check`; Edit → `/models/:id/edit` (S04 prefilled, `PUT /api/models/{id}`, G01); Duplicate → `/models/new?from=:id`; copy CLI `crucible models check <id>`.
**States:** check running (spinner on rows), check failed rows (danger badge + detail), host offline (ST05 pattern), loading, error.

## S04 Models · Add model form (`/models/new`, `/models/:id/edit`)
**Purpose:** add or edit a model without writing YAML by hand; writes one file.
**Data:** form fields = A5.1; live YAML preview (from `dry_run` response `yaml`, G01).
**Actions:** Validate → `POST /api/models?dry_run=true` (G01); Save & check → `POST /api/models` (or `PUT`) then `POST /api/models/{id}/check`; Cancel → back.
**Validation:** `id` `^[a-z0-9][a-z0-9._-]*$`, unique, equals file name; `display_name` required; tags free key/value (no reserved keys); `artifact.format` enum; `hf_repo` `owner/name`; `sha256` empty or 64 hex; `serving.backend` enum; `endpoint` URL or `${VAR:-default}`; `api_key_env` env-var name `^[A-Z_][A-Z0-9_]*$` (never a key: values that look like keys are rejected); `ctx_len` integer > 0 and ≤ model max if known; `reasoning.toggle` enum, `on`/`off` JSON objects when toggle = chat_template_kwargs; sampling `temperature` 0–2, `top_p` 0–1, `top_k` integer ≥ 0, `min_p` 0–1. Server errors (G02) map to fields by `path`.
**States:** valid (success banner), validation errors (ST13; Save disabled), saving, error.

## S05 Hosts & backends (`/hosts`)
**Purpose:** where models are served, whether they are reachable, which versions run.
**Data:** `GET /api/env` (G04): host name, backend, endpoint, mode (managed / verify-only), status + latency, loaded model, `api_key_env`; host detail: backend/engine versions, GPU (operator-entered or probed), GPU lock holder, models on server with loaded ctx; engine history (G13); env vars (G05).
**Actions:** Re-check all → `POST /api/env/check`; row → detail panel.
**States:** host offline (ST05), all offline, loading, error. Key values never shown.

## S06 Studies · List (`/studies`)
**Purpose:** all study folders; start a new one.
**Data:** `GET /api/studies` (G06 list fields): name, title, labels, suites, thinking modes, seeds summary, comparisons, hypotheses (auto count), valid, last run.
**Actions:** row → `/studies/:name/edit`; New study / Duplicate from the template → `POST /api/studies {name, from}` (G06).
**Validation:** name `^[a-z0-9_-]+$`, not existing; `from` must exist.
**States:** empty (only `_template`), invalid study (danger badge), loading, error.

## S07 / S08 Studies · Builder (`/studies/:name/edit`)
**Purpose:** edit `study.yaml` (A5.2) section by section; validate; save.
**Data:** `GET /api/studies/{name}` (G06); model picker from `GET /api/models` (with check status, G03); suite list and option schema (WP1: from the `Suite` registry); validation result (G02).
**Sections:** 1 Basics (name, title) · 2 Models & labels (2–8, G22; label free text; series color follows order) · 3 Suites & options (per suite: tasks per seed, s3 length buckets) · 4 Thinking modes (unsupported modes skipped and logged, G21) · 5 Seeds (public list; `private_env` name, Set/Not set) · 6 Comparisons (id, a, b, question) · 7 Hypotheses (text; optional check builder: metric ∈ analysis metrics, compare [a, b], expect `>= | <= | > | < | ratio>=N`) · 8 Score weights (default equal or custom per quality suite; S6 always separate) · 9 Fairness (`same_engine_required`) · 10 Review & validate (YAML preview + problems list).
**Actions:** Validate → `POST /api/studies/{name}/validate`; Save → `PUT /api/studies/{name}` (G06); Add model/comparison/hypothesis/seed (client-side).
**Validation:** labels unique and non-empty; model ids exist; comparisons reference existing labels and a ≠ b; hypothesis check metric known; weights ≥ 0 and not all 0; s3 lengths ≤ smallest `ctx_len` of the study's models; at least 1 public seed (warning below 3).
**States:** valid, errors (ST14; save disabled), warnings (savable), loading, error.

## S09 Run launcher · Preflight (`/runs/new`)
**Purpose:** configure a run like `crucible run`, prove it can start, list what the operator must do by hand.
**Data:** study (`GET /api/studies/{name}`), seed set, model subset (`--models`), suites (`--suite`), thinking modes, limit (`--limit`); derived: run id, task count (models × modes × tasks per suite × seeds), estimate (G07); preflight checks and operator steps (G07); CLI equivalent.
**Actions:** Re-check → `POST /api/runs/preflight` (G07); Start run → `POST /api/runs` → `/runs/:id`.
**Validation:** ≥ 1 model, ≥ 1 suite, ≥ 1 mode; limit empty or integer ≥ 1; private seed set only if `private_env` is set.
**States:** all pass (Launch run enabled; frame shows this with M1 loaded and only the mid-run `before_model:M2` operator step listed), fail (ST07: wrong model loaded before start, or `private_seeds` missing `CRUCIBLE_PRIVATE_SEEDS`/`CRUCIBLE_SEED_HMAC_KEY`; Launch run disabled), drift warning (allowed, explained), loading, error. Operator steps only describe mid-run model switches and never block launch.

## S10 Run monitor · Live (`/runs/:id`)
**Purpose:** watch a run; act on prompts; pause, resume, cancel.
**Data:** `GET /api/runs/{id}` (G08, G11): status, elapsed, ETA, tasks done/total, progress matrix per model × mode × suite, current task, live tok/s, errors by type (G12); `GET /api/runs/{id}/events` SSE (G09) appends to the event log and updates tiles.
**Actions:** Pause / Resume / Cancel → `POST /api/runs/{id}/pause|resume|cancel` (Cancel via ST15 confirm); error row View → `/inspect?run=:id&error=<type>`; operator prompt → ST10 dialog → `POST /api/runs/{id}/operator/{prompt_id}/continue` (G10).
**States:** running, paused / waiting for operator (ST10), interrupted (ST11), resumed (ST12), cancel confirm (ST15), done (link to Results), private seeds (hashes, ST09), SSE disconnected (info banner "Reconnecting…", tiles keep last values), loading, error.

## S11 Results · Leaderboard (`/results/:study`)
**Purpose:** headline scores with uncertainty; per suite; errors.
**Data:** `GET /api/analysis/{study}` (G14): models (label, display name, tags), Crucible Score + CI, suite scores + CI + n, S6 tok/s, errors (G12); charts (G16).
**Actions:** run select (from `/api/runs?study=`), thinking on/off, seed set public/private, tag filters (`tag.<key>`, G18; filters the leaderboard rows and charts) → refetch; Export CSV (client-side from payload); Open C1 → `/comparisons/:study?c=C1`; chart PNG/SVG/1080² → G16.
**States:** loading (ST03), error (ST04), empty (no finished run: ST01 pattern with Run launcher action), private seed set (scores shown, content masked, ST09), overlapping-CI info banner when any adjacent pair is n.s.

## S12 Results · 5-model study
Same screen as S11 with study `smallmix5` (5 models, 5 families, thinking off only). Proves 2–8 models: one row per model, series 1–5 in label order, segmented control shows only the study's modes.

## S13 Comparisons & hypotheses (`/comparisons/:study`)
**Purpose:** one view per comparison; hypothesis verdicts with evidence.
**Data:** `comparisons.Cn` (G14): a, b, question, rows (crucible_score + each quality suite): diff, CI, p, p_holm, verdict; speed comparison with fairness (G13); `hypotheses` with verdict, values, evidence links; `thinking_effect`.
**Actions:** tabs C1…Cn + Hypotheses (from study); thinking toggle; Evidence → Output inspector / chart with filters.
**Rules:** verdict "M1 better" only if CI excludes 0 and p_holm < 0.05; H with a check shows Supported / Rejected / Inconclusive; H without a check shows "Text only" + numbers, never a computed verdict.
**States:** loading, error, comparison missing data (row shows "—" with reason), speed withheld for engine drift (G13).

## S14 Charts · Gallery (`/charts/:study`)
**Purpose:** all charts the analysis engine renders, exportable.
**Data:** `charts[]` (G16); chart files rendered by A8 (the Figma charts show the layout and the sample values).
**Actions:** per chart PNG / SVG / 1080² → `GET /api/analysis/{study}/charts/{id}.{ext}?size=1080`; Export all → `charts.zip`; run select and thinking on/off/both.
**States:** loading (skeleton cards), error, chart not available for this study (card says why, e.g. no thinking off mode).

## S15 / S16 / S17 Output inspector (`/inspect/:ref`)
**Purpose:** see exactly what a model did on one task and why it was graded that way.
**Data:** record list `GET /api/results?study=&suite=&model=&thinking=&seed_set=&passed=&error=` (G18); record = A5.4 fields (prompt/completion/reasoning tokens, ttft, latency, tok/s, server_stats, sampling, error, output_ref); content `GET /api/outputs/{ref}` (G19).
**Tabs:** Trace (S2) or Diff / Test output (S1) or Needles (S3), Prompt, Reasoning, Answer, Grader; Raw JSON opens the JSON viewer.
- S15 S2: turns with tool calls and tool results; grader rules list.
- S16 S1: unified diff of applied patches; hidden test output; grader rule (all tests must pass).
- S17 S3: context bar with needle depth markers; table depth / token offset / expected / answer / match; excerpt around the selected needle.
**Actions:** filter chips; ↑/↓ moves through records, Enter opens; Raw JSON → `/api/outputs/{ref}`.
**States:** context overflow (ST08), private seeds masked (ST09), error record (badge + error type), loading, error.

## S18 Efficiency (`/efficiency/:study`)
**Purpose:** speed and memory per model, with engine labels and offload warnings.
**Data:** `efficiency` (G15): gen tok/s, TTFT, peak VRAM, offload layers, tokens per correct, run count, engine label; fairness (G13).
**Actions:** run select, thinking on/off, Export CSV, chart exports (G16).
**States:** offload warning banner (any `offload_layers > 0`), engine drift (speed withheld with reason), no S6 in study (empty state "This study has no s6_efficiency suite"), loading, error.

## S19 Reports (`/reports/:study`)
**Purpose:** draft write-ups from templates, with every number checked.
**Data:** templates (G17), run list, generated markdown, fact-check table (claim → source path → value → status).
**Actions:** Generate → `POST /api/reports/{study}` (G17); Apply suggestion (client edit, re-check); Export .md → `GET /api/reports/{study}/{file}` (blocked while a claim is flagged).
**States:** not generated yet, generating, flagged claim (warning banner, export blocked), loading, error.

## Page 04 states (shared patterns)
| Frame | Trigger | UI |
|---|---|---|
| ST01 Empty | list endpoint returns `[]` | State message Empty + primary action |
| ST02 First run | no hosts, no models, no runs | 3-step checklist; later steps disabled until earlier ones pass |
| ST03 Loading | request pending > 150 ms | skeleton blocks in the final layout; `aria-busy`; announced once |
| ST04 Error | HTTP 5xx / network error | danger banner with error id + Retry; data stays on disk message |
| ST05 Backend offline | host `status: offline` (G04) | danger banner, host row Offline badge, sidebar footer Offline |
| ST06 Service offline | `/api/health` fails (G24) | full-page message, start command, auto-retry every 10 s |
| ST07 Wrong model loaded | preflight `model_loaded: fail` (G07) | warning banner with expected vs found; Launch disabled |
| ST08 Context overflow | record `error: context_overflow` | danger banner with token budget bar (prompt + max_tokens vs loaded_ctx) |
| ST09 Private seeds masked | `seed_set: private` / `content_masked` (G23) | info banner, seed hash, Masked state message; no content requests |
| ST10 Paused · operator prompt | SSE `operator_prompt` (G09) | modal dialog over the monitor; Continue (G10) / Pause run |
| ST11 Interrupted | run status `interrupted` (G08) | danger banner with saved count + Resume |
| ST12 Resumed | `state` event interrupted → running | success banner + toast |
| ST13 / ST14 Validation | G02 errors | summary banner, field errors under inputs, problems table with field paths; save disabled |
| ST15 Cancel confirm | Cancel pressed | confirm dialog stating what is kept and that cancel is final |
| ST16 State matrix | — | which state frame each screen uses |
