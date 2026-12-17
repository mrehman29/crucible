# Hypotheses

## Study-specific caveats

This section gives the study-specific caveats bound to this analysis snapshot, or states why they are omitted.

- **H2 post-hoc speed filter:** the decode-window filter (`latency_s - ttft_s < 0.05s`, i.e. 50ms) was selected after viewing the results, so H2 depends on a results-seen analysis choice. Without the filter the pooled M1/M3 speed ratio was about 0.86× and H2 was rejected; with it the pooled paired estimate (both thinking modes and both seed sets of this analysis snapshot) is 2.54× and H2 is supported. The rule excludes all thinking-off S6 speed rows (8 per model).
- **H1 inference:** overall-score differences are CI-only and have null p-values. Suite rows use an exact task-cluster sign-flip test of net binary discordance (each task, with all its seeds and, in pooled rows, both thinking modes, is one randomization unit; the test assumes the two models' outcomes are exchangeable within a task under the null) with Holm adjustment in three separate families, each spanning all comparisons: the thinking-on suite rows, the thinking-off suite rows, and the pooled suite rows. A suite row names a direction only when the mean-score difference and the exact-pass net discordance favor the same model (analysis v13); in this analysis that rule changes no verdict.
- **Post-hoc significance-test change (analysis v11 to v12):** after the results were seen, the suite-row test was changed from a pair-level exact McNemar test, which counted every seed and thinking-mode repeat of a task as an independent trial, to the task-cluster test above. Differences, confidence intervals, sample sizes, scores and hypothesis verdicts are unchanged; suite-row p-values changed, and two thinking-on `s5_ifeval` verdicts changed. The C1 (M1 vs M3) verdict went from `a_higher` (v11 Holm p 0.000917) to `no_significant_difference` (Holm p 0.174), because its discordant results are concentrated in a few tasks. The C2 (M2 vs M1) verdict went from `no_significant_difference` (v11 Holm p 0.0736) to `a_higher` (Holm p 0.049, just below 0.05), because tasks whose discordant results cancel exactly (net discordance zero) no longer count as evidence, while tasks with discordance in both directions still contribute their net count; this verdict is borderline and should not be presented as a robust finding. Thinking-off and pooled `s5_ifeval` verdicts and all other suite verdicts are unchanged.
- **Small coding and tool-use samples:** `s1_coding` has only 2 distinct tasks (16 graded results per model) and `s2_tools` only 2 (16 graded results per model), counted across seed sets, thinking modes and repeats. Two tasks cannot establish general coding or tool-use ability. The M1-versus-M3 coding and tool-use intervals are degenerate (`[0.0, 0.0]`): every paired outcome was identical, so the zero width reflects the two tasks, not certainty that the models are equal. The other pairs' intervals on these suites reach 0.
- **Long-context scope:** the 65,536-token bucket combines needle retrieval, multi-hop, and aggregation tasks; do not interpret it as needle-only accuracy.
- **Missing VRAM telemetry:** the serving backend exposed no VRAM or offload telemetry (`peak_vram_gb` is null for every model), so this study establishes no memory budget.
- **Unverified licenses:** exact derivative model licenses were not verified; consult each model card and upstream terms before reuse.
- **Observed failures:** one public M3 logic-grid record returned an empty completion (0 tokens after 15.47 seconds) and received a format-miss score of 0. One M2 tool trace asked for an ID without making a tool call, incorrectly assuming `find_user` needs one; that tool requires a `name`.
- **TTFT scope:** pooled all-suite mean TTFT mixes reasoning modes and suites; it is not a per-mode estimate.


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



<!-- crucible-generation-sha256: d943b64aee107068403bf4730b5449031aa2acfd86e2e779b25a8e246a138d52 -->
