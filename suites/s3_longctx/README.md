# S3 Long Context (`s3_longctx`)

Deterministic, model-agnostic long-context evaluation suite measuring retrieval, multi-hop reasoning, aggregation, and conflict resolution as context length grows (`4096` -> `65536` tokens).

## Task Types

1. **`multi_needle`**: Retrieve 4 assigned security badge codes scattered across the haystack (anchor at requested depth `10`/`50`/`90`, others spaced >= 15% apart). Partial credit: `matched / 4`.
   - *Example*: `What are the security badge codes for Alen Nerden, Bris Mont, Cora Vale, Daris Holt? Format your answer as: <name1>=<code>; ...` -> `ANSWER: Alen Nerden=BG-4102; ...`
2. **`multi_hop`**: Trace 2 linked facts placed >= 25% apart (invoice -> approver, approver -> manager) amid near-identical distractor invoices.
   - *Example*: `Who manages the person who approved invoice #4812?` -> `ANSWER: Loris Ward`
3. **`aggregation`**: Count matching operational incidents (`sev-1`/`sev-2` in `Q1`..`Q4`) scattered uniformly across the documents with hard negatives interleaved. Depth facet is `"uniform"`.
   - *Example*: `How many sev-1 incidents occurred in Q3?` -> `ANSWER: 3`
4. **`conflict`**: A team's primary region is stated and later updated 1–2 times (`Correction as of 2026-09-01: ...`). The latest value at the requested depth is correct.
   - *Example*: `What is the latest primary region for team Telemetry?` -> `ANSWER: eu-central`

## Options

| Option | Default | Description |
|---|---|---|
| `lengths` | `[4096, 16384, 32768, 65536]` | Nominal full-prompt token targets |
| `depths` | `[10, 50, 90]` | Target needle depth percentages (types 1, 2, 4) |
| `types` | `["multi_needle", "multi_hop", "aggregation", "conflict"]` | Task types to generate |
| `per_cell` | `4` | Tasks per `(type, length, depth)` cell (default total: 192) |
| `filler_mix` | `{"wiki": 0.4, "meetings": 0.35, "logs": 0.25}` | Synthetic document genre mix |
| `length_tolerance` | `0.03` | Max relative error vs nominal target `(0, 0.03]` |
| `token_calibration` | `None` | Optional `{tokens_per_word, tokens_per_digit, tokens_per_punct, chat_overhead}` |
| `n_tasks` | `None` | Optional cap over interleaved tasks |

## Approved Tokenizer Interpretation & Length Targeting

A3 tokenizer ±3 %: frozen-contract interpretation. Suites are model-agnostic; prompts are within ±3 % of the nominal target by the suite's deterministic estimator; per-model actual prompt tokens are recorded by the runner. Approved by the coordinator as a non-blocking exception.

- Full-prompt estimation covers `system` + instruction header + all documents + `question` + answer line + `chat_overhead` per message.
- `Task.meta["expected_prompt_tokens"]` is set to `floor(0.85 * estimated_prompt_tokens)` as a truncation guard.
- Note for 64k-context models: the default `65536` bucket plus output token budget exceeds `ctx_len=65536`. Studies targeting 64k-ctx models should either set `lengths: [4096, 16384, 32768, 57344]` or `allow_overflow: true`.

## Scoring & Reporting

- `Grade.score`: `1.0` for exact/normalized/numeric match (`0.0` otherwise); `multi_needle` awards `matched / 4.0`. `passed = (score == 1.0)`.
- `Grade.detail` follows G19 (`length_bucket`, `estimated_prompt_tokens`, `needles`, `excerpt`, `facets`, `format_miss`).
- **By-depth reporting (`metrics.accuracy_by_depth`)**: numeric depth rows (`10`, `50`, `90`) are computed from `multi_needle`, `multi_hop`, and `conflict` only. `aggregation` appears in a separate `uniform (aggregation)` row and is excluded from the depth curve (`metrics.depth_curve_points`).
