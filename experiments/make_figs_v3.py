# -*- coding: utf-8 -*-
import os, sys, json
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei"]; plt.rcParams["axes.unicode_minus"] = False
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
import analyze as A
OUT = os.path.join(BASE, "paper", "figures"); os.makedirs(OUT, exist_ok=True)

chars = A.load_chars(os.path.join(BASE, "人物表.csv")); names = [c["name"] for c in chars]; n = len(names)
lines, _ = A.clean_lines(A.read_decoded(os.path.join(BASE, "data", "三国演义_原始.txt"))); chs = A.split_chapters(lines)
units = A.make_units(chs, "paragraph", 200, 4); W, _ = A.build_matrix(units, chars)
deg, perron, pr, vals = A.centrality(W)
rho, obs = A.power_convergence(W, vals, perron)
print("power theory %.4f obs %.4f | lam1 %.4f lam2 %.4f min %.4f" % (rho, obs, vals[0], vals[1], vals[-1]))
print("resid", np.linalg.norm(W @ perron - vals[0] * perron))

r = lambda a: pd.Series(a).rank(ascending=False, method="min").astype(int).to_numpy()
rdeg, reig, rpr = r(deg), r(perron), r(pr)
print("rank pr == rank deg:", bool((rdeg == rpr).all()))
top = list(np.argsort(-deg)[:10]); order = sorted(top, key=lambda i: rdeg[i])
fig, ax = plt.subplots(figsize=(6.8, 4.0), dpi=200)
ys = np.arange(len(order))[::-1]
for y, i in zip(ys, order):
    ax.plot([min(rdeg[i], reig[i]), max(rdeg[i], reig[i])], [y, y], color="#CFCFCF", lw=1.8, zorder=1)
ax.scatter([rdeg[i] for i in order], ys, s=48, color="#1F4E79", label="度 = PageRank", zorder=3)
ax.scatter([reig[i] for i in order], ys, s=48, color="#B03A2E", marker="s", label="特征向量中心性", zorder=3)
ax.set_yticks(ys); ax.set_yticklabels([names[i] for i in order], fontsize=9.5)
ax.set_xlim(0.6, 12.4); ax.set_xticks(range(1, 13))
ax.set_xlabel("名次（1 = 最高，越靠左越好）", fontsize=10)
ax.grid(axis="x", ls=":", alpha=0.45); ax.spines[["top", "right"]].set_visible(False)
ax.legend(loc="upper right", fontsize=8.5, frameon=False)
plt.tight_layout(); plt.savefig(os.path.join(OUT, "fig1_ranks.png"), dpi=200); plt.close()

rdata = json.load(open(os.path.join(BASE, "experiments", "results_v3.json"), encoding="utf-8"))
keys = ["paragraph", "sentence", "fixed100", "fixed200", "fixed400", "chapter"]
labs = ["自然段", "句子", "100字", "200字", "400字", "整回"]
sp1 = [rdata[k]["spearman"]["deg_eig"] for k in keys]
sp2 = [rdata[k]["spearman"]["deg_pr"] for k in keys]
acc = [rdata[k]["seed"]["acc"] * 100 for k in keys]
accc = [rdata[k]["seed_cos"]["acc"] * 100 for k in keys]
fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.1), dpi=200, gridspec_kw={"wspace": 0.30})
ax = axes[0]; xx = np.arange(len(keys))
ax.plot(xx, sp1, "o-", color="#1F4E79", lw=1.6, ms=4, label="度/PR – 特征向量")
ax.plot(xx, sp2, "s--", color="#2A9D8F", lw=1.6, ms=4, label="度 – PageRank（恒为 1）")
ax.set_xticks(xx); ax.set_xticklabels(labs, fontsize=8.5); ax.set_ylim(0.70, 1.03)
ax.set_ylabel("Spearman ρ", fontsize=9.5); ax.tick_params(axis="y", labelsize=8.5)
ax.grid(axis="y", ls=":", alpha=0.4); ax.spines[["top", "right"]].set_visible(False)
ax.legend(fontsize=7.2, frameon=False, loc="lower right"); ax.set_title("(a) 三种排序的一致性", fontsize=9.8, pad=4)
ax = axes[1]; w = 0.36
ax.bar(xx - w/2, acc, w, color="#1F4E79", label="直接种子归类")
ax.bar(xx + w/2, accc, w, color="#2A9D8F", label="度归一化变体")
for i, (a, b) in enumerate(zip(acc, accc)):
    ax.text(i - w/2, a + 0.8, f"{a:.0f}", ha="center", fontsize=7, color="#1F4E79")
    ax.text(i + w/2, b + 0.8, f"{b:.0f}", ha="center", fontsize=7, color="#167A6E")
ax.set_xticks(xx); ax.set_xticklabels(labs, fontsize=8.5); ax.set_ylim(42, 92)
ax.set_ylabel("50 人命中率（%）", fontsize=9.5); ax.tick_params(axis="y", labelsize=8.5)
ax.grid(axis="y", ls=":", alpha=0.4); ax.spines[["top", "right"]].set_visible(False)
ax.legend(fontsize=7.2, frameon=False, loc="upper right"); ax.set_title("(b) 种子归类的命中率", fontsize=9.8, pad=4)
plt.tight_layout(); plt.savefig(os.path.join(OUT, "fig2_windows.png"), dpi=200); plt.close()
print("figs v3 done")
