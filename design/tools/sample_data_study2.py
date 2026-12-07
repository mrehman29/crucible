"""Sample numbers for the second study frame (5 models, mixed families).
Run: python3 design/tools/sample_data_study2.py > design/sample-data-study2.json
Illustrative design data only. CIs: 95% percentile bootstrap (see bootstrap.py).
Suite score = 100 x mean(task score) (G26); sample task scores are 0/1."""
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bootstrap as bs  # noqa: E402

SUITES = ["s1_coding", "s2_tools", "s3_longctx", "s4_reasoning", "s5_ifeval", "s7_honesty"]
N = {"s1_coding": 80, "s2_tools": 240, "s3_longctx": 192, "s4_reasoning": 300, "s5_ifeval": 240, "s7_honesty": 160}
MODELS = {  # label: (model_id, family, arch, quant, passed per suite)
 "A": ("llama4-8b-official-q4km", "llama4", "dense", "Q4_K_M", [22, 168, 104, 171, 190, 90]),
 "B": ("gemma4-12b-official-q4km", "gemma4", "dense", "Q4_K_M", [27, 175, 121, 186, 197, 101]),
 "C": ("mistral-small4-24b-bartowski-q4km", "mistral4", "dense", "Q4_K_M", [31, 186, 128, 195, 199, 98]),
 "D": ("phi5-14b-official-q5km", "phi5", "dense", "Q5_K_M", [25, 160, 99, 204, 201, 94]),
 "E": ("granite4-tiny-moe-unsloth-q8", "granite4", "moe", "Q8_0", [18, 171, 95, 150, 185, 87]),
}
rng = random.Random(bs.SEED + 2)
labels = list(MODELS)
vecs = {s: bs.make_vectors(N[s], {l: MODELS[l][4][i] for l in labels}, rng) for i, s in enumerate(SUITES)}
samples = list(bs.resample(vecs, SUITES, labels, rng))
out = {"study": "smallmix5",
       "ci_method": f"95% percentile bootstrap, B={bs.B}, tasks resampled within suite, seed {bs.SEED + 2}",
       "models": {}}
for l, (mid, fam, arch, q, ks) in MODELS.items():
    ps = [k / N[s] for k, s in zip(ks, SUITES)]
    m = sum(ps) / 6
    lo, hi = bs.ci95([sum(x[l][s] for s in SUITES) / 6 for x in samples])
    out["models"][l] = {"model_id": mid, "family": fam, "arch": arch, "quant": q,
        "suites": {s: round(100 * p, 1) for s, p in zip(SUITES, ps)},
        "crucible": round(100 * m, 1), "ci": [round(100 * lo, 1), round(100 * hi, 1)]}
print(json.dumps(out, indent=1))
