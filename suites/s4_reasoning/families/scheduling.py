"""S4 family: meeting scheduling with constraints and approved infeasible cases (R-7)."""

from __future__ import annotations

import random
from typing import Any

from s4_reasoning.families._types import Instance

_LEVEL_PARAMS: dict[int, tuple[int, int, int]] = {
    # level: (n_meetings, n_slots, n_rooms)
    1: (3, 4, 1),
    2: (4, 5, 1),
    3: (5, 6, 2),
    4: (6, 8, 2),
    5: (7, 10, 2),
}


def enumerate_solutions(spec: dict[str, Any], cap: int = 2) -> list[dict[str, tuple[int, int]]]:
    """Exhaustively enumerate complete (slot, room) schedules, capped at `cap`."""
    meetings: list[str] = [str(m) for m in spec["meetings"]]
    n_slots: int = int(spec["n_slots"])
    n_rooms: int = int(spec["n_rooms"])
    avail: dict[str, set[int]] = {
        str(m): set(int(s) for s in slots) for m, slots in spec.get("available", {}).items()
    }
    before: list[tuple[str, str]] = [(str(a), str(b)) for a, b in spec.get("before", [])]
    not_same_slot: list[tuple[str, str]] = [
        (str(a), str(b)) for a, b in spec.get("not_same_slot", [])
    ]
    room_fixed: dict[str, int] = {str(m): int(r) for m, r in spec.get("room_fixed", {}).items()}

    # Build adjacency for fast consistency checking
    before_pred: dict[str, list[str]] = {m: [] for m in meetings}
    before_succ: dict[str, list[str]] = {m: [] for m in meetings}
    for a, b in before:
        before_pred[b].append(a)
        before_succ[a].append(b)

    neq_map: dict[str, list[str]] = {m: [] for m in meetings}
    for a, b in not_same_slot:
        neq_map[a].append(b)
        neq_map[b].append(a)

    # Order meetings most-constrained first (only affects search order, not completeness)
    ordered = sorted(
        meetings,
        key=lambda m: (
            len(avail.get(m, set(range(1, n_slots + 1)))),
            0 if m in room_fixed else 1,
            -len(before_pred[m]) - len(before_succ[m]),
        ),
    )

    assigned: dict[str, tuple[int, int]] = {}
    used_slot_room: set[tuple[int, int]] = set()
    solutions: list[dict[str, tuple[int, int]]] = []

    def backtrack(idx: int) -> None:
        if len(solutions) >= cap:
            return
        if idx == len(ordered):
            solutions.append(dict(assigned))
            return
        m = ordered[idx]
        slots = sorted(avail.get(m, set(range(1, n_slots + 1))))
        rooms = [room_fixed[m]] if m in room_fixed else list(range(1, n_rooms + 1))

        for s in slots:
            # Check before constraints against already-assigned meetings
            ok = True
            for p in before_pred[m]:
                if p in assigned and not (assigned[p][0] < s):
                    ok = False
                    break
            if not ok:
                continue
            for q in before_succ[m]:
                if q in assigned and not (s < assigned[q][0]):
                    ok = False
                    break
            if not ok:
                continue
            for other in neq_map[m]:
                if other in assigned and assigned[other][0] == s:
                    ok = False
                    break
            if not ok:
                continue

            for r in rooms:
                if (s, r) in used_slot_room:
                    continue
                assigned[m] = (s, r)
                used_slot_room.add((s, r))
                backtrack(idx + 1)
                used_slot_room.remove((s, r))
                del assigned[m]
                if len(solutions) >= cap:
                    return

    backtrack(0)
    return solutions


def _render_prompt(spec: dict[str, Any], asked_meeting: str) -> str:
    meetings = spec["meetings"]
    n_slots = spec["n_slots"]
    n_rooms = spec["n_rooms"]
    level = spec["level"]
    lines = [
        f"Meeting Scheduling (Level {level}):",
        f"Meetings: {', '.join(meetings)}",
        f"Time slots: 1 through {n_slots}. Rooms: {n_rooms} (numbered 1..{n_rooms}).",
        "No two meetings may use the same (slot, room) pair.",
    ]
    for m in meetings:
        if m in spec.get("available", {}):
            slots_str = ", ".join(str(s) for s in sorted(spec["available"][m]))
            lines.append(f"- {m} is only available in slots: {slots_str}.")
    for m, r in sorted(spec.get("room_fixed", {}).items()):
        lines.append(f"- {m} must be held in Room {r}.")
    for a, b in spec.get("before", []):
        lines.append(f"- {a} must be scheduled strictly before {b} (slot({a}) < slot({b})).")
    for a, b in spec.get("not_same_slot", []):
        lines.append(f"- {a} and {b} cannot be in the same time slot.")
    lines.append(
        f"If a unique valid schedule exists, what time slot is {asked_meeting} scheduled in? "
        f"If no valid schedule exists, answer IMPOSSIBLE."
    )
    return "\n".join(lines)


def generate(rng: random.Random, level: int, *, feasible: bool = True) -> Instance:
    """Generate a scheduling instance (unique schedule if feasible, 0 schedules if infeasible)."""
    n_meetings, n_slots, n_rooms = _LEVEL_PARAMS[level]
    meetings = [f"M{i + 1}" for i in range(n_meetings)]

    for _ in range(200):
        if feasible:
            # Pick a target schedule
            all_sr = [(s, r) for s in range(1, n_slots + 1) for r in range(1, n_rooms + 1)]
            chosen_sr = rng.sample(all_sr, n_meetings)
            target = dict(zip(meetings, chosen_sr, strict=True))

            available: dict[str, list[int]] = {}
            for m in meetings:
                ts = target[m][0]
                others = [s for s in range(1, n_slots + 1) if s != ts]
                k_extra = rng.randint(1, min(2, len(others)))
                allowed = sorted([ts, *rng.sample(others, k_extra)])
                available[m] = allowed

            room_fixed: dict[str, int] = {}
            if n_rooms > 1:
                for m in meetings:
                    room_fixed[m] = target[m][1]

            before: list[list[str]] = []
            not_same: list[list[str]] = []
            # Add ordering constraints consistent with target until unique
            pairs = [(a, b) for i, a in enumerate(meetings) for b in meetings[i + 1 :]]
            rng.shuffle(pairs)
            for a, b in pairs:
                sa, sb = target[a][0], target[b][0]
                if sa < sb:
                    before.append([a, b])
                elif sb < sa:
                    before.append([b, a])
                else:
                    continue
                spec_try: dict[str, Any] = {
                    "family": "scheduling",
                    "level": level,
                    "meetings": meetings,
                    "n_slots": n_slots,
                    "n_rooms": n_rooms,
                    "available": available,
                    "before": before,
                    "not_same_slot": not_same,
                    "room_fixed": room_fixed,
                }
                sols = enumerate_solutions(spec_try, cap=2)
                if len(sols) == 1:
                    break

            # Tighten availability if still > 1
            for m in meetings:
                spec_try = {
                    "family": "scheduling",
                    "level": level,
                    "meetings": meetings,
                    "n_slots": n_slots,
                    "n_rooms": n_rooms,
                    "available": available,
                    "before": before,
                    "not_same_slot": not_same,
                    "room_fixed": room_fixed,
                }
                if len(enumerate_solutions(spec_try, cap=2)) == 1:
                    break
                if len(available[m]) > 1:
                    available[m] = [target[m][0]]

            spec = {
                "family": "scheduling",
                "level": level,
                "meetings": meetings,
                "n_slots": n_slots,
                "n_rooms": n_rooms,
                "available": available,
                "before": before,
                "not_same_slot": not_same,
                "room_fixed": room_fixed,
            }
            sols = enumerate_solutions(spec, cap=2)
            if len(sols) != 1:
                continue
            asked = rng.choice(meetings)
            ans = str(sols[0][asked][0])
            return Instance(
                prompt_body=_render_prompt(spec, asked),
                spec=spec,
                answer=ans,
                answer_kind="int",
                difficulty_metric=float(n_meetings * n_slots * n_rooms),
            )

        # infeasible case (R-7)
        available = {
            m: sorted(rng.sample(range(1, n_slots + 1), min(3, n_slots))) for m in meetings
        }
        room_fixed = {m: 1 for m in meetings} if n_rooms > 1 else {}
        cyc = rng.sample(meetings, 3)
        before = [[cyc[0], cyc[1]], [cyc[1], cyc[2]], [cyc[2], cyc[0]]]
        spec = {
            "family": "scheduling",
            "level": level,
            "meetings": meetings,
            "n_slots": n_slots,
            "n_rooms": n_rooms,
            "available": available,
            "before": before,
            "not_same_slot": [],
            "room_fixed": room_fixed,
        }
        sols = enumerate_solutions(spec, cap=2)
        if len(sols) != 0:
            continue
        asked = rng.choice(meetings)
        return Instance(
            prompt_body=_render_prompt(spec, asked),
            spec=spec,
            answer="IMPOSSIBLE",
            answer_kind="impossible",
            difficulty_metric=float(n_meetings * n_slots * n_rooms),
        )

    raise RuntimeError(
        f"scheduling: failed to generate instance (feasible={feasible}) at level {level}"
    )
