# WP0 design review, round 1 (`cr_design_rev_1`, Claude, Figma read-only)

**Reviewed:** Figma file `BT0TjvDMIuOU4LnHK11Awe`, read-only through the Figma MCP: page metadata for all 5 pages, screenshot of `12:2`, and variable values for `20:2767` (light) and `28:7204` (dark). Also `design/README.md`, `coverage.md`, `spec.md`, `contract-gaps.md`, `sample-data*.json`, `tools/*`, and the PNG exports. Checked against `PLAN.md` A5.1–A5.7, A6 and Part B, and against `agents/D0-design.md`.

**What I verified mechanically**
- `tools/sample_data.py` and `tools/sample_data_study2.py` regenerate `sample-data.json` and `sample-data-study2.json` byte for byte.
- All 49 frame names and node ids in Figma match `coverage.md` and `tools/frames.json`. There is one PNG per frame.
- Every A6 row has at least one frame.
- I recomputed by hand: Crucible Score = mean of the 6 quality suites, the thinking on−off deltas, error totals, failures, task counts (1,818 / 1,908 / 11,448 / 1,212 / 6,360 / 210), H2 ratio 2.39, and S10 progress, ETA and clock arithmetic. Bar, whisker, scatter and forest-plot positions on S11, S12, S14 and S18 match the JSON to about 1 px.
- Token contrast:
  - Light: text-secondary on surface 7.05:1; chart series 1/2/3 on white 4.75 / 3.24 / 3.52.
  - Dark: series 1/2/3 on canvas 3.98 / 5.84 / 5.38; series 1 on raised surface 3.21.
  - The AA claims hold for the tokens I checked.

**PNGs I opened:** S01 (1440, 1024), S02, S03, S04, S05, S06, S07, S08, S09, S10, S11 (1440, 1024, dark), S12, S13, S14, S15, S17, S18, S19, ST06, ST07, ST08, ST09, ST10, ST11, ST16.

**PNGs I did not open:** S16, S02·1024, S09·1024, S10·1024, S10·dark, ST01–ST05, ST12–ST15, the 01 design-system boards, F01 and the cover. For those I checked only metadata and names. Text inside component instances is not in Figma metadata, so the placeholder scan covers only the frames I looked at.

Overall this is strong work. Coverage is complete, the numbers are computed rather than invented, and the contract-gap list is thorough. The findings below are mostly contradictions between frames, one layout defect, and one contract proposal that would leak private seeds.

---

## Blockers

### C-01 · blocker · Private-seed "hash" in G23 can be brute-forced, so it does not mask the seeds
- **Where:** `contract-gaps.md` G23. Shown on S10 current task (`19:2489`), ST09 (`30:1140`) and the S07 seeds section.
- **Evidence:** G23 proposes `seed = first 4 + last 2 hex of sha256(study + seed)`. There is no secret in the hash input, and seeds are small integers. Anyone can compute `sha256("quantduel" + n)` for n = 0…10⁹ in seconds and match `#a41f…9c`. The results JSONL and SSE stream would then leak the private seeds. That defeats A1 (contamination resistance) and A5.6 ("never committed or logged in public files").
- **Fix:** Use a keyed hash: `HMAC-SHA256(key, study + ":" + seed)`, with the key in a second env var (for example `CRUCIBLE_SEED_HMAC_KEY`) or derived from `CRUCIBLE_PRIVATE_SEEDS` itself. Or use an opaque per-seed index such as `private#1`, `private#2`. State in G23 that the displayed value must not be reversible without the env var, and update the ST09 copy to match.

### C-02 · blocker · S01 Home and S03 Model detail have the sidebar on the right, and S01·1024 clips its table
- **Where:**
  - S01 Home · 1440 `12:2`: Sidebar `12:3` at x=1208.
  - S03 Models · Detail & check `13:771`: Sidebar `13:772` at x=1208.
  - S01 Home · 1024 `28:5199`: Sidebar `28:5307` at x=792, width 232.
- **Evidence:**
  - All other 41 app frames put the sidebar at x=0 (64 px wide at 1024). The Figma screenshot of `12:2` confirms the sidebar is on the right.
  - S01·1024 keeps a 232 px sidebar shell holding the 64 px icon rail, so a strip of blank space sits beside the icons.
  - Its Recent runs table is cut at the frame edge: the Study column is truncated, and Seeds, Status and Tasks are not visible.
  - On S01·1440 the Serving hosts card runs past the 900 px frame bottom, so the hosted-api row is cut off.
  - These frames are the WP5 screenshot baselines and contradict the shell rule in `spec.md` (sidebar left; collapses to icons at 1024).
- **Fix:**
  - Reorder Main and Sidebar to Sidebar-first in all three frames, and use the 64 px collapsed sidebar on S01·1024.
  - On S01·1024, stack Recent runs above Studies / Serving hosts at full width, as S10·1024 does.
  - Grow S01·1440 to fit its content (or hug height), then re-export the 3 PNGs.

---

## Should-fix

### C-03 · should-fix · Suite score is defined as pass rate, but suites produce partial scores
- **Where:** S17 `26:4458` ("Partial · score 0.75 · 3/4 needles"); S11 `20:2767`; S14 `24:3610` ("Values = percent of tasks passed per suite"); `tools/sample_data.py` (`score = passed / n`).
- **Evidence:** A5.3 makes `grade()` return a score in [0,1], and A5.4 carries both `score` and `passed`. The leaderboard, CIs, comparisons and the Crucible Score are all computed from `passed / n`. Is a 0.75 needle task 0 or 0.75 in the suite score? The design answers both ways, and PLAN does not say.
- **Fix:** Add a contract gap (G26) that defines suite score as either `mean(score)` or `mean(passed)`, says what `passed` means for partial grades (for example `score == 1`), and states the CI method on that quantity. Make the S14 footnote and the S11 subtitle match whichever is chosen.

### C-04 · should-fix · Same task shown with two different context sizes; the s3 length rule allows guaranteed overflow
- **Where:** S17 `26:4458` (Records list: `s3-multihop-0090 · 3 hops · 32,768 · Overflow`); ST08 `29:1251` (`s3-multihop-0090 · length bucket 65,536 · prompt_tokens 66,912`); S07 / `spec.md` validation ("s3 lengths ≤ smallest ctx_len").
- **Evidence:**
  - The same task id appears in the 32,768 bucket on S17 and the 65,536 bucket on ST08.
  - The S07 rule passes `lengths: [..., 65536]` with `ctx_len: 65536`. But a 65,536-token bucket plus `max_tokens` can never fit, which is exactly what ST08 shows.
  - The sample `context_overflow = 6` for every model fits that reading. The design would be building a validator that passes a configuration certain to fail.
- **Fix:**
  - Give the ST08 task a different id (or put it in the 65,536 bucket on S17 as well).
  - Change the validation rule to `max(lengths) + max_tokens (+ reasoning budget) ≤ min(ctx_len)`, raised as an error, or as a warning with an explicit "expected overflow" message.
  - Add the rule to G02 / G22.

### C-05 · should-fix · ST10 "paused 13:52" shows the run's 16:42 numbers
- **Where:** ST10 Run paused · Operator prompt `30:1360`.
- **Evidence:**
  - The header says "paused 13:52", and the S10 event log puts `operator_prompt` "Load M2…" at 13:52:40.
  - At that point only M1 on and M1 off are done: 2 × 1,908 = **3,816** tasks, 33.3%.
  - ST10 instead shows 6,346 / 55.4%, 66 errors and "elapsed 7 h 12 m". Those are S10's values at 16:42, and 09:30 + 7 h 12 m = 16:42, not 13:52.
- **Fix:** Use 3,816 / 11,448 (33.3%) with elapsed 4 h 22 m and that moment's error count, or move the prompt to a later model switch (M3 at the end of M2 off) and update the event log to match.

### C-06 · should-fix · ST07 and S09 contradict each other for the same run and preflight
- **Where:** S09 `18:2239` vs ST07 `29:1016`, both for run `2026-12-12T09-30Z_private`; `contract-gaps.md` G07.
- **Evidence:**
  - **Check names differ.** S09 shows Config valid, Private seeds available, Endpoint up, Right model loaded, GPU lock free, Engine matches. ST07 shows Hosts reachable, Models resolvable, Loaded model matches, Context fits, Engine version, Private seeds present. ST07 drops `config_valid` and `gpu_lock_free`, and G07 names a seventh check (`context_fits`) that S09 does not show.
  - **Scenario differs.** On S09 the first model is M1 and gpu-box has M2 loaded. On ST07 the expected model is M2 and M1 is found.
  - **Severity differs.** On S09 a wrong loaded model is a non-blocking "Operator step"; on ST07 the same condition is a blocking "Fail".
  - **Copy contradicts the rule.** ST07 says "Launch is disabled until every check passes or is skipped" while showing a Drift warning, which `spec.md` says does not block.
  - **Labels differ.** "Launch run" vs "Start run".
- **Fix:**
  - Use one ordered list of preflight check names, taken from G07, on both frames.
  - Define when `model_loaded` is `operator` and when it is `fail`. For example: `operator` before start on a verify-only host when an operator step will load the model; `fail` when the host is managed, or at a model switch after Continue (ties in with G10 409).
  - Make ST07 the M1 case for that run (or a different run id), fix the disable copy to "until no check fails", and use one button label.

### C-07 · should-fix · Private seeds said to come from `seeds/private.yaml`
- **Where:** ST09 `30:1140` (info banner); ST07 `29:1016` (row "Private seeds present · seeds/private.yaml · values hidden").
- **Evidence:** A5.2 and A5.6 say private seeds come **only** from the env var named in `private_env` (`CRUCIBLE_PRIVATE_SEEDS`). A `seeds/private.yaml` file is not in the A4 layout. Telling users that seeds live in a repo-relative file invites committing them, which breaks a hard project rule. S07 and S09 correctly cite the env var, so the frames also contradict each other. The ST09 banner also says "Task ids show a hash", but its table shows plain task ids and hashed seeds.
- **Fix:** Replace both strings with `CRUCIBLE_PRIVATE_SEEDS (env) · values hidden` and "Seeds show as a hash".

### C-08 · should-fix · Console start command shown as `crucible serve`
- **Where:** ST06 `29:996` (body and code line `crucible serve --host 127.0.0.1 --port 7860`); ST11 `30:1553` ("crucible serve stopped…"); ST16 `30:2541` footnote.
- **Evidence:** A5.5 defines `crucible ui [--port 7860]` as the command that starts the Console and service. `crucible serve <model_id>` serves a **model**. Users following ST06 would run the wrong command. Also, A4 says the API process serves the built Console, so ST06 can only appear when the page is already loaded and the service then dies.
- **Fix:** Use `crucible ui --port 7860` in all three places. Add a line to `spec.md` ST06: "shown when /api/health fails after the app has loaded; a cold load with the service down is a browser error".

### C-09 · should-fix · Errors percentage uses the wrong denominator
- **Where:** S10 `19:2489` (ERRORS tile "66 · 0.6%"); ST10 `30:1360` and ST11 `30:1553` copy the same value.
- **Evidence:** 66 errors / 6,346 tasks done = **1.04%**. 0.6% is 66 / 11,448, the total tasks including ones that have not run yet.
- **Fix:** Show "1.0% of done", or label it "of 11,448 planned". Write the rule in `spec.md` S10.

### C-10 · should-fix · Home figures contradict S02
- **Where:** S01 · 1440 `12:2` and · 1024 `28:5199`; S02 `13:322`.
- **Evidence:**
  - The "MODELS IN REGISTRY 8 · **5 families**" tile is wrong: S02 lists families qwen4, qwen3.8, llama4, gemma4, mistral4, phi5 and granite4, which is **7**.
  - The "Host localhost is offline … **No active study uses it**" warning is wrong: S02 shows smallmix5 model E (`granite4-tiny-moe-unsloth-q8`) on `llamacpp`, Unreachable, which is the localhost host.
- **Fix:** Change the tile to "7 families · 2 backends". Change the warning to "Used by smallmix5 (E)", or move model E to a host that is up and make its S02 status Passed.

### C-11 · should-fix · Coverage says Home shows "wrong model loaded", but S01 does not
- **Where:** `coverage.md` Home → "Warning: wrong model loaded" → ST07 + Banner component `5:205` ("Same warning banner is listed in the Home warnings card"); S01 `12:2`.
- **Evidence:** The S01 Warnings card holds only "Engine version drift" and "Host localhost is offline". A6 Home explicitly lists the wrong-model warning. The only frames showing it are the Run launcher state and a component.
- **Fix:** Add a third banner to the S01 warnings card, for example "gpu-box has M1 loaded; next run step expects M2 · View run", with Retry/View. Or add an ST frame for Home with that warning and point coverage at it.

### C-12 · should-fix · Reports: export enabled while a claim is flagged; fact check covers 4 of about 12 numbers
- **Where:** S19 Reports `28:4914`; `spec.md` S19; G17.
- **Evidence:**
  - `spec.md` and G17 say export is blocked while any claim is mismatched or has unacknowledged wording, and the frame's own banner says the same. But "Export .md" is enabled while 1 claim shows "Wording".
  - The preview paragraph contains about 12 checkable figures (71.4 with CI, 68.5 with CI, 68.3 with CI, +3.0, 2.39×, 92.4, 38.6, +6.9, p = 0.059, H1/H2 verdicts). The fact check says "4 claims found", which contradicts "Every number is checked".
- **Fix:** Show Export .md disabled with a tooltip ("1 claim needs review"). Either extract one row per number (and show more rows, or "12 claims · 11 match · 1 flagged" with scrolling), or change the copy to "every claim sentence" and define what counts as a claim in G17.

### C-13 · should-fix · Report output path conflicts with PLAN A4
- **Where:** S19 `28:4914` ("POST /api/reports (proposed) → report/<run_id>/"); G17 (`path: "report/<run_id>/<file>.md"`).
- **Evidence:** A4 fixes the layout as `report/<study>/` ("generated write-up per study").
- **Fix:** Use `report/<study>/<run_id>/<file>.md`, or `report/<study>/<file>.md` with `run_id` in front matter, and flag the A4 change in G17 for the coordinator.

### C-14 · should-fix · F01 flow step 5 uses a different continue endpoint from G10
- **Where:** F01 Main user flow `31:2`, node `31:37`.
- **Evidence:** The flow says `SSE operator_prompt → POST /api/runs/{id}/continue`. G10 and `spec.md` say `POST /api/runs/{id}/operator/{prompt_id}/continue`. The flow label also lacks "(proposed)", unlike its other proposed calls.
- **Fix:** Change `31:37` to `POST /api/runs/{id}/operator/{prompt_id}/continue (proposed)`, and regenerate the FigJam copy if it has the same label.

### C-15 · should-fix · Study YAML preview is not valid YAML, and code text renders `>=` as `≥`
- **Where:** S08 `17:2140` (10 Review & validate, H1/H2 "Writes check"); S04 `15:789` YAML preview.
- **Evidence:**
  - Lines 8–9 read `comparisons: [C1 M1/M3, …]` and `hypotheses: [H1 crucible_score ⩾, …, H3…H6 text]`. That is not A5.2 YAML, and `title` is missing.
  - H1 "Writes check: expect: "⩾"" and "ratio⩾2" show a glyph the validator would reject. A5.2 uses `">="` and `"ratio>=2"`.
  - The README blames JetBrains Mono ligatures, but the PNGs are the WP5 screenshot baselines, so the wrong glyph is baked into the reference.
- **Fix:** Turn off ligatures (`calt`/`liga` off) on the Mono text styles in Figma. Render the real `study.yaml` (block style, with title, comparisons and hypotheses as A5.2 lists them), scrolled or truncated with "… 24 more lines".

### C-16 · should-fix · Clipped or truncated text without an ellipsis in several frames
- **Where and what:**
  - S13 `23:3329`: "M1 better" verdict badge in the S5 row is cut at the table's right edge.
  - S05 `16:1383`: the Engine history Run column is unreadable ("2(" / "2E"), and Engine is truncated to "llama.cpp b61…". Without the run ids the table is meaningless. The Endpoint column cuts mid-URL ("http://192.168.1.40:123", "https://api.example-inf") with no ellipsis.
  - S15 `25:3833`: the meta line ends "thinking o", clipped by the status badge.
  - S17 `26:4458`: Expected `warehouse = "Tilburg-2` is missing its closing quote (clipped).
  - S11·1024 `28:6779`: the model name is cut to "M2 Qwen4-35B-A3B · Unsloth UD-".
  - S07 `17:1583`: the "Options" links touch or overflow the table's right border.
- **Fix:**
  - Widen or reflow the affected columns: drop the Engine column width in favour of Run on S05; give S13's Verdict column a minimum width that fits the widest badge.
  - Set text truncation to ending ellipsis with full value as tooltip in the Table/Cell component, and put that rule in `spec.md` (Shared rules).
  - Let the S15 meta line wrap.

### C-17 · should-fix · Limit field holds the literal value "none"
- **Where:** S09 `18:2239` and S09·1024 `28:5956`, "Limit per suite (--limit)".
- **Evidence:** The input shows `none` in value style, while the helper text and the validation rule say "empty or integer ≥ 1". The value as drawn would fail validation.
- **Fix:** Leave the field empty with a placeholder style (`e.g. 5`), or use the placeholder token colour for "none (full run)".

---

## Nits

- **C-18 · nit · Cover badge:** Cover `32:2` says "48 frames", but `coverage.md` says "49 frames, 49 PNGs" (the index table has 48 rows because it leaves out the cover itself). Say "49 frames incl. cover", or "48 indexed".
- **C-19 · nit · Validation state:** S07 `17:1583` shows "Valid · checked 09:12" (no warning) while S08 `17:2140` for the same study shows "Valid · 1 warning". The S07 nav also shows sections 6–10 as unchecked bullets. Use one state for both halves of the same builder.
- **C-20 · nit · Legend and question text:**
  - The S11/S14 legend reads "M1 · Q4_K_M", "M2 · UD-Q5_K_XL", "M3 · 27B Q4_K_M". The M3 label differs in style, so derive all of them from one rule (label · `tags.quant`, or the short display name).
  - S13 C1 title "Should I upgrade from Qwen3.8-27B to Qwen4?" comes from the PLAN B2 table, while S08 shows the study.yaml text "Upgrade from Qwen3.8-27B to Qwen4?". Since S13 reads from the study, use the study.yaml string.
- **C-21 · nit · S12 vs S11 columns:** S12 `22:3069` shows `model_id` in the Model column where S11 shows `display_name`, and it drops the S6 TOK/S and ERRORS columns, although smallmix5 has 7 suites (S01/S06) and its run includes S6 (6,360 = 5×1,212 + 300). Use the same columns so the scaling proof covers the full table.
- **C-22 · nit · Design annotation in product UI:** The S12 bottom banner "Layout scales from 2 to 8 models…" is a design note drawn as a product info banner. WP5 would be expected to build it. Move it outside the frame as an annotation, or turn it into the real G22 validator message shown only at 8 models.
- **C-23 · nit · Scaling proof:** Only 3 and 5 models are drawn. The 8-model worst case (S10 matrix with 16 rows, S13 forest plot, S12 grouped bars with 8 series × 6 groups, legends) is untested. One 8-model S12 variant, or a note on the overflow behaviour, would close it. Series 1 (blue #2f6fdb) and series 5 (purple) are also close for deuteranopes: check the 8-colour palette with a CVD simulator.
- **C-24 · nit · Dark mode:** Dark mode is drawn only for S10 and S11, and no states or design-system component boards are drawn in dark mode. This is acceptable under D0, but ST04/ST07 banners in dark mode would confirm the subtle-banner tokens. The theme toggle shows a moon in both modes; use sun in dark mode.
- **C-25 · nit · Event types:** The S10 event log subtitle lists 5 SSE types, but G09 defines 6 (`current_task` is missing).
- **C-26 · nit · Statistics notes for A8:** These are not design defects, but should be passed on to A8:
  - Holm is applied across 7 rows including `crucible_score`, which is a function of the other 6.
  - The sample CIs use a normal approximation while frames say "95% bootstrap CI". This is already noted as illustrative, and it is fine.
  - The comparisons are computed only for thinking on, while S13 offers an on/off toggle. State what "off" shows.
- **C-27 · nit · ST16 matrix:**
  - Home · Offline "● ST05*" points to a footnote about ST06.
  - Most cells are "○ shared pattern". That is reasonable, but D0 says "for each screen". Consider drawing the loading skeleton for S13 and S14, whose layouts differ most from ST03.
- **C-28 · nit · Operator dialog:** ST10's dialog offers "Pause run" while the run is already "Paused · waiting for you". Rename it to "Keep paused" or "Later", matching G08 `waiting_operator`.
- **C-29 · nit · Minus sign:** Signed numbers use a hyphen in tables (`-2.1 – 2.5`) and U+2212 in banners (`−2.1`). `spec.md` asks for `−5.0`, so use U+2212 throughout.

---

## Coverage and contract summary

- **A6 coverage:** All 13 rows and 73 functions map to frames whose node ids exist. The weak spots are C-11 (Home wrong-model warning) and the extra "Raw record" row, which is not in A6 and is covered only by a component; that is fine.
- **States and responsiveness:** All D0 states exist. Every A6 area has a 1440 frame, and key screens have 1024 frames, but the S01·1024 frame is broken (C-02).
- **Secrets:** No secret values appear in any frame I opened. Only the env-var names `CRUCIBLE_ENDPOINT_KEY` and `CRUCIBLE_PRIVATE_SEEDS` are shown. The G23 masking proposal is unsafe (C-01), and the private-seed source copy is wrong (C-07).
- **Sample data:** The leaderboard, per-suite, comparison, hypothesis, chart, efficiency and S03 numbers all agree with `sample-data.json`. The run-monitor states disagree among themselves (C-05, C-09), and Home disagrees with S02 (C-10).
- **New contract gaps to add:** suite-score definition (C-03), s3 length vs context validation (C-04), report path (C-13), and a keyed seed hash (C-01).

**Count:** 2 blockers, 15 should-fix, 12 nits.

VERDICT: CHANGES NEEDED
