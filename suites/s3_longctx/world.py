"""Seeded synthetic enterprise world for s3_longctx (single source of truth)."""

from __future__ import annotations

import random
from dataclasses import dataclass

_FIRST_SYL = (
    "Al",
    "Br",
    "Cor",
    "Dar",
    "El",
    "Fen",
    "Gar",
    "Hal",
    "Ir",
    "Jon",
    "Kel",
    "Lor",
    "Mar",
    "Nor",
    "Or",
    "Pel",
    "Quin",
    "Rav",
    "Sol",
    "Tar",
    "Ul",
    "Val",
    "Wen",
    "Xan",
    "Yor",
    "Zan",
)
_LAST_SYL = (
    "ber",
    "den",
    "ford",
    "gate",
    "holt",
    "kin",
    "land",
    "mont",
    "ner",
    "park",
    "quist",
    "ridge",
    "shaw",
    "ton",
    "vale",
    "ward",
    "well",
    "wick",
    "wood",
    "worth",
)
_TEAMS = (
    "Platform",
    "Telemetry",
    "Storage",
    "Logistics",
    "Billing",
    "Security",
    "Scheduler",
    "Analytics",
    "Compliance",
    "Gateway",
)
_SERVICES = (
    "auth-proxy",
    "ledger-sync",
    "blob-store",
    "queue-router",
    "metric-ingest",
    "index-worker",
    "cache-edge",
    "cron-runner",
)
_REGIONS = ("us-east", "us-west", "eu-central", "ap-south", "ca-central")
_QUARTERS = ("Q1", "Q2", "Q3", "Q4")
_SEVS = ("sev-1", "sev-2", "sev-3")


@dataclass(frozen=True)
class Person:
    name: str
    team: str
    manager: str | None
    badge: str
    floor: int
    timezone: str


@dataclass(frozen=True)
class Invoice:
    invoice_id: str
    approver: str
    amount: int


@dataclass(frozen=True)
class Incident:
    incident_id: str
    severity: str
    quarter: str
    service: str


@dataclass(frozen=True)
class World:
    people: tuple[Person, ...]
    invoices: tuple[Invoice, ...]
    incidents: tuple[Incident, ...]
    team_regions: tuple[tuple[str, str], ...]


def _make_name(rng: random.Random, used: set[str]) -> str:
    for _ in range(100):
        first = rng.choice(_FIRST_SYL) + rng.choice(("a", "en", "is", "or", "an", "el"))
        last = rng.choice(_FIRST_SYL) + rng.choice(_LAST_SYL)
        full = f"{first} {last}"
        if full not in used:
            used.add(full)
            return full
    raise RuntimeError("failed to generate unique safe name")


def build_world(seed: int, n_people: int = 48) -> World:
    """Build a deterministic world of people, reporting tree, invoices, and incidents."""
    rng = random.Random(f"s3_world|{seed}")
    used_names: set[str] = set()
    names = [_make_name(rng, used_names) for _ in range(n_people)]

    # First 6 are directors (manager=None), rest report to someone earlier
    people: list[Person] = []
    used_badges: set[str] = set()
    tzs = ("UTC-8", "UTC-5", "UTC+0", "UTC+1", "UTC+9")
    for idx, name in enumerate(names):
        team = _TEAMS[idx % len(_TEAMS)]
        manager = None if idx < 6 else names[rng.randrange(0, min(idx, 18))]
        while True:
            badge = f"BG-{rng.randint(1000, 9999)}"
            if badge not in used_badges:
                used_badges.add(badge)
                break
        people.append(
            Person(
                name=name,
                team=team,
                manager=manager,
                badge=badge,
                floor=rng.randint(1, 8),
                timezone=rng.choice(tzs),
            )
        )

    # Invoices with near-identical 4-digit IDs as distractors
    base_num = rng.randint(2000, 8900)
    invoices: list[Invoice] = []
    used_inv: set[str] = set()
    for i in range(16):
        inv_num = base_num + (i if i < 6 else rng.randint(10, 900))
        inv_id = f"#{inv_num}"
        if inv_id in used_inv:
            inv_id = f"#{base_num + 900 + i}"
        used_inv.add(inv_id)
        approver = rng.choice(people[6:]).name
        invoices.append(
            Invoice(invoice_id=inv_id, approver=approver, amount=rng.randint(400, 9500))
        )

    # Incidents across quarters and severities
    incidents: list[Incident] = []
    for i in range(28):
        inc_id = f"INC-{100 + i}"
        sev = _SEVS[i % len(_SEVS)]
        q = _QUARTERS[(i // 3) % len(_QUARTERS)]
        svc = rng.choice(_SERVICES)
        incidents.append(Incident(incident_id=inc_id, severity=sev, quarter=q, service=svc))

    team_regions = tuple((t, rng.choice(_REGIONS)) for t in _TEAMS)
    return World(
        people=tuple(people),
        invoices=tuple(invoices),
        incidents=tuple(incidents),
        team_regions=team_regions,
    )
