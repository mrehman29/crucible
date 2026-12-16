---
name: Submit results for my GPU
about: Share reproducible Crucible evaluation results from your local hardware
title: "[Results] <study> on <GPU / Apple Silicon>"
labels: results
---

## Hardware & Serving Environment
- **GPU / SoC & VRAM:**
- **OS:**
- **Serving backend & engine version (e.g. LM Studio / llama.cpp / vLLM / Ollama):**
- **Loaded context length (`ctx_len`):**

## Study & Models Evaluated
- **Study (`studies/<name>`):**
- **Model YAML IDs (`models/<id>.yaml`) & GGUF SHA-256 hashes:**
- **Seed set (`public`):**

## Verification Outputs
- [ ] `uv run crucible models check <model_id>` passed before the run
- [ ] `uv run crucible validate results/<study>/raw/<run_id>` reported `valid=True`
- [ ] `uv run crucible analyze --study studies/<study>` completed with no comparability errors

Paste `results/<study>/analysis/leaderboard.md` and `inputs_fingerprint` from `summary.json` below (never include private seeds or API keys):
