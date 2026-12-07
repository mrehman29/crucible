"""A deterministic, mutable fake tool world."""

from __future__ import annotations

import json
import random
from typing import Any

from suites.s2_tools.names import name


class World:
    def __init__(self, key: str | int) -> None:
        self.rng = random.Random(str(key))
        used: set[str] = set()
        year = self.rng.randrange(1, 9)
        month = self.rng.randrange(1, 13)
        day = self.rng.randrange(1, 28)
        self.today = f"203{year}-{month:02d}-{day:02d}"
        self.users = [
            {"id": f"u{i:03d}", "name": name(self.rng, used), "email": f"u{i}@example.test"}
            for i in range(20)
        ]
        self.orders = [
            {
                "id": f"o{i:03d}",
                "user_id": self.users[i % 20]["id"],
                "amount": round(10 + self.rng.random() * 90, 2),
                "status": "open",
            }
            for i in range(60)
        ]
        self.products = [
            {
                "id": f"p{i:03d}",
                "name": name(self.rng, used),
                "price": round(5 + self.rng.random() * 95, 2),
                "stock": self.rng.randrange(1, 50),
            }
            for i in range(30)
        ]
        self.mutations: list[dict[str, Any]] = []

    def call(self, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        if tool == "find_user":
            found = [
                u
                for u in self.users
                if str(args.get("name", "")).casefold() == u["name"].casefold()
            ]
            return found[0] if found else {"error": "not_found"}
        if tool == "list_orders":
            return {
                "orders": [
                    o
                    for o in self.orders
                    if o["user_id"] == args.get("user_id") and o["status"] == "open"
                ]
            }
        if tool == "refund_order":
            order = next((o for o in self.orders if o["id"] == args.get("order_id")), None)
            if order is None:
                return {"error": "not_found"}
            order["status"] = "refunded"
            self.mutations.append({"id": order["id"], "status": order["status"]})
            return order
        if tool == "get_product":
            return next(
                (p for p in self.products if p["id"] == args.get("product_id")),
                {"error": "not_found"},
            )
        if tool == "weather_now":
            return {"city": args.get("city"), "unit": args.get("unit", "c"), "temperature": 21.5}
        if tool == "schedule_lookup":
            return {"date": args.get("date"), "available": True}
        if tool == "temperature_convert":
            value = float(args["value"])
            if args["from_unit"] != args["to_unit"]:
                value = value * 9 / 5 + 32 if args["from_unit"] == "c" else (value - 32) * 5 / 9
            return {"value": round(value, 2), "unit": args["to_unit"]}
        if tool.startswith("lookup_"):
            return {"tool": tool, "query": args.get("query"), "value": "catalog result"}
        return {"error": "unknown_tool"}

    def state_diff(self) -> list[dict[str, Any]]:
        return sorted(self.mutations, key=lambda item: json.dumps(item, sort_keys=True))
