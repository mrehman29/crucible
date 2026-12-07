"""S4 family: arithmetic expression-tree word problems with distractors."""

from __future__ import annotations

import random
import re
from fractions import Fraction
from typing import Any

from s4_reasoning.families._types import Instance

_LEVEL_PARAMS: dict[int, tuple[int, int, int]] = {
    # level: (tree_depth, max_leaf, n_distractors)
    1: (2, 15, 1),
    2: (3, 25, 2),
    3: (4, 40, 2),
    4: (5, 60, 3),
    5: (6, 80, 4),
}

_STEP_RE = re.compile(
    r"^\s*Step\s+(\d+):\s+(\w+)\s*=\s*(\w+)\s*([+\-*/])\s*(\w+)\.\s*$",
    re.MULTILINE,
)
_INIT_RE = re.compile(r"\b(v\d+)\s*=\s*(-?\d+)\b")


def _eval_tree(node: dict[str, Any]) -> Fraction:
    if node["op"] == "const":
        return Fraction(int(node["val"]))
    left = _eval_tree(node["left"])
    right = _eval_tree(node["right"])
    op = node["op"]
    if op == "+":
        return left + right
    if op == "-":
        return left - right
    if op == "*":
        return left * right
    if op == "/":
        if right == 0:
            raise ZeroDivisionError("division by zero")
        return left / right
    raise ValueError(f"unknown op: {op}")


def enumerate_solutions(spec: dict[str, Any], cap: int = 2) -> list[int]:
    """Parse structured quantities from prompt_body (or spec) and evaluate."""
    prompt_body = str(spec.get("prompt_body", ""))
    if prompt_body:
        env: dict[str, Fraction] = {k: Fraction(int(v)) for k, v in _INIT_RE.findall(prompt_body)}
        last_var: str | None = None
        for _, out_var, a_tok, op, b_tok in _STEP_RE.findall(prompt_body):
            a_val = env[a_tok] if a_tok in env else Fraction(int(a_tok))
            b_val = env[b_tok] if b_tok in env else Fraction(int(b_tok))
            if op == "+":
                res = a_val + b_val
            elif op == "-":
                res = a_val - b_val
            elif op == "*":
                res = a_val * b_val
            elif op == "/":
                if b_val == 0 or a_val % b_val != 0:
                    return []
                res = a_val / b_val
            else:
                return []
            env[out_var] = res
            last_var = out_var
        if last_var is None:
            return []
        val = env[last_var]
        if val.denominator != 1:
            return []
        return [int(val)][:cap]

    try:
        val = _eval_tree(spec["tree"])
    except ZeroDivisionError:
        return []
    if val.denominator != 1:
        return []
    return [int(val)][:cap]


def _build_tree(rng: random.Random, depth: int, max_leaf: int) -> tuple[dict[str, Any], int]:
    if depth <= 1:
        v = rng.randint(2, max_leaf)
        return {"op": "const", "val": v}, v
    left, lv = _build_tree(rng, depth - 1, max_leaf)
    right, rv = _build_tree(rng, depth - 1, max_leaf)
    ops = ["+", "-", "*"]
    if rv != 0 and lv % rv == 0 and abs(rv) > 1:
        ops.append("/")
    op = rng.choice(ops)
    # Keep intermediate values bounded
    if op == "*" and abs(lv * rv) > 50000:
        op = rng.choice(["+", "-"])
    if op == "+":
        val = lv + rv
    elif op == "-":
        val = lv - rv
    elif op == "*":
        val = lv * rv
    else:
        val = lv // rv
    return {"op": op, "left": left, "right": right}, val


def generate(rng: random.Random, level: int) -> Instance:
    """Generate an arithmetic expression-tree word problem with distractors."""
    depth, max_leaf, n_dist = _LEVEL_PARAMS[level]

    for _ in range(200):
        tree, expected = _build_tree(rng, depth, max_leaf)
        if abs(expected) > 500000:
            continue

        inits: list[tuple[str, int]] = []
        steps: list[tuple[int, str, str, str, str]] = []
        var_idx = 0
        step_idx = 0

        def emit(node: dict[str, Any]) -> str:
            nonlocal var_idx, step_idx
            if node["op"] == "const":
                name = f"v{var_idx}"
                var_idx += 1
                inits.append((name, int(node["val"])))
                return name
            a_name = emit(node["left"])
            b_name = emit(node["right"])
            step_idx += 1
            out_name = f"s{step_idx}"
            steps.append((step_idx, out_name, a_name, str(node["op"]), b_name))
            return out_name

        final_var = emit(tree)
        distractors = [f"d{i} = {rng.randint(5, 200)}" for i in range(n_dist)]
        init_str = ", ".join(f"{k} = {v}" for k, v in inits)
        dist_str = "; ".join(distractors)
        step_lines = "\n".join(
            f"Step {idx}: {out_v} = {a_v} {op} {b_v}." for idx, out_v, a_v, op, b_v in steps
        )
        prompt_body = (
            f"Arithmetic Chain (Level {level}):\n"
            f"Initial quantities: {init_str}.\n"
            f"Unused reference figures (ignore in calculations): {dist_str}.\n"
            f"Operations:\n{step_lines}\n"
            f"What is the integer value of {final_var}?"
        )
        spec: dict[str, Any] = {
            "family": "arithmetic",
            "level": level,
            "tree": tree,
            "prompt_body": prompt_body,
        }
        sols = enumerate_solutions(spec, cap=2)
        if len(sols) != 1 or sols[0] != expected:
            continue
        return Instance(
            prompt_body=prompt_body,
            spec=spec,
            answer=str(expected),
            answer_kind="int",
            difficulty_metric=float(depth * len(steps)),
        )
    raise RuntimeError(f"arithmetic: failed to generate unique instance at level {level}")
