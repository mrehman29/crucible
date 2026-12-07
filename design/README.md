# Crucible Console design (WP0)

- **Figma file:** [Crucible Console](https://www.figma.com/design/BT0TjvDMIuOU4LnHK11Awe)
- **FigJam copy of the main user flow** (generated from Mermaid; the same flow is drawn natively on page `02 Flows`): https://www.figma.com/board/SFQZXHNS0kjzg8zbEztgdw
- Spec: `D0-design.md` and `PLAN.md` A6. Status: ready for review (`design/review_v1.md`).

## What is here

| File | Content |
|---|---|
| `coverage.md` | Every A6 row and function → frame(s) → node id, plus frame → PNG table (generated) |
| `spec.md` | Per screen: purpose, data (A5.7 / A5.1 / A5.2 / A5.4), actions → API calls, validation, states |
| `contract-gaps.md` | G01–G25: everything the screens need that PLAN does not define yet, with proposed contract changes |
| `frames/*.png` | One 1× export per frame, named `<page>__<frame>.png` (49 files) |
| `sample-data.json`, `sample-data-study2.json` | The numbers shown on the frames |
| `tools/sample_data.py`, `tools/sample_data_study2.py` | Compute those numbers (CIs, paired differences, Holm), so every screen agrees |
| `tools/frames.json`, `tools/build_coverage.py` | Frame manifest (page, frame, node id, A6 row, PNG) and the script that writes `coverage.md` |

Regenerate:
```
python3 design/tools/sample_data.py > design/sample-data.json
python3 design/tools/sample_data_study2.py > design/sample-data-study2.json
python3 design/tools/build_coverage.py      # fails if a frame's PNG is missing
```
The sample numbers are illustrative design data, not results.

## Figma pages

| Page | Content |
|---|---|
| `00 Cover & index` | Every frame with its page, A6 row and node id |
| `01 Design system` | Variables: Primitives, Color (Light / Dark modes), Spacing, Radius, Typography. Text and effect styles. `Color · Light`, `Color · Dark`, `Type ramp`, `Spacing & radius` boards. `Components` board: icons, Button, Input, Select, Checkbox, Toggle, Segment, Tag chip, Menu option, Status badge, Progress, Toast, Banner, State message, Dialog, JSON viewer, Nav item, Tab, Table header cell, Table cell, Code line (diff/code viewer), Stat tile, Legend item, Chart frame header/footnote, Sidebar, Top bar |
| `02 Flows` | `F01 Main user flow`: add model → check → use in study → launch → load remote model → monitor → results → report, with the branch state under each step |
| `03 Screens` | S01–S19 at 1440; S01, S02, S09, S10, S11 at 1024; S10 and S11 in dark mode |
| `04 States` | ST01–ST15 and `ST16 State matrix` (every screen × every state) |

Every color, spacing, radius and type value on the screens is bound to a variable or style. Web code syntax is set on each variable (`var(--color-bg-canvas)`, `var(--color-text-primary)`, `var(--color-chart-series-1)` …), so WP5 can map tokens to CSS custom properties one to one.

## Frames → Console routes

| Route | Frame(s) | A6 row |
|---|---|---|
| `/` | S01 Home (1440, 1024); ST02 first run | Home |
| `/models` | S02 Models · Registry (1440, 1024); ST01 empty | Models |
| `/models/:id` | S03 Models · Detail & check | Models |
| `/models/new`, `/models/:id/edit` | S04 Models · Add model form; ST13 validation | Models |
| `/hosts` | S05 Hosts & backends; ST05 offline | Hosts & backends |
| `/studies` | S06 Studies · List (with Duplicate from the template) | Studies |
| `/studies/:name/edit` | S07 Builder (setup, sections 1–5), S08 Builder (analysis, sections 6–10); ST14 validation | Studies |
| `/runs/new` | S09 Run launcher · Preflight (1440, 1024); ST07 wrong model | Run launcher |
| `/runs/:id` | S10 Run monitor (1440, 1024, dark); ST10 operator prompt, ST11 interrupted, ST12 resumed, ST15 cancel | Run monitor |
| `/results/:study` | S11 Results · Leaderboard (1440, 1024, dark); S12 five-model study; ST03 loading, ST04 error, ST09 masked | Results |
| `/comparisons/:study` (`?c=C1`, `?tab=hypotheses`) | S13 Comparisons & hypotheses | Comparisons & hypotheses |
| `/charts/:study` | S14 Charts · Gallery | Charts |
| `/inspect/:ref` (list: `/inspect?study=&suite=&model=…`) | S15 S2 tool trace, S16 S1 diff & tests, S17 S3 needles; ST08 context overflow, ST09 masked | Output inspector |
| `/efficiency/:study` | S18 Efficiency | Efficiency |
| `/reports/:study` | S19 Reports | Reports |
| any route, service down | ST06 Service offline | States |

## Sample content
- Main sample: QuantDuel, M1 / M2 / M3 (PLAN Part B), core run `2026-12-10T14-00Z_core` (public seeds 1–3, 11,448 tasks) and a live private run `2026-12-12T09-30Z_private`.
- Scale check: `smallmix5`, five models from five families (S12), to show 2–8 models.
- Hosts: `gpu-box` (LM Studio, remote, verify-only), `localhost` (llama.cpp, managed), `hosted-api` (OpenAI-compatible, key in `CRUCIBLE_ENDPOINT_KEY`). Example IP and domain are placeholders (`192.168.1.40`, `api.example-inference.com`).
- No secret values appear anywhere; private seeds appear only as hashes.

## Accessibility
- Text pairs ≥ 4.5:1 and chart series ≥ 3:1 against both canvases, light and dark (checked with a script during the build).
- Focus ring on every interactive component variant (`State=Focus`).
- Status is icon + word in badges, banners, progress and table cells.

## Notes for reviewers and WP5
- Figma charts show layout and sample values; the real charts are rendered by the analysis engine (A8) and served as files (G16), so the Console and the report use the same images.
- Items marked "(proposed)" on frames depend on a contract gap in `contract-gaps.md`.
- JetBrains Mono ligatures render `>=` as `≥` in code text; turn ligatures off in the code viewer CSS if exact characters matter.
