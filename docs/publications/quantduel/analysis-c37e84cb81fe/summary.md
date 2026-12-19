# Crucible Report: quantduel

## QuantDuel: Qwen4-35B-A3B (official Q4 vs Unsloth Q5_K_XL) vs Qwen3.8-27B

**Question:** QuantDuel: Qwen4-35B-A3B (official Q4 vs Unsloth Q5_K_XL) vs Qwen3.8-27B
**Inputs fingerprint:** `c37e84cb81febbd9dc69313eefb93368ddaab20df78eb66e0887ec8109818a9b`
**Results:** 20592

## Findings

### Leaderboard

`Graded results` counts scored result records (task × seed × thinking mode × repeat), not distinct tasks.

| Label | Score | 95% CI | Graded results | Pass rate | Errors | Generation tok/s |
|---|---:|---|---:|---:|---:|---:|
| M1 | 93.53131742063493 | 92.67218609126984–94.34606055555558 | 6848 | 0.8278329439252337 | 25 | 71.92004798943353 |
| M2 | 91.41538774305555 | 89.2066444593254–93.63706993716933 | 6848 | 0.8235981308411215 | 3 | 67.85803126369626 |
| M3 | 94.707990244709 | 93.93814484126983–95.45798197751321 | 6848 | 0.9065420560747663 | 63 | 28.305220172567598 |


## Comparisons

Analysis version: `wp6-analysis-v14`. Overall-score rows are CI-only and have null p-values. Suite-row p-values come from an exact two-sided task-cluster sign-flip test of net binary discordance, where a result passes only when its score equals 1; they are Holm-adjusted within each family. Repeated seeds of a task, and in pooled rows both thinking modes, are not independent trials: each suite-task cluster is one randomization unit, contributing its net count of discordant pairs (A passes and B fails, minus the reverse), so a row's n (matched result pairs) can exceed the number of independent tasks behind its p-value. The test assumes independent tasks and, within each task, that the whole set of A and B outcomes is exchangeable between the two models under the null. With one pair per task it equals the exact McNemar test. The reported difference and 95% CI are a separate statistic: the paired mean-score difference with a task-clustered bootstrap CI. A suite row reports a directional verdict only when its CI excludes 0, its Holm-adjusted p-value is below the five-percent significance level, and the mean-score difference and the exact-pass net discordance favor the same model; when a row passes both the CI and Holm gates but the two favor different models, the direction is withheld and the verdict cell gives that reason, while a row that fails either gate is reported as no significant difference with no reason. When mode-grouped comparisons are present, suite-row differences and Holm-adjusted p-values use the same mode-specific families as the Console.



### Pooled modes

#### C1 · M1 vs M3
| Metric | Difference (points) | 95% CI | n | Holm p | Verdict |
|---|---:|---:|---:|---:|---|
| crucible_score | -1.1766728240740605 | [-1.8847193121693238, -0.47921044312168704] | 6848 | None | b_higher |
| s1_coding | 0.0 | [0.0, 0.0] | 16 | 1.0 | no_significant_difference |
| s2_tools | 0.0 | [0.0, 0.0] | 16 | 1.0 | no_significant_difference |
| s3_longctx | -0.3255208333333333 | [-1.1067708333333335, 0.390625] | 1536 | 1.0 | no_significant_difference |
| s4_reasoning | -5.6875 | [-7.875, -3.5624999999999996] | 1600 | 8.442309304159545e-06 | b_higher |
| s5_ifeval | 2.013888888888889 | [-1.1805555555555554, 5.2976190476190474] | 1680 | 1.0 | no_significant_difference |
| s7_honesty | -3.0609050000000027 | [-4.5087850000000005, -1.6604749999999995] | 2000 | 7.491523927070612e-31 | b_higher |


#### C2 · M2 vs M1
| Metric | Difference (points) | 95% CI | n | Holm p | Verdict |
|---|---:|---:|---:|---:|---|
| crucible_score | -2.1159296775793877 | [-4.286082040343899, 0.024805849867746588] | 6848 | None | no_significant_difference |
| s1_coding | -6.25 | [-12.5, 0.0] | 16 | 1.0 | no_significant_difference |
| s2_tools | -6.25 | [-12.5, 0.0] | 16 | 1.0 | no_significant_difference |
| s3_longctx | -0.6022135416666666 | [-1.3834635416666665, 0.17903645833333331] | 1536 | 1.0 | no_significant_difference |
| s4_reasoning | 5.25 | [3.4375000000000004, 7.187499999999999] | 1600 | 1.1768357292094998e-06 | a_higher |
| s5_ifeval | 0.1636904761904763 | [-0.8432539682539684, 1.1755952380952384] | 1680 | 1.0 | no_significant_difference |
| s7_honesty | -5.007054999999999 | [-6.806329999999998, -3.308195] | 2000 | 0.0008010603394144448 | b_higher |


#### C3 · M2 vs M3
| Metric | Difference (points) | 95% CI | n | Holm p | Verdict |
|---|---:|---:|---:|---:|---|
| crucible_score | -3.292602501653448 | [-5.467837886904746, -1.1156220783729793] | 6848 | None | b_higher |
| s1_coding | -6.25 | [-12.5, 0.0] | 16 | 1.0 | no_significant_difference |
| s2_tools | -6.25 | [-12.5, 0.0] | 16 | 1.0 | no_significant_difference |
| s3_longctx | -0.927734375 | [-1.7578125, -0.17903645833333331] | 1536 | 0.3366956505924463 | no_significant_difference |
| s4_reasoning | -0.4375 | [-2.1875, 1.3125] | 1600 | 1.0 | no_significant_difference |
| s5_ifeval | 2.177579365079365 | [-0.7490079365079368, 5.28769841269841] | 1680 | 1.0 | no_significant_difference |
| s7_honesty | -8.067960000000022 | [-9.81490000000001, -6.371425000000004] | 2000 | 3.1134345728102326e-49 | b_higher |




### Thinking off

#### C1 · M1 vs M3
| Metric | Difference (points) | 95% CI | n | Holm p | Verdict |
|---|---:|---:|---:|---:|---|
| crucible_score | -2.7325073148147965 | [-3.465840462962973, -2.0405108862433963] | 3424 | None | b_higher |
| s1_coding | 0.0 | [0.0, 0.0] | 8 | 1.0 | no_significant_difference |
| s2_tools | 0.0 | [0.0, 0.0] | 8 | 1.0 | no_significant_difference |
| s3_longctx | -0.9114583333333334 | [-2.473958333333333, 0.390625] | 768 | 1.0 | no_significant_difference |
| s4_reasoning | -11.125 | [-14.249999999999998, -8.25] | 800 | 1.8833079009563812e-11 | b_higher |
| s5_ifeval | -5.5555555555555545 | [-7.728174603174604, -3.442460317460317] | 840 | 0.00017206500389308892 | b_higher |
| s7_honesty | 1.1969700000000005 | [-0.3031099999999998, 2.7973700000000004] | 1000 | 0.00254249734004498 | no_significant_difference |


#### C2 · M2 vs M1
| Metric | Difference (points) | 95% CI | n | Holm p | Verdict |
|---|---:|---:|---:|---:|---|
| crucible_score | -5.712314153439181 | [-9.995896693121708, -1.456390436507931] | 3424 | None | b_higher |
| s1_coding | -12.5 | [-25.0, 0.0] | 8 | 1.0 | no_significant_difference |
| s2_tools | -12.5 | [-25.0, 0.0] | 8 | 1.0 | no_significant_difference |
| s3_longctx | -1.0416666666666667 | [-2.604166666666667, 0.5208333333333333] | 768 | 1.0 | no_significant_difference |
| s4_reasoning | 5.75 | [3.0, 8.625] | 800 | 0.0014502376097087885 | a_higher |
| s5_ifeval | -1.3789682539682542 | [-3.0158730158730154, 0.25793650793650774] | 840 | 0.06867412357798103 | no_significant_difference |
| s7_honesty | -12.60325 | [-15.401899999999996, -10.00356] | 1000 | 2.2598964483468513e-11 | b_higher |


#### C3 · M2 vs M3
| Metric | Difference (points) | 95% CI | n | Holm p | Verdict |
|---|---:|---:|---:|---:|---|
| crucible_score | -8.444821468253977 | [-12.70952608465609, -4.16895082010582] | 3424 | None | b_higher |
| s1_coding | -12.5 | [-25.0, 0.0] | 8 | 1.0 | no_significant_difference |
| s2_tools | -12.5 | [-25.0, 0.0] | 8 | 1.0 | no_significant_difference |
| s3_longctx | -1.953125 | [-3.515625, -0.5208333333333333] | 768 | 0.16223663091659546 | no_significant_difference |
| s4_reasoning | -5.375 | [-8.0, -2.875] | 800 | 0.0011159924917323316 | b_higher |
| s5_ifeval | -6.934523809523812 | [-8.958333333333332, -5.009920634920634] | 840 | 2.9407064019781637e-10 | b_higher |
| s7_honesty | -11.40628 | [-14.40567, -8.50826] | 1000 | 4.8223097722556785e-24 | b_higher |




### Thinking on

#### C1 · M1 vs M3
| Metric | Difference (points) | 95% CI | n | Holm p | Verdict |
|---|---:|---:|---:|---:|---|
| crucible_score | 0.3791616666666471 | [-0.6767136772486708, 1.4454516534391786] | 3424 | None | no_significant_difference |
| s1_coding | 0.0 | [0.0, 0.0] | 8 | 1.0 | no_significant_difference |
| s2_tools | 0.0 | [0.0, 0.0] | 8 | 1.0 | no_significant_difference |
| s3_longctx | 0.2604166666666667 | [0.0, 0.6510416666666667] | 768 | 1.0 | no_significant_difference |
| s4_reasoning | -0.25 | [-2.75, 2.25] | 800 | 1.0 | no_significant_difference |
| s5_ifeval | 9.583333333333334 | [4.315476190476191, 15.17857142857143] | 840 | 0.17424093668787577 | no_significant_difference |
| s7_honesty | -7.318780000000005 | [-9.5157, -5.315690000000005] | 1000 | 2.2196567674905102e-42 | b_higher |


#### C2 · M2 vs M1
| Metric | Difference (points) | 95% CI | n | Holm p | Verdict |
|---|---:|---:|---:|---:|---|
| crucible_score | 1.4804547982804195 | [0.9052466104497512, 2.0848279563492156] | 3424 | None | a_higher |
| s1_coding | 0.0 | [0.0, 0.0] | 8 | 1.0 | no_significant_difference |
| s2_tools | 0.0 | [0.0, 0.0] | 8 | 1.0 | no_significant_difference |
| s3_longctx | -0.16276041666666666 | [-0.48828125, 0.0] | 768 | 1.0 | no_significant_difference |
| s4_reasoning | 4.75 | [2.625, 7.124999999999999] | 800 | 0.000509458826854825 | a_higher |
| s5_ifeval | 1.7063492063492063 | [0.4464285714285714, 2.956349206349205] | 840 | 0.049005792685757665 | a_higher |
| s7_honesty | 2.58914 | [0.18826999999999966, 5.0854099999999995] | 1000 | 0.16664419204237346 | no_significant_difference |


#### C3 · M2 vs M3
| Metric | Difference (points) | 95% CI | n | Holm p | Verdict |
|---|---:|---:|---:|---:|---|
| crucible_score | 1.8596164649470666 | [0.8833545634920767, 2.8371942427249053] | 3424 | None | a_higher |
| s1_coding | 0.0 | [0.0, 0.0] | 8 | 1.0 | no_significant_difference |
| s2_tools | 0.0 | [0.0, 0.0] | 8 | 1.0 | no_significant_difference |
| s3_longctx | 0.09765625 | [-0.32552083333333337, 0.5859375] | 768 | 1.0 | no_significant_difference |
| s4_reasoning | 4.5 | [2.25, 6.875000000000001] | 800 | 0.0027683514701948297 | a_higher |
| s5_ifeval | 11.289682539682538 | [6.2400793650793664, 16.666666666666664] | 840 | 0.003258942716788619 | a_higher |
| s7_honesty | -4.729639999999994 | [-6.128650000000005, -3.428139999999999] | 1000 | 4.878760733393283e-41 | b_higher |






## Hypotheses
# Hypotheses


## H1: M1 >= M3 on Crucible Score

**Verdict:** rejected  
threshold comparison

- pooled evidence: n=6848, CI=[-1.8847193121693238, -0.47921044312168704]
- on evidence: n=3424, CI=[-0.6767136772486708, 1.4454516534391786]
- off evidence: n=3424, CI=[-3.465840462962973, -2.0405108862433963]



## H2: M1 generates >= 2x faster than M3

**Verdict:** supported  
threshold comparison

- pooled evidence: n=6687, CI=[2.5020969312314385, 2.5686038319821507]
- on evidence: n=3406, CI=[2.1688576020804655, 2.2381234516055812]
- off evidence: n=3281, CI=[2.895906085490447, 3.0098372616940696]



## H3: M2 beats M1 clearly on long context and tool calling, but by little or nothing on short reasoning

**Verdict:** text_only  
manual hypothesis




## H4: Thinking mode improves reasoning and coding but costs latency and sometimes breaks structured output

**Verdict:** text_only  
manual hypothesis




## H5: Qwen4 (M1/M2) has fewer JSON and schema failures than Qwen3.8 (M3)

**Verdict:** text_only  
manual hypothesis




## H6: The dense M3 holds up better on long multi-step tasks, even if it loses overall

**Verdict:** text_only  
manual hypothesis





## Charts
- [suite_scores](charts/suite_scores-afd1b1f9afb832a2.png)
- [comparisons](charts/comparisons-60a8acd1b5e42cbe.png)
- [speed](charts/speed-72ca228ccbcef66f.png)
- [thinking_effect](charts/thinking_effect-5e1bac3bdefe369d.png)
- [long_context](charts/long_context-3d1b8680782b59f5.png)
- [format_failures](charts/format_failures-c97c94f2d8753953.png)
- [tag_groups](charts/tag_groups-0a8ada985e1f62ad.png)


## Limitations

- This report summarizes 20592 result records from the supplied tasks, seeds, models, and environment; it does not establish performance on other workloads or environments.
- Confidence intervals quantify uncertainty under the analysis resampling design. They do not remove limitations from task coverage, sample size, or model and serving configuration.
- Repeated seeds and thinking modes of one task are not independent observations: confidence intervals resample whole tasks, and suite-row p-values treat each task as one randomization unit weighted by its net count of discordant pass/fail pairs, assuming the two models' outcomes are exchangeable within a task under the null. Repeating the whole design uniformly does not change these p-values; tasks with more repeated results carry more weight. Suite-row p-values use binary pass/fail outcomes (score equal to 1); partial scores enter the mean-score differences and intervals only. A suite row names a direction only when the mean-score difference and the exact-pass net discordance agree.
- Comparisons describe observed results under the recorded conditions and should not be read as causal effects of model size, quantization, or reasoning mode.
- Missing telemetry is reported as unavailable and is not treated as zero. Error outcomes are reported separately from incorrect answers.


## Study-specific caveats

- **H2 post-hoc speed filter:** the decode-window filter (`latency_s - ttft_s < 0.05s`, i.e. 50ms) was selected after viewing the results, so H2 depends on a results-seen analysis choice. Without the filter the pooled M1/M3 speed ratio was about 0.86× and H2 was rejected; with it the pooled paired estimate (both thinking modes and both seed sets of this analysis snapshot) is 2.54× and H2 is supported. The rule excludes all thinking-off S6 speed rows (8 per model).
- **H1 inference:** overall-score differences are CI-only and have null p-values. Suite rows use an exact task-cluster sign-flip test of net binary discordance (each task, with all its seeds and, in pooled rows, both thinking modes, is one randomization unit; the test assumes the two models' outcomes are exchangeable within a task under the null) with Holm adjustment in three separate families, each spanning all comparisons: the thinking-on suite rows, the thinking-off suite rows, and the pooled suite rows. A suite row names a direction only when the mean-score difference and the exact-pass net discordance favor the same model (analysis v13); in this analysis that rule changes no verdict.
- **Post-hoc significance-test change (analysis v11 to v12):** after the results were seen, the suite-row test was changed from a pair-level exact McNemar test, which counted every seed and thinking-mode repeat of a task as an independent trial, to the task-cluster test above. Differences, confidence intervals, sample sizes, scores and hypothesis verdicts are unchanged; suite-row p-values changed, and two thinking-on `s5_ifeval` verdicts changed. The C1 (M1 vs M3) verdict went from `a_higher` (v11 Holm p 0.000917) to `no_significant_difference` (Holm p 0.174), because its discordant results are concentrated in a few tasks. The C2 (M2 vs M1) verdict went from `no_significant_difference` (v11 Holm p 0.0736) to `a_higher` (Holm p 0.049, just below 0.05), because tasks whose discordant results cancel exactly (net discordance zero) no longer count as evidence, while tasks with discordance in both directions still contribute their net count; this verdict is borderline and should not be presented as a robust finding. Thinking-off and pooled `s5_ifeval` verdicts and all other suite verdicts are unchanged.
- **Small coding and tool-use samples:** `s1_coding` has only 2 distinct tasks (16 graded results per model) and `s2_tools` only 2 (16 graded results per model), counted across seed sets, thinking modes and repeats. Two tasks cannot establish general coding or tool-use ability. The M1-versus-M3 coding and tool-use intervals are degenerate (`[0.0, 0.0]`): every paired outcome was identical, so the zero width reflects the two tasks, not certainty that the models are equal. The other pairs' intervals on these suites reach 0.
- **Long-context scope:** the 65,536-token bucket combines needle retrieval, multi-hop, and aggregation tasks; do not interpret it as needle-only accuracy.
- **Missing VRAM telemetry:** the serving backend exposed no VRAM or offload telemetry (`peak_vram_gb` is null for every model), so this study establishes no memory budget.
- **Unverified licenses:** exact derivative model licenses were not verified; consult each model card and upstream terms before reuse.
- **Observed failures:** one public M3 logic-grid record returned an empty completion (0 tokens after 15.47 seconds) and received a format-miss score of 0. One M2 tool trace asked for an ID without making a tool call, incorrectly assuming `find_user` needs one; that tool requires a `name`.
- **TTFT scope:** pooled all-suite mean TTFT mixes reasoning modes and suites; it is not a per-mode estimate.
<!-- crucible-generation-sha256: d48b7bc593f8bb2aedf36739c19171b83aa242edde5aa3bc0825552be1f96e9f -->
