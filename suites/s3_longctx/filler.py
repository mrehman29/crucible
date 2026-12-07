"""Original synthetic filler templates (>= 30 per genre) for s3_longctx."""

from __future__ import annotations

import random

from s3_longctx.world import World

# 30 original wiki templates (mention only non-questioned attributes: team, floor, timezone)
WIKI_TEMPLATES: tuple[str, ...] = (
    (
        "The {team} engineering handbook outlines standard procedures for onboarding new staff "
        "members on floor {floor}."
    ),
    (
        "Internal documentation for the {team} group describes how weekly retrospectives are "
        "archived in the shared repository."
    ),
    (
        "Architecture notes for {team} explain why configuration files are reviewed before each "
        "scheduled maintenance window."
    ),
    (
        "A reference guide maintained by {person} ({timezone}) summarizes the naming "
        "conventions used across internal repositories."
    ),
    (
        "The {team} runbook specifies that alerts must be acknowledged within fifteen minutes "
        "during primary business hours."
    ),
    (
        "Workspace guidelines for floor {floor} remind contributors to label shared equipment "
        "and update desk booking logs."
    ),
    (
        "Design notes from {person} cover the motivation behind separating read replicas from "
        "transactional storage nodes."
    ),
    (
        "The {team} onboarding checklist lists required access groups, local development "
        "scripts, and documentation links."
    ),
    (
        "Quarterly planning notes for {team} highlight improvements in build caching and faster "
        "continuous integration feedback."
    ),
    (
        "A style guide authored by {person} recommends short function signatures and explicit "
        "error messages in internal tools."
    ),
    (
        "The {team} glossary defines common acronyms used in architecture reviews, capacity "
        "briefings, and post-incident summaries."
    ),
    (
        "Operational notes for floor {floor} describe backup power testing and routine network "
        "switch firmware upgrades."
    ),
    (
        "The {team} release checklist requires passing unit tests, clean linter output, and "
        "updated changelog entries."
    ),
    (
        "A troubleshooting note by {person} explains how to inspect local cache hit rates "
        "without restarting worker processes."
    ),
    (
        "The {team} capacity guide documents baseline memory budgets for batch workers running "
        "during overnight windows."
    ),
    (
        "Security hygiene notes for {team} remind engineers to rotate temporary tokens and "
        "avoid committing local scratch files."
    ),
    (
        "The {team} API conventions page describes pagination cursors, consistent timestamp "
        "formatting, and idempotency keys."
    ),
    (
        "A short memo from {person} ({timezone}) details how cross-office handoffs are "
        "scheduled between morning and afternoon shifts."
    ),
    (
        "The {team} testing handbook recommends deterministic fixtures and isolated temporary "
        "directories for all integration suites."
    ),
    (
        "Facility notes for floor {floor} list quiet focus zones, printer locations, and "
        "conference room reservation etiquette."
    ),
    (
        "The {team} observability page outlines structured logging fields, request correlation "
        "headers, and health-check endpoints."
    ),
    (
        "A migration note by {person} summarizes the steps taken to retire legacy configuration "
        "flags safely."
    ),
    (
        "The {team} dependency policy requires pinning exact versions in lockfiles and "
        "reviewing transitive updates monthly."
    ),
    (
        "Training materials for {team} walk through common debugging workflows using "
        "reproducible local test harnesses."
    ),
    (
        "A brief overview by {person} explains how queue backpressure prevents downstream "
        "worker saturation under bursty load."
    ),
    (
        "The {team} archive index catalogs historical design documents, RFC numbers, and "
        "retired service endpoints."
    ),
    (
        "Performance notes for {team} compare sequential disk reads against buffered streaming "
        "under typical batch workloads."
    ),
    (
        "A note from {person} ({timezone}) documents the standard template used for monthly "
        "engineering status updates."
    ),
    (
        "The {team} branching guide recommends small, focused pull requests with clear commit "
        "messages and linked test runs."
    ),
    (
        "Internal wiki notes for floor {floor} outline emergency exit routes, badge reader "
        "maintenance, and visitor sign-in rules."
    ),
)

# 30 original meeting-note templates
MEETING_TEMPLATES: tuple[str, ...] = (
    (
        "Weekly sync ({team}): {person} opened the session by reviewing sprint velocity and "
        "upcoming documentation tasks."
    ),
    (
        "Design review ({team}): attendees discussed schema validation ergonomics and agreed to "
        "keep error messages concise."
    ),
    (
        "Standup note ({timezone}): {person} reported steady progress on test coverage and "
        "plans to pair on code review."
    ),
    (
        "Planning session ({team}): the group prioritized reducing flaky test retries and "
        "simplifying local setup scripts."
    ),
    (
        "Retrospective ({team}): contributors noted that smaller pull requests significantly "
        "shortened review turnaround times."
    ),
    (
        "Handoff call ({timezone}): {person} walked through open maintenance tickets and "
        "confirmed no blockers for the afternoon."
    ),
    (
        "Architecture sync ({team}): participants compared polling intervals against "
        "event-driven notifications for status updates."
    ),
    (
        "Triage meeting ({team}): {person} categorized incoming minor UI polish requests for "
        "the next maintenance cycle."
    ),
    (
        "Onboarding check-in (floor {floor}): new team members shared feedback on the local "
        "build guide and sample fixtures."
    ),
    (
        "Tech talk summary ({team}): {person} demonstrated profiling techniques for locating "
        "unexpected string allocations."
    ),
    (
        "Cross-team sync ({team}): representatives aligned on shared JSON field names and "
        "consistent date formatting rules."
    ),
    (
        "Readiness review ({team}): {person} verified that rollback scripts and backup "
        "snapshots were tested in staging."
    ),
    (
        "Tooling discussion ({team}): attendees evaluated linter rules to catch unused imports "
        "and overly complex functions."
    ),
    (
        "Documentation sprint ({team}): {person} ({timezone}) reorganized the getting-started "
        "guide into clearer sections."
    ),
    (
        "Lunch-and-learn ({team}): the presenter covered deterministic random number generation "
        "for reproducible benchmarks."
    ),
    (
        "Capacity check-in ({team}): {person} reviewed disk usage trends on build runners and "
        "scheduled cache pruning."
    ),
    (
        "Roadmap alignment ({team}): leads discussed balancing feature delivery with technical "
        "debt reduction next month."
    ),
    (
        "Sync notes ({timezone}): {person} confirmed that the staging environment mirrors "
        "production configuration defaults."
    ),
    (
        "Review meeting ({team}): contributors agreed on naming conventions for test helpers "
        "and fixture directories."
    ),
    (
        "Operations sync ({team}): {person} shared metrics showing lower build times after "
        "parallelizing static checks."
    ),
    (
        "Design critique ({team}): participants simplified the command-line flags and removed "
        "redundant configuration options."
    ),
    (
        "Quality sync ({team}): {person} highlighted edge cases around empty inputs, Unicode "
        "normalization, and timeouts."
    ),
    (
        "Infrastructure update (floor {floor}): facilities confirmed weekend maintenance will "
        "not affect remote build servers."
    ),
    (
        "Sprint demo ({team}): {person} showcased the updated summary table layout and keyboard "
        "navigation shortcuts."
    ),
    (
        "API review ({team}): the group confirmed backward compatibility for existing "
        "serialized output schemas."
    ),
    (
        "Mentorship sync ({timezone}): {person} reviewed recent code comments and discussed "
        "strategies for clearer docstrings."
    ),
    (
        "Cleanup kickoff ({team}): volunteers signed up to archive stale branches and remove "
        "deprecated helper scripts."
    ),
    (
        "Benchmarking sync ({team}): {person} noted the importance of warm-up runs before "
        "measuring steady-state latency."
    ),
    (
        "Security check-in ({team}): attendees verified that secret scanning hooks run "
        "automatically before every push."
    ),
    (
        "Closing notes ({team}): {person} thanked everyone for keeping documentation "
        "synchronized with recent code changes."
    ),
)

# 30 original ops/deploy log templates
LOG_TEMPLATES: tuple[str, ...] = (
    (
        "[INFO] {team}-worker: completed scheduled cache compaction cleanly; memory footprint "
        "remains nominal."
    ),
    "[INFO] scheduler: dispatched nightly backup verification job for {team} storage volume.",
    "[INFO] gateway: reloaded routing table from verified snapshot; active connections unaffected.",
    "[INFO] ci-runner: finished static typecheck and lint pass on branch maintained by {person}.",
    "[INFO] healthcheck: all {team} worker processes responded within expected latency thresholds.",
    (
        "[INFO] build-agent: cached wheel artifacts verified against checksum manifest on floor "
        "{floor}."
    ),
    "[INFO] metrics-exporter: flushed counter batch for {team} dashboards without dropped samples.",
    (
        "[INFO] config-watcher: no drift detected between repository defaults and active {team} "
        "settings."
    ),
    "[INFO] storage-gc: reclaimed expired temporary artifacts from scratch directory cleanly.",
    "[INFO] audit-log: recorded routine permission check initiated by {person} ({timezone}).",
    "[INFO] deploy-hook: preflight validation passed for {team} staging container image.",
    "[INFO] queue-monitor: consumer lag returned to zero after brief morning traffic spike.",
    "[INFO] cert-manager: verified TLS certificate validity window remains above thirty days.",
    "[INFO] test-harness: parallel fixture setup completed with deterministic seed ordering.",
    "[INFO] log-rotator: compressed and archived previous week operational logs for {team}.",
    "[INFO] artifact-sync: mirrored documentation bundle to internal static server.",
    "[INFO] lock-manager: released advisory file lock after clean completion of batch job.",
    "[INFO] proxy-node: upstream connection pool warmed and ready for {team} requests.",
    "[INFO] db-vacuum: routine index maintenance finished without blocking read queries.",
    "[INFO] env-check: confirmed Python runtime and pinned dependencies match lockfile.",
    "[INFO] lint-gate: zero formatting or import-order issues reported across {team} modules.",
    "[INFO] snapshotter: incremental volume snapshot completed and verified for {team}.",
    "[INFO] secret-scan: repository scan completed with zero leaked credentials or tokens.",
    "[INFO] worker-pool: scaled idle worker count down smoothly after batch queue drained.",
    "[INFO] schema-check: validated exported JSON schema against frozen contract baseline.",
    "[INFO] cron-daemon: triggered weekly dependency audit report for {team} maintainers.",
    "[INFO] net-probe: internal loopback latency within normal bounds across {timezone} nodes.",
    "[INFO] package-build: wheel metadata and entrypoints verified in clean virtual environment.",
    "[INFO] trace-collector: sampled request spans exported to local diagnostics buffer.",
    "[INFO] shutdown-hook: drained in-flight tasks gracefully before planned worker restart.",
)

GENRE_TEMPLATES: dict[str, tuple[str, ...]] = {
    "wiki": WIKI_TEMPLATES,
    "meetings": MEETING_TEMPLATES,
    "logs": LOG_TEMPLATES,
}

FINE_TUNE_SENTENCE = "Routine status checks remain normal across all active regional teams."


def render_filler_paragraph(
    rng: random.Random, world: World, genre: str, doc_idx: int, para_idx: int
) -> str:
    """Render one coherent filler paragraph without leaking any questioned attributes."""
    templates = GENRE_TEMPLATES[genre]
    tmpl = templates[(doc_idx * 7 + para_idx) % len(templates)]
    person = rng.choice(world.people)
    return tmpl.format(
        team=person.team, person=person.name, floor=person.floor, timezone=person.timezone
    )
