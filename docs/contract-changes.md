# Contract Changes

## Round 6

- Added typed service error responses, masked-output responses, run-state literals, and SSE event schemas to the exported API contract.
- Documented the optional multi-turn suite tool executor and the managed-backend plugin hooks.

## Round 7

- Corrected result model/suite labels and graders, clarified SSE follow termination, and aligned typed error response documentation with runtime shapes.
- Added the merge-base contract gate requirement for changing `openapi.json`, plus the existing-run 409 and run-state literal contract details.
- Changed `GET /api/runs/{run_id}/events` `follow` default from `false` to `true` so a normal event stream follows the run through its terminal state.
