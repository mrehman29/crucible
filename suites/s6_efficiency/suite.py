"""S6 plugin entry point."""
# ruff: noqa: E402

from __future__ import annotations

import random
import sys
from pathlib import Path
from typing import cast

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
from crucible.registry import register_suite
from crucible.schema import Completion, Grade, Task
from suites.s6_efficiency.bench import plan


@register_suite("s6_efficiency")
class S6EfficiencySuite:
    name = "s6_efficiency"
    options_schema = {
        "type": "object",
        "properties": {
            "n_tasks": {"type": "integer", "minimum": 1},
            "repeats": {"type": "integer", "minimum": 1},
            "prompt_lengths": {"type": "array"},
            "gen_lengths": {"type": "array"},
        },
    }

    def generate(self, seed: int, n: int, options: dict[str, object]) -> list[Task]:
        count = int(cast(int, options.get("n_tasks", n)))
        all_entries = plan(
            seed,
            int(cast(int, options.get("repeats", 3))),
            options.get("prompt_lengths")  # type: ignore[arg-type]
            if isinstance(options.get("prompt_lengths"), list)
            else None,
            options.get("gen_lengths") if isinstance(options.get("gen_lengths"), list) else None,  # type: ignore[arg-type]
        )
        if count >= len(all_entries):
            entries = all_entries
        else:
            # Keep a warmup, baseline, prompt, and generation measurement in
            # short smoke runs instead of taking a prefix of the plan.
            buckets: dict[str, list[dict[str, object]]] = {
                "warmup": [],
                "baseline": [],
                "pp": [],
                "gen": [],
            }
            for entry in all_entries:
                bucket = str(entry["bucket"])
                category = (
                    "warmup"
                    if bucket == "warmup"
                    else "baseline"
                    if bucket == "baseline"
                    else bucket[:2]
                    if bucket.startswith("pp")
                    else "gen"
                )
                buckets[category].append(entry)
            entries = []
            while len(entries) < count:
                added = False
                for category in ("warmup", "baseline", "pp", "gen"):
                    if buckets[category] and len(entries) < count:
                        entries.append(buckets[category].pop(0))
                        added = True
                if not added:
                    break
        tasks: list[Task] = []
        for index, entry in enumerate(entries):
            bucket = str(entry["bucket"])
            nonce = f"{random.Random(f's6:{seed}:{bucket}:{index}').getrandbits(64):016x}"
            if bucket == "warmup" or bucket == "baseline":
                prompt = f"Session {nonce}\nReply with OK."
            elif bucket.startswith("pp"):
                prompt = (
                    f"Session {nonce}\n"
                    + "steady measured filler " * max(1, int(entry["target_tokens"]) // 4)
                    + "\nReply with the single word DONE."
                )
            else:
                amount = int(entry["target_tokens"]) // 4
                prompt = (
                    f"Session {nonce}\nWrite numbers from 1 to {amount} in words, one per line."
                )
            tasks.append(
                Task(
                    task_id=f"s6-{bucket}-r{int(entry['repeat'])}",
                    suite=self.name,
                    seed_set="public",
                    seed=seed,
                    bucket=bucket,
                    prompt=prompt,
                    meta={
                        "bucket": bucket,
                        "target_tokens": entry["target_tokens"],
                        "repeat": entry["repeat"],
                        "nonce": nonce,
                    },
                )
            )
        return tasks

    def build_messages(self, task: Task) -> dict[str, object]:
        return {
            "messages": [
                {
                    "role": "system",
                    "content": "Complete the throughput measurement and follow the user request.",
                },
                {"role": "user", "content": task.prompt or ""},
            ]
        }

    def grade(self, task: Task, completion: Completion) -> Grade:
        bucket = str(task.bucket)
        valid = completion.error is None
        reason = ""
        measured_ttft = float((completion.server_stats or {}).get("ttft_s", completion.ttft_s))
        if bucket.startswith("pp"):
            target = int(task.meta["target_tokens"])
            valid = valid and 0.6 * target <= completion.prompt_tokens <= 1.6 * target
            if measured_ttft <= 0:
                valid = False
                reason = "non-positive ttft"
        elif bucket.startswith("gen"):
            valid = valid and completion.completion_tokens >= 0.5 * int(task.meta["target_tokens"])
            if measured_ttft <= 0:
                valid = False
                reason = "non-positive ttft"
        elif bucket == "baseline" and measured_ttft <= 0:
            valid = False
            reason = "non-positive ttft"
        derived = {
            "pp_tok_per_s": completion.prompt_tokens / measured_ttft if measured_ttft > 0 else None,
            "gen_tok_per_s": (completion.server_stats or {}).get("tok_per_s", completion.tok_per_s),
            "ttft_s": measured_ttft,
            "ttft_source": "server"
            if completion.server_stats and "ttft_s" in completion.server_stats
            else "client",
        }
        return Grade(
            score=1.0 if valid else 0.0,
            passed=valid,
            reason="valid measurement" if valid else reason or "measurement outside validity rule",
            rules=[{"text": "valid measurement", "passed": valid}],
            detail={
                "bucket": bucket,
                "target_tokens": task.meta["target_tokens"],
                "valid": valid,
                "invalid_reason": reason,
                "derived": derived,
            },
        )
