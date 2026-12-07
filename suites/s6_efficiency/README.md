# S6 Efficiency

S6 measures warm-up, baseline, prompt processing and generation buckets through the normal runner. The default plan has 19 tasks per seed and three repeats for every measured bucket. `bench.py summarize` reports median, interpolated quartiles, IQR, CV, engine/offload flags, and optional sampler data. Validity is represented by a float score because the frozen result contract does not permit null; this score is not a quality score. Sampling parameters remain model-controlled because suites cannot override the runner request.

Run the standalone sampler on the serving host with `python vram_sampler.py --out samples.jsonl --label <id> --ctx 4096 --duration 10`; it uses only the standard library and flushes every line.
