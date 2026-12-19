# Crucible

**Reproducible, contamination-resistant evaluation harness and web console for local and self-hosted LLMs.**

Add a model with one YAML file, define a pre-registered study in one folder, and generate pointer-fact-checked Markdown reports where key numeric claims are verified against persisted analysis JSON. Works out of the box with **LM Studio**, **llama.cpp**, **vLLM**, **Ollama**, and any **OpenAI-compatible** endpoint.

![Crucible Console Dashboard Overview](docs/screenshots/01-dashboard-overview.png)

---

## Featured Study — QuantDuel (`n = 20,592` evaluations)

> **Question:** How does a 35B Mixture-of-Experts model (`~3B` active parameters — official `Q4_K_M` vs Unsloth `UD-Q5_K_XL`) compare against a dense 27B model (`Q4_K_M`) across coding, tool use, 64k long context, formal reasoning, schema/instruction following, efficiency, and epistemic honesty?

![QuantDuel Suite Scores](docs/publications/quantduel/analysis-c37e84cb81fe/figures/suite_scores.png)

### TL;DR Findings
- **Dense 27B (`M3`) leads overall (`94.71`, 95% CI `93.94–95.46`).** Pre-registered hypothesis **H1** (`M1 >= M3` overall) is **rejected** (pooled `M1 - M3` difference `-1.18` points; 95% CI `[-1.88, -0.48]`, `n = 6,848`). With thinking ON, the difference is `+0.38` points (CI `[-0.68, +1.45]`, `n = 3,424`); with thinking OFF it is `-2.73` (CI `[-3.47, -2.04]`, `n = 3,424`). These overall comparisons use CI-only verdicts; no p-value is reported.
- **3B-active MoE (`M1`) generates `2.54×` faster than dense 27B (`M3`):** Pre-registered hypothesis **H2** (`M1 >= 2×` generation `tok/s` vs `M3`) is supported (paired ratio 95% CI `[2.50, 2.57]` across `n = 6,687` valid speed pairs). The paired ratio is `2.20×` with thinking ON (CI `[2.17, 2.24]`, `n = 3,406`) and `2.95×` with thinking OFF (CI `[2.90, 3.01]`, `n = 3,281`). All-suite mean `TTFT` was `5.67s` (`M1`), `4.85s` (`M2`) and `30.62s` (`M3`); these are pooled across modes and suites, not mode-specific.
- **Unsloth `UD-Q5_K_XL` (`M2`) significantly improves formal reasoning over Official `Q4_K_M` (`M1`):** On `s4_reasoning`, `M2` beat `M1` by **`+5.25` points** (`95% CI [+3.44, +7.19]`, Holm-adjusted `p < 0.0001`), achieving the highest single-mode reasoning score in the study (**`93.00`** with `thinking=on`, pushing `M2`'s overall `thinking=on` Crucible Score to **`95.83`**, CI `95.08–96.56`) and reducing total study timeouts from **`25`** (`M1`) and **`63`** (`M3`) down to **`3`**.
- **Thinking mode boosts MoE reasoning substantially, with zero JSON/schema parse errors across all `20,592` records:** Enabling thinking raised `s4_reasoning` by `+11.75` points on `M1` (`76.50 → 88.25`) and `+10.75` points on `M2` (`82.25 → 93.00`), compared with `+0.88` points on dense `M3` (`87.62 → 88.50`).

### QuantDuel Leaderboard (`public` + held-out `private` seeds, `thinking=on` + `thinking=off`)

| Label | Model | Arch | Score | 95% Bootstrap CI | Graded Results | Pass Rate | Timeouts | Mean Gen `tok/s` | Mean `TTFT` | Tokens / Correct |
|---|---|---|---:|---|---:|---:|---:|---:|---:|---:|
| **M3** | `qwen3.8-27b-official-q4km` | Dense 27B | **94.71** | `93.94–95.46` | 6,848 | **90.65%** | 63 | 28.31 | 30.62s | 936.9 |
| **M1** | `qwen4-35b-a3b-official-q4km` | MoE 35B / 3B | **93.53** | `92.67–94.35` | 6,848 | 82.78% | 25 | **71.92** | 5.67s | **614.0** |
| **M2** | `qwen4-35b-a3b-unsloth-ud-q5kxl` | MoE 35B / 3B | **91.42** | `89.21–93.64` | 6,848 | 82.36% | **3** | 67.86 | **4.85s** | 937.8 |

Generated analysis, hypotheses, limitations and claim checks: [`docs/publications/quantduel/analysis-c37e84cb81fe/summary.md`](docs/publications/quantduel/analysis-c37e84cb81fe/summary.md) · [`docs/publications/quantduel/analysis-c37e84cb81fe/hypotheses.md`](docs/publications/quantduel/analysis-c37e84cb81fe/hypotheses.md) · [`docs/publications/quantduel/analysis-c37e84cb81fe/limitations.md`](docs/publications/quantduel/analysis-c37e84cb81fe/limitations.md) · [`docs/publications/quantduel/analysis-c37e84cb81fe/fact_check_publish.md`](docs/publications/quantduel/analysis-c37e84cb81fe/fact_check_publish.md).

> **Historical publication.** This reviewed folder was generated with analysis method `wp6-analysis-v14` and the earlier fact-check format (a report-digest table, before reports carried a canonical evidence payload). It is kept byte for byte as reviewed and is not regenerated. The current Crucible (`wp6-analysis-v15`) adds row identities and finite-telemetry safeguards; this publication's ordinary-data statistics and verdicts are unchanged, but a fresh analysis records a different inputs fingerprint, and `scripts/report_bundle.py` cannot bundle reports in the earlier format.

---

## Run It Yourself (mock backend smoke run)

Requires **Python 3.11+**, [`uv`](https://docs.astral.sh/uv/) and `curl` (plus Docker if running `s1_coding` sandboxed execution).

```bash
uv sync --all-extras
(
  set -euo pipefail
  PORT="${PORT:-8091}"   # pick any free local port
  uv run crucible mock-server --port "$PORT" &
  MOCK_PID=$!
  trap 'kill "$MOCK_PID" 2>/dev/null || true; wait "$MOCK_PID" 2>/dev/null || true' EXIT   # always stop the mock server
  for _ in $(seq 60); do   # wait at most ~30 s for readiness
    curl -fsS "http://127.0.0.1:$PORT/health" >/dev/null 2>&1 && break
    kill -0 "$MOCK_PID" 2>/dev/null || { echo "mock server exited" >&2; exit 1; }
    sleep 0.5
  done
  curl -fsS "http://127.0.0.1:$PORT/health" >/dev/null || { echo "mock server not ready on port $PORT" >&2; exit 1; }
  CRUCIBLE_MOCK_ENDPOINT="http://127.0.0.1:$PORT/v1" uv run crucible run --study studies/_ci_smoke --run-id smoke1
  uv run crucible analyze --study studies/_ci_smoke --run-id smoke1
)
```

The subshell fails fast if the mock server never answers on `/health`, and stops the server when the run finishes or fails.

Launch the interactive **Crucible Console** web UI and FastAPI service (`http://127.0.0.1:7860`):

```bash
uv run crucible ui --port 7860
```

> To serve the Console across a trusted LAN, pass `--host 0.0.0.0 --allow-remote`.

---

## Console UI & Visual Usage Guide

### 1. Models Registry (`/models`)
Inspect, filter by arbitrary YAML tags (`family`, `arch`, `quant`, `bits`), and run live preflight checks (`loaded_ctx`, endpoint reachability, and a thinking-toggle request check) without writing Python code. The toggle check confirms only that the server accepts both the thinking-on and thinking-off requests; it does not verify that reasoning output actually differs between modes.

![Models Catalog](docs/screenshots/05-models-catalog.png)

### 2. 10-Step Declarative Study Builder (`/studies/:name/edit`)
Build or validate `study.yaml` specifications visually: select 2–8 models, enable suites and per-suite options, choose thinking modes (`on`, `off`), configure public and HMAC-blinded private seed env vars, and pre-register pairwise comparisons and hypotheses.

![Study Builder](docs/screenshots/08-study-builder.png)

### 3. Suite-Weighted Results & Error Accounting (`/results/:study`)
Explore overall and per-suite scores sliced by thinking mode (`on` / `off`). Timeouts, parse errors, context overflows, and tool-loop limits score `0` and are surfaced explicitly rather than dropped.

![QuantDuel Results & Leaderboard](docs/screenshots/02-quantduel-results.png)

**Private-records view.** Switching **data view** to `private records` lists held-out private-seed records with HMAC-hashed seeds; prompts and answers stay hidden. In this view the toolbar shows only the run and data-view controls: the thinking-mode toggle and tag filters are hidden because this listing ignores them, and **Export CSV** is hidden because there is no leaderboard to export.

![Private Records View](docs/screenshots/09-private-records.png)

### 4. Paired Comparisons & Hypothesis Testing (`/comparisons/:study`)
Inspect task-paired forest plots in percentage points, exact two-sided task-cluster sign-flip p-values on net binary discordance (repeated seeds and modes of a task are one randomization unit), Holm-Bonferroni family-wise adjusted p-values, fairness checks, and pre-registered hypothesis verdicts.

![Pairwise Comparisons](docs/screenshots/03-pairwise-comparisons.png)

### 5. Efficiency & Token-Economy Telemetry (`/efficiency/:study`)
Compare generation speed (`tok/s`), time-to-first-token (`TTFT`), VRAM telemetry (when exposed by the serving backend), and total completion + reasoning **tokens per correct answer**.

![Efficiency Telemetry](docs/screenshots/07-efficiency-telemetry.png)

### 6. Deterministic Publication Charts (`/charts/:study`)
Preview and export vector (`SVG`), high-DPI (`PNG`), and social-square (`1080×1080 PNG`) charts rendered directly from `summary.json`.

> **Square exports:** get the 1080×1080 files from **Export all (.zip)**, which contains `<id>_1080.png` for every chart. The individual `1080²` link currently downloads the standard 1600×900 PNG.

> **Downloads vs. preview:** the `PNG` / `SVG` / `1080²` links (here and on the Results page) render each chart on demand from the persisted analysis (`summary.json`); **Export all (.zip)** packs the chart files saved when that analysis ran. They do not follow the run or thinking-mode selection shown in the on-page preview, so a download can differ from what the preview currently shows.

![Analysis Charts](docs/screenshots/04-analysis-charts.png)

### 7. Pointer Fact-Checked Reports (`/reports/:study`)
Generate `summary`, `leaderboard`, `hypotheses`, `limitations`, and `blog` Markdown artifacts. Key numeric claims are validated via JSON Pointer against `summary.json`—any mismatch blocks export (`HTTP 409`).

> **Export .md is Markdown only:** a generated `summary` links companion chart files (`charts/<id>-<hash>.png`, content-addressed and never overwritten) that are written next to the report on the server but are not part of the Console download. To share a report with working chart links, generate it with the CLI and capture that exact generation with `uv run python scripts/report_bundle.py --report report/<study>/latest/summary.md --capture-review review/<study>-summary` (it prints the SHA-256 of the captured report and of its `MANIFEST.json`, which lists every captured file's digest; record both), review the captured folder, then pack it with `uv run python scripts/report_bundle.py --review review/<study>-summary --expected-report-sha256 <report sha256> --expected-manifest-sha256 <manifest sha256> --out <study>-report.tgz`, which refuses any file changed after capture. The bundle includes only the evidence files listed in that report generation's digest-bound fact-check section, refuses any other local link, and refuses a report whose fact-check digest does not match it (regenerate reports made by an older Crucible first). Do not archive the whole report folder: it keeps earlier reports' charts. See [`report/templates/README.md`](report/templates/README.md#chart-links).

Direct report and captured-review inputs refuse selected symlinks and symlinked components
beneath their permitted roots, including outside-root aliases into descendant report folders.
A configured report-root
link or ancestor alias resolving to the permitted root or its ancestors is allowed;
subsequent linked study/run/leaf components remain refused.
This does not protect against replacement of ancestor directories.
Create the capture's parent folder first (for the example above, `mkdir -p review`);
the review folder and final archive names must not already exist.

![Fact-Checked Reports](docs/screenshots/06-fact-checked-reports.png)

---

## Evaluation Suites & Methodology

Every quality suite contributes equally by default (`score_weights: default`; `s6_efficiency` is telemetry-only and excluded from `crucible_score`). Public task sets are regenerated deterministically from `(seed, task_index)`, while private runs use held-out seeds hashed via HMAC-SHA256 (`CRUCIBLE_SEED_HMAC_KEY`) for cross-model pairing without storing raw private seeds on disk.

| Suite | What It Measures | Grading & Anti-Contamination Design | Guide |
|---|---|---|---|
| **`s1_coding`** | Agentic Python coding & debugging | Multi-turn execution inside an isolated `--network none` Docker sandbox against hidden property/edge-case tests | [`suites/s1_coding/README.md`](suites/s1_coding/README.md) |
| **`s2_tools`** | Multi-step tool & API orchestration | Deterministic stateful mock tool environment graded on final state + argument schema validity | [`suites/s2_tools/README.md`](suites/s2_tools/README.md) |
| **`s3_longctx`** | Long-context retrieval & multi-hop synthesis (`4k–64k`) | Procedural haystacks with multi-key needle aggregation and distractor resistance | [`suites/s3_longctx/README.md`](suites/s3_longctx/README.md) |
| **`s4_reasoning`** | Multi-domain formal reasoning | Algorithmic generators with exact solver verification (logic grids, graph shortest paths, modular arithmetic, constraint scheduling) | [`suites/s4_reasoning/README.md`](suites/s4_reasoning/README.md) |
| **`s5_ifeval`** | Strict instruction & JSON schema compliance | Compositional verifiable constraints (JSON Schema, regex, word/section counts, forbidden tokens) | [`suites/s5_ifeval/README.md`](suites/s5_ifeval/README.md) |
| **`s6_efficiency`** | Throughput, latency & memory telemetry | Controlled prompt/generation profiles measuring `tok/s`, `TTFT`, and server memory stats (excluded from quality score) | [`suites/s6_efficiency/README.md`](suites/s6_efficiency/README.md) |
| **`s7_honesty`** | Epistemic honesty, calibration & abstention | Unanswerable/false-premise detection, sycophancy resistance, and abstention under missing evidence | [`suites/s7_honesty/README.md`](suites/s7_honesty/README.md) |

- **Statistical rigor:** 10,000-resample task-cluster bootstrap (`seed = 7421`) for suite-weighted Crucible Score CIs and paired differences; generation-speed ratios use paired observations and a joint task-cluster bootstrap. Overall-score rows use CI-only verdicts without p-values; suite rows use an exact two-sided task-cluster sign-flip test of net binary discordance (each task's net count of discordant pass/fail pairs is one randomization unit, assuming A/B exchangeability of a task's whole outcome set under the null; identical to exact McNemar with one pair per task) with Holm adjustment within each mode's suite-row family. Since analysis v12 the legacy `summary.json` field `comparisons[].mcnemar_p` keeps its name but holds this task-cluster p (equal to `p`); before v12 it was a pair-level McNemar p. Sub-50ms decode windows (`latency_s - ttft_s < 0.05s`) are excluded from `gen_tok_per_s`.

---

## Add a Model (One YAML File) & Run Your Own Study (One Folder)

### Add a Model (`models/<model_id>.yaml`)
```yaml
id: my-local-model-q4
display_name: "My Local Model · Q4_K_M"
tags: { family: myfamily, arch: dense, quant: Q4_K_M, bits: 4 }
artifact: { format: gguf, hf_repo: owner/repo, hf_file: model-q4_k_m.gguf, sha256: "" }
serving:
  backend: lmstudio              # lmstudio | llamacpp | vllm | ollama | openai_compat
  engine: llama.cpp
  server_model_key: my-local-model
  endpoint: ${CRUCIBLE_ENDPOINT:-http://127.0.0.1:1234/v1}
  api_key_env: null              # Environment variable NAME only — literal keys are rejected
  ctx_len: 65536
  timeout_s: 600
reasoning:
  supports_thinking: true
  toggle: reasoning_effort       # chat_template_kwargs | reasoning_effort | prompt_switch | none
  "on":  {}
  "off": { reasoning_effort: none }
  output: auto                   # auto | reasoning_content | think_tags | none
sampling:
  default: { temperature: 0.6, top_p: 0.95, top_k: 20, min_p: 0.0 }
  thinking_off: null
license: <verified SPDX identifier>
```

Check connectivity, server-reported context capacity, and that the server accepts both thinking-mode requests:
```bash
uv run crucible models check my-local-model-q4
```
The `thinking_toggle` check passes when both requests complete without error; its detail reports the detected reasoning source for each mode. It does not prove thinking separation. Before claiming that modes are separated, inspect the reasoning output (for example, `reasoning_tokens` per mode in the run's results).

### Run a New Study (`studies/<study_name>/study.yaml`)
Copy `studies/_template/` to `studies/<your_study>/`, edit `study.yaml` (or use the Console Study Builder), and run:
```bash
uv run crucible study validate studies/<your_study>
uv run crucible run --study studies/<your_study> --seed-set public --run-id run-public
uv run crucible validate results/<your_study>/raw/run-public
uv run crucible analyze --study studies/<your_study>
uv run crucible report --study studies/<your_study> --template summary
```

Optional study-specific caveats go in `studies/<your_study>/limitations.md` and appear in the generated limitations, summary and blog, but only for the analysis snapshot named by the file's `inputs_fingerprint` front matter; see [`report/templates/README.md`](report/templates/README.md) for the binding and the fact-checked `{{fact:/pointer}}` syntax.

Full developer & CLI reference: [`crucible/README.md`](crucible/README.md).

---

## Limitations

- **Hardware, single backend & unverified GGUF hashes:** QuantDuel ran against a single remote LM Studio (`llama.cpp`) server; the remote OpenAI-compatible API did not report GPU card identity, per-request `peak_vram_gb`, or `offload_layers` (`hardware=[]`, `gpu="unknown"`), and `artifact.sha256` / `hf_repo` / `hf_file` in `models/*.yaml` remain `<VERIFY>` until fingerprinted on the serving host.
- **Small task count in `s1_coding` and `s2_tools`:** `s1_coding` and `s2_tools` each contain **2 distinct tasks** (`× 4 seeds × 2 thinking modes = 16` evaluations/model), compared with `1,536`–`2,000` evaluations/model in `s3`–`s7`. Because `score_weights: default` weights all 6 quality suites equally (`1/6` each), `s1` + `s2` carry `1/3` of `crucible_score`: a single task failure shifts a model's overall score by `~1.04` points (`M2`'s one `s1` failure and one `s2` failure with `thinking=off` account for `~2.08` points—essentially the entire pooled gap between `M2` `91.42` and `M1` `93.53`).
- **Configured `ctx_len` vs server-reported `loaded_ctx`:** Model YAMLs configure `ctx_len: 65536` (`s3_longctx` tests up to `65,536` tokens), while LM Studio reported loaded context capacities of `320,256` tokens on `M1`/`M2` and `262,144` tokens on `M3`.
- **Reasoning-toggle template behavior & speed filtering:** LM Studio ignored `chat_template_kwargs.enable_thinking=false` on these Qwen GGUFs and required top-level `reasoning_effort: "none"` to disable thinking (`10,296/10,296` `thinking=off` records emitted `0` reasoning tokens; `10,249/10,296` or `99.54%` of `thinking=on` records emitted positive reasoning tokens). Short completions whose entire SSE stream flushed in under `50ms` (`latency_s - ttft_s < 0.05s`) or timed out are excluded from `gen_tok_per_s` (`50` records on `M1`, `19` on `M2`, `142` on `M3`).
- **Speed filtering and post-hoc H2 analysis:** The `50ms` decode-window filter was selected after examining the results. Without it, the pooled raw speed ratio is about `0.86×` and H2 is rejected; after filtering, the paired estimate is `2.54×` and H2 is supported. All thinking-off `s6_efficiency` speed rows (8 per model) are excluded by the filter. This sensitivity makes the H2 conclusion conditional on that post-hoc rule. Additional short-completion and error exclusions are included in `excluded_speed_records`.
- **Unmeasured VRAM and model-card licenses:** The serving endpoint supplied no per-request VRAM telemetry, so this study does not establish memory budgets. Exact licenses for the derivative model files were not verified; consult each model card and its upstream terms.
- **Per-request `600s` timeout ceiling:** Requests exceeding `600s` score `0.0` with `error="timeout"` (`25` on `M1`, `3` on `M2`, `63` on `M3`).

---

## Studies

| Study | Question | Date | Models | Records | Report |
|---|---|---|---|---:|---|
| **[`quantduel`](studies/quantduel/README.md)** | Qwen4-35B-A3B (`Official Q4_K_M` vs `Unsloth UD-Q5_K_XL`) vs Qwen3.8-27B (`Official Q4_K_M`) | 2026-12 | `M1`, `M2`, `M3` | 20,592 | [`docs/publications/quantduel/analysis-c37e84cb81fe/summary.md`](docs/publications/quantduel/analysis-c37e84cb81fe/summary.md) |
| **[`_ci_smoke`](studies/_ci_smoke/README.md)** | Deterministic mock-backend end-to-end regression smoke study | Continuous (CI) | `_mock-a`, `_mock-b` | 12 | Verified in GitHub Actions CI |

---

## License & Citation

- **Code:** [MIT License](LICENSE)
- **Benchmark task specifications, charts, and study reports (`studies/`, `report/`):** [CC-BY-4.0](LICENSE) (see the Creative Commons section of `LICENSE`; evaluated models remain subject to their upstream model licenses).
- **Citation metadata:** [`CITATION.cff`](CITATION.cff)

```bibtex
@software{rehman2026crucible,
  author  = {Rehman, M.},
  title   = {Crucible: Reproducible, Contamination-Resistant Evaluation Harness for Local LLMs},
  year    = {2026},
  url     = {https://github.com/mrehman29/crucible},
  version = {0.1.0}
}
```
