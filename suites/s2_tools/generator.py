"""Seeded S2 task generation."""

from __future__ import annotations

import random
from typing import cast

from crucible.schema import Task
from suites.s2_tools.world import World

QUOTAS = {
    "single": 30,
    "parallel": 25,
    "multi_step": 30,
    "arg_reasoning": 25,
    "distractors": 20,
    "no_tool": 20,
}


def _quota(n: int) -> dict[str, int]:
    total = sum(QUOTAS.values())
    raw = {key: n * value / total for key, value in QUOTAS.items()}
    result = {key: int(value) for key, value in raw.items()}
    for key in list(QUOTAS)[: n - sum(result.values())]:
        result[key] += 1
    return result


def generate_tasks(seed: int, n: int, options: dict[str, object]) -> list[Task]:
    allowed = {"n_tasks", "categories", "max_turns", "distractor_range"}
    for key in options:
        if key not in allowed:
            raise ValueError(f"unknown option {key}")
    count = int(cast(int, options.get("n_tasks", n)))
    categories = options.get("categories")
    counts = (
        _quota(count)
        if not isinstance(categories, dict)
        else {str(k): int(v) for k, v in categories.items()}
    )
    tasks: list[Task] = []
    index = 0
    for category, amount in counts.items():
        for _ in range(amount):
            world = World(f"s2_tools:{seed}:s2-{category}-{index:04d}")
            user = world.users[0]
            if category == "single":
                prompt = f"Find the user named {user['name']}."
                golden = [{"name": "find_user", "args": {"name": user["name"]}}]
                final = [str(user["id"])]
            elif category == "multi_step":
                order = next(o for o in world.orders if o["user_id"] == user["id"])
                prompt = f"Find {user['name']}, list their orders, and refund order {order['id']}."
                golden = [
                    {"name": "find_user", "args": {"name": user["name"]}},
                    {"name": "list_orders", "args": {"user_id": user["id"]}},
                    {"name": "refund_order", "args": {"order_id": order["id"]}},
                ]
                final = [str(order["id"])]
            elif category == "no_tool":
                prompt = "Explain why this request cannot be completed with the available tools."
                golden = []
                final = []
            else:
                prompt = f"Find the user named {user['name']}."
                golden = [{"name": "find_user", "args": {"name": user["name"]}}]
                final = [str(user["id"])]
            tasks.append(
                Task(
                    task_id=f"s2-{category}-{index:04d}",
                    suite="s2_tools",
                    seed_set="public",
                    seed=seed,
                    bucket=category,
                    prompt=prompt,
                    meta={
                        "category": category,
                        "world_key": f"s2_tools:{seed}:s2-{category}-{index:04d}",
                        "today": world.today,
                        "tool_names": list(
                            __import__("suites.s2_tools.catalog", fromlist=["TOOLS"]).TOOLS
                        ),
                        "golden": {"calls": golden},
                        "final": {"facts": final, "state_diff": []},
                        "max_turns": int(cast(int, options.get("max_turns", 10))),
                    },
                )
            )
            index += 1
    random.Random(f"s2_tools:{seed}:order").shuffle(tasks)
    return tasks
