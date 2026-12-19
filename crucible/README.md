# Crucible Harness Guide

`crucible` is a reusable, model-agnostic evaluation harness. Every model, study, suite, and backend is plugged in via YAML specs and Python registries—no study- or model-specific logic lives in harness code.

## 1. Quick Start (Mock Backend)

```bash
uv sync --all-extras
uv run crucible models list
uv run crucible study validate studies/_ci_smoke
```

To run `_ci_smoke` end-to-end against the built-in mock server (use `--resume <run_id>` to resume an interrupted or paused run):

```bash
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
  uv run crucible validate results/_ci_smoke/raw/smoke1
  uv run crucible analyze --study studies/_ci_smoke --run-id smoke1
  uv run crucible report --study studies/_ci_smoke --run-id smoke1
)
```

Launch the Service API & Console UI (binds `127.0.0.1:7860` by default):

```bash
uv run crucible ui --port 7860
```

## 2. Adding a Model

Create `models/<model_id>.yaml` (the `id` field must match the filename stem):

```yaml
id: my-model-q4
display_name: "My Model Q4_K_M"
tags:
  family: myfamily
  arch: dense
  quant: Q4_K_M
  bits: 4
artifact:
  format: gguf
  hf_repo: owner/my-model-gguf
  hf_file: my-model-q4.gguf
  sha256: ""
serving:
  backend: lmstudio            # lmstudio | llamacpp | vllm | ollama | openai_compat
  engine: llama.cpp
  server_model_key: my-model-q4
  endpoint: ${CRUCIBLE_ENDPOINT:-http://127.0.0.1:1234/v1}
  api_key_env: null            # env var NAME only, never a literal secret
  ctx_len: 32768
  timeout_s: 600
reasoning:
  supports_thinking: true
  toggle: chat_template_kwargs # chat_template_kwargs | reasoning_effort | prompt_switch | none
  "on":  { chat_template_kwargs: { enable_thinking: true } }
  "off": { chat_template_kwargs: { enable_thinking: false } }
  output: auto                 # auto | reasoning_content | think_tags | none
sampling:
  default: { temperature: 0.6, top_p: 0.95, top_k: 20, min_p: 0.0, max_tokens: 1024 }
  thinking_off: null
license: Apache-2.0
```

For OpenAI-compatible servers (such as LM Studio) that control thinking via top-level `reasoning_effort` rather than `chat_template_kwargs`, set `toggle: reasoning_effort` (an empty `"on": {}` omits `reasoning_effort` to use the server's default thinking mode, `"on": { reasoning_effort: null }` strips any pre-existing key, and `"off": { reasoning_effort: none }` disables thinking):

```yaml
reasoning:
  supports_thinking: true
  toggle: reasoning_effort
  "on":  {}
  "off": { reasoning_effort: none }
  output: auto
```

Verify the model config, endpoint, loaded context length, and thinking toggle (note: LM Studio endpoints that do not expose `/api/v0/models` operational fields report `unqueryable` for JIT/TTL/parallel/context checks):

```bash
uv run crucible models show my-model-q4
uv run crucible models check my-model-q4
```

To populate `artifact.sha256` on the serving host:

```bash
uv run python scripts/model_fingerprint.py models/my-model-q4.yaml --artifact /path/to/my-model-q4.gguf
```

## 3. Adding a Study

Copy `studies/_template` and edit `studies/<name>/study.yaml`:

```bash
uv run crucible study new my-study
uv run crucible study validate studies/my-study
```

Optional study-specific report caveats live in `studies/<name>/limitations.md` (plain Markdown outside the `study.yaml` schema, with fact-checked `{{fact:/json/pointer}}` tokens). The file's front matter binds it to one analysis `inputs_fingerprint`; reports for any other analysis omit the caveats with a note and keep the generic limitations. See [`report/templates/README.md`](../report/templates/README.md).

Reference your new model under `models:` (2–8 models per study), choose registered `suites:`, configure `seeds.public` (and optional `seeds.private_env`), `comparisons`, and `hypotheses`, then run:

```bash
uv run crucible run --study studies/my-study
```

**Hypothesis metrics.** `hypotheses[].check.metric` must be `crucible_score`, `gen_tok_per_s`, or one of the study's own `suites:` ids (the list is in `crucible/metrics.py`). `ttft_s` and `peak_vram_gb` are recorded per result but cannot be hypothesis metrics yet. `study validate`, saving in the Console and run preflight refuse them with `unknown_metric`, before any run is spent.

*Migrating an older study:* a `study.yaml` saved before this check, with such a metric, now fails validation, and analysing it fails with an `AnalysisError` naming the hypothesis; the engine never falls back to task scores. Change the metric to a supported one, or move the hypothesis to `text` only (no `check`), then run `uv run crucible study validate studies/<name>` and `uv run crucible analyze --study studies/<name> --force`. Raw results do not need to change.

## 4. Adding a Suite

Implement the `Suite` protocol (`crucible/schema.py`) and register it with `@register_suite` (`crucible/registry.py`):

```python
from crucible.registry import register_suite
from crucible.schema import Completion, Grade, Task


@register_suite("s8_custom")
class CustomSuite:
    name = "s8_custom"

    def generate(self, seed: int, n: int, options: dict) -> list[Task]: ...

    def build_messages(self, task: Task) -> dict:
        return {"messages": [{"role": "user", "content": task.prompt or ""}]}

    # Optional multi-turn extension. Executor failures are returned to the
    # model as type-only tool_error messages so one bad call does not fail the run;
    # the full exception is retained only in the inspector-facing output trace.
    # def tool_executor(self, task: Task) -> Callable[[str, dict], str] | None: ...
    # build_messages may return {"tools": [...], "max_turns": 8}.

    def grade(self, task: Task, completion: Completion) -> Grade: ...
```

Suites never call models directly and never branch on model IDs or thinking modes.

- **Auto-discovery:** Place your suite module at `suites/<suite_name>/suite.py` (or register a `crucible.suites` entry point); `registry.load_plugins()` imports all `suites/*/suite.py` automatically.
- **Silent truncation detection:** Long-context suites (e.g., `s3_longctx`) can set `task.meta["expected_prompt_tokens"]` so `client.py` flags `error="context_overflow"` if the backend silently truncates `prompt_tokens` below 90% of expected.
- **Multi-turn tools:** A suite may optionally implement `tool_executor(task)` and return `max_turns` with its tool definitions. The runner uses `client.chat_loop`; reaching the limit records `tool_loop_limit` and preserves the full tool trace in the output document.

## 5. Adding a Backend

Implement the `Backend` protocol (`crucible/backends/base.py`) with `prepare`, `verify`, `env_info`, and `teardown`, and register it with `@register_backend("<name>")`. The optional `managed(model)` hook reports whether Crucible starts or loads the model locally; `launcher_available(model)` reports whether that local launcher is installed. Optional `operator_steps(model)` and `is_remote(model)` hooks can provide operator guidance and remote classification. Missing optional hooks use safe service defaults.

The built-in llama.cpp and vLLM backends record a child pid under the run directory and refuse an already-serving health port; their engine versions and artifact fingerprints may be unavailable or YAML-derived, so those fields are documented as best-effort rather than a binary build identity.

```python
from crucible.backends.base import LoadedInfo
from crucible.registry import register_backend
from crucible.schema import ModelSpec


@register_backend("my_backend")
class MyBackend:
    def managed(self, model: ModelSpec) -> bool: ...
    def launcher_available(self, model: ModelSpec) -> bool: ...
    def prepare(self, model: ModelSpec) -> None: ...
    def verify(self, model: ModelSpec) -> LoadedInfo: ...
    def env_info(self) -> dict: ...
    def teardown(self, model: ModelSpec) -> None: ...
```

Import the module in `crucible/backends/__init__.py` so it is registered automatically.
Alternatively, package a plugin entry point that `registry.load_plugins()` discovers; the same protocol and optional-hook defaults apply.

## 6. Recovering analysis artifacts after an interrupted upgrade or rollback

`crucible analyze` reuses `results/<study>/analysis/summary.json` only when its `inputs_fingerprint` (which includes the analysis engine version) matches the installed version and every chart listed in `charts/manifest.json` has its `.png`, `.svg` and `_1080.png` files. Reports (`crucible report`, the Console Reports page) and chart downloads read the persisted artifacts as they are: a single chart download is rendered on demand from the persisted `summary.json`, while the `.zip` packs the chart files saved when that analysis ran. None of them checks which engine version wrote those artifacts. Since analysis v13, `summary.json` also records `analysis_version` and `requested_scope` (`{"kind": "pooled"}` or `{"kind": "run", "run_id": …}`): reports describe the current inference method only for a summary that records a current version (otherwise they say the method is not recorded and ask for a re-analysis), and a run-scoped report (`--run-id`) is refused unless the analysis was requested for that run. If an `analyze` is interrupted, or Crucible is upgraded or rolled back between analysing and publishing, `summary.json` and the chart files can come from different engine versions.

Recovery, before generating any report or downloading charts:

1. Install the version you intend to publish with (`uv sync --all-extras` at that commit) and make sure no other `analyze`, Console analysis request or report generation is running for the study.
2. Force a fresh analysis of the scope you publish, under that installed version. The persisted analysis is a single scope per study (the last `analyze` wins), so use the same arguments the report will use:
   ```bash
   uv run crucible analyze --study studies/<study> --force                      # pooled, all runs
   uv run crucible analyze --study studies/<study> --run-id <run_id> --force    # or one run
   ```
   `--force` recomputes from the validated raw records, re-renders every chart and writes `summary.json` last. It reads raw results and never modifies them, settings or private seeds.
3. Check the result: `summary.json` has the expected `run_id` (the `--run-id` you passed; without `--run-id`, null when records from several runs are pooled, or that run's id when the study has exactly one run), every chart with `"status": "ok"` in `charts/manifest.json` has all three files. (`results/` is not tracked by git; `analyze` only reads `raw/` and does not touch `runs/`, so both stay unchanged.)
4. Only then regenerate reports (`uv run crucible report --study studies/<study> [--run-id <run_id>] --template <id>`) and download charts.

If step 2 fails, move `results/<study>/analysis/` aside (it holds derived artifacts only) and run step 2 again. Do not edit or delete anything under `results/<study>/raw/` or `results/<study>/runs/`.
