# PR8 final consolidated correction — developer self-check

VERDICT: DEVELOPER REQUIRED CHECKS PASS — AUTHORIZED SERIAL RETEST actual0.
Observed 754 passed / one dependency warning. Original full actual1 and all failure
logs remain preserved, not relabelled0; this is not targeted-equivalent full PASS.
Developer evidence only, not independent source or QA approval.

## Identity / authority

- Starting SHA/tree: `acb7fd591c9a6b2014acf10662bcfc33e4120a5d` /
  `42f9c46793277eb1d9ef385692f2cba9f61ffe31`; clean base verified.
- Approved 121-line plan SHA256:
  `8986a6bf04bdfb1016285322b93a1657f6c1eb012327a47fd01e211e61341862`,
  `../worktrees/pr8-final-correction-plan.md`. Coordinator explicitly authorized
  one correction after eligible different-family approvals and settled old-head QA.
- Sole editor. No model calls, new agents, private contexts, authentic raw/curated
  writes, package/UI regeneration, schema/estimator/cap/containment/atomicity changes,
  push or merge.
- Historical acb format FAILED and was masked by aggregate shell status, then
  misrecorded as0. `selfcheck-PR8-round4.md` now explicitly corrects that history.
  Original `/tmp/opencode/pr8-round4-format-final.log`, audit ledger and old frozen
  identity remain unchanged; no claim that the old formatter command passed.
- New exact commit/tree, source/assets and this report's hashes will be recorded in
  `/tmp/opencode/pr8-final-frozen-identity.json` after the single owned-file commit.
- Final held source/assets **775 paths**, SHA256
  `626f0f6c3e169185a884271d2c0c348031171ef84cd08087438bdd9dfc757cad`,
  `/tmp/opencode/pr8-final-source-assets-corrected.json`; this live selfcheck is excluded.
  New `hold-before` command's captured actual_returncode0 verifies the hold,
  exact package/UI/design bytes, and statistics/loader/schema/routes byte carry.

## Implemented whole class

| Item | Current implementation / evidence |
|---|---|
| FMT / evidence | One missing blank line repaired. Historical report corrected. New recorder captures each actual returncode beside immutable raw stdout/stderr/status JSON; no hard-coded0 or final-shell substitution. |
| F1/F2/N-a/TG2 | Shared metadata-only first nonlink occupying prefix/leaf classifier; stable exact quoted root-relative token. Analysis preflight, required chart/report summary input and ZIP directory checks use precise remove/rename FIRST, then validated recovery. No duplicate analysis/analysis, appended /. or nonexistent child. Configured root itself has safe directory wording. |
| Pre-fstat sockets / swaps | Prefix lstat identifies static socket/special input without opening/reading. Captured nonregular fstat raises narrow typed cause; ENXIO/ENODEV/ENOTDIR only may consult safe metadata after failed open, without read/reparse/hash/follow to learn type. Captured descriptor cause retains selected leaf identity. |
| Missing/corrupt/link controls | Missing/regular malformed summary keeps scoped force recovery. Replaceable cache symlink keeps force/atomic-entry policy and outside target unchanged. Denied/invalid/escaping/link mappings remain distinct. ZIP never globally requires summary; report/chart do not globally require unrelated persisted charts. |
| TG1 | Actual TCP studies alias chart/ZIP controls, canonical filename and intended request-identity/route-resolution mutants. Existing production route identity remains byte-unchanged. Unknown/escaping controls; analysis alias/name mismatch422 stays a policy FU. |
| Existing 32 / G1 / R-a | Same 32 reserved analysis destinations and prior report publication/lock/capture policy retained. Linked report components403; unsafe captured fact_check symlink409 pinned separately. No change to estimator/publication algorithms. |
| T1 | FIFO unsafe-reader mutants now swap AFTER metadata so a new prefix guard cannot falsely stand in for descriptor safety. Bounded owned-child TCP tests identify consumer readiness, assert completion/failure, terminate/kill/reap on deadline. Four separate actual pytest exit1 records retained. |
| N-b/c/d/e/f | Direct render_all lacks requested-run context, kept pooled; normal analysis preflight retains run. Semantic renderer-shape error remains safe generic500. Expected trusted-loader422 diagnostics remain outside unexpected-only G2, tracked as trusted-runtime FU with privacy claims limited. Exact current NUL/report-link403 and sidecar409 preserved; no safety rollback. |

## Actual command evidence

All commands use `.venv/bin/python` from this clone unless stated. Logs and tools
are under `/tmp/opencode`, separate from this report.

| Evidence | Actual result / scope |
|---|---|
| `pytest analysis/tests/test_final_occupancy.py -q -x --basetemp=/tmp/opencode/pr8-final-development` → `pr8-final-development.log` | **exit0: 38 passed**, one dependency warning, 44.18s |
| Expanded selected new/adjacent tests → `pr8-final-development-expanded.log` | **exit0: 55 passed / 47 deselected**, one warning, 84.11s |
| `ruff-development2.log` | **FAILED** E501 test_final_occupancy.py429, 103>100. Preserved; patched afterward. It is NOT final lint PASS. |
| New individual `ruff check .` → `pr8-final-ruff.status.json` | **actual_returncode0** after patch; raw stdout/stderr hashes captured |
| New individual `ruff format --check .` → `pr8-final-format-preflight.status.json` | **actual_returncode0**, separate new command; does not repair/relabel the historical failed formatter |
| New individual `mypy crucible scripts` → `pr8-final-mypy.status.json` | **actual_returncode0**, 44 source files |
| New individual `npm run check:api` from console → `pr8-final-api-client.status.json` | **actual_returncode0**, client/stored contract check |
| Four after-metadata restored-reader commands → `pr8-final-reader-mutant-{template,preview,zip,chart}.status.json` | each **actual_returncode1 / expected1**, named consumer-ready deadline failure. Outer recorder0 means expected mutation failure, never product PASS/timeout refusal |
| New two-file adjacent development → `pr8-final-final-adjacent-development.status.json` | **actual_returncode0: 102 passed**, one warning, 141.46s pytest terminal; recorder142.265s includes launch overhead |
| Separate final format check → `pr8-final-format.status.json` | **actual_returncode0**, new command with raw logs; old format failure remains unchanged |
| Live OpenAPI equality → `pr8-final-live-api.status.json` | **actual_returncode0**, live equals stored equals acb contract |
| Recorder negative/success control → `pr8-final-recorder-{negative,success}.status.json` | deliberate command7 / later separate0, first expectation remains false; evidence self-test, not product checks or masked status |
| Sole final 15-file suite → `pr8-final-python-final.status.json` | **actual_returncode1 / expected0, expectation_met=false: 752 passed, 2 CLI-oracle failures, 1 warning, 711.33s**; immutable full log retained |
| Corrected CLI oracle target → `pr8-final-cli-oracle-retest.status.json` | **actual_returncode0: 5 passed / 76 deselected**, 14.06s; whitespace normalization only, product command and scope unchanged |
| Checks after test-oracle correction → `pr8-final-{ruff-after-oracle,format-after-oracle}.status.json` | each **actual_returncode0**, separate new commands |
| Post-test corrected hold → `pr8-final-hold-corrected.status.json` | **actual_returncode0**; only test_captured_round3.py differs from initial hold; product bytes/AST and raw/curated/package/UI unchanged |
| Lock / cleanup → `pr8-final-{lock-final,cleanup-final}.status.json` | each **actual_returncode0**; two serialized control commits and whole-lock/early-release mutants; owned cleanup only, no global-process absence claim |
| Authorized serial 15-file retest → `pr8-final-python-final-retest.status.json` | **actual_returncode0 / expected0: 754 passed, 1 warning, 732.56s**; recorder733.434s includes launch overhead |
| Fresh final Ruff/format/mypy → `pr8-final-{ruff-final,format-final,mypy-final}.status.json` | each **actual_returncode0**, separate commands; 199 formatted / 44 typed files |
| Fresh final API/live schema → `pr8-final-{api-client-final,live-api-final}.status.json` | each **actual_returncode0**, live equals stored equals acb schema; no regeneration |
| Fresh lock and post-retest hold/cleanup → `pr8-final-{lock-retest-final,hold-final,cleanup-retest-final}.status.json` | each **actual_returncode0**; source/assets/AST/raw/curated verified after retest; owned cleanup only |

Recorder:
`.venv/bin/python /tmp/opencode/pr8-final-record-command.py <label> <expected> <cwd> <command...>`.
Each status includes actual command, cwd, actual returncode, expected returncode,
elapsed time, raw stdout/stderr paths and their hashes. Existing records cannot be
silently overwritten. Exact arguments are in the JSON; no aggregate status certificate.

## Completed jobs / remaining independent gates

- **No active developer job.** The first final full suite completed exit1.
  Its raw log shows correct scoped CLI commands wrapped by Rich between `run1` and
  `--force`, failing two legacy raw-substring assertions (leaderboard/manifest cases).
  The sole correction normalizes whitespace while preserving the exact command assertion;
  all five target cases pass. No product source changed after the full run.
- Targeted adjacent checks, live API equality and exact byte/AST carries/hold completed.
  Recorder negative control explicitly retains7 even after the separate success0.
- Source/tests/report draft were held during the first final suite. The test-only oracle
  correction followed completion, then targeted checks and a fresh corrected hold.
- The first full command's recorded exit1 is NOT relabelled0. Coordinator authorized
  one serial full retest; it observed actual0/754 PASS. Fresh unique logs/status/basetemp
  preserve both runs. No duplicate concurrent job or targeted-equivalent waiver.
- Intended final suite extends the prior 14-file list with
  `analysis/tests/test_final_occupancy.py`; no model/benchmark or package comparison job.
- Package/UI/design and authentic raw/curated exact unchanged verification completed
  before and after the full run and after the test-only correction.
  No regeneration authorized. Carry only exact byte/AST scope, not changed-backend QA.

## Exact byte/AST carry before final suite

`pr8-final-hold-before.stdout.log` and its status record prove:

- Authentic raw **20,659 files**:
  `ed69404fc75b867f6f8048c3c1d8ab4ffa22e1cee4c46d4c2006195538491b2c`;
  publication **42 files**:
  `35ed7030326c5a84668845403cfd62e629a66fb743e380ddf0a5ad05bc7bf92f`, unchanged.
- Every inventoried console/console_dist/design file byte-equal to the acb hold.
  Old package9/design49/UI108/journey11/CSV4 can carry for those bytes only, never
  as certification of changed backend error/recovery behavior.
- Statistics, loader, schema, stored OpenAPI and API routes bytes equal acb.
  ASTs unchanged for `_figure`, `_caption`, `render_chart`, `render_all`, `_write_once`,
  `_CapturedTemplates`, `_preflight_report_destinations`, analysis/publication locks
  and known-chart-study validation; each AST digest is in the hold log.
- All original acb identity log hashes, including the FAILED format log, unchanged.

## First final suite — recorded failure preserved

```sh
.venv/bin/python -m pytest \
  analysis/tests/test_charts.py analysis/tests/test_bundle_bound_round2.py \
  analysis/tests/test_public_snapshot.py analysis/tests/test_report_bundle.py \
  analysis/tests/test_report_evidence_round2.py analysis/tests/test_load.py \
  analysis/tests/test_captured_reads_round2.py analysis/tests/test_stats.py \
  analysis/tests/test_reports.py analysis/tests/test_finite_round2.py \
  analysis/tests/test_captured_round3.py analysis/tests/test_errors_round4.py \
  analysis/tests/test_final_occupancy.py tests/test_api.py \
  tests/test_security_integrity.py -q \
  --basetemp=/tmp/opencode/pr8-final-python-tests
```

Executed through the single-command recorder under label `python-final`; actual exit
and immutable stdout/stderr hashes are in `pr8-final-python-final.status.json`.
No source writes/regeneration during this one final 15-file run.

The initial hold remains `2afae866bd8b883e1a1696e23121ce165fe055d129909da9191b0df79609a3aa`.
The current **775-path** corrected hold is
`626f0f6c3e169185a884271d2c0c348031171ef84cd08087438bdd9dfc757cad`,
`/tmp/opencode/pr8-final-source-assets-corrected.json`. Only the CLI whitespace
oracle file differs; no product source, schema, estimator or package/UI bytes changed.
This was equivalence evidence for the coordinator decision, not a self-granted waiver.
The coordinator authorized one serial full retest using the same 15-file
command with `--basetemp=/tmp/opencode/pr8-final-python-retest`, recorded under
`python-final-retest`. Source/tests/report draft held throughout; no concurrent edits.
Actual exit0/754 PASS recorded after completion. Its shell
`sh_28d320cfa001vbt6mzoz0n1fNA`, PID3863795 completed; no source writes during the run.
Raw stdout hash `9914053770f89f6e119a7717f944c1e0fee45655711c918935b24b0cc97960ee`.

## Mandatory matrix / honest limits

| Area | Developer disposition / independent limits |
|---|---|
| Validation/order, input identity, files/path error mapping | Targeted TCP/CLI controls, first-entry/no-open and full retest PASS |
| Report generation/bundle binding | Existing algorithm/canonical schema unchanged; full retest PASS |
| Publication/cleanup/concurrency | No atomicity/parent-race change; bounded children reaped; final real-lock/mutation and cleanup records actual0 |
| Statistics/telemetry | No statistics/loader/schema edits; exact byte/AST proof PASS; semantic renderer shape not newly certified |
| UI/design/privacy/curated | No package/UI/schema/private identity changes; exact carry hashes PASS; trusted-loader diagnostic FU explicitly outside claim |
| Preview/ZIP/recovery | New exact-entry/alias/filename and captured-status controls PASS; independent changed-backend QA still required |
| Docs/evidence | Old format/status contradiction corrected, not erased; each new actual status captured; authorized full retest PASS |

Old 711-test PASS is historical, never a waiver for this candidate. Claude quota
remains BLOCKED: no funds/bypass and **no mandatory Claude coverage waiver**.
Independent fallback tooling/validation and QA preparation are not source/QA approval.
New-head two cumulative source reviews, changed/unfinished independent QA,
coordinator and full143-claim CodeRabbit/hosted-CI reconciliation remain required
before any push. Never merge.
