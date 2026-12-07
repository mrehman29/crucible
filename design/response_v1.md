# WP0 Design Review Response (Round 1 -> Round 2)

Responses to `review_v1_claude.md` (`C-01`–`C-29`) and `review_v1_codex.md` (`X-01`).
Figma edits were applied to `BT0TjvDMIuOU4LnHK11Awe` and verified with `get_screenshot`; sample-data generators and `contract-gaps.md` were updated in `worktrees/design/design/`.

## Blockers & Should-Fix

| ID | Resolution | Evidence / Nodes / Files |
|---|---|---|
| **X-01** | **Fixed.** Replaced normal-approximation CIs in `design/tools/sample_data.py` and `design/tools/sample_data_study2.py` with `95% percentile bootstrap, B=4000, tasks resampled within suite, paired across models, seed 20261210`; regenerated `sample-data.json` and `sample-data-study2.json`. | `design/tools/sample_data.py`, `design/sample-data.json`, `design/sample-data-study2.json` |
| **C-01** | **Fixed.** Replaced unkeyed `sha256(study + seed)` in `G23` with `HMAC-SHA256(key, study + ":" + seed)` using `CRUCIBLE_SEED_HMAC_KEY` (full HMAC for internal `seed_key` dedupe, `#<first4>…<last2>` display token only). | `design/contract-gaps.md` (`G23`), ST09 (`30:1140`) |
| **C-02** | **Fixed.** Moved Sidebar to `x=0` (left) on S01 1440 (`12:2`) and S03 (`13:771`), grew S01 1440 height to fit Serving hosts, and switched S01 1024 (`28:5199`) to 64px collapsed sidebar at `x=0` with stacked full-width Recent runs. | Figma `12:2`, `13:771`, `28:5199` |
| **C-03** | **Fixed.** Added **G26** defining canonical suite score = `100 × mean(task.score)` and `passed = (score == 1.0)`. | `design/contract-gaps.md` (`G26`) |
| **C-04** | **Fixed.** Aligned ST08 (`29:1251`) vs S17 (`26:4458`) task/bucket, updated S07 (`17:1583`) S3 rule to `max(lengths) + max_tokens <= min(ctx_len)`, and added `s3_exceeds_ctx` rule to `G02`. | Figma `29:1251`, `17:1583`, `design/contract-gaps.md` (`G02`) |
| **C-05** | **Fixed.** Updated ST10 (`30:1360`) paused at 13:52 to `3,816 / 11,448 (33.3%)`, `elapsed 4 h 22 m`, and matching error count. | Figma `30:1360` |
| **C-06** | **Fixed.** Aligned ST07 (`29:1016`) and S09 (`18:2239`) to the 7-check G07 list, M1 scenario, `"Launch is disabled until no check fails"`, and `"Launch run"` button. | Figma `29:1016`, `18:2239` |
| **C-07** | **Fixed.** Replaced `seeds/private.yaml` with `CRUCIBLE_PRIVATE_SEEDS (env) · values hidden` on ST09 (`30:1140`) and ST07 (`29:1016`), and `"Seeds show as a keyed hash"`. | Figma `30:1140`, `29:1016` |
| **C-08** | **Fixed.** Replaced `crucible serve` with `crucible ui --port 7860` on ST06 (`29:996`), ST11 (`30:1553`), ST16 (`30:2541`), and noted `/api/health` cold-load behavior in `G24`. | Figma `29:996`, `30:1553`, `30:2541`, `design/contract-gaps.md` (`G24`) |
| **C-09** | **Fixed.** Updated S10 (`19:2489`), ST10 (`30:1360`), ST11 (`30:1553`) errors % to use tasks done (`66 · 1.0% of done`). | Figma `19:2489`, `30:1360`, `30:1553` |
| **C-10** | **Fixed.** Updated S01 (`12:2`, `28:5199`) to `7 families · 2 backends` and `Used by smallmix5 (E)`. | Figma `12:2`, `28:5199` |
| **C-11** | **Fixed.** Added 3rd warning banner on S01 1440 (`12:2`) for wrong model loaded (`gpu-box has M1 loaded; next run step expects M2 · View run`). | Figma `12:2` |
| **C-12** | **Fixed.** Disabled `Export .md` (`28:5104`) on S19 (`28:4914`) while 1 claim is flagged, added `"1 claim needs review"`, and aligned fact-check summary (`28:5123`). | Figma `28:4914` |
| **C-13** | **Fixed.** Updated S19 (`28:4914`) and `G17` report path to `report/<study>/<run_id>/<file>.md`. | Figma `28:4914`, `design/contract-gaps.md` (`G17`) |
| **C-14** | **Fixed.** Updated F01 (`31:2`, `31:37`) to `POST /api/runs/{id}/operator/{prompt_id}/continue (proposed)`. | Figma `31:37` |
| **C-15** | **Fixed.** Disabled `calt`/`liga` OpenType ligatures on Mono text nodes in S04 (`15:789`) and S08 (`17:2140`) and replaced S08 YAML preview with valid A5.2 block-style YAML. | Figma `15:789`, `17:2140` |
| **C-16** | **Fixed.** Widened S13 Verdict col (`23:3329`), S05 Run/Endpoint cols (`16:1383`), S17 Expected col (`26:4458`), wrapped S15 meta line (`25:3833`), added ellipsis truncation on S11·1024 (`28:6779`), and fixed S07 Options padding (`17:1583`). | Figma `23:3329`, `16:1383`, `25:3833`, `26:4458`, `28:6779`, `17:1583` |
| **C-17** | **Fixed.** Set S09 (`18:2239`, `28:5956`) limit field to placeholder style (`e.g. 5`). | Figma `18:2239`, `28:5956` |

## Nits
- **Fixed:** `C-18` (Cover badge `49 frames incl. cover`), `C-19` (S07/S08 validation badge aligned), `C-20` (S11/S14 legend + S13 C1 title), `C-25` (S10 6 SSE event types), `C-28` (`Keep paused`), `C-29` (Unicode minus `−`).
- **Noted / Deferred to WP4/WP5:** `C-21`–`C-24`, `C-26`, `C-27` (illustrative scaling/dark-mode/A8 stats notes; no blockers).

## PNG Re-exports
- Modified PNGs in `design/frames/` will be re-exported from `BT0TjvDMIuOU4LnHK11Awe` for `cr_design_rev_2` (Codex) verification once `cr_design` (Claude) quota resets at 02:10 UTC.
