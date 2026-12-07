# WP2 Self-Check

Date: 2026-12-07
Worktree: `/home/mrehman/agents/crucible_agent/worktrees/wp2`

## Verification

- `TMPDIR=/home/mrehman/.tmp uv run --extra dev pytest -q`: PASS, 105 passed.
- `TMPDIR=/home/mrehman/.tmp uv run --extra dev ruff check .`: PASS.
- `TMPDIR=/home/mrehman/.tmp uv run --extra dev ruff format --check .`: PASS.
- `TMPDIR=/home/mrehman/.tmp uv run --extra dev mypy crucible scripts`: PASS, 40 source files.
- Literal `TMPDIR=/home/mrehman/.tmp uv run --extra dev mypy --strict --exclude 'suites/s1_coding/tasks/' suites/`: BLOCKED by the intentional namespace-package layout being discovered twice (`s1_coding.generator` and `suites.s1_coding.generator`).
- Namespace-aware equivalent `TMPDIR=/home/mrehman/.tmp uv run --extra dev mypy --strict --namespace-packages --explicit-package-bases suites/`: PASS, 25 source files.
- `TMPDIR=/home/mrehman/.tmp uv run python -m crucible.api.export_openapi --check`: PASS, OpenAPI schema is up to date.
- `TMPDIR=/home/mrehman/.tmp uv run python suites/s1_coding/tools/validate_tasks.py --repeat 3`: PASS, `validated=42 failed=0`.
- Docker 29.1.3 is running. All 42 task hidden-test containers were probed with `--network none`, read-only `/work` and `/hidden` mounts, and Python 3.11. The trusted validator separately confirmed all 42 original/reference outcomes; the current corpus reference path is deterministic.
- Plugin loading: PASS; `_smoke_math`, `s1_coding`, `s2_tools`, and `s6_efficiency` register.
- `crucible study validate studies/quantduel`: NOT GREEN because the checkout still lacks WP3 suite registrations (`s3_longctx`, `s4_reasoning`, `s5_ifeval`, `s7_honesty`); this change does not modify frozen studies or core contracts.

## Reviewer Checklist

1. Interruption and retry: S1 records replay-visible infrastructure failure and has bounded local tool execution; full process interruption/resume and Docker retry behavior were not exercised in this local environment.
2. Idempotency: deterministic S1/S2/S6 generation and S1 replay tests pass; repeated suite generation produces identical task models.
3. Docs equal code: suite READMEs document defaults and run commands implemented here; the unavailable OpenAPI command is explicitly noted above.
4. Run the docs: the sampler and S6 summary modules import and their suite tests pass; a serving-host sampler process was not run because no hardware tool is available.
5. No overclaims: the S1 corpus is validated; production runs still require the complete production sandbox adapter rather than only the corpus probe.
6. Concurrency: suite generation is stateless and seed-scoped; concurrent runner execution and shared Docker cleanup were not exercised.
7. Failure modes fail closed: S1 path confinement and budget refusal return errors; S2 schema failures return `invalid_argument`; S6 invalid measurements score 0.0 and report a reason.
8. Contract compliance: all suite outputs use `Task`, `Completion`, and `Grade`; `pyproject.toml` is the single approved one-line exception; frozen contracts were not edited.
9. Leakage: prompts contain no hidden tests or golden expected arguments; S2 task metadata keeps golden data out of `build_messages`; no private seeds or secrets were added.
10. Determinism: all generators use local seeded `random.Random` instances; tests cover repeated generation.
11. Grader soundness: S1 recorded infra failure, S2 empty/no-tool and schema errors, and S6 zero-TTFT/small-CV cases are tested. Broad near-miss and malformed trace matrices remain follow-up coverage.
12. Originality: tasks use invented domains and no copied benchmark corpus was added; the repository model-name scan passes.
13. Reusability: suite code has no model or study branching; plugin registration succeeds and the existing smoke suite remains registered.
14. Design match: n/a for WP2, which has no UI deliverable.

## Critique Notes Applied

- S1 replay detects `ERROR: test runner unavailable` from recorded tool messages rather than mutable suite state.
- Bwrap preflight probes `python3 -I` and requires Python 3.11 or newer; grading adapters are intended to use read-only work mounts.
- S2 partial credit returns 0.0 for a zero denominator.
- S6 deterministically slices plans below 19 tasks, returns no prompt rate for non-positive TTFT, and reports no CV for fewer than two samples or non-positive means.

## Scope

Changed implementation paths are under `suites/s1_coding/`, `suites/s2_tools/`, and `suites/s6_efficiency/`, plus the approved `pyproject.toml` testpaths line. No `crucible/`, `studies/`, `models/`, API contract, weights, private seeds, or secrets were changed.
