"""S4 family: deterministic string-rewrite symbolic manipulation."""

from __future__ import annotations

import random
from typing import Any

from s4_reasoning.families._types import Instance

_LEVEL_PARAMS: dict[int, tuple[int, int, int, int]] = {
    # level: (alphabet_size, init_len, n_rules, steps)
    1: (3, 4, 3, 3),
    2: (4, 5, 4, 5),
    3: (4, 6, 4, 7),
    4: (5, 7, 5, 10),
    5: (5, 8, 6, 12),
}

_ALPHABET = ("A", "B", "C", "D", "E")


def enumerate_solutions(spec: dict[str, Any], cap: int = 2) -> list[list[str]]:
    """Simulate all valid k-step rewrite traces under the stated policy, capped at `cap`."""
    current: str = str(spec["initial"])
    rules: list[tuple[str, str]] = [(str(lhs), str(rhs)) for lhs, rhs in spec["rules"]]
    steps: int = int(spec["steps"])
    policy: str = str(spec.get("policy", "earliest_leftmost"))

    if policy == "earliest_leftmost":
        trace: list[str] = [current]
        for _ in range(steps):
            applied = False
            for lhs, rhs in rules:
                pos = current.find(lhs)
                if pos != -1:
                    current = current[:pos] + rhs + current[pos + len(lhs) :]
                    trace.append(current)
                    applied = True
                    break
            if not applied:
                return []
        return [trace]

    # General non-deterministic branching over all matching (rule, pos) if policy is unspecified
    results: list[list[str]] = []

    def dfs(s: str, depth: int, trace: list[str]) -> None:
        if len(results) >= cap:
            return
        if depth == steps:
            results.append(list(trace))
            return
        for lhs, rhs in rules:
            start = 0
            while True:
                pos = s.find(lhs, start)
                if pos == -1:
                    break
                nxt = s[:pos] + rhs + s[pos + len(lhs) :]
                trace.append(nxt)
                dfs(nxt, depth + 1, trace)
                trace.pop()
                if len(results) >= cap:
                    return
                start = pos + 1

    dfs(current, 0, [current])
    return results


def generate(rng: random.Random, level: int) -> Instance:
    """Generate a symbolic string-rewrite instance with exactly 1 k-step trace."""
    alpha_sz, init_len, n_rules, steps = _LEVEL_PARAMS[level]
    chars = _ALPHABET[:alpha_sz]

    for _ in range(200):
        initial = "".join(rng.choice(chars) for _ in range(init_len))
        rules: list[list[str]] = []
        seen_lhs: set[str] = set()
        while len(rules) < n_rules:
            lhs_len = rng.choice([1, 2]) if len(rules) < 2 else rng.choice([2, 2, 3])
            rhs_len = rng.choice([1, 2])
            lhs = "".join(rng.choice(chars) for _ in range(lhs_len))
            rhs = "".join(rng.choice(chars) for _ in range(rhs_len))
            if lhs == rhs or lhs in seen_lhs:
                continue
            seen_lhs.add(lhs)
            rules.append([lhs, rhs])

        spec: dict[str, Any] = {
            "family": "symbolic",
            "level": level,
            "initial": initial,
            "rules": rules,
            "steps": steps,
            "policy": "earliest_leftmost",
        }
        sols = enumerate_solutions(spec, cap=2)
        if len(sols) != 1:
            continue
        trace = sols[0]
        final_str = trace[-1]
        if len(final_str) > 36 or len(set(trace)) < min(steps, 3):
            continue

        rule_lines = "\n".join(
            f"  Rule {i + 1}: {lhs} -> {rhs}" for i, (lhs, rhs) in enumerate(rules)
        )
        prompt_body = (
            f"String Rewriting (Level {level}):\n"
            f"Initial string: {initial}\n"
            f"Rules (in priority order):\n{rule_lines}\n\n"
            f"Policy: At each step, scan the rules in order (Rule 1 first) and pick the FIRST rule "
            f"whose left-hand side appears in the current string. Replace its LEFTMOST occurrence "
            f"with its right-hand side. Repeat for exactly {steps} steps.\n"
            f"What is the final string after {steps} steps?"
        )
        return Instance(
            prompt_body=prompt_body,
            spec=spec,
            answer=final_str,
            answer_kind="string",
            difficulty_metric=float(steps * n_rules),
        )
    raise RuntimeError(f"symbolic: failed to generate unique instance at level {level}")
