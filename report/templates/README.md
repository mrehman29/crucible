# Generic report templates

Templates are Jinja files rendered from the persisted `summary.json` analysis
artifact. The supported IDs are `summary`, `leaderboard`, `hypotheses`,
`limitations`, and `blog`; their filenames are the matching `.md` name.

The context contains `study`, `summary`, `analysis`, and `fact` helpers. Templates
must display supplied values and must not calculate headline statistics or embed
study/model-specific logic. Numeric claims are recorded by the report renderer's
fact-check table before publication.
