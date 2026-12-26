# -*- coding: utf-8 -*-
"""以 2026-12-22 最新交付包（50 人全部蜀/魏/吴；蜀18 魏19 吴13）为基准，
按最终方案重算：三种中心性（度、特征向量、无向图 PageRank π=d/vol）
+ 种子归类（刘备/曹操/孙权）+ 六种窗口。"""
import os, sys, json, itertools
import numpy as np

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
import analyze as A

TEXT = os.path.join(BASE, "data", "三国演义_原始.txt")
CHARS = os.path.join(BASE, "人物表.csv")
SEED_NAMES = ["刘备", "曹操", "孙权"]
CAMPS = ["蜀", "魏", "吴"]

chars = A.load_chars(CHARS)
names = [c["name"] for c in chars]
camps = [c["camp"] for c in chars]
n = len(names)
SEEDS = [names.index(s) for s in SEED_NAMES]
assert all(len([1 for c in camps if c == x]) > 0 for x in CAMPS)

lines, dropped = A.clean_lines(A.read_decoded(TEXT))
chapters = A.split_chapters(lines)
print("chars:", n, "| camp counts:", {c: camps.count(c) for c in CAMPS},
      "| chapters:", len(chapters), "| lines:", len(lines), "| dropped:", dropped)


def seed_eval(W, deg, cosine=False):
    if cosine:
        S = W[:, SEEDS] / np.sqrt(np.outer(deg, deg[SEEDS]))
    else:
        S = W[:, SEEDS].copy()
    lab = S.argmax(axis=1)          # 固定顺序 蜀、魏、吴；并列取前者
    for k, s in enumerate(SEEDS):
        lab[s] = k
    hits = sum(1 for i in range(n) if CAMPS[lab[i]] == camps[i])
    nonseed = [i for i in range(n) if i not in SEEDS]
    hits_ns = sum(1 for i in nonseed if CAMPS[lab[i]] == camps[i])
    conf = np.zeros((3, 3), int)
    for i in range(n):
        conf[CAMPS.index(camps[i]), int(lab[i])] += 1
    errs = [{"name": names[i], "true": camps[i], "pred": CAMPS[lab[i]]}
            for i in range(n) if CAMPS[lab[i]] != camps[i]]
    sizes = [int((lab == k).sum()) for k in range(3)]
    members = {CAMPS[k]: [names[i] for i in range(n) if lab[i] == k] for k in range(3)}
    ties = int((np.sort(S, axis=1)[:, -1] == np.sort(S, axis=1)[:, -2]).sum())
    return {"hits": hits, "acc": hits / n, "hits_ns": hits_ns, "n_ns": len(nonseed),
            "acc_ns": hits_ns / len(nonseed), "conf": conf.tolist(), "errors": errs,
            "sizes": sizes, "members": members, "ties": ties,
            "scores": {names[i]: [int(v) for v in W[i, SEEDS]] for i in range(n)},
            "cos_scores": {names[i]: [float(v) for v in S[i]] for i in range(n)}}


WINDOWS = [
    ("paragraph", "自然段", "paragraph", None),
    ("sentence", "句子", "sentence", None),
    ("fixed100", "固定 100 字", "fixed", 100),
    ("fixed200", "固定 200 字", "fixed", 200),
    ("fixed400", "固定 400 字", "fixed", 400),
    ("chapter", "整回", "chapter", None),
]

out = {}
for key, label, mode, chunk in WINDOWS:
    units = A.make_units(chapters, mode, chunk if chunk else 200, 4)
    W, Amat = A.build_matrix(units, chars)
    deg, perron, pr, vals = A.centrality(W)
    edges = int((W > 0).sum() // 2)
    wsum = float(W.sum() / 2)
    dens = edges / (n * (n - 1) / 2)
    v = perron
    resid = float(np.linalg.norm(W @ v - vals[0] * v))
    sp = {"deg_eig": A.spearman(deg, v), "deg_pr": A.spearman(deg, pr), "eig_pr": A.spearman(v, pr)}
    kt = {"deg_eig": A.kendall_tau_b(deg, v), "deg_pr": A.kendall_tau_b(deg, pr), "eig_pr": A.kendall_tau_b(v, pr)}
    se = seed_eval(W, deg, cosine=False)
    sec = seed_eval(W, deg, cosine=True)
    rec = {
        "key": key, "label": label, "mode": mode, "chunk": chunk,
        "n_units": len(units), "n_edges": edges, "weight_sum_half": wsum, "vol": float(W.sum()),
        "density": dens, "deg_min": float(deg.min()), "deg_max": float(deg.max()),
        "lam1": float(vals[0]), "lam2": float(vals[1]), "lam_min": float(vals[-1]),
        "eig_resid": resid,
        "spearman": sp, "kendall": kt,
        "top5_deg": [names[i] for i in np.argsort(-deg)[:5]],
        "top5_eig": [names[i] for i in np.argsort(-v)[:5]],
        "top5_pr": [names[i] for i in np.argsort(-pr)[:5]],
        "seed": se, "seed_cos": sec,
    }
    out[key] = rec
    print(f"[{key}] units={len(units)} edges={edges} w={wsum:.0f} dens={dens:.3f} "
          f"lam1={vals[0]:.4f} lam2={vals[1]:.4f} min={vals[-1]:.4f} resid={resid:.1e}")
    print("   sp", {k: round(x, 3) for k, x in sp.items()}, "kt", {k: round(x, 3) for k, x in kt.items()})
    print("   top5 deg", rec["top5_deg"], "| eig", rec["top5_eig"])
    print(f"   seed hits {se['hits']}/50 ({se['acc']*100:.1f}%) ns {se['hits_ns']}/{se['n_ns']} sizes {se['sizes']} ties {se['ties']}")
    print(f"   cos  hits {sec['hits']}/50 ({sec['acc']*100:.1f}%) sizes {sec['sizes']}")

json.dump(out, open(os.path.join(BASE, "experiments", "results_v3.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("saved experiments/results_v3.json")
