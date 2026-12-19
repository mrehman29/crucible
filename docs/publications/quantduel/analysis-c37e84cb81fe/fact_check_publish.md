# QuantDuel Key Claims: Source Check

Source: `results/quantduel/analysis/summary.json` (fingerprint `c37e84cb81febbd9dc69313eefb93368ddaab20df78eb66e0887ec8109818a9b`, analysis `wp6-analysis-v14`, 20,592 records). This table covers the headline publication claims; it is not a claim that every sentence in external drafts is mechanically validated.

| Claim | JSON source | Persisted value |
|---|---|---|
| M1 score / 95% CI / n / pass rate / timeouts / mean tok/s | `/leaderboard/0` | 93.53131742; [92.67218609, 94.34606056]; 6848; 0.82783294; 25; 71.92004799 |
| M2 score / 95% CI / n / pass rate / timeouts / mean tok/s | `/leaderboard/1` | 91.41538774; [89.20664446, 93.63706994]; 6848; 0.82359813; 3; 67.85803126 |
| M3 score / 95% CI / n / pass rate / timeouts / mean tok/s | `/leaderboard/2` | 94.70799024; [93.93814484, 95.45798198]; 6848; 0.90654206; 63; 28.30522017 |
| H1 pooled M1−M3 difference / CI / n | `/hypotheses/0/evidence/0` | -1.17667282; [-1.88471931, -0.47921044]; 6848 |
| H1 on M1−M3 difference / CI / n | `/hypotheses/0/evidence/1` | 0.37916167; [-0.67671368, 1.44545165]; 3424 |
| H1 off M1−M3 difference / CI / n | `/hypotheses/0/evidence/2` | -2.73250731; [-3.46584046, -2.04051089]; 3424 |
| H2 pooled paired M1/M3 speed ratio / CI / n | `/hypotheses/1/evidence/0` | 2.53529345; [2.50209693, 2.56860383]; 6687 |
| H2 on paired M1/M3 speed ratio / CI / n | `/hypotheses/1/evidence/1` | 2.20249610; [2.16885760, 2.23812345]; 3406 |
| H2 off paired M1/M3 speed ratio / CI / n | `/hypotheses/1/evidence/2` | 2.95193028; [2.89590609, 3.00983726]; 3281 |
| C2 s4 M2−M1 points / CI / pooled-family Holm p | `/comparison_summaries/all/1/rows/4` | +5.25; [+3.44, +7.19]; 1.18e-06 |
| C2 s7 M2−M1 points / CI / pooled-family Holm p | `/comparison_summaries/all/1/rows/6` | -5.01; [-6.81, -3.31]; 8.01e-04 |
| C1 thinking-on s5 M1−M3 points / CI / on-family Holm p / verdict | `/comparison_summaries/on/0/rows/5` | +9.58; [+4.32, +15.18]; 0.174; no_significant_difference (v11: a_higher) |
| C2 thinking-on s5 M2−M1 points / CI / on-family Holm p / verdict | `/comparison_summaries/on/1/rows/5` | +1.71; [+0.45, +2.96]; 0.0490; a_higher (v11: no_significant_difference; borderline) |
| Pooled 65,536-token mixed-task bucket accuracy, n per model | `/long_context/3`, `/long_context/7`, `/long_context/11` | M1 99.74%, M2 98.70%, M3 98.18%; n=384 each across modes |
| M3 all-suite on−off mean latency delta | `/thinking_effect/M3/latency_delta` | +7.466 seconds per task; not suite-specific |
| Public M3 empty-completion record (manual trace audit, not a value persisted at `/surprises`) | `/surprises` lists the record and its output file `outputs/quantduel-m3-public/s4v1-logic_grid-l1-004__qwen3.8-27b-official-q4km__t1__s3.json`; that output JSON has `final_answer` empty, `grade.detail.format_miss` true and `grade.score` 0; its row in `results/quantduel/raw/quantduel-m3-public/results.jsonl` has `completion_tokens` 0 and `latency_s` 15.472268 | 0 completion tokens after 15.47s; format miss; score 0 |

## Interpretation and limits

- H1 is rejected on the pooled estimate. Overall-score rows use bootstrap CIs only; their `p` and `p_holm` fields are null. Suite-level rows use an exact task-cluster sign-flip test of net binary discordance (each task, with its seeds and, pooled, both modes, is one randomization unit; it assumes A/B exchangeability of a task's outcomes under the null) and Holm adjustment within each mode's family of suite rows.
- Post-hoc test change (v11 to v12): after the results were seen, the suite-row test changed from a pair-level exact McNemar test, which treated every seed and mode repeat as independent, to the task-cluster test. Scores, differences, CIs, n and hypothesis verdicts are unchanged; suite-row p-values changed. Two thinking-on `s5_ifeval` verdicts changed: C1 (M1 vs M3) from `a_higher` (Holm p 0.000917) to `no_significant_difference` (Holm p 0.174), and C2 (M2 vs M1) from `no_significant_difference` (Holm p 0.0736) to `a_higher` (Holm p 0.0490). The C2 verdict is borderline (just below 0.05); do not present it as a robust finding. Other cited Holm p-values changed without changing direction (C2 s4 8.1e-08 to 1.18e-06, C2 s7 6.19e-05 to 8.01e-04).
- Analysis v13 (no change to any value in this table): a suite row now names a direction only when the mean-score difference and the exact-pass net discordance favor the same model, and `summary.json` records `analysis_version` and `requested_scope`. In this analysis seven suite rows have opposite directions and one has zero net discordance; all eight were already `no_significant_difference`, so no verdict changed. The fingerprint changed only because the analysis version is part of it.
- Analysis v14 (no change to any value in this table): the 50ms decode-window rule now compares whole recorded microseconds, so a recorded window of exactly 50ms is kept (the float difference of two six-decimal timings can fall just below 0.05). No QuantDuel record sits on that boundary: speed-eligible rows, ratios, CIs and verdicts are unchanged, and the fingerprint changed only because the analysis version is part of it. Every report now ends with a generation marker, so report digests changed while the visible text changed only in the fingerprint and analysis-version lines.
- H2's filter is post-hoc. The unfiltered pooled speed ratio was about 0.86× (H2 rejected); the result after excluding decode windows under 50ms is 2.54× (H2 supported). All thinking-off S6 speed rows (8 per model) are filtered out.
- Speed exclusions also include invalid/error records and zero-token completions. The excluded count is not solely the 50ms filter. A raw audit found 14 short-completion rows above 10,000 tok/s (2–19 completion tokens); all 116 window-excluded rows contained 2–47 tokens (median 7).
- The 64k long-context bucket combines needle retrieval, multi-hop and aggregation tasks. Do not describe its aggregate as needle-only accuracy.
- `peak_vram_gb` and `offload_layers` were unavailable. No VRAM budget is established. Exact licenses for derivative model files were not verified; check each model card and upstream terms.
- One public M3 logic-grid surprise was an empty completion: 0 completion tokens after 15.47s, a format miss and score 0. Do not describe this as a completed contradictory deduction. The M2 tool trace incorrectly assumed `find_user` needed an ID, asked the user for one, and made no tool call; the tool requires a `name`, which the task supplied. Do not describe the ID as a real tool requirement.
- Pooled all-suite mean TTFT is mixed across modes and suites; it is not a per-mode measurement.
