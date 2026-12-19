# PR8 round 2 self-check

VERDICT: DEVELOPER CHECKS PASS; S1/C1 GAP CLOSED; INDEPENDENT EXACT-SHA GATES REQUIRED.
This is developer evidence, not independent source-review or QA approval.

## Identity and restrictions

- Branch `feature/wp6_publish_docs`; starting HEAD `6bac259a6bf3888cc972e2a6e8f822ad2794e737`.
- All starting edits preserved; sole editor. No push/merge, real model calls, new agents,
  schema changes, authentic raw/cache writes or partial upload.
- Frozen candidate: **769 paths**, SHA256
  `b280f06e609b16cc0b4ffb2a2ca595e042f0fed25596254806e996db353bdb5f`,
  `/tmp/opencode/pr8-round2-source-assets-frozen.json`. Earlier holds are historical.
  Only stats.py and test_finite_round2.py changed since the formatted hold; package/UI
  bytes are exactly unchanged. Single commit identity is recorded externally below.
  The live selfcheck is intentionally excluded from this source/assets manifest.
- Final git SHA/tree will be recorded immediately after the single final commit in
  `/tmp/opencode/pr8-round2-frozen-identity.json` and the handoff. A committed file cannot
  embed its own commit SHA; the external identity record resolves that self-reference.

## Actual order / current job

1. Initial targeted evidence: 312 class1, 36/35 class1/2, 144 stats/finite, 48 allpath,
   eight UI transitions, 49 Vite design captures. Historical, not final acceptance.
2. First 12-file adjacent suite completed **exit0: 562 passed in 518.77s**,
   `/tmp/opencode/pr8-round2-adjacent-full.log`; one dependency deprecation warning.
3. Added finite `parse_float` for `1e999`, weighted-product fallback, precise ratio
   failure causes/counts, README capture-parent and truthful-limit copy. No estimator,
   threshold, version or schema change. Final finite/status target command exits0.
4. Current-source QuantDuel + fresh `_ci_smoke` comparison completed **exit0**:
   `/tmp/opencode/pr8-round2-ordinary-current.log`, 20,592/12 records, both pairs
   byte-identical. This preceded the final diagnostic-only refinement.
5. Literal README recipe completed **exit0**, then package build **exit0**, packaged
   real-HTTP acceptance **exit0**, packaged 49-frame design **exit0**, then source/assets
   manifest hold. Source/assets have not been edited since that hold.
6. Final pure-summary comparison completed **exit0**:
   `/tmp/opencode/pr8-round2-ordinary-final.log`, 20,592/12 records, both pairs byte-identical.
7. Supplemental full-renderer job completed **exit0**, 20,592/12 original/new byte-identical
   pairs; `/tmp/opencode/pr8-round2-ordinary-full-renderer.log`. No ordinary numerical drift.
8. Repository CI `ruff format --check .` found six owned files; corrected with patch only.
   All six syntax trees proved unchanged. Ruff check/format and mypy (44 source files)
   now exit0; model-name check exit0. No unrelated files changed. Packaged real-HTTP
   acceptance rerun on formatted source: **9 passed**, `pr8-round2-packaged-final.log`.
   The actual package bytes and design sources/baselines were unchanged by formatting.
9. **Completed formatted-source full-renderer rerun (exit0)**:
   `.venv/bin/python /tmp/opencode/pr8-round2-ordinary.py > /tmp/opencode/pr8-round2-ordinary-final-formatted.log 2>&1`,
   shell `sh_28bb2047f001mCTd6Fmwf3uHGR`, PID3228771 exited. Both 20,592/12 pairs
   byte-identical, raw/curated unchanged. No redundant comparison launched.
10. One concrete remaining S1/C1 case reproduced while checking the required weighted path:
    valid bounded B score `5e-324` yields the correct null point/whole CI but falsely reports
    its positive denominator as nonpositive, suppressing the required aggregate warning.
    Ordinary control point2/CI[2,2] passes. Historical reproducer command exit1:
    `/tmp/opencode/pr8-round2-weighted-denormal-reproducer.log`. This is not ordinary
    numerical drift or an out-of-range score injection. Fix cause/count diagnostics and
    its regression is now closed: positive B is classified as aggregate-not-representable,
    not denominator-nonpositive; null point/whole CI remain unchanged and warning count
    is preserved. One/two-task admitted controls and cause mutation pass.
11. Final targeted finite command **exit0: 22 passed in 6.53s**,
    `pr8-round2-finite-final.log`; ordinary two-task CI explicitly [2,2].
12. Refined lock command **exit0**, `pr8-round2-lock-process-final.log`: two control
    writers serialized with two locked commits; whole-lock removal killed; release after
    captured read killed with two unlocked commits and lost contender section.
13. Final explicit 12-file Python command **exit0: 571 passed in 499.59s**, one dependency
    deprecation warning, `pr8-round2-adjacent-final.log`. Ruff check/format and mypy
    final-freeze logs pass (195 formatted files, 44 typed source files).
14. Final hash/cleanup command **exit0**, `pr8-round2-final-freeze.log`: authentic hashes
    unchanged; ports5189/5191 closed; zero remaining owned private copies; zero foreign
    processes killed. No package/UI regeneration or authentic raw/cache writes.

## Completed checks (commands run from clone unless noted)

Python script rows use `.venv/bin/python /tmp/opencode/<name>.py`.
Console commands run from `console`; design capture/comparison runs from owned
`/tmp/opencode/pr8-round2-design/console`.

| Command / evidence | Actual result |
|---|---|
| `pr8-round2-literal-recipe.py` → `pr8-round2-literal-recipe.log` | Four literal `uv run` analyze/report/capture/pinned-bundle commands exit0; independent captured hashes and archive bytes verified; 12 public synthetic records |
| `npm run build:package` → `pr8-round2-build-package.log` | exit0; actual `crucible/console_dist` replaced once, secret/model-name package scan passed |
| `playwright test --config /tmp/opencode/pr8-round2-packaged.config.ts` → `pr8-round2-packaged-retest.log` | **9 passed**: 15 exact generated→preview→download cells, named private metadata/API/DOM controls, four views × both directions held→realHTTP503→recovery; actual packaged bytes, not Vite |
| Same packaged command on formatted candidate → `pr8-round2-packaged-final.log` | **9 passed**, source/assets not edited during the command |
| `playwright test --config /tmp/opencode/pr8-round2-packaged-design.config.ts`; `node scripts/compare-design.mjs` | exit0; **49 fresh packaged captures**, unchanged 0.01 tolerance and original comparator/baselines; `pr8-round2-packaged-design-{captures,compare}.log` |
| `npm run test`, `npm run check:api`, `npm run lint` (final) | all exit0; **108 unit tests**; `pr8-round2-final-{ui-unit,check-api,ui-lint}.log` |
| Repository `ruff check .`, `ruff format --check .`, `mypy crucible scripts` (retest) | exit0; **195 formatted files**, mypy **44 source files**; `pr8-round2-final-{ruff,format,mypy}-retest.log` |
| Full Vite journey → `pr8-round2-ui-journey-full.log` | **11 passed**; source-level corroboration, separate from packaged acceptance |
| Browser requested-scope mutations → `pr8-round2-ui-mutations.log` | **8 detected**, all four views/both directions; actual source-response mutation at the intended held boundary |
| Actual CSV downloads → `pr8-round2-csv-retest.log` | **4 passed**, Results/Efficiency both directions; retained bytes unchanged held/failed; recovered filenames/navigation switch scope |
| `pr8-round2-fraction-draws.py` → `pr8-round2-fraction-draws-final.log` | **60,006 observed/draw values** independently checked on summed-ratio path; numerator/denominator/both/cancellation/normal; undefined case exactly 2,550 draws, whole CI withheld. Separate weighted denormal gap closed by final finite controls/mutation |
| `pr8-round2-weighted-draws.py` | **10,001** bounded-score/extreme-weight observed/draw values match Fraction oracle; removed-safe-weighted-product mutation killed |
| `pr8-round2-http-telemetry.py` → `pr8-round2-http-telemetry-real-charts.log` | **7** actual loader→strictJSON→HTTP200→report200 cases, real chart renderer enabled: TTFT/speed/VRAM, huge completion/reasoning/offload integers, normal |
| `pr8-round2-descriptor-process.py` | **10** real-process FIFO/symlink refusals + **10** NOFOLLOW/fstat mutation kills, five input roles |
| `pr8-round2-descriptor-snapshot.py` | **5** descriptor-byte snapshot controls + **5** second-open mutation kills; **1** NONBLOCK flag-boundary mutation kill, no timeout counted as a refusal/kill |
| `pr8-round2-producer-swaps.py` → `pr8-round2-producer-swaps-retest.log` | FIFO/symlink typed409, unchanged prior report/charts; both corresponding mutants killed |
| `pr8-round2-caveat-swaps.py` | FIFO/symlink typed422, unchanged report tree; both corresponding mutants killed |
| `pr8-round2-alias-walk.py` | **3** selected aliases refused, **2** allowed ancestor controls, **2** deterministic walk/removal faults typed |
| `pr8-round2-readonly-cli.py` | All **3** real CLI paths refuse read-only parent with error/exit1/no traceback/no output; unrelated sentinel unchanged |
| `pr8-round2-lock-process.py` → `pr8-round2-lock-process-final.log` | exit0; two real writers: control serialized/2 locked commits, whole-lock removal killed; refined release-after-captured-read mutation killed |
| `pr8-round2-publication-process.py` | **7** real-child commit/fault controls + **3** mutation kills; ENOSPC/fsync/interrupt, postcommit warnings, original error/leftovers/sentinel |
| `pr8-round2-capture-interrupt.py` | **5** real-child interruption boundaries + **5** safe retries; original KeyboardInterrupt plus actual cleanup leftovers named |
| `pr8-round2-canonical-mutation.py` | Exact-fact tamper refuses on all **3** CLI paths; disabling only shared marker recomputation accepts each and is killed; original report pin unchanged |

Logs and public synthetic test tools are retained under `/tmp/opencode`; no private fixtures
are archived into package/release artifacts.

## Raw, curated and ordinary evidence

- Final pure-summary QuantDuel original/new SHA256:
  `e374b180f23ec378dcf03f90e16f704e5a5490a6c1982363b8509449b3b541ca`.
  Fresh 12-row `_ci_smoke` original/new:
  `90eb74bcefe289401825702885ff95684eb956a414bea846179a394f9d527e20`.
  Both byte-identical, no numerical drift; original/new recomputed in the same owned root,
  never reused cached summaries. Full-renderer supplemental also completed exit0:
  QuantDuel pair `8366ae6acfd975d7430e28c43ffc74a6ddc6e0f0aba58eb016a50b1fb08f1c6c`,
  smoke pair `dce9d7d206a81d27f34fa3fac7d90d4a0ac78bf173ced3b0c19ed9e2d1102e60`.
  Final formatted renderer pairs: QuantDuel
  `29580dd046cca31b0f6703ad1093ad25293fabefba58fdadd128995ed5080157`;
  smoke `1a72188a8d2229ca985266a20e1b30d6122ebf90848b1bfe20d54003af242062`.
  Both pairs byte-identical (exit0). Later changes are diagnostic-only and their ordinary
  control passes; no redundant full-renderer comparison claimed.
- Authentic raw **20,659 files**, before/after manifest
  `ed69404fc75b867f6f8048c3c1d8ab4ffa22e1cee4c46d4c2006195538491b2c`, unchanged.
  Publication directory **42 files**, before/after manifest
  `35ed7030326c5a84668845403cfd62e629a66fb743e380ddf0a5ad05bc7bf92f`, unchanged.
- Original **45-file** curated manifest also independently verified unchanged:
  SHA256 `939b3239178c54d63001d0c2b5cf6d76177088120ce38425852aa454ee4c3f35`,
  `/tmp/opencode/pr8-round2-curated-45.log`; includes three study source documents.
- Completed owned sensitive copies disposed after hashes; zero private copies remain.
  Hash/count-only authentic logs; original API/cache unused.
- Owned synthetic leftovers investigated/disposed; ports 5189/5191 verified closed, **zero
  foreign processes killed**, `/tmp/opencode/pr8-round2-owned-cleanup.log`. Reverify at handoff.

## C01–C17 and mandatory matrix (developer mapping; independent QA still required)

All named repository tests below are in the passing final adjacent suite. This table maps
developer targeted/unchanged-byte evidence, not independent QA approval.

| AC | Named evidence / disposition |
|---|---|
| C01 | `test_generation_marker_covers_statuses_caveat_source_and_chart_inventory`; allpath bound-input tests; three-path canonical mutation |
| C02 | `test_malformed_provenance_is_refused_before_any_render_or_write` (all five templates, both scopes); `test_report_endpoint_refuses_malformed_provenance_with_409_and_writes_nothing` |
| C03 | `test_a_suite_named_like_the_overall_metric_keeps_a_distinct_row_identity`; `test_summary_rows_use_identity_not_metric_names`; independent cluster/Holm/swap controls |
| C04 | Same malformed-provenance matrix; `test_absent_version_is_legacy_but_present_null_is_refused`; status/depth/type mutations |
| C05 | `test_raw_timings_that_overflow_are_excluded_and_the_summary_stays_strict_json`; `test_decode_window_threshold_is_unchanged_in_recorded_microseconds`; real telemetry/ordinary/Fraction controls |
| C06 | `test_pooled_and_explicit_run_scopes_differ_on_a_one_run_study`; `test_caveats_bound_to_one_run_are_omitted_for_a_different_scope`; real caveat swaps |
| C07 | `test_templates_and_native_includes_are_read_once_and_hashed_as_compiled`; captured raw/model fingerprint tests; descriptor snapshot mutation |
| C08 | `test_concurrent_report_writers_keep_both_fact_sections`; final real two-process whole-lock/after-capture early-release controls pass |
| C09 | `test_reports_do_not_claim_the_current_method_for_unknown_analysis_versions`; current/legacy template controls; inference-method prose/guards unchanged |
| C10 | Literal recipe; `test_report_generation_never_writes_a_published_copy` (default and explicit run); 45-file curated hashes |
| C11 | `test_runtime_report_root_tracks_only_templates`; `tests/test_security_integrity.py` NUL-safe indexed-path/adversarial controls; those policy guards unchanged |
| C12 | `test_suite_rows_withhold_direction_with_one_task_cluster_despite_mcnemar`; `test_summary_states_the_direction_reason_only_after_both_gates`; Fraction whole-CI and reason/count controls |
| C13 | `test_cleanup_failure_after_the_commit_is_a_warning_and_the_archive_stands`; precommit/leftover tests; real-child fault/mutation controls |
| C14 | `test_directory_form_links_are_refused_before_normalization`; HTML/CommonMark/traversal controls; grammar/normalization checks unchanged |
| C15 | `test_an_interrupted_capture_leaves_no_review_folder`; `test_capture_rollback_keeps_the_original_error_and_lists_real_leftovers`; five actual interruption/retry boundaries |
| C16 | `test_an_occupied_output_name_is_never_followed_or_replaced` (six types); descriptor/alias/readonly controls; supplied-name/no-overwrite guards preserved |
| C17 | Actual packaged four-view realHTTP held/failed/recovered tests, 15 preview/download cells; eight per-view source mutations; four actual CSV controls; known private metadata/public-control checks |

Mandatory rows covered by the mapping: validation/order C02/C04; source identity C07;
generation/bundle C01/C06; file/path safety C14/C16; publication/cleanup C13/C15;
concurrency C08; statistical semantics C03/C12; telemetry C05/G1/G4; UI C17;
preview C17; privacy known-field/API/marker controls + P1; curated C10/C11; docs/design
literal recipe + 49 packaged frames. No blanket “unimplemented” or unearned independent PASS.
Privacy claims are limited to named metadata keys, runner-persisted masked private seeds,
documented output masking and synthetic controls—not arbitrary-text/unknown-key scrubbing.

## Historical failures (superseded; not present blockers)

Stale class2 read hooks/NameError; one reason-string SyntaxError; import/line-length lint;
missing child payload/mode props; hidden option locator; bound-input error-wording assertions;
CSV fixture correctly reporting `thinking-all`; mutant-only os.open mode argument; Reports
test retaining run1 for pooled phase. Each was corrected transparently before its passing
retest. The first packaged run's scope409 was a correct product refusal, not a product defect.

## CodeRabbit and independent gates

Canonical historical ledger `/tmp/opencode/pr8-coderabbit-reconciliation.md` is COMPLETE:
90 inline bodies, 94 inline findings accounted for, 32 issue comments, **143 unique issues**;
**126** ledger entries fixed at6bac by code-read evidence, **15** adjacent residuals in scope.
No bot badge is proof and no final-HEAD CodeRabbit approval is claimed.

Local residual mapping: CR023/039 → navigation/retained scope/CSV/package controls;
CR029/144 → pooled-ID/ancestor/destination docs + literal recipe; CR055/057/133 →
finite observed/every-draw/huge-int/cache/writer controls; CR064/066/067/077/124 →
descriptor/producer sidecar+caveat captures, swaps and canonical binding; CR129 →
typed status/plain/depth allpath controls; CR141/143 → real readonly/commit/rollback/
interruption controls. Final-HEAD residual and unchanged-126 reconciliation belongs to
the independent source reviews/coordinator gate, not this developer's historical carry.

CR045 stays pre-existing and outside round2 under root PLAN's
`FU-CHART-SQUARE-ROUTE`; preserve documented ZIP limitation. Other named deferrals unchanged.
After the final commit: both cumulative source reviews on the exact SHA/tree, separate
changed-AC QA (571-cell tooling preparation is not acceptance), coordinator checks and
CodeRabbit/hosted CI remain required. No upload or merge authorized.
