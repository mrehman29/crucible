# WP5 Self-Check

Date: 2026-12-07
Worktree: `/home/mrehman/agents/crucible_agent/worktrees/wp5`

## Scope

The Console implementation, tests, packaged `crucible/console_dist/`, and the three
`console-*` CI jobs were changed. Frozen Python/API contracts were not changed. The approved
design inputs are present in this worktree and the generated API client matches the frozen
OpenAPI document.

## PM Playbook section 9

1. **Interruption and retry:** Pass for the implemented run monitor. `SseController` uses
   bounded backoff, `Last-Event-ID`, status reconciliation, terminal drain, and expected
   paused/interrupted close handling. Service and route errors expose Retry. Full live-run
   browser interruption against a running service was not run locally.
2. **Idempotency:** Pass for SSE event-id dedupe and reducer monotonic progress unit tests.
   Mutation serialization disables duplicate action buttons. A two-browser mutation stress
   test is not included.
3. **Docs equal code:** Pass for the documented Vite port 5174, service port 7864, mock port
   8094, build/package commands, HashRouter, API generation, and screenshot tolerance.
4. **Run the docs:** Pass for `npm run lint`, `npm test -- --run`, `npm run check:api`,
   `npm run check:names`, `npm run build:package`, `npm run e2e:journey`, `npm run e2e:a11y`,
    and `npm run e2e:screens`. `npm run compare:design` was run and remains blocked by residual
    visual pixel differences; see Visual Gate below.
5. **No overclaims:** Pass. The README and this report explicitly distinguish completed checks
   from the unproven visual/live-service checks.
6. **Concurrency:** Partial. SSE has one active stream per monitor and generation-based abort;
   the API remains authoritative. Concurrent tabs and CLI/UI operation were not stress-tested.
7. **Failure modes fail closed:** Pass for service offline, API errors, validation errors,
   wrong model/preflight states, private masking, operator 409, resume drift, report export
   gating, and unavailable analysis states represented in the code and unit tests. Full E2E
   failure-state matrix was not run.
8. **Contract compliance:** Pass. `npm run check:api` reports the generated client matches
   `crucible/api/openapi.json`; `TMPDIR=/home/mrehman/.tmp uv run --extra dev pytest -q`
   reports 80 passed. No frozen contract file was edited.
9. **Leakage:** Pass for source integrity and masking checks. `npm run check:names` passes over
   Console source/tests/docs; private output rendering uses server mask tokens only and does
   not request content after masking. No secrets or private seed values were added.
10. **Determinism:** Pass for the Console's client formatting, YAML, CSV, SSE reducer, and
    deterministic Playwright fixture data. Visual capture freezes the route data and viewport;
   runtime fixtures now load the approved sample JSON and route all ST01-ST16 states; no
   state-specific upstream payload fixture is missing from the harness.
11. **Grader soundness:** n/a for WP5; Console only displays API-provided grader results.
12. **Originality:** n/a for WP5; no benchmark items or golden answers were added.
13. **Reusability:** Pass. Production code has no model-name or study-label assumptions; all
    displayed model/study data comes from API payloads. `_ci_smoke` Python tests remain green.
14. **WP5 design match/A6/accessibility:** Accessibility route gate passes for all 13 primary
    route entry points with no serious or critical axe violations; setup journey passes; all
      49 baseline PNGs are captured at exact baseline dimensions by the screenshot harness with
      runtime sample and ST01-ST16 state payloads. The design comparison does not pass yet because
      34 frames remain above the strict 0.01 pixel-difference threshold; the worst monitor-state
      mismatch was reduced from 0.91 to approximately 0.08 without changing the comparator.
      PIL inspection identified and corrected the monitor banner/column geometry and the model
      form tag-card height; the remaining differences are content/layout mismatches in the
      reference boards and several route-specific screens.
     This is an explicit acceptance blocker, not waived by the test.

## Verification output

- `TMPDIR=/home/mrehman/.tmp uv run --extra dev pytest -q`: **80 passed, 1 warning**.
- `npm run lint`: **pass**.
- `npm test -- --run`: **5 files, 55 tests passed**.
- `npm run check:api`: **pass**.
- `npm run check:names`: **pass**.
- `npm run build:package`: **pass**, copied 33 assets to `crucible/console_dist/`.
- `npm run e2e:journey`: **pass**.
- `npm run e2e:a11y`: **13 passed**.
- `npm run e2e:screens`: **pass**, captured all 49 frame names at the exact baseline PNG dimensions.
- `npm run compare:design`: **fail**, all 49 captures exist and dimensions match; 15 frames pass
  and 34 remain above the strict `<= 0.01` requirement. The representative model-form frame
  improved from `0.0310` to `0.0164`, and the normal monitor frame from `0.0489` after the
  systemic geometry fixes. Remaining differences are concentrated
  in the reference boards, run launcher/monitor state content, five-model analysis, efficiency,
  and inspector/report screens. The comparator tolerance and frame set were not changed.
- `crucible ui --host 127.0.0.1 --port 7864`: **pass**; `/api/health` and packaged JS asset
  returned successfully without Node.

## Open blocker

The remaining blocker is the visual acceptance gate: the deterministic state fixtures and exact
frame-sized captures are implemented, but the rendered Console still differs from the approved
Figma exports above the strict 0.01 threshold. No contract workaround, frame skip, tolerance
change, or frozen-file edit was made.
