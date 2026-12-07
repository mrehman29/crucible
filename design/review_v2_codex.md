# WP0 independent design review — Round 2 (Codex)

Scope: updated design frames and exports, `sample_data.py`, `sample_data_study2.py`, `bootstrap.py`, `contract-gaps.md`, `response_v1.md`, and the screen spec, checked against PLAN.md A5–A6 and Part B.

## Findings

### R2-01 — resolved — Preflight launch state is consistent

**Frame:** `design/frames/03-screens__s09-run-launcher-preflight-1440.png` versus `design/frames/04-states__st07-wrong-model-loaded-run-launcher.png`.

**Round 1 evidence:** Earlier S09 and ST07 exports classified the same M1/M2 mismatch differently.

**Round 2 re-verification:** Updated S09 at nodes `18:2239` and `28:5956` now shows M1 loaded and passing, with only mid-run operator steps for M2/M3; launch is enabled. ST07 at `29:1016` still shows the wrong M2 loaded, `model_loaded: Fail`, and launch disabled. The updated S09 copy says operator steps only describe mid-run switches, consistent with G07 and A5.8.

### R2-02 — resolved — Private-seed HMAC key dependency is explicit

**File/frame:** `design/contract-gaps.md` G05, G07, G23; private-seed preflight in `design/frames/03-screens__s09-run-launcher-preflight-1440.png`.

**Round 1 evidence:** G23 required the key, but the env status and preflight behavior did not define the missing-key case.

**Round 2 re-verification:** `CRUCIBLE_SEED_HMAC_KEY` now appears in G05 env status without values, G07 preflight fails if either it or `CRUCIBLE_PRIVATE_SEEDS` is unset, PLAN A5.8 records the same rule, and S09 (both widths) shows both variable names as required. ST07 also shows the two-variable preflight detail. The private-seed builder status refers to these env-var names without exposing values.

## Review checks

- **Round 1 response:** X-01 and C-01–C-17 are addressed in the response; the C-18–C-29 notes identify deferred items. The inspected updates include the keyed HMAC rule, context validation, corrected error percentages, 7-check preflight, and valid YAML preview.
- **Bootstrap/sample data:** Both generators use deterministic percentile bootstrap sampling (B=4000) with shared task indices for paired model differences. Regenerated JSON matched the checked-in JSON byte-for-byte. Values inspected on S11, S12, and S13 match the current sample data; suite scores and pass counts follow G26.
- **Coverage/exports:** `build_coverage.py` completed successfully and found 49 PNGs for 49 frames, covering all 73 mapped functions across 13 A6 areas.
- **Other inspected layouts/states:** Home at 1024/1440, model detail, hosts, study builder, results at 1024/1440, 5-model results, comparisons, wrong-model, context-overflow, private-seed, paused, interrupted, resumed, and state-matrix frames. No additional clipping, overlap, or placeholder text found in these frames. Status uses icon and text.
- **Contracts and sample realism:** The gaps cover the additional API behavior needed by the screens, sample totals reconcile (11,448 includes S6; 1,818 is the graded-task subset), and the QuantDuel comparisons follow Part B's model labels and pairings.

## Final re-verification

Both Round 2 findings are resolved in the updated contract text and re-exported frames. R2-01 and R2-02 are consistent across the reviewed S09/ST07 exports, `design/spec.md`, `design/contract-gaps.md`, and PLAN A5.8. No additional issue was found in this targeted re-verification.

VERDICT: APPROVE
