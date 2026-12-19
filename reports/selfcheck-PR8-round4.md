# PR8 round4 developer self-check

VERDICT: HISTORICAL CHECK CLAIM CORRECTED — FORMAT FAILED AT acb7fd5.
The original format log reports one file would reformat / 197 already formatted.
Its nonzero exit was masked by later successful shell commands, then falsely recorded
as format0 in the original external identity. That historical identity and all failed
logs are preserved. See `/tmp/opencode/pr8-round4-evidence-audit.md`; the final correction's
new checks and identity, not this historical report, certify any subsequent candidate.
This is developer evidence, not independent source approval or QA acceptance.

## Identity and approved scope

- Base SHA/tree: `b139ec9e8bf897393335646dae57ea363b905aab` /
  `1af9612b321b9467598ee077a67730d9dc37947d`.
- Approved 173-line plan SHA256:
  `007388688eca6087d62f00c06e09e20f699652496c68d588ff88ccb6a4123f8d`,
  `../worktrees/pr8-correction-round4-plan.md`. Coordinator authorized one build after
  both final approvals and settled old-head QA.
- Sole editor. No model calls, new agents, raw/curated writes, UI/package regeneration,
  schema/estimator/threshold/cap changes, push or merge.
- Final source/assets hash and exact new commit/tree will be recorded externally in
  `/tmp/opencode/pr8-round4-frozen-identity.json` after the single owned-file commit.
- Frozen source/assets: **773 paths**, SHA256
  `66e5ddab3538486e8bf580fd179af52c2bfafc4d0b8d592f55a3b8c9033af82a`,
  `/tmp/opencode/pr8-round4-source-assets.json`; this live selfcheck is excluded.
  `.venv/bin/python /tmp/opencode/pr8-round4-freeze.py` exit0,
  `pr8-round4-freeze-before.log`.

## Implemented consolidated class

- N1/N3: narrow SummaryCaptureError vs ChartNotApplicableError, fixed404/403/409
  capture messages and validated pooled command; inapplicable422 without force advice.
- N2: both lexical selection and descriptor capture map expected missing/ENOTDIR,
  denied, overlong and other read errors to fixed404/403/422/409.
- N4/Q3-1 historical limitation: regular incomplete-summary copy had validated scope,
  but occupying report/chart inputs still gave force-only advice (F2). ZIP parent
  identity duplicated analysis (F1); exact parent/studies-alias tests were incomplete
  (TG1/TG2). These are corrected only by the subsequent authorized final round.
- N5/G3: chart and ZIP use a validated known study before messages/ZIP filename;
  contained study/ancestor boundary matches report/analysis, escaping targets refused.
- N6/N7: manifestless ZIP skips nonregular/link entries without follows; listed entries
  captured safely. Missing bundle leaf/component diagnostics are specific.
- N8: all 27 reserved chart variants + five R1 destinations statically preflighted,
  including inapplicable reserved names and analysis/chart parent entries; direct
  render_all preflight added.
- R-a/G1: single-descriptor existing-chart equality under publication lock; selected
  report, sidecar, charts parent and in-memory planned hashed chart names preflighted
  before first report write. Report-specific symlink refusal preserved.
- G2: unexpected analysis fallback never interpolates exception text/root/errno;
  validated scope-preserving recovery retained.
- N9: deliberate unsafe422 / only genuine ENOENT TemplateNotFound preserved.
- T1: owned-process test helper with HTTP/consumer readiness, deadline assertion,
  terminate/kill/reap cleanup. Direct FIFO regressions now bounded.

## Actual commands and logs

Raw logs/tools under `/tmp/opencode`, separate from this report.

| Command / evidence | Actual result |
|---|---|
| Initial `pytest analysis/tests/test_errors_round4.py -q -x` → `pr8-round4-development-tests.log` | exit1: 35 passed, one CLI fixture assumed stderr but actual CLI emits stdout; diagnostic oracle corrected without product change |
| Two-file development `pytest test_errors_round4.py test_captured_round3.py -q -x` → `pr8-round4-development-retest.log` | exit1: 106 passed; historical destination mutation disabled old guards but new service preflight survived; mutation corrected to disable all four layers, retaining original500/partial-write assertion |
| Selected remaining round3 controls → `pr8-round4-development-tail.log` | exit0: 25 passed / 56 deselected, 36.22s |
| Selected round4 controls/mutations → `pr8-round4-development-new-tail.log` | exit0: 27 passed / 29 deselected, 48.31s |
| `.venv/bin/python /tmp/opencode/pr8-round4-current-mutants.py` → `pr8-round4-current-mutants.log` | collector exit0; template/preview/ZIP/chart restored readers each **pytest exit1**, HTTP-ready deadline assertions, no unbounded suite/exit137; individual logs retained |
| `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .`, `.venv/bin/mypy crucible scripts` → `pr8-round4-{ruff,format,mypy}-final.log` | Historical aggregate shell exit0 masked format failure: **1 file would reformat / 197 already formatted**. Individual statuses were not saved. Lint/mypy success output corroborated; audit read-only format check exit1, lint/mypy exit0 |
| Final 14-file command below → `pr8-round4-adjacent-final.log` | **exit0: 711 passed, 1 dependency deprecation warning, 653.79s** |
| `.venv/bin/python /tmp/opencode/pr8-round2-lock-process.py` → `pr8-round4-lock-final.log` | exit0; two control writers serialized/two locked commits; whole-lock-removal and release-after-captured-read mutants detected |
| `.venv/bin/python /tmp/opencode/pr8-round4-freeze.py --verify` → `pr8-round4-freeze-final.log` | exit0; exact held source/assets and raw/curated/package/UI/design bytes verified after suite |
| Owned cleanup socket/child check → `pr8-round4-cleanup-final.log` | exit0; ports5189/5191 closed, no authentic private copies, owned children reaped, zero foreign processes killed |
| Plan hash / base status | exact approved hash and clean starting base verified |

Development commands use explicit `/tmp/opencode/pr8-round4-*` basetemp folders.
Actual HTTP is application/TestClient handlers; actual CLI launches verify imports
against this checkout. Exact-base comparison evidence remains in round4 preflight
isolated-export logs; no editable-install base leak claimed.

## Completed checkpoint / remaining gates

- **No active developer test job.** Completed development shell
  `sh_28ca0399000185fgRz4SCOegJ9` settled exit1 as described; no duplicate job launched.
- Last added all-template/two-scope report-output controls and escaping-study controls
  completed exit0: **2 passed / 56 deselected**, 6.25s,
  `pr8-round4-development-last-controls.log`. Existing template/chart-symlink controls
  completed exit0: **7 passed / 148 deselected**, 8.06s,
  `pr8-round4-development-existing-controls.log`.
- Historical format claim withdrawn: original raw log FAILED; 197 already formatted,
  one file needed formatting. Lint and mypy44-file success separately corroborated.
  `npm run check:api` exit0; generated client matches unchanged stored contract.
  Actual `create_app().openapi()` equals the stored/base schema exactly:
  `pr8-round4-openapi-live-contract.log`, canonical SHA256
  `be47cdb96cdc11d043f93babd65f15c19dd89ab35b1629e60aef3c6d29697e12`.
- Source/tests/report draft and manifest were finished before ONE final 14-file adjacent
  suite. Source held throughout testing. Final suite, locks, post-test hashes/cleanup PASS;
  single explicit-owned-file commit/identity recorded externally as described above.
- Package/UI/design and authentic raw/curated exact byte-unchanged proof completed
  exit0 before testing and verified exit0 after testing.
  Old package9/design49/UI108/journey11/CSV4 evidence may carry
  only for those unchanged bytes, never as changed-backend acceptance.
- Exactly one full adjacent suite ran for round4; no duplicate or supplemental heavy job.
- Final changed-boundary smoke exit0: **4 passed / 62 deselected**, 9.44s,
  `pr8-round4-development-final-smoke.log`; chart fixtures now explicitly create
  known valid study metadata for G3 rather than relying on orphaned result files.
- Final shell `sh_28cac5271001aEtm7jzXYTpGi1`, PID3632794 completed exit0; recorded in
  `/tmp/opencode/pr8-round4-active-job.json`. No source edits during its run.

### Final suite executed

```sh
.venv/bin/python -m pytest \
  analysis/tests/test_charts.py analysis/tests/test_bundle_bound_round2.py \
  analysis/tests/test_public_snapshot.py analysis/tests/test_report_bundle.py \
  analysis/tests/test_report_evidence_round2.py analysis/tests/test_load.py \
  analysis/tests/test_captured_reads_round2.py analysis/tests/test_stats.py \
  analysis/tests/test_reports.py analysis/tests/test_finite_round2.py \
  analysis/tests/test_captured_round3.py analysis/tests/test_errors_round4.py \
  tests/test_api.py tests/test_security_integrity.py -q \
  --basetemp=/tmp/opencode/pr8-round4-final-tests
```

Final raw log: `/tmp/opencode/pr8-round4-adjacent-final.log`. No source edits or
regeneration occurred while this single 14-file acceptance command ran.

## Evidence matrix / limitations (developer, not independent QA)

| Area | Current disposition / evidence |
|---|---|
| Validation/order | Targeted PASS: all incomplete-summary branches × request scopes; narrow summary vs rendering stages; report output checks after in-memory name computation/before writes |
| Source identity | Targeted PASS: single descriptor chart equality, post-open replacement, bounded consumer tests; original read/hash/parse tests retained |
| Generation/bundle | Binding/schema unchanged; precise missing-leaf CLI, existing template controls and final adjacent suite PASS |
| Files/paths | Targeted PASS: lexical ENOTDIR/overlong/denied; contained vs escaping aliases; manifestless no-follow; 32 reserved destinations × three special types × two scopes |
| Publication/cleanup | Targeted PASS: static parent/output/chart/sidecar refusal, manual rename then CLI recovery, original preflight-removal partial-write mutations; no multiwrite atomicity claim |
| Concurrency | Lock code unchanged; final real-process control + whole-lock/after-capture-release mutants PASS |
| Statistics/telemetry | No arithmetic/estimator change; final adjacent stats/finite suite PASS; inapplicable charts distinct from invalid inputs |
| UI/design | Exact byte carry verified after suite; no geometry/client/schema regeneration; not changed-backend acceptance |
| Preview/ZIP | Targeted error/captured-byte tests PASS; independent changed-backend QA still required |
| Privacy/curated | Fixed expected/unexpected errors never reflect root/errno; mock fixtures only; authentic hash verification PASS |
| Docs | Reserved-name compatibility boundary, remove/rename-first advice, no parent-race/generation atomicity claims recorded |

No valid claim is disposed by test count. N2 overlong failure was pre-existing but
fixed as an adjacent case; N9 rollback rejected on the approved only-ENOENT contract.
N8/R-a pre-existing residuals included rather than silently deferred. G1/G2/G3
included; no genuine plan departure claimed.

## Mandatory matrix / independent gate

Current developer evidence covers input/error stages, identity, generation ordering,
bundle paths, static publication, scoped recovery, preview/ZIP byte identity and
bounded mutation liveness. Final 711-test suite corroborates the developer matrix.
No parent-race sandbox, generation stamp or multiwrite atomicity claim.

Independent QA tooling READY339 is preparation, not PASS. Old baseline
78PASS/209 expected FINDING/52UNPROVEN is not corrected-product acceptance.
Both new-head cumulative source reviews, changed-backend QA, coordinator checks and
full143-claim CodeRabbit/hosted-CI reconciliation remain mandatory before any push.

## Immutable/carry hashes (verified before and after final suite)

- Authentic QuantDuel tree **20,659 files**:
  `ed69404fc75b867f6f8048c3c1d8ab4ffa22e1cee4c46d4c2006195538491b2c`, unchanged.
- Publication tree **42 files**:
  `35ed7030326c5a84668845403cfd62e629a66fb743e380ddf0a5ad05bc7bf92f`, unchanged.
- `console/`, `crucible/console_dist/`, `design/` every inventoried file matches the
  prior frozen manifest exactly. These are byte-unchanged carries only; modified
  backend preview/chart/ZIP/recovery requires independent new-head QA.
- Stored OpenAPI bytes unchanged and actual live schema equals that stored schema;
  no API client, package, screenshot baseline or estimator regeneration performed.

## Regression quality / independence

- Four restored unsafe reader commands each exit1 with named consumer-ready deadline
  assertions, not suite hangs/exit137. Safe counterparts complete with typed status or
  exact captured bytes. Narrow original b139 error-stage and preflight-removal mutations
  fail at missing-path, misleading-rendering or prior-write invariants.
- Historical preflight-removal test was expanded to bypass every newly added defense
  layer, preserving its original500/partial-write assertion. The valid control still
  requires earliest typed refusal/no prior writes; this is not a weakened oracle.
- Older chart tests now explicitly create known valid study metadata for G3; empty-chart
  control remains a known study without artifacts, not an unknown study fixture.
- Explicit owned paths only; prior selfchecks and user files preserved. No model calls,
  schema/cap/estimator/UI changes, push or merge. Final new-head source reviews,
  changed-backend QA and coordinator143-claim CodeRabbit/CI reconciliation still required.
