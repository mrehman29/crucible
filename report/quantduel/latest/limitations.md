## Limitations

- This report summarizes 20592 result records from the supplied tasks, seeds, models, and environment; it does not establish performance on other workloads or environments.
- Confidence intervals quantify uncertainty under the analysis resampling design. They do not remove limitations from task coverage, sample size, or model and serving configuration.
- Comparisons describe observed results under the recorded conditions and should not be read as causal effects of model size, quantization, or reasoning mode.
- Missing telemetry is reported as unavailable and is not treated as zero. Error outcomes are reported separately from incorrect answers.

## Study-specific caveats

- **H2 filter sensitivity:** the decode-window filter (`latency_s - ttft_s < 0.05s`) was selected after viewing results. The unfiltered pooled speed ratio was about 0.86× (H2 rejected); the filtered paired estimate is 2.54× (supported). All thinking-off S6 speed rows (8 per model) are excluded.
- **H1 inference:** overall-score differences are CI-only and have null p-values. Suite rows use exact McNemar tests with Holm adjustment within each mode's suite-row family.
- **Long-context scope:** the 65,536-token bucket combines needle retrieval, multi-hop, and aggregation tasks; do not interpret it as needle-only accuracy.
- **Hardware and licensing:** VRAM/offload telemetry was unavailable, so this study establishes no memory budget. Exact derivative model licenses were not verified; consult each model card and upstream terms.
- **Observed failures:** one public M3 logic-grid record returned an empty completion (0 tokens after 15.47 seconds) and received a format-miss score of 0. One M2 tool trace requested an ID required by `find_user` without making a tool call.
- **TTFT scope:** pooled all-suite mean TTFT mixes reasoning modes and suites; it is not a per-mode estimate.
