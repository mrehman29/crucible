# PR8 CodeRabbit consolidated self-check

Base: `d7e1ba172655d4a8f2078fd048efd1fffd2f0aff`

VERDICT: APPROVE

## External adjudication

All 29 findings were valid and fixed; none deferred or rejected.

1. Cached chart symlinks are cache misses.
2. Cached summaries require exact requested scope.
3. Artifact preflight uses configured results root.
4. Finite means recover from overflowing ordinary sums.
5. Pooled speed estimate survives an unrepresentable pair quotient; CI is withheld.
6. Thinking latency excludes nonfinite pairs and charts omit unusable points.
7. Historical mutation regressions use checked-in fixtures, not `git show`.
8. Bundle snapshot test hooks descriptor capture.
9. ZIP route retains requested alias and uses canonical attachment name.
10. Recovery command quotes unsafe identifiers; run-ID grammar is full-string.
11. Cyclic study resolution maps to invalid-path 403.
12. Publication lock rejects symlink/hard-link aliasing of `.lock`.
13. `match` evidence values must equal declared expected values when present.
14. Template captures normalize include names before caching/digesting.
15. Summary study identity is verified before report rendering.
16. Fact-sidecar size is checked before any publication write.
17. Caveat-number payload disclosure is documented.
18. Preview refuses symlinked report study roots.
19. Bundle section extraction removes framing delimiters only.
20. Bundle capture has one typed regular-file boundary.
21. Destination symlink loops become `BundleError`.
22. Post-commit archive warnings are best-effort.
23. Git path checks classify NUL-separated bytes before decoding.
24. Chart-free reports do not preflight unused chart paths.
25. FIFO mutation emits/required consumer-specific readiness.
26. Bad telemetry fixture changes its otherwise-positive throughput.
27. Raw-data canary is serialized in `meta` and asserted in JSONL.
28. Bounded child receive remains deadline-aware for fragmented messages.
29. All above changes were tested as one consolidated round.

Protected UI/Console/Design/OpenAPI/curated-report paths are unchanged from the base; OpenAPI contract check confirmed byte stability.

## Checks

| Command | Exit | Result |
|---|---:|---|
| `source .venv/bin/activate && ruff check .` | 0 | all checks passed |
| `source .venv/bin/activate && ruff format --check .` | 0 | 210 files formatted |
| `source .venv/bin/activate && mypy crucible scripts` | 0 | 44 source files clean |
| `source .venv/bin/activate && python -m crucible.api.export_openapi --check --contract-gate` | 0 | schema up to date |
| `source .venv/bin/activate && pytest tests/test_security_integrity.py tests/test_api.py analysis/tests/test_*.py` | 0 | 754 passed, 1 FastAPI TestClient deprecation warning, 747.33s |

Remaining: none.
