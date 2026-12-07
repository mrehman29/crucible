# WP0 independent design review — Codex

Scope: exported PNG frames and design documents reviewed against `PLAN.md` A5–A6 and Part B. I verified the frame manifest, PNG presence, sample data JSON, and the computations in both sample-data generators. The coverage generator reports 73 functions across 13 A6 rows and all 49 manifest exports are present.

## Findings

### X-01 — should-fix — CI method is presented inaccurately

**Frame/file:** `design/tools/sample_data.py`; `design/tools/sample_data_study2.py`; S11/S12/S13 and other analysis frames, including `design/frames/03-screens__s11-results-leaderboard-1440.png`.

**Evidence:** The generators calculate intervals with a normal approximation (`p ± 1.96 × SE`); `sample_data.py` explicitly documents that these are not bootstrap intervals. The exported frames and `spec.md` call them “95% bootstrap CI”, while PLAN Part C2 requires 95% bootstrap CIs. The displayed interval values are internally consistent with the supplied counts, but their stated method is not.

**Fix:** Either generate the illustrative intervals using the specified bootstrap method, or label them as approximate illustrative 95% CIs in every frame/spec location that exposes them. Keep “bootstrap” for actual analysis results only.

## Review checks

- **Coverage and exports:** `build_coverage.py` completed successfully: 73 functions mapped, 49 frames listed; each manifest PNG exists. Key A6 areas and the 5-model scaling frame are represented.
- **API/contracts:** Screen actions that need behavior beyond A5.7 are generally called out in G01–G25. The docs name env-var keys only and describe masking private-seed content. No unlisted frame data dependency was found in the inspected screens.
- **Sample consistency:** Leaderboard scores, suite values, comparisons, thinking deltas, error totals, efficiency figures, and the live progress matrix agree with the supplied sample data and generators. The 11,448 run total correctly includes S6 measurements (1,908 per model × mode); the 1,818 graded-task count excludes S6 and is labeled that way.
- **Visual/layout:** Inspected 1024 results, launcher, and monitor frames, the 5-model results frame, comparisons, and private-seed state. No clipped or overlapping content or leftover placeholder text found in those exports. Status indicators use icons and text.

VERDICT: CHANGES NEEDED
