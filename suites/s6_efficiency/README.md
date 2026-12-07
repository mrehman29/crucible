# S6 Efficiency

S6 measures the cost axis through the normal runner. Each seed has one warm-up, three baselines, three prompt-processing repeats at 512, 4096, and 16384 target tokens, and three generation repeats at 256 and 1024 target tokens: 19 tasks total. Every prompt begins with a seeded nonce to defeat prefix-cache reuse.

Prompt buckets are valid when actual prompt tokens are within 0.6–1.6 times the target. Generation buckets are valid at 0.5 times the target completion count. A non-positive TTFT produces a null derived prompt rate and an invalid measurement. Since the frozen result contract requires a float score, valid measurements score 1.0 and invalid measurements 0.0; this is validity, not quality. Sampling temperature and output caps remain model-controlled because suites cannot add request overrides.

## Summary

```bash
python suites/s6_efficiency/bench.py summarize \
  --results results/<study>/raw/<run_id>/results.jsonl \
  --vram results/<study>/raw/<run_id>/vram/samples.jsonl \
  --out results/<study>/derived/<run_id>/s6_summary.json
```

The versioned output is `crucible.s6_summary/1`. It reports median, interpolated p25/p75, IQR, and sample CV per model, thinking mode, and bucket. CV at least 0.10 flags `unstable_cv`; fewer than three valid repeats flags `few_repeats`; CPU offload, mixed engine metadata, and client-side timing are retained. No cross-model speed ratios are calculated.

## Host Sampler

Start the standalone sampler on the serving host before loading a model and stop it after the run:

```bash
python suites/s6_efficiency/vram_sampler.py --out samples.jsonl --label <model-id> --ctx 4096 --interval-ms 200 --duration 60
```

It uses only the standard library, flushes header/sample/footer JSONL records, reads NVIDIA or fallback host memory sources, records GGUF size when supplied, and never invokes elevated commands. An unavailable probe is recorded as `source: unavailable`. `token_efficiency.py` consumes quality-suite JSONL and divides all completion/reasoning tokens by passed answers; zero correct answers are reported as null with reason `no correct answers`.

The sampler and summary are mode-agnostic and reusable across studies. The study runbook should also capture the existing hardware profile script output beside the raw run.
