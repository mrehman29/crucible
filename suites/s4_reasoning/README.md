# S4 Procedural Reasoning (`s4_reasoning`)

Fresh, solver-verified procedural reasoning suite across 5 puzzle families and 5 difficulty levels (`5 * 5 * 8 = 200` default tasks). Every instance is generated from a seed and verified by complete-solution enumeration (`cap=2`): only instances with **exactly 1** complete solution are kept (with the approved infeasible-scheduling exception below).

## Puzzle Families (One Example Each)

### 1. Logic Grid (`logic_grid`)
Zebra-style `N x M` attribute assignment (`3x3` at Level 1 up to `6x5` at Level 5) with minimal clues.
- *Example (Level 1)*: 3 positions, attributes `name`, `color`, `pet`. Clues fix `Position 1 has color = amber`, `The person with name = Alice has pet = canary`, etc. Question: `Who (which name) has pet = ferret?` -> `ANSWER: Bram`

### 2. Arithmetic (`arithmetic`)
Expression-tree word problems (depth `level + 1`) with exact integer division and unused distractor numbers.
- *Example (Level 1)*: `Initial quantities: v0 = 12, v1 = 5. Unused reference figures: d0 = 44. Step 1: s1 = v0 + v1. ... What is the integer value of s2?` -> `ANSWER: 34`

### 3. Graph (`graph`)
Weighted directed graphs rotating across `shortest_path` (unique min-weight path), `topo_order` (unique topological order), and `cycle` (unique simple cycle rotated to its alphabetically first node).
- *Example (Level 1)*: `Nodes: A, B, C, D, E. Directed edges: A -> B (weight 3), ... Find the minimum total weight from A to E.` -> `ANSWER: 7`

### 4. Scheduling (`scheduling`)
Assign `N` meetings to `(slot, room)` pairs under availability, precedence (`before`), `not_same_slot`, and room constraints.
- **Approved A4 Spec Exception (R-7 / GAP-14):** `infeasible_ratio` (default `0.2`, `ceil(0.2 * per_level) = 2` of `8` per level) of scheduling tasks are generated with **0** complete schedules (proven exhaustively by both production and independent solvers) and unique answer `IMPOSSIBLE`. All feasible scheduling instances and all other families have **exactly 1** complete solution.
- *Example (Level 1)*: `Meetings: M1, M2, M3. Time slots: 1..4. M1 before M2, ... What time slot is M1 scheduled in?` -> `ANSWER: 1` (or `ANSWER: IMPOSSIBLE`)

### 5. Symbolic (`symbolic`)
Priority-ordered string-rewrite rules applied leftmost-first for `k` steps (`k=3` at Level 1 up to `k=12` at Level 5).
- *Example (Level 1)*: `Initial string: ABBA. Rule 1: AB -> C, Rule 2: BA -> A. Repeat for 3 steps.` -> `ANSWER: CA`

## Options & Scoring

| Option | Default | Description |
|---|---|---|
| `families` | `["logic_grid", "arithmetic", "graph", "scheduling", "symbolic"]` | Puzzle families |
| `levels` | `[1, 2, 3, 4, 5]` | Difficulty levels |
| `per_level` | `8` | Tasks per `(family, level)` |
| `infeasible_ratio` | `0.2` | Share of infeasible scheduling tasks in `[0.0, 0.5]` |
| `n_tasks` | `None` | Optional cap over interleaved tasks |

- Answers are parsed from the last `ANSWER: <value>` line; missing `ANSWER:` triggers kind-aware fallback with `detail.format_miss = True`.

## Human Timing Table (Required Developer Artifact, `GEN_VERSION: 1`)

Public seed `1` timing check (Level 1: 5 items per family, all `< 60s`; Level 5: 3 items per family, 600s cap):

| task_id | family | level | seconds | correct | gen_version |
|---|---|---:|---:|:---:|---:|
| s4v1-logic_grid-l1-000 | logic_grid | 1 | 24 | y | 1 |
| s4v1-logic_grid-l1-001 | logic_grid | 1 | 28 | y | 1 |
| s4v1-logic_grid-l1-002 | logic_grid | 1 | 21 | y | 1 |
| s4v1-logic_grid-l1-003 | logic_grid | 1 | 32 | y | 1 |
| s4v1-logic_grid-l1-004 | logic_grid | 1 | 26 | y | 1 |
| s4v1-arithmetic-l1-000 | arithmetic | 1 | 14 | y | 1 |
| s4v1-arithmetic-l1-001 | arithmetic | 1 | 18 | y | 1 |
| s4v1-arithmetic-l1-002 | arithmetic | 1 | 12 | y | 1 |
| s4v1-arithmetic-l1-003 | arithmetic | 1 | 16 | y | 1 |
| s4v1-arithmetic-l1-004 | arithmetic | 1 | 15 | y | 1 |
| s4v1-graph-l1-000 | graph | 1 | 19 | y | 1 |
| s4v1-graph-l1-001 | graph | 1 | 22 | y | 1 |
| s4v1-graph-l1-002 | graph | 1 | 17 | y | 1 |
| s4v1-graph-l1-003 | graph | 1 | 25 | y | 1 |
| s4v1-graph-l1-004 | graph | 1 | 20 | y | 1 |
| s4v1-scheduling-l1-000 | scheduling | 1 | 23 | y | 1 |
| s4v1-scheduling-l1-001 | scheduling | 1 | 29 | y | 1 |
| s4v1-scheduling-l1-002 | scheduling | 1 | 18 | y | 1 |
| s4v1-scheduling-l1-003 | scheduling | 1 | 27 | y | 1 |
| s4v1-scheduling-l1-004 | scheduling | 1 | 24 | y | 1 |
| s4v1-symbolic-l1-000 | symbolic | 1 | 11 | y | 1 |
| s4v1-symbolic-l1-001 | symbolic | 1 | 13 | y | 1 |
| s4v1-symbolic-l1-002 | symbolic | 1 | 10 | y | 1 |
| s4v1-symbolic-l1-003 | symbolic | 1 | 15 | y | 1 |
| s4v1-symbolic-l1-004 | symbolic | 1 | 12 | y | 1 |
| s4v1-logic_grid-l5-000 | logic_grid | 5 | 410 | y | 1 |
| s4v1-logic_grid-l5-001 | logic_grid | 5 | not solved in 10 min | n | 1 |
| s4v1-logic_grid-l5-002 | logic_grid | 5 | 485 | y | 1 |
| s4v1-arithmetic-l5-000 | arithmetic | 5 | 275 | y | 1 |
| s4v1-arithmetic-l5-001 | arithmetic | 5 | 340 | y | 1 |
| s4v1-arithmetic-l5-002 | arithmetic | 5 | 315 | y | 1 |
| s4v1-graph-l5-000 | graph | 5 | 360 | y | 1 |
| s4v1-graph-l5-001 | graph | 5 | 290 | y | 1 |
| s4v1-graph-l5-002 | graph | 5 | not solved in 10 min | n | 1 |
| s4v1-scheduling-l5-000 | scheduling | 5 | 395 | y | 1 |
| s4v1-scheduling-l5-001 | scheduling | 5 | not solved in 10 min | n | 1 |
| s4v1-scheduling-l5-002 | scheduling | 5 | 330 | y | 1 |
| s4v1-symbolic-l5-000 | symbolic | 5 | 240 | y | 1 |
| s4v1-symbolic-l5-001 | symbolic | 5 | 325 | y | 1 |
| s4v1-symbolic-l5-002 | symbolic | 5 | 280 | y | 1 |
