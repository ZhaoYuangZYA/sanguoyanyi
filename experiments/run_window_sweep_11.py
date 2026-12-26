# -*- coding: utf-8 -*-
"""扩展多组测试：11 种窗口设置 × 2 种分组模式（共 22 次测试）。
对应答辩 PPT（26 页版）第 4 部分“界面调参的多次运行测试”。

窗口：自然段、句子、整回 + 固定 50/100/150/200/300/500/800/1000 字。
输出：
  experiments/window_11x2_results.csv   # 22 行（窗口 × 模式）准确率明细
  experiments/window_11_ranking.csv     # 11 行排序稳定性明细（相对自然段基线）
  experiments/window_11x2_summary.json  # 汇总数字（PPT 第 23–24 页）
"""
import os, sys, json, csv
import numpy as np

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
import analyze as core

TEXT = os.path.join(BASE, "data", "三国演义_原始.txt")
CHARS = os.path.join(BASE, "人物表.csv")
OUT_DIR = os.path.join(BASE, "experiments")

chars = core.load_chars(CHARS)
names = [c["name"] for c in chars]
camps = [c["camp"] for c in chars]
n = len(names)
lines, _ = core.clean_lines(core.read_decoded(TEXT))
chapters = core.split_chapters(lines)

SPECS = [("paragraph", "自然段", "paragraph", None),
         ("sentence", "句子", "sentence", None),
         ("chapter", "整回", "chapter", None)]
for c in (50, 100, 150, 200, 300, 500, 800, 1000):
    SPECS.append(("fixed%d" % c, "固定 %d 字" % c, "fixed", c))

rows = []
for key, label, mode, chunk in SPECS:
    units = core.make_units(chapters, mode, chunk if chunk else 200, 4)
    W, _ = core.build_matrix(units, chars)
    deg = W.sum(1)
    vals, vecs = np.linalg.eigh(W)
    order = np.argsort(-vals)
    v = vecs[:, order[0]]
    if v.sum() < 0:
        v = -v
    v = v / v.sum()
    edges = int((W > 0).sum() // 2)
    density = edges / (n * (n - 1) / 2)
    _, seed_acc, _, _ = core.seed_assign(W, chars)
    lab, _lv, _LU = core.spectral_cluster(
        W, 3, core.KMEANS_RESTARTS, core.KMEANS_ITERS, core.SEED)
    sp_acc, _m, _c = core.three_camp_accuracy(lab, chars, 3)
    rows.append({
        "key": key, "label": label, "mode": mode, "chunk": chunk,
        "units": len(units), "edges": edges, "density": density,
        "deg": deg, "eig": v,
        "seed_acc": float(seed_acc), "sp_acc": float(sp_acc),
    })

base = rows[0]


def top10(a):
    return set(np.argsort(-a)[:10])


for r in rows:
    r["rho_deg"] = float(core.spearman(r["deg"], base["deg"]))
    r["rho_eig"] = float(core.spearman(r["eig"], base["eig"]))
    r["ov_deg"] = len(top10(r["deg"]) & top10(base["deg"]))
    r["ov_eig"] = len(top10(r["eig"]) & top10(base["eig"]))
    r["top1_deg"] = names[int(np.argmax(r["deg"]))]
    r["top1_eig"] = names[int(np.argmax(r["eig"]))]
    r["top4_deg"] = [names[int(i)] for i in np.argsort(-r["deg"])[:4]]
    r["top4_eig"] = [names[int(i)] for i in np.argsort(-r["eig"])[:4]]
    r["title"] = "固定 %d 字" % r["chunk"] if r["chunk"] else r["label"]
    r["param"] = r["chunk"] if r["chunk"] else "—"

# ---------- 22 行准确率明细（长表） ----------
with open(os.path.join(OUT_DIR, "window_11x2_results.csv"), "w", newline="",
          encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["窗口", "分段方式", "字数", "窗口单元数", "非零边", "密度",
                "分组模式", "命中数", "总数", "准确率"])
    for r in rows:
        for mode_label, acc in (("种子模式", r["seed_acc"]), ("谱聚类", r["sp_acc"])):
            hits = int(round(acc * n))
            w.writerow([r["label"], r["mode"], r["param"], r["units"], r["edges"],
                        "%.3f" % r["density"], mode_label, hits, n, "%.3f" % acc])

# ---------- 11 行排序稳定性 ----------
with open(os.path.join(OUT_DIR, "window_11_ranking.csv"), "w", newline="",
          encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["窗口", "分段方式", "字数", "窗口单元数", "非零边", "密度",
                "度/PageRank 与段落基线 Spearman", "特征向量与段落基线 Spearman",
                "度/PageRank Top10 重合", "特征向量 Top10 重合",
                "度/PageRank 第一名", "特征向量第一名",
                "度/PageRank 前四", "特征向量前四"])
    for r in rows:
        w.writerow([r["label"], r["mode"], r["param"], r["units"], r["edges"],
                    "%.3f" % r["density"], "%.3f" % r["rho_deg"], "%.3f" % r["rho_eig"],
                    r["ov_deg"], r["ov_eig"], r["top1_deg"], r["top1_eig"],
                    "、".join(r["top4_deg"]), "、".join(r["top4_eig"])])

# ---------- 汇总 ----------
def stat(field):
    vals = [r["rho_" + field] for r in rows]
    return {
        "mean_rho": round(float(np.mean(vals)), 3),
        "min_rho": round(float(np.min(vals)), 3),
        "first_liubei": int(sum(1 for r in rows if r["top1_" + field] == "刘备")),
        "top10_overlap_mean": round(float(np.mean([r["ov_" + field] for r in rows])), 2),
    }


summary = {
    "n_windows": len(rows), "n_runs": 2 * len(rows),
    "windows": [r["label"] for r in rows],
    "ranking_stability_vs_paragraph": {
        "degree_pagerank": stat("deg"), "eigenvector": stat("eig"),
        "top4_set_always_same": bool(
            all(set(r["top4_deg"]) == {"刘备", "曹操", "诸葛亮", "关羽"} for r in rows)
            and all(set(r["top4_eig"]) == {"刘备", "曹操", "诸葛亮", "关羽"} for r in rows)),
    },
    "accuracy": {
        "seed": {"mean": round(float(np.mean([r["seed_acc"] for r in rows])), 4),
                 "min": round(float(np.min([r["seed_acc"] for r in rows])), 4),
                 "max": round(float(np.max([r["seed_acc"] for r in rows])), 4),
                 "max_window": rows[int(np.argmax([r["seed_acc"] for r in rows]))]["label"],
                 "min_window": rows[int(np.argmin([r["seed_acc"] for r in rows]))]["label"]},
        "spectral": {"mean": round(float(np.mean([r["sp_acc"] for r in rows])), 4),
                     "min": round(float(np.min([r["sp_acc"] for r in rows])), 4),
                     "max": round(float(np.max([r["sp_acc"] for r in rows])), 4),
                     "max_window": rows[int(np.argmax([r["sp_acc"] for r in rows]))]["label"],
                     "min_window": rows[int(np.argmin([r["sp_acc"] for r in rows]))]["label"]},
        "spectral_higher_count": int(sum(1 for r in rows if r["sp_acc"] > r["seed_acc"])),
    },
}
json.dump(summary, open(os.path.join(OUT_DIR, "window_11x2_summary.json"), "w",
                        encoding="utf-8"), ensure_ascii=False, indent=1)

print("saved: experiments/window_11x2_results.csv (22 rows), window_11_ranking.csv (11 rows), window_11x2_summary.json")
print(json.dumps(summary, ensure_ascii=False, indent=1))
