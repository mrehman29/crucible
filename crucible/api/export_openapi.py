"""Export or verify deterministic OpenAPI schema at crucible/api/openapi.json."""

from __future__ import annotations

import argparse
import difflib
import json
import os
import subprocess
import sys
from pathlib import Path

from crucible.api.app import create_app

OPENAPI_PATH = Path(__file__).with_name("openapi.json")
CONTRACT_NOTE = Path(__file__).parents[2] / "docs" / "contract-changes.md"


def _merge_base(repo_root: Path, base_ref: str) -> str | None:
    """Resolve the review base used by CI's contract-change gate."""
    proc = subprocess.run(
        ["git", "merge-base", base_ref, "HEAD"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else None


def render_openapi_json() -> str:
    """Generate deterministic OpenAPI JSON string from FastAPI app."""
    app = create_app()
    schema = app.openapi()
    return json.dumps(schema, sort_keys=True, indent=2) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export or check Crucible OpenAPI schema.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail with unified diff if crucible/api/openapi.json is out of date.",
    )
    parser.add_argument(
        "--contract-gate",
        action="store_true",
        help="Also require contract-change documentation against the merge base.",
    )
    args = parser.parse_args(argv)

    generated = render_openapi_json()
    if args.check:
        if not OPENAPI_PATH.exists():
            print(f"Missing {OPENAPI_PATH}", file=sys.stderr)
            return 1
        existing = OPENAPI_PATH.read_text(encoding="utf-8")
        if existing != generated:
            diff = difflib.unified_diff(
                existing.splitlines(keepends=True),
                generated.splitlines(keepends=True),
                fromfile=str(OPENAPI_PATH),
                tofile="<generated>",
            )
            sys.stderr.writelines(diff)
            return 1
        if not args.contract_gate and not os.environ.get("CRUCIBLE_CONTRACT_BASE"):
            print(f"OpenAPI schema is up to date ({OPENAPI_PATH}).")
            return 0
        repo_root = OPENAPI_PATH.parents[2]
        base_ref = os.environ.get("CRUCIBLE_CONTRACT_BASE", "origin/main")
        try:
            base = _merge_base(repo_root, base_ref)
            if base is None and base_ref == "origin/main":
                subprocess.run(
                    [
                        "git",
                        "fetch",
                        "--no-tags",
                        "origin",
                        "+refs/heads/main:refs/remotes/origin/main",
                    ],
                    cwd=str(repo_root),
                    capture_output=True,
                    text=True,
                    check=False,
                )
                base = _merge_base(repo_root, base_ref)
        except OSError:
            base = None
        if base is None:
            print(
                "Cannot resolve origin/main merge-base for the OpenAPI contract gate.",
                file=sys.stderr,
            )
            return 1
        openapi_changed = (
            subprocess.run(
                ["git", "diff", "--quiet", base, "--", str(OPENAPI_PATH)],
                cwd=str(repo_root),
                check=False,
            ).returncode
            != 0
        )
        note_changed = (
            subprocess.run(
                ["git", "diff", "--quiet", base, "--", str(CONTRACT_NOTE)],
                cwd=str(repo_root),
                check=False,
            ).returncode
            != 0
        )
        if openapi_changed and not note_changed:
            print(
                "OpenAPI differs from the merge-base but docs/contract-changes.md "
                "was not changed in the same range.",
                file=sys.stderr,
            )
            return 1
        print(f"OpenAPI schema is up to date ({OPENAPI_PATH}).")
        return 0

    OPENAPI_PATH.write_text(generated, encoding="utf-8")
    print(f"Wrote {OPENAPI_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
