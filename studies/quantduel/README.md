# QuantDuel Study

Compares:
- **M1:** `qwen4-35b-a3b-official-q4km` (MoE, 35B total / ~3B active, official Q4_K_M)
- **M2:** `qwen4-35b-a3b-unsloth-ud-q5kxl` (MoE, 35B total / ~3B active, Unsloth UD-Q5_K_XL)
- **M3:** `qwen3.8-27b-official-q4km` (Dense, 27B, official Q4_K_M)

Before running:
1. Verify `<VERIFY>` fields (`hf_repo`, `hf_file`, `server_model_key`, `license`) in `models/*.yaml`.
2. Run `scripts/model_fingerprint.py models/<id>.yaml --artifact /path/to/model.gguf` on the serving host.
3. Set `CRUCIBLE_ENDPOINT` (if remote) and `CRUCIBLE_PRIVATE_SEEDS` + `CRUCIBLE_SEED_HMAC_KEY` for private-seed runs.
