# Generic report templates

Templates are Jinja files rendered from the persisted `summary.json` analysis
artifact. The supported IDs are `summary`, `leaderboard`, `hypotheses`,
`limitations`, and `blog`; their filenames are the matching `.md` name.

The context contains `study`, `summary`, `analysis`, and `fact` helpers. Templates
must display supplied values and must not calculate headline statistics or embed
study/model-specific logic. Numeric claims are recorded by the report renderer's
fact-check table before publication.

## Study-specific caveats

A study may add an optional `studies/<name>/limitations.md` next to its `study.yaml`
(it is not part of the study schema). The `limitations` template renders it under
"Study-specific caveats", so the caveats also appear wherever `limitations` is included
(`summary`, `blog`). The file is plain Markdown read as data, never as a Jinja template;
it must be a regular UTF-8 file inside the study folder (no symlinks, at most 64 KiB).

Write values that come from the analysis as pointer tokens so they are fact-checked like
any template fact: `{{fact:/hypotheses/H2/observed|.2f}}` renders the value rounded to two
decimals while the fact check compares the raw `summary.json` value. Allowed formats are
`d`, `f` and `%` with optional `,` grouping and up to two decimals. An unresolvable pointer
blocks the report. Numbers typed literally in the file (for example, values from an
exploratory check that `summary.json` does not hold) are listed in the fact check as
`authored` so readers can see which numbers are not pointer-checked.
