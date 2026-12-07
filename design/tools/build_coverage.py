"""Build design/coverage.md from the frame manifest and the A6 function map.

Run: python3 design/tools/build_coverage.py
The manifest (design/tools/frames.json) lists every exported frame with its
Figma node id and PNG name, so coverage.md and design/frames/ always agree.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
rows = json.load(open(os.path.join(HERE, "frames.json")))
by_code = {}
for r in rows:
    code = r["frame"].split(" ")[0]
    by_code.setdefault(code, []).append(r)
by_code["Banner"] = [{"frame": "Components · Banner (Warning: wrong model loaded)", "node": "5:205", "file": "01-design-system__components.png"}]
by_code["JSON"] = [{"frame": "Components · JSON viewer", "node": "34:539", "file": "01-design-system__components.png"}]

# A6 row -> list of (function, [frame codes], where on the frame)
A6 = [
 ("Home", [
   ("Recent runs", ["S01"], "Recent runs table"),
   ("Studies", ["S01"], "Studies card"),
   ("Serving-host status", ["S01"], "Serving hosts card + sidebar footer"),
   ("Warning: wrong model loaded", ["ST07", "Banner"], "Same warning banner is listed in the Home warnings card"),
   ("Warning: engine version drift", ["S01"], "Warnings card, first item"),
 ]),
 ("Models", [
   ("Registry list with tag filters", ["S02"], "Tag filter chips + table"),
   ("Model detail", ["S03"], "Identity, artifact, serving, reasoning, sampling"),
   ("Add / edit model (form with validation, writes YAML)", ["S04", "ST13"], "Form + YAML preview; Edit on S03 opens the same form prefilled"),
   ("Check: endpoint ping", ["S03"], "Check card row 1"),
   ("Check: loaded model", ["S03"], "Check card row 2"),
   ("Check: context", ["S03"], "Check card row 3"),
   ("Check: thinking-toggle test", ["S03"], "Check card row 4"),
   ("Check: fingerprint", ["S03"], "Check card row 5"),
 ]),
 ("Hosts & backends", [
   ("Endpoints", ["S05"], "Hosts table"),
   ("Backend type", ["S05"], "Hosts table, Backend column"),
   ("Versions", ["S05"], "Host detail: backend + engine versions; engine history"),
   ("Remote / local", ["S05"], "Mode column"),
   ("Reachability", ["S05", "ST05"], "Reachability column; offline state"),
   ("API key env-var names (never values)", ["S05"], "API keys card"),
 ]),
 ("Studies", [
   ("List", ["S06"], "Studies table"),
   ("Builder: pick models -> labels", ["S07"], "Section 2"),
   ("Builder: suites + options", ["S07"], "Section 3"),
   ("Builder: thinking modes", ["S07"], "Section 4"),
   ("Builder: seeds", ["S07"], "Section 5"),
   ("Builder: comparisons", ["S08"], "Section 6"),
   ("Builder: hypotheses with a check builder", ["S08"], "Section 7"),
   ("Builder: score weights", ["S08"], "Section 8"),
   ("Builder: fairness", ["S08"], "Section 9"),
   ("Validate", ["S08", "ST14"], "Section 10 + header Validate; error state"),
   ("Duplicate from the template", ["S06"], "Duplicate from the template panel"),
 ]),
 ("Run launcher", [
   ("Choose study, model subset, suites, limit, seed set", ["S09"], "Run configuration card"),
   ("Preflight: config valid", ["S09"], "Preflight row 1"),
   ("Preflight: endpoint up", ["S09"], "Preflight row 3"),
   ("Preflight: right model loaded", ["S09", "ST07"], "Preflight row 4; failing state"),
   ("Preflight: GPU lock free", ["S09"], "Preflight row 5"),
   ("Preflight: operator steps for remote loads", ["S09"], "Operator steps list"),
 ]),
 ("Run monitor", [
   ("Live progress per model x suite", ["S10"], "Progress matrix"),
   ("Current task", ["S10"], "Current task card"),
   ("tok/s", ["S10"], "Live speed tile + current task"),
   ("Errors", ["S10"], "Errors tile + Errors so far table"),
   ("ETA", ["S10"], "ETA tile"),
   ("Pause / resume / cancel", ["S10", "ST11", "ST12", "ST15"], "Header actions; interrupted, resumed, cancel confirm"),
   ("Operator prompts", ["ST10", "S10"], "Prompt dialog; event log"),
 ]),
 ("Results", [
   ("Leaderboard with CIs", ["S11", "S12"], "Leaderboard card (QuantDuel; 5-model study)"),
   ("Per-suite tables", ["S11"], "Per suite card"),
   ("Filters by tag, thinking, seed set", ["S11", "S12"], "Filter row"),
   ("Error breakdown", ["S11"], "Error breakdown card"),
 ]),
 ("Comparisons & hypotheses", [
   ("One view per comparison (paired differences, significance)", ["S13"], "Tabs C1-C3, forest plot + numbers table"),
   ("Hypothesis verdicts with the numbers behind them", ["S13"], "Hypotheses card"),
 ]),
 ("Charts", [
   ("Gallery of all study charts", ["S14"], "Six chart cards"),
   ("Export PNG / SVG / 1080x1080", ["S14"], "Chart header buttons + Export all"),
 ]),
 ("Output inspector", [
   ("Prompt, reasoning, final answer", ["S15"], "Tabs + Reasoning card + trace"),
   ("Grader verdict and reason", ["S15", "S16"], "Grader verdict cards"),
   ("Tool-call trace (S2)", ["S15"], "Tool-call trace card"),
   ("Diff + test output (S1)", ["S16"], "Diff + Hidden test output"),
   ("Long-context needle positions (S3)", ["S17"], "Needle positions card"),
   ("Raw record", ["JSON"], "Raw JSON button opens the JSON viewer"),
 ]),
 ("Efficiency", [
   ("Speed and memory per model", ["S18"], "Tiles, Per model table, charts"),
   ("Engine labels", ["S18"], "Filter row engine label"),
   ("Offload warnings", ["S18"], "Warning banner + Fit column"),
 ]),
 ("Reports", [
   ("Generate README section / blog / post drafts from templates", ["S19"], "Generate report card"),
   ("Fact-check table (claim -> source -> value)", ["S19"], "Fact check card"),
 ]),
 ("States", [
   ("Empty", ["ST01", "ST02"], ""),
   ("Loading", ["ST03"], ""),
   ("Error", ["ST04"], ""),
   ("Backend offline", ["ST05", "ST06"], "Host offline; whole service offline"),
   ("Wrong model loaded", ["ST07"], ""),
   ("Context overflow", ["ST08"], ""),
   ("Private seeds masked", ["ST09"], ""),
   ("Run interrupted / resumed", ["ST11", "ST12"], ""),
   ("Run paused (D0)", ["ST10"], ""),
   ("Validation errors in forms (D0)", ["ST13", "ST14"], ""),
   ("Every screen x every state", ["ST16"], "State matrix"),
 ]),
]

def refs(codes):
    out = []
    for c in codes:
        if c not in by_code:
            sys.exit(f"unknown frame code {c}")
        for r in by_code[c]:
            out.append(f"{r['frame']} (`{r['node']}`)")
    return "<br>".join(out)

lines = ["# Coverage matrix: PLAN.md A6 -> Figma frames", "",
         "Figma file: https://www.figma.com/design/BT0TjvDMIuOU4LnHK11Awe (Crucible Console).",
         "Generated by `design/tools/build_coverage.py` from `design/tools/frames.json`; node ids open with `?node-id=<id>` (replace `:` with `-`).",
         "Every A6 row and every function in it has at least one frame. 1024-wide and dark-mode copies are listed per frame in the export table below.", ""]
total = 0
for area, funcs in A6:
    lines += [f"## {area}", "", "| Function | Frame(s) and node id | Where |", "|---|---|---|"]
    for fn, codes, where in funcs:
        total += 1
        lines.append(f"| {fn} | {refs(codes)} | {where} |")
    lines.append("")
lines += [f"**{total} functions across {len(A6)} A6 rows, 0 uncovered.**", "",
          "## Frame -> export", "", "Every frame below has one 1x PNG in `design/frames/`.", "",
          "| Page | Frame | Node | A6 row | PNG |", "|---|---|---|---|---|"]
for r in rows:
    lines.append(f"| {r['page']} | {r['frame']} | `{r['node']}` | {r['a6']} | `frames/{r['file']}` |")
    if not os.path.exists(os.path.join(ROOT, "frames", r["file"])):
        sys.exit(f"missing export {r['file']}")
lines += ["", f"{len(rows)} frames, {len(rows)} PNGs."]
open(os.path.join(ROOT, "coverage.md"), "w").write("\n".join(lines) + "\n")
print(total, "functions;", len(rows), "frames")
