# Contributing to Crucible

Contributions are welcome—whether adding a new model YAML, submitting reproducible benchmark results from your hardware, or proposing a new procedural task generator.

## Core Principles

1. **No model- or study-specific logic in harness code:** Adding a model must require only a `models/<id>.yaml` file; adding a study must require only a `studies/<name>/study.yaml` folder. CI enforces a strict check forbidding model family or study names inside `crucible/` and `suites/`.
2. **Contamination resistance & originality:** Never copy items from existing public benchmarks (HumanEval, SWE-bench, GSM8K, IFEval, BFCL, RULER, etc.). Procedural generators must be deterministic functions of `(seed, task_index)`.
3. **Never commit secrets, model weights, or private seeds:** API keys and held-out private seeds are referenced strictly via environment variable names (`api_key_env`, `private_env`). Never commit `.env` files, bearer tokens, `.gguf`/`.safetensors` weights, or raw private seeds.
4. **Statistical honesty:** All error outcomes (`timeout`, `parse_error`, `api_error`, `context_overflow`, `tool_loop_limit`) score `0.0` and are reported explicitly. Numeric claims in reports must trace directly to `analysis/summary.json`.

## Local Development & Verification

Run the full local gate before opening a pull request:

```bash
uv sync --all-extras
uv run ruff check .
uv run ruff format --check .
uv run mypy crucible analysis scripts
uv run python -m crucible.api.export_openapi --check --contract-gate
uv run pytest -q
```

If your change touches `console/`:

```bash
cd console
npm ci
npm run lint
npm test
```

## Recovering analysis artifacts after an interrupted upgrade or rollback

If an `analyze` was interrupted, or Crucible was upgraded or rolled back between analysing and publishing, follow [the recovery steps in the harness guide](crucible/README.md#6-recovering-analysis-artifacts-after-an-interrupted-upgrade-or-rollback) before generating reports or downloading charts.
