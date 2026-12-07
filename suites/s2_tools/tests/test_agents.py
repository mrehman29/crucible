import json
import random
from typing import Any

from crucible.schema import Completion
from suites.s2_tools.generator import generate_tasks
from suites.s2_tools.grader import grade_completion


def oracle(task: Any) -> Completion:
    calls = task.meta["golden"]["calls"]
    messages = []
    for call in calls:
        messages.append(
            {
                "role": "assistant",
                "tool_calls": [
                    {
                        "function": {
                            "name": call["name"],
                            "arguments": json.dumps(call["args"], sort_keys=True),
                        }
                    }
                ],
            }
        )
        messages.append({"role": "tool", "content": "{}"})
    facts = " ".join(str(fact) for fact in task.meta["final"]["facts"])
    messages.append({"role": "assistant", "content": facts})
    return Completion(text=facts or "No matching tool is available.", messages=messages)


def test_oracle_scores_100_percent() -> None:
    tasks = generate_tasks(1, 150, {})
    grades = [grade_completion(task, oracle(task)) for task in tasks]
    assert all(grade.score == 1.0 for grade in grades)


def test_random_tool_agent_below_ten_percent() -> None:
    rng = random.Random(7)
    scores = []
    for task in generate_tasks(1, 150, {}):
        names = list(task.meta["tool_names"])
        name = rng.choice(names)
        completion = Completion(
            text="random",
            messages=[
                {
                    "role": "assistant",
                    "tool_calls": [{"function": {"name": name, "arguments": "{}"}}],
                }
            ],
        )
        scores.append(grade_completion(task, completion).score)
    assert sum(scores) / len(scores) < 0.10
