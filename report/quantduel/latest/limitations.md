## Limitations

- This report summarizes 20592 result records from the supplied tasks, seeds, models, and environment; it does not establish performance on other workloads or environments.
- Confidence intervals quantify uncertainty under the analysis resampling design. They do not remove limitations from task coverage, sample size, or model and serving configuration.
- Comparisons describe observed results under the recorded conditions and should not be read as causal effects of model size, quantization, or reasoning mode.
- Missing telemetry is reported as unavailable and is not treated as zero. Error outcomes are reported separately from incorrect answers.


## Study-specific caveats

- **H2 post-hoc speed filter:** the decode-window filter (`latency_s - ttft_s < 0.05s`, i.e. 50ms) was selected after viewing the results, so H2 depends on a results-seen analysis choice. Without the filter the pooled M1/M3 speed ratio was about 0.86× and H2 was rejected; with it the pooled paired estimate (both thinking modes and both seed sets of this analysis snapshot) is 2.54× and H2 is supported. The rule excludes all thinking-off S6 speed rows (8 per model).
- **H1 inference:** overall-score differences are CI-only and have null p-values. Suite rows use exact McNemar tests with Holm adjustment in three separate families, each spanning all comparisons: the thinking-on suite rows, the thinking-off suite rows, and the pooled suite rows.
- **Small coding and tool-use samples:** `s1_coding` has only 2 distinct tasks (16 graded results per model) and `s2_tools` only 2 (16 graded results per model), counted across seed sets, thinking modes and repeats. Two tasks cannot establish general coding or tool-use ability. The M1-versus-M3 coding and tool-use intervals are degenerate (`[0.0, 0.0]`): every paired outcome was identical, so the zero width reflects the two tasks, not certainty that the models are equal. The other pairs' intervals on these suites reach 0.
- **Long-context scope:** the 65,536-token bucket combines needle retrieval, multi-hop, and aggregation tasks; do not interpret it as needle-only accuracy.
- **Missing VRAM telemetry:** the serving backend exposed no VRAM or offload telemetry (`peak_vram_gb` is null for every model), so this study establishes no memory budget.
- **Unverified licenses:** exact derivative model licenses were not verified; consult each model card and upstream terms before reuse.
- **Observed failures:** one public M3 logic-grid record returned an empty completion (0 tokens after 15.47 seconds) and received a format-miss score of 0. One M2 tool trace asked for an ID without making a tool call, incorrectly assuming `find_user` needs one; that tool requires a `name`.
- **TTFT scope:** pooled all-suite mean TTFT mixes reasoning modes and suites; it is not a per-mode estimate.
