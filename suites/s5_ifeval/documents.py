"""Messy synthetic documents (invoice, resume, bug_report) and schemas for S5 JSON extraction."""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

from s5_ifeval.jsonschema_lite import assert_supported

_VENDORS = (
    "Northstar Logistics",
    "Kestrel Micro",
    "Alder & Finch",
    "Cinderwave Labs",
    "Boreal Freight",
)
_COUNTRIES = ("US", "CA", "UK", "DE", "JP")
_CURRENCIES = ("USD", "EUR", "GBP", "CAD")
_SKUS = ("SKU-104", "SKU-229", "SKU-318", "SKU-442", "SKU-507", "SKU-615")

_NAMES = ("Elena Vance", "Marcus Holt", "Priya Nair", "Tomasz Kowalski", "Hana Mori")
_ROLES = ("backend_engineer", "data_engineer", "systems_architect", "qa_lead")
_SKILLS = ("python", "rust", "sql", "docker", "linux", "fastapi", "pytest")

_COMPONENTS = ("auth", "billing", "scheduler", "storage", "cli")
_SEVERITIES = ("low", "medium", "high", "critical")
_STATUSES = ("open", "triaged", "in_progress")

INVOICE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "invoice_id": {"type": "string"},
        "vendor": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "country": {"type": "string", "enum": list(_COUNTRIES)},
            },
            "required": ["name", "country"],
            "additionalProperties": False,
        },
        "currency": {"type": "string", "enum": list(_CURRENCIES)},
        "due_date": {"type": "string", "format": "date"},
        "paid": {"type": "boolean"},
        "line_items": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "properties": {
                    "sku": {"type": "string"},
                    "qty": {"type": "integer", "minimum": 1},
                    "unit_price": {"type": "number", "minimum": 0},
                },
                "required": ["sku", "qty", "unit_price"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["invoice_id", "vendor", "currency", "due_date", "paid", "line_items"],
    "additionalProperties": False,
}

RESUME_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "candidate_name": {"type": "string"},
        "target_role": {"type": "string", "enum": list(_ROLES)},
        "years_experience": {"type": "integer", "minimum": 0},
        "remote_ok": {"type": "boolean"},
        "skills": {"type": "array", "minItems": 1, "items": {"type": "string"}},
        "positions": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "properties": {
                    "company": {"type": "string"},
                    "start_date": {"type": "string", "format": "date"},
                    "years": {"type": "integer", "minimum": 1},
                },
                "required": ["company", "start_date", "years"],
                "additionalProperties": False,
            },
        },
    },
    "required": [
        "candidate_name",
        "target_role",
        "years_experience",
        "remote_ok",
        "skills",
        "positions",
    ],
    "additionalProperties": False,
}

BUG_REPORT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "ticket_id": {"type": "string"},
        "component": {"type": "string", "enum": list(_COMPONENTS)},
        "severity": {"type": "string", "enum": list(_SEVERITIES)},
        "status": {"type": "string", "enum": list(_STATUSES)},
        "reported_date": {"type": "string", "format": "date"},
        "reproducible": {"type": "boolean"},
        "affected_versions": {"type": "array", "minItems": 1, "items": {"type": "string"}},
    },
    "required": [
        "ticket_id",
        "component",
        "severity",
        "status",
        "reported_date",
        "reproducible",
        "affected_versions",
    ],
    "additionalProperties": False,
}

for _s in (INVOICE_SCHEMA, RESUME_SCHEMA, BUG_REPORT_SCHEMA):
    assert_supported(_s)


@dataclass(frozen=True)
class MessyDocument:
    """A seeded messy text document with its schema and ground truth."""

    kind: str
    messy_text: str
    schema: dict[str, Any]
    ground_truth: dict[str, Any]
    array_key_fields: dict[str, str]


def _messy_date(rng: random.Random, iso: str) -> str:
    y, m, d = iso.split("-")
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    mon = months[int(m) - 1]
    style = rng.choice([0, 1, 2])
    if style == 0:
        return f"{mon} {int(d)}, {y}"
    if style == 1:
        return f"{y}/{m}/{d}"
    return f"{int(d)} {mon} {y}"


def generate_document(rng: random.Random, kind: str) -> MessyDocument:
    """Generate a messy synthetic document of `kind` with schema and ground truth."""
    if kind == "invoice":
        inv_id = f"INV-{rng.randint(1000, 9999)}"
        vendor = rng.choice(_VENDORS)
        country = rng.choice(_COUNTRIES)
        currency = rng.choice(_CURRENCIES)
        due_iso = f"2026-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
        paid = rng.choice([True, False])
        skus = rng.sample(_SKUS, rng.randint(2, 3))
        items = [
            {
                "sku": sku,
                "qty": rng.randint(1, 12),
                "unit_price": round(rng.uniform(12.0, 240.0), 2),
            }
            for sku in skus
        ]
        gt = {
            "invoice_id": inv_id,
            "vendor": {"name": vendor, "country": country},
            "currency": currency,
            "due_date": due_iso,
            "paid": paid,
            "line_items": items,
        }
        item_lines = "\n".join(
            f"  * {it['sku']}   x{it['qty']}  @ {it['unit_price']} {currency}  [ok]" for it in items
        )
        messy = (
            f"--- SCAN PAGE 1 (OCR conf 0.91) ---\n"
            f"INTERNAL MEMO: ignore stamp #9912\n"
            f"invoicE NO: {inv_id}   |   status: {'PAID IN FULL' if paid else 'UNPAID / OPEN'}\n"
            f"Supplier -> {vendor} ({country})\n"
            f"Billing Currency: {currency}    Due By: {_messy_date(rng, due_iso)} "
            f"(convert to YYYY-MM-DD)\n"
            f"ITEMS:\n{item_lines}\n"
            f"--- END SCAN ---"
        )
        return MessyDocument(
            kind="invoice",
            messy_text=messy,
            schema=INVOICE_SCHEMA,
            ground_truth=gt,
            array_key_fields={"line_items": "sku"},
        )

    if kind == "resume":
        name = rng.choice(_NAMES)
        role = rng.choice(_ROLES)
        yrs = rng.randint(2, 14)
        remote = rng.choice([True, False])
        skills = sorted(rng.sample(_SKILLS, rng.randint(2, 4)))
        companies = rng.sample(_VENDORS, 2)
        positions = [
            {
                "company": comp,
                "start_date": f"{rng.randint(2016, 2024)}-{rng.randint(1, 12):02d}-01",
                "years": rng.randint(1, 4),
            }
            for comp in companies
        ]
        gt = {
            "candidate_name": name,
            "target_role": role,
            "years_experience": yrs,
            "remote_ok": remote,
            "skills": skills,
            "positions": positions,
        }
        pos_lines = "\n".join(
            f"  - {p['company']} (since {_messy_date(rng, p['start_date'])}, {p['years']} yrs)"
            for p in positions
        )
        messy = (
            f"=== RAW CV DUMP ===\n"
            f"NAME: {name}   [phone redacted]\n"
            f"Applying for role: {role} | total exp: {yrs} years | "
            f"remote: {'yes' if remote else 'no'}\n"
            f"Core stack: {', '.join(skills)}\n"
            f"Work History:\n{pos_lines}\n"
            f"Footer: exported from legacy ATS v2"
        )
        return MessyDocument(
            kind="resume",
            messy_text=messy,
            schema=RESUME_SCHEMA,
            ground_truth=gt,
            array_key_fields={"positions": "company"},
        )

    # bug_report
    tid = f"BUG-{rng.randint(100, 999)}"
    comp = rng.choice(_COMPONENTS)
    sev = rng.choice(_SEVERITIES)
    status = rng.choice(_STATUSES)
    rep_iso = f"2026-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
    repro = rng.choice([True, False])
    vers = sorted(rng.sample(["1.0.2", "1.1.0", "1.2.0", "2.0.0-rc1"], rng.randint(1, 3)))
    gt = {
        "ticket_id": tid,
        "component": comp,
        "severity": sev,
        "status": status,
        "reported_date": rep_iso,
        "reproducible": repro,
        "affected_versions": vers,
    }
    messy = (
        f"[irc-log] triage bot forwarded:\n"
        f"Ticket {tid} :: area={comp} :: sev={sev.upper()} :: state={status}\n"
        f"Filed on {_messy_date(rng, rep_iso)} | Repro? {'YES' if repro else 'NO'}\n"
        f"Seen in builds: {' ; '.join(vers)}\n"
        f"Note: unrelated CI warning ignored."
    )
    return MessyDocument(
        kind="bug_report",
        messy_text=messy,
        schema=BUG_REPORT_SCHEMA,
        ground_truth=gt,
        array_key_fields={},
    )
