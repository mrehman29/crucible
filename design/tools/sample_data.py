"""Compute the sample numbers shown in the Crucible Console Figma frames.

Every number on the leaderboard, per-suite, comparison, hypothesis, chart and
efficiency frames comes from this script, so the frames agree with each other.
Run: python3 design/tools/sample_data.py > design/sample-data.json

The numbers are illustrative design data, not real results.
CIs are 95% percentile bootstrap intervals (B=4000, tasks resampled within each
suite, same task indices for every model so differences are paired; see
bootstrap.py). p values come from the same bootstrap distribution, Holm-adjusted
per comparison. Suite score = 100 x mean(task score) (G26); sample task scores
are 0/1, so in the sample it equals the pass rate.
"""

import json
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bootstrap as bs  # noqa: E402

Z = 1.96
SUITES_Q = ["s1_coding", "s2_tools", "s3_longctx", "s4_reasoning", "s5_ifeval", "s7_honesty"]
# tasks per model x mode, across the 3 public seeds
N = {"s1_coding": 120, "s2_tools": 360, "s3_longctx": 288, "s4_reasoning": 450,
     "s5_ifeval": 360, "s7_honesty": 240}
S6_RUNS = 90  # efficiency measurements per model x mode (30 per seed)

# passed counts, thinking on / off
PASSED = {
    "on": {
        "M1": {"s1_coding": 51, "s2_tools": 292, "s3_longctx": 198, "s4_reasoning": 334, "s5_ifeval": 300, "s7_honesty": 147},
        "M2": {"s1_coding": 54, "s2_tools": 309, "s3_longctx": 218, "s4_reasoning": 338, "s5_ifeval": 303, "s7_honesty": 150},
        "M3": {"s1_coding": 57, "s2_tools": 282, "s3_longctx": 202, "s4_reasoning": 322, "s5_ifeval": 279, "s7_honesty": 156},
    },
    "off": {
        "M1": {"s1_coding": 42, "s2_tools": 286, "s3_longctx": 190, "s4_reasoning": 266, "s5_ifeval": 310, "s7_honesty": 139},
        "M2": {"s1_coding": 44, "s2_tools": 301, "s3_longctx": 211, "s4_reasoning": 272, "s5_ifeval": 313, "s7_honesty": 142},
        "M3": {"s1_coding": 49, "s2_tools": 274, "s3_longctx": 195, "s4_reasoning": 259, "s5_ifeval": 292, "s7_honesty": 148},
    },
}

# error breakdown, thinking on (errors are a subset of failures)
ERRORS_ON = {
    "M1": {"timeout": 4, "parse_error": 9, "api_error": 1, "context_overflow": 6, "tool_loop_limit": 5},
    "M2": {"timeout": 5, "parse_error": 7, "api_error": 0, "context_overflow": 6, "tool_loop_limit": 3},
    "M3": {"timeout": 11, "parse_error": 17, "api_error": 2, "context_overflow": 6, "tool_loop_limit": 4},
}

# S6 efficiency, thinking on (median over runs); same LM Studio + llama.cpp build
EFF = {
    "M1": {"gen_tok_per_s": 92.4, "ttft_s": 0.41, "peak_vram_gb": 23.1, "offload_layers": 0, "tokens_per_correct": 1460},
    "M2": {"gen_tok_per_s": 71.8, "ttft_s": 0.52, "peak_vram_gb": 23.8, "offload_layers": 6, "tokens_per_correct": 1395},
    "M3": {"gen_tok_per_s": 38.6, "ttft_s": 0.66, "peak_vram_gb": 21.4, "offload_layers": 0, "tokens_per_correct": 1610},
}

MODELS = ["M1", "M2", "M3"]


def r1(x):
    return round(100 * x, 1)


def run_boot(mode, rng):
    """Bootstrap one thinking mode: returns point estimates and B resamples."""
    vecs = {s: bs.make_vectors(N[s], {m: PASSED[mode][m][s] for m in MODELS}, rng) for s in SUITES_Q}
    samples = list(bs.resample(vecs, SUITES_Q, MODELS, rng))
    return samples


def stats_for(mode, label, samples):
    st = {}
    for s in SUITES_Q:
        k = PASSED[mode][label][s]
        n = N[s]
        lo, hi = bs.ci95([x[label][s] for x in samples])
        st[s] = {"n": n, "passed": k, "score": r1(k / n), "ci": [r1(lo), r1(hi)]}
    point = sum(PASSED[mode][label][s] / N[s] for s in SUITES_Q) / len(SUITES_Q)
    cs = [sum(x[label][s] for s in SUITES_Q) / len(SUITES_Q) for x in samples]
    lo, hi = bs.ci95(cs)
    return st, {"score": r1(point), "ci": [r1(lo), r1(hi)]}


def diff_row(samples, a, b, suite):
    """a - b in points with paired bootstrap CI and two-sided p."""
    if suite == "crucible_score":
        f = lambda x, m: sum(x[m][s] for s in SUITES_Q) / len(SUITES_Q)  # noqa: E731
        point = (sum(PASSED["on"][a][s] / N[s] for s in SUITES_Q) - sum(PASSED["on"][b][s] / N[s] for s in SUITES_Q)) / len(SUITES_Q)
    else:
        f = lambda x, m: x[m][suite]  # noqa: E731
        point = PASSED["on"][a][suite] / N[suite] - PASSED["on"][b][suite] / N[suite]
    ds = [f(x, a) - f(x, b) for x in samples]
    lo, hi = bs.ci95(ds)
    return {"diff": r1(point), "ci": [r1(lo), r1(hi)], "p": bs.boot_p(ds, point)}


def holm(pvals):
    order = sorted(range(len(pvals)), key=lambda i: pvals[i])
    m = len(pvals)
    adj = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvals[i]))
        adj[i] = running
    return adj


def main():
    rng = random.Random(bs.SEED)
    data = {"study": "quantduel", "run_id": "2026-12-10T14-00Z_core", "tasks_per_suite": N,
            "s6_runs": S6_RUNS,
            "ci_method": f"95% percentile bootstrap, B={bs.B}, tasks resampled within suite, paired across models, seed {bs.SEED}",
            "suite_score": "100 x mean(task score); passed = (score == 1)",
            "modes": {}}
    boots = {}
    for mode in ["on", "off"]:
        boots[mode] = run_boot(mode, rng)
        data["modes"][mode] = {}
        for label in MODELS:
            st, cs = stats_for(mode, label, boots[mode])
            data["modes"][mode][label] = {"suites": st, "crucible": cs}

    on = data["modes"]["on"]
    comps = [("C1", "M1", "M3"), ("C2", "M2", "M1"), ("C3", "M2", "M3")]
    comparisons = {}
    for cid, a, b in comps:
        rows = {"crucible_score": diff_row(boots["on"], a, b, "crucible_score")}
        for s in SUITES_Q:
            rows[s] = diff_row(boots["on"], a, b, s)
        keys = list(rows)
        adj = holm([rows[k]["p"] for k in keys])
        for k, pa in zip(keys, adj):
            rows[k]["p"] = round(rows[k]["p"], 4)
            rows[k]["p_holm"] = round(pa, 4)
            lo, hi = rows[k]["ci"]
            rows[k]["verdict"] = ("a better" if lo > 0 else "b better" if hi < 0 else "no significant difference")
            if rows[k]["verdict"] != "no significant difference" and pa >= 0.05:
                rows[k]["verdict"] = "no significant difference (after Holm)"
        comparisons[cid] = {"a": a, "b": b, "rows": rows}
    data["comparisons"] = comparisons

    # thinking effect for H4 (on - off, per model, s4 and s1, and s5)
    th = {}
    for label in ["M1", "M2", "M3"]:
        th[label] = {s: round(on[label]["suites"][s]["score"] - data["modes"]["off"][label]["suites"][s]["score"], 1)
                     for s in SUITES_Q}
    data["thinking_effect_points"] = th

    data["errors_on"] = ERRORS_ON
    for label in ERRORS_ON:
        fails = sum(N[s] - PASSED["on"][label][s] for s in SUITES_Q)
        errs = sum(ERRORS_ON[label].values())
        assert errs <= fails
        data["errors_on"][label] = dict(ERRORS_ON[label], total=errs, failures=fails,
                                        tasks=sum(N.values()))
    data["efficiency_on"] = EFF

    # hypotheses
    c1 = on["M1"]["crucible"]["score"], on["M3"]["crucible"]["score"]
    r = EFF["M1"]["gen_tok_per_s"] / EFF["M3"]["gen_tok_per_s"]
    h1_diff = comparisons["C1"]["rows"]["crucible_score"]
    data["hypotheses"] = {
        "H1": {"text": "M1 >= M3 on Crucible Score", "values": c1, "diff": h1_diff,
               "verdict": "supported" if h1_diff["ci"][0] >= 0 else
               ("inconclusive" if h1_diff["ci"][1] >= 0 else "rejected")},
        "H2": {"text": "M1 generates >= 2x faster than M3", "ratio": round(r, 2),
               "verdict": "supported" if r >= 2 else "rejected"},
    }
    print(json.dumps(data, indent=1))


if __name__ == "__main__":
    main()
