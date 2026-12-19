# PR8 round3 developer self-check

VERDICT: DEVELOPER CHECKS PASS. NOT INDEPENDENT SOURCE APPROVAL OR QA ACCEPTANCE.

## Identity / authorization

- Base SHA/tree: `f4d0e50be73f59439dff06c7662a3c482daabe06` /
  `f6a49bb41ca26037639fbd32a0efd9c37b0446fc`.
- Approved 162-line plan: `../worktrees/pr8-correction-round3-plan.md`,
  SHA256 `2fadfc8add79977254c5801764b0d94d98dba5f2131a0d0ac9fae764fd427a60`.
  Coordinator settled old-head QA and authorized one consolidated class-2 build.
- Frozen source/assets: **770 paths**, SHA256
  `dd8aad7b47d21f77f85b47c334bb88987ffb5390ebf6ef17255af1784d9aae9e`,
  `/tmp/opencode/pr8-round3-source-assets-final.json`. This live selfcheck is excluded;
  the preceding round2 selfcheck is preserved.
- Exact final SHA/tree, source/assets and this report's hash are recorded after the
  single commit in `/tmp/opencode/pr8-round3-frozen-identity.json` (avoids self-reference).
- Sole editor; explicit owned files only. No model calls, private-context probing,
  new agents, push/merge, authentic raw/cache writes or package/UI regeneration.
  No source edits during either final suite. Between suites only the stale historical
  mutation oracle was corrected, then the source/assets hold was renewed.

## Consolidated class and technical dispositions

| Finding / boundary | Implemented invariant / evidence |
|---|---|
| F1 / CR-067 | Walk selected lexical prefixes before resolve. Outside-root file/directory aliases to descendants refuse on direct and capture CLI. Permitted root/ancestor aliases and configured root links remain allowed; continued links below that boundary refuse, including re-entry to a root ancestor. Traversal refuses. Logical ordinary filename remains. Resolution/lstat failures are BundleError, not raw traceback. |
| F2 / CR-064 report summary | Single regular descriptor capture, UTF8 decode and plain-JSON validation of the same bytes before rendering/writes; no is_file/read_text gap. HTTP static symlink/FIFO/directory/socket and deterministic pre-open swaps refuse. All five templates × pooled/explicit run have scope-preserving recovery-copy controls. |
| F2 cache summary + completeness manifest | Captured strict JSON; unsafe replaceable cache means recomputation. Valid cache reuse proven by a recomputation spy; missing controls recompute; post-check/open swaps recompute; symlink outside targets unchanged and entries atomically replaced. Completeness manifest has the same rule. |
| F2 third summary reader | `analysis/charts.py::_summary` captures bytes and validates plain JSON. Actual chart HTTP controls cover static special entries and open-boundary swaps, descriptor identity and original base-follow mutation. |
| F3 templates / native include/import/extends | Each name captured once and hashed from compiled bytes. Final/intermediate links, special files and malformed UTF8 give typed422; only genuine ENOENT maps to TemplateNotFound. No new size cap. Native directives exercised over actual HTTP; once-per-name/digest and missing controls retained. |
| Preview / ZIP manifest + chart readers | Safe descriptor captures, typed refusal, no follow/hang; ZIP parses and archives the identical captured manifest bytes. HTTP static/swap controls and post-open replacement identity tests; preview and ZIP exact captured bytes asserted. Exact base-function follow mutations return200 where corrected code refuses. |
| F4 | Early incomplete-summary409 includes `crucible analyze --study <validated study> [--run-id <validated run>] --force`. Pooled requests omit run; recovery does not derive scope from persisted metadata. |
| R1(a) | Early lstat of summary.json, leaderboard.md, hypotheses.md, surprises.md, charts/manifest.json before any analysis artifact write. Directory/FIFO/socket typed409, relative identity/actionable scope text, no errno/absolute path, unchanged prior artifacts. All five symlink destinations replace the entry without changing outside targets; actual CLI refusals checked. Removing both preflight call sites restores500. |
| F5 | Pure Efficiency redundant-expression nit deferred deliberately; UI/package/design bytes untouched. |

R1(a)'s static nonregular/nonsymlink destination refusal takes precedence over cache
recomputation for an occupied FIFO/directory/socket destination. Missing and symlink
destinations retain the approved atomic-entry policy. No parent-race sandbox,
multi-file atomicity, generation-stamp, schema, version, estimator or threshold change.
Existing caveat64KiB and sidecar16MiB limits remain; no summary/template size cap added.
Shared config/raw/seed/run-state/worker readers remain outside the approved inventory,
with trusted-runtime follow-up tracking owned by the coordinator.

## Commands / exact results

All commands from the clone; logs under `/tmp/opencode`, separate from this report.

Final suite command:

```sh
.venv/bin/python -m pytest \
  analysis/tests/test_charts.py analysis/tests/test_bundle_bound_round2.py \
  analysis/tests/test_public_snapshot.py analysis/tests/test_report_bundle.py \
  analysis/tests/test_report_evidence_round2.py analysis/tests/test_load.py \
  analysis/tests/test_captured_reads_round2.py analysis/tests/test_stats.py \
  analysis/tests/test_reports.py analysis/tests/test_finite_round2.py \
  analysis/tests/test_captured_round3.py tests/test_api.py \
  tests/test_security_integrity.py -q \
  --basetemp=/tmp/opencode/pr8-round3-final-retest
```

| Command / log | Result |
|---|---|
| Above → `pr8-round3-adjacent-final-retest.log` | **exit0, 652 passed, 1 dependency deprecation warning, 578.50s**; 13 files, including 81 round3 cells |
| Earlier same suite with `--basetemp=/tmp/opencode/pr8-round3-final-tests` → `pr8-round3-adjacent-final.log` | **exit1, 651 passed / 1 stale mutation failure, 563.43s**; historical, not final PASS |
| `python -m pytest analysis/tests/test_finite_round2.py -q --basetemp=/tmp/opencode/pr8-round3-finite-retest` using `.venv/bin/python` → `pr8-round3-finite-retest.log` | **exit0, 22 passed, 6.66s** after oracle correction |
| `.venv/bin/ruff check .` → `pr8-round3-ruff-final.log` | exit0 |
| `.venv/bin/ruff format --check .` → `pr8-round3-format-final.log` | exit0, 196 formatted files |
| `.venv/bin/mypy crucible scripts` → `pr8-round3-mypy-final.log` | exit0, 44 source files |
| `.venv/bin/python /tmp/opencode/pr8-round2-lock-process.py` → `pr8-round3-lock-final.log` | exit0; control two serialized/locked commits; whole-lock removal and release-after-captured-read mutants detected |
| `.venv/bin/python /tmp/opencode/pr8-round3-freeze.py --verify` → `pr8-round3-freeze-final-verify.log` | exit0; exact frozen source/assets, raw/curated and package/UI/design hashes verified |
| Owned socket/leftover check → `pr8-round3-cleanup-final.log`; `git diff --check` | exit0; ports5189/5191 closed, no preflight synthetic/private copies remaining, zero foreign processes killed |

### Historical failures and critical mutation expectations

- Initial development alias mutation attempted `git show` from synthetic CWD: fixture/tooling
  error, corrected by explicit repository cwd. Root-reentry refusal initially replaced its
  own BundleError through the broad ValueError catch: preserve the original typed error.
  CLI fixture initially used nonexistent `python -m crucible`; corrected to the actual
  `crucible.cli:main` entry point. Logs retained; final tests prove corrected expectations.
- The first full suite's lone failure was **not a product regression**: the historical
  finite test disabled the parse-constant gate but round3's new plain-JSON gate still
  correctly rejected the planted nonfinite cache. The combined mutation now disables
  both defenses and preserves the original `"bad" in reused cache` assertion.
  The normal control still requires recomputation, warning and strict persisted JSON.
  Coordinator explicitly accepted this defense-layer oracle correction.
- Critical expected failures: exact base selector accepts forbidden outside aliases;
  exact base report/chart/preview/ZIP readers follow selected links and return200;
  original cache/completeness functions reuse followed inputs; restored template reader
  follows a swapped link; removed destination preflights restore500. Corrected refusals,
  captured-byte controls and reuse spies distinguish each directional result.
  No timeout is counted as successful refusal or mutation kill.

## Mandatory defect-class matrix (developer evidence only)

| Area | Disposition / evidence |
|---|---|
| Validation / ordering | DEV PASS: summary plain-JSON before render; five-template/two-scope409 controls; five early destination preflights; prior provenance/depth tests in final suite |
| Source identity | DEV PASS: every approved report/cache/chart/template/preview/ZIP consumer inventoried; before-open swaps and post-open descriptor identity; compiled-template digest control |
| Generation / bundle binding | DEV PASS: original report_evidence/report_bundle tests in final suite; no canonical binding/schema change; captured ZIP manifest not reread |
| File / path safety | DEV PASS: real direct/capture CLI outside/inside/continued/configured-root controls; HTTP special files/swap boundaries, typed statuses |
| Publication / cleanup | DEV PASS for changed static destination class: unchanged artifacts and outside targets, removal mutant; unchanged archive commit/rollback tests in final suite; no multiwrite-atomicity claim |
| Concurrency | DEV PASS: final real two-process lock controls + two mutants; lock identity/order/lifetime unchanged |
| Statistics / telemetry | Carried algorithms; final stats/finite tests PASS, including ordinary synthetic summary bytes vs6bac; only new stats entry preflight, no numerical expression changed |
| UI scope / design | Byte-unchanged carry only: package/UI/design hashes exact; no frontend acceptance rerun claimed |
| Preview fidelity | DEV PASS changed backend captures: actual HTTP preview captured bytes and ZIP manifest/chart bytes; independent changed-backend QA still REQUIRED |
| Privacy | No new identity fields/flows; synthetic fixtures only; named round2 privacy controls carried only for unchanged UI bytes, not a new backend QA certification |
| Curated boundary | Hash verification PASS; final public_snapshot/security tests; authentic cache/raw untouched |
| Docs / recovery | DEV PASS: explicit descendant-alias boundary, allowed root ancestors, no new caps/atomicity claim; validated pooled/run recovery and actual CLI checks |

C07/C14/C16 input identity/path criteria, C08 lock lifetime, generation/no-prior-write
criteria and backend preview/chart delivery require independent new-head QA. Existing
C01–C17 evidence in `selfcheck-PR8-round2.md` is historical/byte-unchanged carry only
where applicable, not blanket acceptance of the changed runtime.

## Hashes and carried evidence

- Authentic QuantDuel tree: **20,659 files**, SHA256
  `ed69404fc75b867f6f8048c3c1d8ab4ffa22e1cee4c46d4c2006195538491b2c`, unchanged.
- Publication tree: **42 files**, SHA256
  `35ed7030326c5a84668845403cfd62e629a66fb743e380ddf0a5ad05bc7bf92f`, unchanged.
- Original 45-file curated evidence, including study documents: prior manifest
  `939b3239178c54d63001d0c2b5cf6d76177088120ce38425852aa454ee4c3f35`
  carried by untouched relevant Git files; not claimed freshly recomputed here.
- Exact unchanged `console/`, `crucible/console_dist/`, `design/` bytes compared to the
  round2 frozen manifest. Prior package **9 PASS**, design **49 captures**, UI **108 unit**,
  **11 journey**, **4 CSV** evidence carries for those bytes only. New backend
  preview/chart changes need independent QA; package carry does not prove them.
- Round2 ordinary full-renderer 20,592/12 byte-equal evidence remains historical:
  QuantDuel `29580dd046cca31b0f6703ad1093ad25293fabefba58fdadd128995ed5080157`,
  smoke `1a72188a8d2229ca985266a20e1b30d6122ebf90848b1bfe20d54003af242062`.
  No redundant authentic comparison or package/design regeneration launched.

## Remaining gates / improvement ledger

- Both eligible independent cumulative SOURCE reviews on the new exact SHA/tree;
  changed-AC QA, coordinator checks and full CodeRabbit/hosted-CI reconciliation remain.
  QA's **184 input cells / 50 R1 destination cells** are preparation/base validation,
  not product PASS. Neither old-head QA nor this developer report is new-head approval.
- CR-067 escaped because previous alias inventory was inside-root only; add external
  aliases and continued root-boundary controls (path/identity matrix).
  CR-064 escaped because safe bundler/sidecar reads were mistaken for all producer
  reads; this round enumerates report/cache/third summary, completeness, templates,
  preview and ZIP readers with original-function mutants (identity/order matrix).
- Historical 143-issue ledger is a coordinator reconciliation input, not a new-head bot
  badge or claim that all historical fixes have been independently reapproved.
- F5 deferred; parent-race, multiwrite atomicity and generation-stamp follow-ups unchanged.
  No plan departure or silent scope expansion claimed. No push or merge authorized.
