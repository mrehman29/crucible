# WP2 Self-Check

Date: 2026-12-07
Worktree: `/home/mrehman/agents/crucible_agent/worktrees/wp2`

## Verification

- `TMPDIR=/home/mrehman/.tmp uv run --extra dev pytest -q`: PASS, 116 passed, 1 warning.
- `TMPDIR=/home/mrehman/.tmp uv run --extra dev ruff check .`: PASS.
- `TMPDIR=/home/mrehman/.tmp uv run --extra dev ruff format --check .`: PASS.
- `TMPDIR=/home/mrehman/.tmp uv run --extra dev mypy crucible scripts`: PASS, 40 source files.
- `TMPDIR=/home/mrehman/.tmp uv run --extra dev mypy --strict --namespace-packages --explicit-package-bases suites/`: PASS, 24 source files; generated task fixtures and test traces are excluded from type discovery.
- `TMPDIR=/home/mrehman/.tmp uv run python -m crucible.api.export_openapi --check`: PASS, OpenAPI schema is up to date.
- `TMPDIR=/home/mrehman/.tmp uv run python suites/s1_coding/tools/validate_tasks.py --repeat 3`: PASS, `validated=42 failed=0`.
- The trusted validator confirmed all 42 regenerated task reference outcomes across `--repeat 3`; the real S1 grader tests cover unmodified score `0.0`, replayed `solution.patch` score `1.0`, and an available bwrap sandbox score `1.0`.
- Plugin loading: PASS; `_smoke_math`, `s1_coding`, `s2_tools`, and `s6_efficiency` register.
- `crucible study validate studies/quantduel`: NOT GREEN because the checkout still lacks WP3 suite registrations (`s3_longctx`, `s4_reasoning`, `s5_ifeval`, `s7_honesty`); this change does not modify frozen studies or core contracts.

## Reviewer Checklist

1. Interruption and retry: S1 records replay-visible infrastructure failure, marks bwrap/Docker launch failures as infrastructure errors, and has bounded local tool execution; Docker daemon retry behavior was not exercised in this local environment.
2. Idempotency: deterministic S1/S2/S6 generation and S1 replay tests pass; repeated suite generation produces identical task models.
3. Docs equal code: suite READMEs document the implemented defaults, sandbox routing, tool categories, and efficiency validity rules; the S1 worked example matches the checked-in clamp task.
4. Run the docs: the sampler and S6 summary modules import and their suite tests pass; a serving-host sampler process was not run because no hardware tool is available.
5. No overclaims: the S1 corpus is validated; production sandbox availability remains an environment prerequisite.
6. Concurrency: suite generation is stateless and seed-scoped; concurrent runner execution and shared Docker cleanup were not exercised.
7. Failure modes fail closed: S1 path confinement and budget refusal return errors, bwrap/Docker launch failures raise `SandboxUnavailable`, and sandbox execution binds system paths read-only; S2 schema failures return `invalid_argument`; S6 invalid measurements score 0.0 and report a reason.
8. Contract compliance: all suite outputs use `Task`, `Completion`, and `Grade`; only suite tooling and pytest/lint discovery configuration changed; frozen contracts were not edited.
9. Leakage: prompts contain no hidden tests or golden expected arguments; S2 task metadata keeps golden data out of `build_messages`; no private seeds or secrets were added.
10. Determinism: all generators use local seeded `random.Random` instances; tests cover repeated generation.
11. Grader soundness: S1 real hidden-test grading, recorded infra failure, and sandbox execution are tested; S2 empty/no-tool and schema errors, and S6 zero-TTFT/small-CV plus non-S6 summary filtering are tested. Broad near-miss and malformed trace matrices remain follow-up coverage.
12. Originality: tasks use invented domains and no copied benchmark corpus was added; the repository model-name scan passes.
13. Reusability: suite code has no model or study branching; plugin registration succeeds and the existing smoke suite remains registered.
14. Design match: n/a for WP2, which has no UI deliverable.

## Critique Notes Applied

- S1 replay detects `ERROR: test runner unavailable` from recorded tool messages rather than mutable suite state.
- Bwrap and Docker adapters enforce network isolation, read-only system/hidden/harness mounts, resource limits, and non-root Docker execution; launch failures carry `infra_error`; grading uses a fresh replay workspace and cleans it in `finally`.
- S2 partial credit returns 0.0 for a zero denominator.
- S6 deterministically slices plans below 19 tasks, returns no prompt rate for non-positive TTFT, and reports no CV for fewer than two samples or non-positive means.

## Scope

Changed implementation paths are under `suites/s1_coding/` and `suites/s6_efficiency/`, plus this report. No `crucible/`, `studies/`, `models/`, API contract, weights, private seeds, or secrets were changed.
