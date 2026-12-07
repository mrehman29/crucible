# S1 Coding

S1 measures whether an agent can repair a small Python repository through a bounded tool loop. The corpus contains 42 original, standard-library-only tasks: six each in `logic`, `api_misuse`, `concurrency`, `feature`, `refactor`, `perf`, and `cross_file`. Each task has `repo/`, `issue.md`, `hidden_tests/`, `meta.yaml`, and `solution.patch`.

## Worked Example

Task `s1-logic-harbor-logic-00` reports that the harbor clamp is wrong. The visible repository contains:

```text
app.py                 # def clamp(value, low, high): return min(max(value, high), low)
README.txt
tests/test_visible.py
```

The request is to preserve `clamp` and constrain the value to the inclusive bounds. A normal trace calls `list_files(".")`, `read_file("app.py")`, applies:

```diff
--- a/app.py
+++ b/app.py
@@
 def clamp(value, low, high):
-    return min(max(value, high), low)
+    return min(max(value, low), high)
```

Then it calls `run_tests()` and `finish()`. Visible tests only check the repository contract; hidden tests check a clamped value. The unmodified repository fails the hidden assertion, while the reference patch passes it. Grade detail exposes only test ids/status/types, counts, edited files, replay status, and sandbox name.

## Tool Loop

The available tools are `list_files`, `read_file`, `write_file`, `apply_patch`, `run_tests`, and `finish`. Paths are relative to a temporary workspace. Reads are capped at 20,000 characters, writes at 200 KB, and the default loop is 25 turns with a 600-second wall budget. Visible tests are run without copying hidden tests into the workspace.

## Variants and Grading

Generation selects a seed-stable subset and shuffles task order with a task-local `Random`. The grader replays only recorded successful mutations into a fresh workspace before running hidden tests. A recorded `ERROR: test runner unavailable` raises `SandboxUnavailable` during replay. Scores are passed hidden tests divided by hidden tests, and `pass_at_1` averages per-seed task rates. No hidden source or assertion text is included in prompts or grade detail.

## Validation

Validate the complete corpus locally:

```bash
TMPDIR=/home/mrehman/.tmp uv run python suites/s1_coding/tools/validate_tasks.py --repeat 3
```

The validator reports `validated=42 failed=0` in the checked-in corpus. Production runs should use `sandbox: auto` (bwrap first, Docker fallback); `trusted_local` is reserved for grader and corpus tests. Change any task or vocabulary only with a new run id.

## Options

`n_tasks` defaults to the runner value and is recommended as 42. `categories` and `difficulties` filter tasks; `variants` defaults true; `max_turns` defaults 25; `wall_clock_s` defaults 600; `test_timeout_s` defaults 60. Unknown options fail before model work.

Tasks are written from scratch for Crucible and are not copied from public benchmark sets. The remaining residual risk is that local corpus validation is trusted-process validation; production hidden-test execution must still use a functioning bwrap or Docker sandbox.
