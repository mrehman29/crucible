---
name: Submit results for my GPU
about: Share reproducible Crucible evaluation results from your local hardware
title: "[Results] <study> on <GPU / Apple Silicon>"
labels: results
---

<!--
Public results only. Submit a run executed with `--seed-set public`. Never paste anything
derived from a private seed set: no private-run aggregates, scores, records, outputs, seed
values or seed hashes, and never API keys or HMAC keys.
-->

## Hardware & Serving Environment
- **GPU / SoC & VRAM:**
- **OS:**
- **Serving backend & engine version (e.g. LM Studio / llama.cpp / vLLM / Ollama):**
- **Loaded context length (`ctx_len`):**

## Study & Models Evaluated
- **Study (`studies/<name>`):**
- **Model YAML IDs (`models/<id>.yaml`) & GGUF SHA-256 hashes:**
- **Public run ID (`<run_id>`):**

## Public-only recipe
Use one run ID throughout; it must be the public run you validated.

```bash
uv run crucible models check <model_id>
uv run crucible run --study studies/<study> --seed-set public --run-id <run_id>
uv run crucible validate results/<study>/raw/<run_id>
uv run crucible analyze --study studies/<study> --run-id <run_id>
uv run python scripts/public_snapshot.py --study <study> --run-id <run_id>
```

`analyze` without `--run-id` pools every run of the study, including private-seed runs, so
its aggregates must not be submitted.

`scripts/public_snapshot.py` reads `results/<study>/analysis/summary.json` once, under the
study's shared analysis lock (a concurrent `analyze` cannot rewrite it mid-read), and refuses
unless that payload is for `<run_id>` and covers only the `public` seed set. It writes one
read-only file, `results/<study>/submissions/public-<run_id>-<fingerprint prefix>-<summary SHA-256 prefix>.md`, holding
the provenance (study, run id, seed sets, inputs fingerprint, summary SHA-256) and the
aggregate leaderboard rows from that same payload. It never reads `leaderboard.md`, raw
records, outputs or seeds, and it never overwrites an existing snapshot.

## Verification Outputs
- [ ] `uv run crucible models check <model_id>` passed before the run
- [ ] The run used `--seed-set public`: `results/<study>/runs/<run_id>/config.json` shows `"seed_set": "public"` and every record in `results/<study>/raw/<run_id>/results.jsonl` has `"seed_set": "public"`
- [ ] `uv run crucible validate results/<study>/raw/<run_id>` reported `valid=True` for that same `<run_id>`
- [ ] `uv run crucible analyze --study studies/<study> --run-id <run_id>` completed with no comparability errors, for that same `<run_id>`
- [ ] `uv run python scripts/public_snapshot.py --study <study> --run-id <run_id>` succeeded and printed the snapshot path (it checks the run id and the public-only seed sets itself)
- [ ] I inspected the snapshot file before pasting it and confirmed it contains no private-seed data, prompts or answers, keys or other secrets

## Results (public run only)
Paste the whole snapshot file printed by `scripts/public_snapshot.py` below, unedited, only after the checks above pass. Do not paste `leaderboard.md` or values copied separately from `summary.json`:
