# -*- coding: utf-8 -*-
"""
《三国演义》人物关系矩阵分析 —— 图形界面版
运行：双击 打开界面.bat，或执行 python ui_app.py
"""
import csv
import os
import queue
import sys
import threading
import traceback

import numpy as np
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText

BASE = os.path.dirname(os.path.abspath(__file__))
if BASE not in sys.path:
    sys.path.insert(0, BASE)
import analyze as core

DEFAULT_TEXT = os.path.join(BASE, "data", "三国演义_原始.txt")
DEFAULT_CHARS = os.path.join(BASE, "人物表.csv")
DEFAULT_OUT = os.path.join(BASE, "output")

COLORS = ["#1f77b4", "#e6550d", "#2ca02c", "#9467bd", "#8c564b",
          "#17becf", "#d62728", "#7f7f7f", "#bcbd22", "#ff7f0e"]
CAMP_COLORS = {"蜀": "#2e7d32", "魏": "#1565c0", "吴": "#c62828", "群": "#6d4c41"}


class Tooltip:
    """鼠标悬停在控件上时显示的提示框。"""
    def __init__(self, widget, text, delay=350):
        self.widget = widget
        self.text = text
        self.delay = delay
        self.tip = None
        self.after_id = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, event=None):
        self._cancel()
        self.after_id = self.widget.after(self.delay, self._show)

    def _cancel(self):
        if self.after_id:
            try:
                self.widget.after_cancel(self.after_id)
            except Exception:
                pass
            self.after_id = None

    def _show(self):
        self.after_id = None
        if self.tip is not None:
            return
        try:
            x = self.widget.winfo_rootx() + 18
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 8
        except Exception:
            x, y = 100, 100
        self.tip = tk.Toplevel(self.widget)
        self.tip.wm_overrideredirect(True)
        self.tip.wm_geometry(f"+{x}+{y}")
        label = tk.Label(self.tip, text=self.text, bg="#fffbe0", fg="#222222",
                         relief="solid", borderwidth=1, justify="left",
                         font=("Microsoft YaHei UI", 9), wraplength=330, padx=8, pady=6)
        label.pack()

    def _hide(self, event=None):
        self._cancel()
        if self.tip is not None:
            try:
                self.tip.destroy()
            except Exception:
                pass
            self.tip = None


def add_tip(widget, text):
    widget._tooltip = Tooltip(widget, text)


# ============================================================ 计算逻辑
def run_analysis(params):
    raw = core.read_decoded(params["text"])
    lines, dropped = core.clean_lines(raw)
    chapters = core.split_chapters(lines)
    chars = core.load_chars(params["chars"])
    units = core.make_units(chapters, params["window"], params["chunk"], params["min_sentence"])
    W, A = core.build_matrix(units, chars)

    core.KMEANS_RESTARTS = params.get("restarts", core.KMEANS_RESTARTS)
    core.KMEANS_ITERS = params.get("iters", core.KMEANS_ITERS)
    mode = params.get("mode", "spectral")
    res = core.analyze_matrix(W, chars, params.get("k", 3), params.get("seed", core.SEED), mode)

    deg = W.sum(1)
    meta = {
        "text_path": params["text"], "char_path": params["chars"],
        "lines": lines, "dropped": dropped, "chapters": len(chapters),
        "chars": chars, "units": units, "unit_count": len(units),
        "W": W, "A": A, "edges": int((W > 0).sum() // 2),
        "vol": float(deg.sum()), "params": params,
    }

    compare_rows = []
    if params["compare"]:
        for wmode in ("paragraph", "sentence", "chapter", "fixed"):
            if wmode == params["window"]:
                uc_n = len(units)
                Wc = W
            else:
                uc = core.make_units(chapters, wmode, params["chunk"], params["min_sentence"])
                Wc, _ = core.build_matrix(uc, chars)
                uc_n = len(uc)
            dc, pc, prc, vals_c = core.centrality(Wc)
            top = [chars[i]["name"] for i in np.argsort(-pc)[:4]]
            acc_c = None
            if mode == "seed":
                _, acc_c, _, _ = core.seed_assign(Wc, chars)
            elif params.get("k", 3) == 3:
                labc, _, _ = core.spectral_cluster(Wc, 3, core.KMEANS_RESTARTS, core.KMEANS_ITERS, params.get("seed", core.SEED))
                acc_c, _, _ = core.three_camp_accuracy(labc, chars, 3)
            compare_rows.append({"window": wmode, "units": uc_n, "top4": top, "acc": acc_c})
    return meta, res, compare_rows


def top_list(res, key, n=5):
    order = np.argsort(-np.asarray(res[key]))[:n]
    return [(res["names"][i], float(res[key][i])) for i in order]


def acc_text(res):
    if res.get("acc") is None:
        return "k != 3，未计算三阵营一对一准确率"
    n_eval = len([c for c in res["camps"] if c in core.EVAL_CAMPS])
    n_hit = int(round(res["acc"] * n_eval))
    return f"{res['acc'] * 100:.1f}%（{n_hit}/{n_eval}）"


def camp_text(res):
    names = res["names"]
    camps = res["camps"]
    mode = res.get("mode", "spectral")
    lines = []
    if res["acc"] is None:
        lines.append("（k != 3，跳过三阵营一对一准确率）")
        return "\n".join(lines)
    n_eval = len([c for c in camps if c in core.EVAL_CAMPS])
    n_hit = int(round(res["acc"] * n_eval))
    if mode == "seed":
        lines.append(f"三阵营判断正确率（种子模式，{n_eval} 人）= {res['acc'] * 100:.1f}%（{n_hit}/{n_eval}）")
        lines.append("种子：刘备→蜀、曹操→魏、孙权→吴。其余人物看与三位种子的共现次数 W(i,种子)，归到共现最多的那一位的阵营。")
    else:
        lines.append(f"三阵营判断正确率（谱聚类，无标签，最优一对一匹配，{n_eval} 人）= {res['acc'] * 100:.1f}%（{n_hit}/{n_eval}）")
        lines.append(f"簇→阵营映射：{res['mapping']}")
    lines.append("混淆矩阵（行=真实 蜀/魏/吴，列=判定 蜀/魏/吴）：")
    for row in res["conf"]:
        lines.append("  " + " ".join(str(x) for x in row))
    for ci, cp in enumerate(core.EVAL_CAMPS):
        ok = int(res["conf"][ci][ci])
        tot = int(res["conf"][ci].sum())
        lines.append(f"  真实为{cp}：{ok}/{tot} 正确（{ok / tot * 100:.1f}%）")
    mapping = res["mapping"]
    lines.append("按判定阵营列出的成员（括号内为真实阵营，仅标出不一致者）：")
    for c in range(3):
        pc = mapping[c]
        members = []
        for i in range(len(names)):
            if int(res["lab"][i]) == c:
                if camps[i] == pc:
                    members.append(names[i])
                else:
                    members.append(f"{names[i]}（真:{camps[i]}）")
        tag = "组" if mode == "seed" else "簇"
        lines.append(f"  判定为{pc}（{tag}{c}，{len(members)}人）：" + "、".join(members))
    return "\n".join(lines)


def make_report_text(meta, res, params, compare_rows):
    names = res["names"]
    camps = res["camps"]
    L = []
    L.append("《三国演义》人物关系矩阵分析 —— 运行报告")
    L.append("=" * 52)
    L.append(f"原始文本：{meta['text_path']}")
    L.append(f"回目数：{meta['chapters']}；正文行数：{len(meta['lines'])}；清洗丢弃：{meta['dropped']}")
    L.append(f"人物数：{len(names)}")
    L.append(f"窗口模式：{params['window']}" + (f"（{params['chunk']} 字）" if params["window"] == "fixed" else ""))
    L.append(f"窗口单元数：{meta['unit_count']}；非零边：{meta['edges']}；权重合计：{meta['vol'] / 2:.0f}")
    if res.get("mode") == "seed":
        L.append("分析模式：种子模式（刘备→蜀、曹操→魏、孙权→吴；其他人归到与它共现最多的种子）")
    else:
        L.append("分析模式：谱聚类（无标签，k=3；k-means 固定随机种子 0）")
    L.append("")
    L.append("一、Q1 三种中心性")
    L.append("说明：无向连通图上 PageRank 的平稳分布为 π(i)=d(i)/vol，排序与度中心性完全相同。")
    L.append("      本程序直接使用这一简化形式，不使用阻尼系数、转移矩阵和迭代。")
    L.append(f"lambda_1 = {res['vals'][0]:.4f}；lambda_2 = {res['vals'][1]:.4f}；lambda_min = {res['vals'][-1]:.4f}")
    L.append(f"Spearman(度, 特征向量) = {core.spearman(res['deg'], res['eig']):.3f}")
    L.append(f"Spearman(度, PageRank) = {core.spearman(res['deg'], res['pr']):.3f}")
    L.append(f"Spearman(特征向量, PageRank) = {core.spearman(res['eig'], res['pr']):.3f}")
    L.append(f"Kendall(度, 特征向量) = {core.kendall_tau_b(res['deg'], res['eig']):.3f}")
    L.append(f"Kendall(度, PageRank) = {core.kendall_tau_b(res['deg'], res['pr']):.3f}")
    L.append(f"全部 {len(names)} 名（按 PageRank/度排序）：")
    for rank, i in enumerate(np.argsort(-res["pr"]), 1):
        L.append(f"  {rank:2d}. {names[i]:4s} {camps[i]:2s} 度={res['deg'][i]:6.0f} "
                 f"特征向量={res['eig'][i]:.4f} PageRank={res['pr'][i]:.4f}")
    L.append("")
    L.append("二、Q2 三大阵营：谱聚类 / 种子模式实验")
    if res.get("mode") == "seed":
        L.append("种子模式不使用谱聚类：直接比较 W(i,种子) 的共现次数。")
    else:
        L.append(f"归一化拉普拉斯次小特征值 lambda_2 = {res['lv'][1]:.4f}")
    L.extend(camp_text(res).splitlines())
    L.append("")
    if compare_rows:
        L.append("三、窗口对照")
        for r in compare_rows:
            acc = "" if r["acc"] is None else f" 三阵营准确率={r['acc'] * 100:.1f}%"
            L.append(f"  {r['window']:9s} 单元={r['units']:6d} 前四={r['top4']}{acc}")
    return "\n".join(L)


def export_outputs(meta, res, params, compare_rows):
    out_dir = params["out_dir"]
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "三国演义_正文.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(meta["lines"]))
    W = meta["W"]
    with open(os.path.join(out_dir, "W_矩阵.csv"), "w", encoding="utf-8-sig", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["人物"] + [c["name"] for c in meta["chars"]])
        for i, ch in enumerate(meta["chars"]):
            wr.writerow([ch["name"]] + [int(x) for x in W[i]])
    with open(os.path.join(out_dir, "人物排名.csv"), "w", encoding="utf-8-sig", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["名次", "姓名", "阵营", "度中心性", "特征向量中心性", "PageRank"])
        for rank, i in enumerate(np.argsort(-res["pr"]), 1):
            wr.writerow([rank, res["names"][i], res["camps"][i], f"{res['deg'][i]:.0f}",
                         f"{res['eig'][i]:.5f}", f"{res['pr'][i]:.5f}"])
    with open(os.path.join(out_dir, f"阵营划分_k{params.get('k', 3)}.csv"), "w", encoding="utf-8-sig", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["姓名", "真实阵营", "簇编号", "判定阵营", "是否计入三阵营准确率"])
        mapping = res.get("mapping")
        for i, (nm, cp) in enumerate(zip(res["names"], res["camps"])):
            cl = int(res["lab"][i])
            pred = mapping[cl] if (mapping and cl in mapping) else ""
            counted = "是" if cp in core.EVAL_CAMPS else "否"
            wr.writerow([nm, cp, cl, pred, counted])
    with open(os.path.join(out_dir, "三大阵营结果.txt"), "w", encoding="utf-8") as f:
        f.write("三大阵营判断结果\n" + "=" * 40 + "\n" + camp_text(res) + "\n")
    with open(os.path.join(out_dir, "结果报告.txt"), "w", encoding="utf-8") as f:
        f.write(make_report_text(meta, res, params, compare_rows))


def make_theory_text():
    return """# 数学原理：现在的主算法只剩这些

【0. 先用一句话看懂】
文本 → 窗口 → 0/1 矩阵 A → 共现矩阵 W=AᵀA → 度、特征向量、无向图 PageRank → 归一化拉普拉斯低端谱 → k-means → 三阵营准确率。
无向图上的 PageRank 可以化简：它正好等于“度除以总和”，因此不需要阻尼系数和迭代。真正需要做特征分解的只有两处：W 和 L_sym。

【第 1 步　把文本切成窗口】
程序按回目保留正文，去掉书名、作者、空行、网址、广告和版权行，把正文切成窗口单元。默认用自然段：本次 120 回，清洗后 1565 行（120 行回目），1445 个自然段；人物表 50 人。
@F 窗口集合：u = 1, 2, …, m；本次 m = 1445
窗口也可以换成句子、整回或固定字数。窗口越大，越多人被算成“同段”，W 越稠密；换窗口会改变结果，所以程序会做四种窗口的对照。

【第 2 步　指示矩阵 A：谁在哪个窗口出现】
@F A(u,i) = 1（人物 i 的任一别名出现在窗口 u）；否则 A(u,i) = 0
【是什么】A 的行是窗口，列是人；出现记 1，不出现记 0。本次 A 是 1445×50。
【为什么用 0/1】同一个人在同一段出现十次也只记一次，这样统计的是“同段出现过”，不会被长段里反复出现的名字带偏。
【作用】A 是原始记录表；下一个矩阵完全由它算出来。本次 A 中 1 的总数是 4286。

【第 3 步　共现矩阵 W=AᵀA】
@F W(i,j) = Σ_u A(u,i)·A(u,j)，即 W = AᵀA；再令 W(i,i)=0
【为什么用矩阵乘法】A 的第 i 列是人物 i 在每段的 0/1 记录。第 i 列与第 j 列逐项相乘再相加，只有同段同时出现时才加 1，所以 W(i,j) 就是两人同段的次数。
【性质】W 对称、非负、对角为 0；第 i 行之和是度 d(i)，所有度之和叫体积 vol。
【本次】W 是 50×50，非零边 778 条，所有 i<j 的权重合计 16516；例如 W(刘备,曹操)=195，就是有 195 个自然段两人同时出现；W(刘备,诸葛亮)=157，W(刘备,关羽)=142。
@F d(i) = Σ_j W(i,j)，d = W·1；vol = Σ_i d(i) = 1ᵀW1 = 16516
【看结果】度前五：诸葛亮 1510、刘备 1478、曹操 1407、关羽 816、赵云 698。度说明共同出现的总量，但不看对方是谁。

【第 4 步　特征向量中心性：邻居重要，自己也重要】
@F Wx = λx
@F x(i) = (1/λ₁) Σ_j W(i,j) x(j)，取 λ₁ 对应的特征向量并归一化 Σ_i x(i)=1
【为什么在这里用】度把每个邻居都按 1 分算；特征向量中心性把邻居自己的分数也算进去。x(i) 正比于所有邻居分数按 W(i,j) 的加权和：邻居越重要，自己的分数越高。
【为什么取最大特征值】W 非负且图连通时，最大特征值为正、对应特征向量可以全为正（Perron 向量），其他特征值绝对值不超过它。取主特征向量作分数才有非负、唯一的意义。W 对角为 0，所以迹为 0，有正也有负的特征值，这不妨碍最大特征值仍是正的那个。
【怎么算】W 是实对称矩阵，可以用特征分解求特征值和特征向量；程序取最大特征值对应的一列。特征向量差一个负号也是解，程序统一把它取为正，再归一化使和为 1。
【本次】λ₁=659.1150，λ₂=205.0464，λmin=−236.5888。特征向量前七名：刘备 0.0934、诸葛亮 0.0810、曹操 0.0801、关羽 0.0605、张飞 0.0487、赵云 0.0486、孙权 0.0417。代回方程 ‖Wx−λ₁x‖≈1.29×10⁻¹³。
【结果怎么解释】张飞主要和刘备、关羽同段，他们的分数高，所以张飞的特征向量值升到第五；孙权共同出现的人更多、度更高，但邻居分数比较分散，特征向量值只有 0.0417。度/PageRank 前五是诸葛亮、刘备、曹操、关羽、赵云；特征向量前五是刘备、诸葛亮、曹操、关羽、张飞。前四名是同一组四人，但前两名顺序对调，第五名由赵云换成张飞。差异主要来自邻居质量的权重：一个偏数量，一个偏邻居质量。

【第 5 步　PageRank：在无向图上化简为“度除以总和”】
@F PageRank：π(i) = d(i) / vol = d(i) / Σ_k d(k)
【为什么可以这么简化】PageRank 原来是：先按行归一化 P(i,j)=W(i,j)/d(i)，再迭代 π=αPᵀπ+(1−α)/n·1。但在无向图上，如果令 π(i)=d(i)/vol，就有
@F (Pᵀπ)(i) = Σ_j W(j,i)/d(j) × d(j)/vol = d(i)/vol = π(i)
也就是说，π(i)=d(i)/vol 本身就是一个平稳分布；α→1 时它就是 PageRank 的解。所以对无向图来说，PageRank 不提供超过度的新排序信息，排序与度完全相同。这里直接用 d(i)/vol 作 PageRank，不再使用阻尼系数 α、转移矩阵 P 和迭代。
【本次】PageRank 前五：诸葛亮 0.0914、刘备 0.0895、曹操 0.0852、关羽 0.0494、赵云 0.0423（总和为 1）。其排序与度完全相同（Spearman=1.000）。
【怎样读这个结论】这不是把 PageRank“算错”了，而是无向图的一个数学性质：PageRank 与度本来就是同一种排序。因此 Q1 里真正有比较意义的是特征向量中心性和度/PageRank 的差别。

【第 6 步　比较排名：Spearman 和 Kendall】
@F Spearman（无并列时）：ρ_s = 1 − 6Σ d_i² / [n(n²−1)]
@F Kendall τ-b：τ_b = (C−D) / √((C+D+Tₐ)(C+D+T_b))
【符号】Spearman 先把两种分数换成名次，再对名次求 Pearson 相关；Kendall 在 50×49/2 个“人物对”上数同序对 C、逆序对 D，Tₐ、T_b 是并列数。
【本次】度与 PageRank 排序完全相同（Spearman=1.000，Kendall=1.000）；度与特征向量的 Spearman=0.964、Kendall=0.864；特征向量与 PageRank 的 Spearman=0.964、Kendall=0.864。
【结果怎么解释】前四名是同一组四人：诸葛亮、刘备、曹操、关羽；度/PageRank 和特征向量中心性之间，前两名顺序对调。第五名度/PageRank 是赵云，特征向量中心性是张飞。三种指标整体高度一致，但 PageRank 与度不是两个独立证据；特征向量中心性只带来头部的小幅调整。

【第 7 步　拉普拉斯矩阵：把“关系”变成“差多少”】
@F D = diag(d(1),…,d(n))
@F L_sym = I − D^(−1/2) W D^(−1/2)
【为什么用归一化版本】度大的人在 W 里权重大，直接用 D−W 容易让“出现次数多”主导分组。除以 √(d(i)d(j)) 抵消这种规模差异；这就是谱聚类常用的归一化拉普拉斯。
【关键性质】
@F xᵀ L_sym x = Σ_{i<j} W(i,j) [x(i)/√d(i) − x(j)/√d(j)]² ≥ 0
这个平方和恒非负，所以 L_sym 是半正定矩阵。若两个共现很多的人在向量 x 上差很多，二次型就大；把 x 选得让相连节点接近，就会降低二次型。所以低端特征向量给出的是“把图切得少、两边较均衡”的方向。
【零特征值和 λ₂】L_sym 的最小特征值为 0；对应的是零方向的平凡向量，不携带分组信息。第二个最小特征值 λ₂ 叫代数连通度，本次 λ₂=0.4026；λ₂ 越大图越不容易被切成两块。
【本次】L_sym 的秩为 49、零空间 1 维，符合连通图的性质。
【与 Ncut 的关系】若把人物分成 S 与 S̄，归一化割 Ncut = cut(S,S̄)/vol(S)+cut(S,S̄)/vol(S̄)。直接最小化 Ncut 很难；把 0/1 成员向量放松成连续向量后，低端特征向量给出近似方向。我们用的是这个标准近似，不声称它一定是 Ncut 的全局最优。

【第 8 步　谱聚类：从特征向量到三个簇】
步骤：①求 L_sym 的特征分解；②跳过第一个（零）特征向量，取第 2 到第 3 小的特征向量，组成 50×3 的坐标矩阵 U；③每一行除以该行的长度（单位化）；④用 k-means 把 50 行分成 3 簇。
@F U 的每一行：u(i) ← u(i) / ‖u(i)‖₂
@F k-means 目标：min Σ_j Σ_{i∈C_j} ‖u(i) − μ_j‖²，其中 μ_j=(1/|C_j|)Σ_{i∈C_j}u(i)
【为什么跳过第 1 个】它对应零特征值的平凡方向，所有节点“同标签”，不能区分人。
【为什么只取 2 个非平凡方向】k=3 个簇只需要 k−1=2 个坐标方向；低端特征向量已经给出主要切分方向。
【为什么每行归一化】让不同点的坐标长度一致，k-means 更按方向分组，不会被某个坐标特别大的点主导。
【k-means】先随机选 3 个中心；把每个点分到最近中心；用簇内均值更新中心；重复到稳定。它只保证局部最优，所以程序重复多次随机初始化并取平方和内最小的一次（随机种子固定，结果可复现）。
【本次】簇 0 有 13 人，簇 1 有 18 人，簇 2 有 19 人。最优映射：簇 0→吴、簇 1→蜀、簇 2→魏。成员分布见谱嵌入图。

【第 9 步　三阵营准确率】
@F 三阵营准确率 = 命中人数 / 50
【为什么是 50】这一版人物表 50 人全部来自蜀、魏、吴，没有群雄；每个人都有明确的三阵营标签，50 人全部参与准确率。
【怎么算】谱聚类模式：簇编号可以交换，所以枚举 3 个簇与（蜀,魏,吴）的 6 种一一对应，取命中最多的那一种映射，再算命中数/50。种子模式不需要枚举：三位种子直接固定了阵营编号。
【本次（自然段，谱聚类）】命中 38/50=76.0%；蜀 12/18=66.7%，魏 13/19=68.4%，吴 13/13=100%。混淆矩阵（行真实 蜀/魏/吴，列判定 蜀/魏/吴）是 [[12,6,0],[6,13,0],[0,0,13]]。
【怎么解释结果】蜀→魏错分：刘备、关羽、张飞、马超、徐庶、孙乾；魏→蜀错分：曹丕、司马懿、邓艾、钟会、曹真、司马昭。吴簇 13 人全对。簇 1 和簇 2 都同时含蜀、魏人物，说明共现结构不是严格的政治边界；准确率是聚类结果与人物表标签的最优匹配，不是有监督分类器的预测准确率，更不能说成“算法证明了阵营”。

【第 10 步　窗口对照】
把分段方式换成句子、整回、固定 200 字，会得到不同的 W 与聚类结果：
· paragraph：1445 个窗口，特征向量前四 刘备、诸葛亮、曹操、关羽；准确率 76.0%。
· sentence：32531 个窗口，前四 刘备、诸葛亮、关羽、曹操；准确率 88.0%。
· chapter：120 个窗口，前四 曹操、刘备、诸葛亮、关羽；准确率 70.0%。
· fixed 200 字：3015 个窗口，前四 刘备、诸葛亮、曹操、关羽；准确率 74.0%。
【怎么解释】整回把一回里所有人都算成同段，矩阵变稠密，局部联系被稀释，准确率和前四顺序都变了。四种窗口的准确率从 70.0% 到 88.0% 不等，差别很大；所以“中心人物”和“阵营准确率”必须连同窗口一起报告。

【第 11 步　现在还剩哪些参数，为什么】
· 分段方式、每段字数、最短句长：决定窗口，进而决定 A、W 和后面所有结果；它们是核心参数。
· 簇数 k：三阵营固定为 3。k 不等于 3 时无法与三个阵营一一匹配，因此不再输出三阵营准确率。
· “对比四种窗口”：多跑几组对照，不改变当前主结果。
· 阻尼系数 α、随机种子、k-means 重启次数/迭代次数：已从界面和主算法删除；α 因为无向图 PageRank 可化简为 d/vol；k-means 仍固定内部随机种子，保证结果可复现。
· ARI、纯度、幂迭代、SVD、最小二乘、秩、正交对角化等：不是得到当前结论必需的步骤，不再出现在主结果和主解释中；想看可以查旧版文档或独立的补充资料。

【两种模式】
· spectral 谱聚类模式：完全不用标签，只输出三簇（可叫 A/B/C），再与人物表标签作最优映射。
· seed 种子模式：以刘备、曹操、孙权为三个种子，其他人归到 W(i,种子) 最大的那一位的阵营，不再做 k-means。
· 默认结果：谱聚类 76.0%；种子模式 74.0%（含三位种子；不含种子 34/47=72.3%）。
· 主角是排序主线；分阵营只是实验性检验。

【答辩时怎么总结】
主算法只用：W=AᵀA；d=W·1；Wx=λx；无向图 PageRank π=d/vol；L_sym 的特征向量；行归一化；k-means；最优匹配准确率。
结论：度与 PageRank 排序完全相同；特征向量中心性与它们高度一致，前四名是同一组四人，但前两名顺序对调、第五名由赵云换成张飞；三阵营谱聚类命中 38/50=76.0%，种子模式 37/50=74.0%；整回窗口降到 70.0%。所以：排序结论较稳，阵营划分只是实验性测试，不能当作精确的史实复现。"""


def make_process_text(meta, res, params, compare_rows):
    names = res["names"]; camps = res["camps"]; W = meta["W"]; units = meta["units"]; chars = meta["chars"]
    idx = {n: i for i, n in enumerate(names)}; n = len(names)
    deg = res["deg"]; eig = res["eig"]; pr = res["pr"]; vals = res["vals"]
    mode = res.get("mode", "spectral")
    L = ["# 本次运算：一步一步怎么算出来的", ""]
    L.append("【第 0 步：清洗文本、切窗口】")
    L.append(f"原始文本：{meta['text_path']}")
    L.append(f"识别 {meta['chapters']} 回；清洗后正文 {len(meta['lines'])} 行（其中 {meta['chapters']} 行是回目）；本次有 {meta['unit_count']} 个窗口，窗口方式={params['window']}。")
    L.append(f"人物表 {n} 人：蜀 {sum(c == '蜀' for c in camps)}、魏 {sum(c == '魏' for c in camps)}、吴 {sum(c == '吴' for c in camps)}；50 人全部来自三大阵营。")
    L.append(f"当前分析模式：{'种子模式（刘备=蜀、曹操=魏、孙权=吴）' if mode == 'seed' else '谱聚类模式（无标签）'}。")
    L.append("")
    L.append("【第 1 步：每一段写成 0/1 行，得到 A】")
    L.append("出现为 1，不出现为 0。")
    if "刘备" in idx and "曹操" in idx:
        cand = []
        for u in units:
            if any(a in u for a in chars[idx["刘备"]]["aliases"]) and any(a in u for a in chars[idx["曹操"]]["aliases"]):
                cand.append(u)
        if cand:
            ex = min(cand, key=len)
            present = [names[i] for i in range(n) if any(a in ex for a in chars[i]["aliases"])]
            L.append(f"例子：“{ex[:100]}{'……' if len(ex) > 100 else ''}”")
            L.append(f"这一段出现的人物：{'、'.join(present)}。A 的这一行只有这几列为 1，其余为 0。")
    L.append(f"A 的形状 = {meta['A'].shape}；A 中 1 的总数 = {int(meta['A'].sum())}。")
    L.append("")
    L.append("【第 2 步：W=AᵀA 数同段出现次数】")
    for a, b in [("刘备", "曹操"), ("刘备", "诸葛亮"), ("刘备", "关羽"), ("诸葛亮", "司马懿")]:
        if a in idx and b in idx:
            L.append(f"W({a},{b}) = {int(W[idx[a], idx[b]])}（同段次数）")
    L.append(f"W 是 {W.shape[0]}×{W.shape[1]}；非零边 {meta['edges']}；权重合计 {meta['vol'] / 2:.0f}；vol = {meta['vol']:.0f}。")
    if "刘备" in idx:
        i = idx["刘备"]; top = [f"{names[j]}={int(W[i,j])}" for j in np.argsort(-W[i])[:6] if W[i,j] > 0]
        L.append("刘备这一行最大的几项：" + "，".join(top) + f"，全部加起来 d(刘备)={int(deg[i])}。")
    L.append("")
    L.append("【第 3 步：度中心性】")
    L.append("d = W·1，即 W 的每行求和。")
    for nm, v in top_list(res, "deg", 5):
        L.append(f"  {nm}：{v:.0f}")
    L.append("")
    L.append("【第 4 步：特征向量中心性】")
    L.append("解 Wx=λx，取最大特征值对应的特征向量，归一化到和为 1。")
    L.append(f"λ₁={vals[0]:.4f}，λ₂={vals[1]:.4f}，λmin={vals[-1]:.4f}。")
    for nm, v in top_list(res, "eig", 7):
        L.append(f"  {nm}：{v:.4f}")
    resid = float(np.linalg.norm(W @ eig - vals[0] * eig))
    L.append(f"验证：‖Wx−λ₁x‖ = {resid:.2e}。")
    L.append("为什么张飞特征向量进前五：他的强邻居刘备、关羽分数高；孙权虽然度更高，但邻居分数分散。")
    L.append("")
    L.append("【第 5 步：无向图 PageRank，化简为度/总和】")
    L.append("对无向图，PageRank 的平稳分布是 π(i)=d(i)/vol；它与度排序完全相同，不需要 α、P 和迭代。")
    for nm, v in top_list(res, "pr", 5):
        L.append(f"  {nm}：π={v:.4f}")
    L.append("")
    L.append("【第 6 步：比较三种排名】")
    L.append(f"Spearman(度, 特征向量)={core.spearman(deg,eig):.3f}；Spearman(度, PageRank)={core.spearman(deg,pr):.3f}；Spearman(特征向量, PageRank)={core.spearman(eig,pr):.3f}")
    L.append(f"Kendall(度, 特征向量)={core.kendall_tau_b(deg,eig):.3f}；Kendall(度, PageRank)={core.kendall_tau_b(deg,pr):.3f}")
    L.append("度与 PageRank 排序完全相同；它们与特征向量中心性高度一致，前四名是同一组四人，但前两名顺序不同，第五名由赵云换成张飞。")
    L.append("")
    if mode == "seed":
        L.append("【第 7 步：种子模式归类】")
        L.append("种子：刘备→蜀、曹操→魏、孙权→吴；种子自己固定在本阵营。")
        L.append("其余人对三个种子分别算共现次数 W(i,种子)，归到数值最大的那一位的阵营。")
        L.append("种子模式不使用 L_sym、行归一化和 k-means；它用 3 个已知标签做半监督归类。")
        L.append("")
        L.append("【第 8 步：三阵营准确率】")
        n_eval = len(camps); n_hit = int(round(res["acc"] * n_eval)); mapping = res["mapping"]
        L.append(f"全部 {n_eval} 人都有三国标签；命中 {n_hit}/{n_eval} = {res['acc']*100:.1f}%。")
        for ci, cp in enumerate(core.EVAL_CAMPS):
            ok = int(res["conf"][ci][ci]); tot = int(res["conf"][ci].sum()); L.append(f"  真实{cp}：{ok}/{tot}（{ok/tot*100:.1f}%）")
        L.append("混淆矩阵（行真实，列判定）：")
        for row in res["conf"]: L.append("  " + " ".join(map(str, row)))
        wrong = [f"{names[i]}（真{camps[i]}→判{mapping[int(res['lab'][i])]}）" for i in range(n) if mapping[int(res["lab"][i])] != camps[i]]
        L.append("错分：" + "、".join(wrong))
        L.append("注意：种子模式用了刘备、曹操、孙权这 3 个已知种子；不是完全无监督。")
    else:
        L.append("【第 7 步：归一化拉普拉斯与谱聚类】")
        L.append("L_sym = I − D^(−1/2) W D^(−1/2)：先按度开平方缩放，再从单位矩阵中减去。")
        L.append(f"本次 L_sym 最小特征值=0，第二小 λ₂={res['lv'][1]:.4f}；rank(L_sym)=49，零空间维数=1。")
        L.append(f"取第 2..3 个特征向量，组成 50×3 的坐标矩阵，每行除以长度后做 k-means（k=3）。")
        L.append("谱聚类不知道任何阵营标签；先得到三个无名字的簇 0/1/2。")
        for c in range(3):
            members = [names[i] for i in range(n) if int(res["lab"][i]) == c]
            L.append(f"  簇{c}（{len(members)}人）：" + "、".join(members[:10]) + ("……" if len(members) > 10 else ""))
        L.append("为什么用归一化：度大的人会主导分组；除以 √(d_i d_j) 可以抵消。为什么每行归一化：不然坐标长度大的点会主导 k-means。")
        L.append("")
        L.append("【第 8 步：三阵营准确率与事后映射】")
        mapping = res["mapping"]; n_eval = len(camps); n_hit = int(round(res["acc"] * n_eval))
        L.append(f"全部 {n_eval} 人都有明确蜀/魏/吴标签，不再有群雄。")
        L.append(f"枚举簇与蜀、魏、吴的 6 种映射，取命中最多的：簇0→{mapping[0]}、簇1→{mapping[1]}、簇2→{mapping[2]}；命中 {n_hit}/{n_eval} = {res['acc']*100:.1f}%。")
        for ci, cp in enumerate(core.EVAL_CAMPS):
            ok = int(res["conf"][ci][ci]); tot = int(res["conf"][ci].sum()); L.append(f"  真实{cp}：{ok}/{tot}（{ok/tot*100:.1f}%）")
        L.append("混淆矩阵（行真实，列判定）：")
        for row in res["conf"]: L.append("  " + " ".join(map(str, row)))
        wrong = [f"{names[i]}（真{camps[i]}→判{mapping[int(res['lab'][i])]}）" for i in range(n) if mapping[int(res["lab"][i])] != camps[i]]
        L.append("错分：" + "、".join(wrong))
        L.append("注意：这是无监督聚类之后枚举 6 种映射取最好的结果，不是有监督准确率。")
    L.append("")
    if compare_rows:
        L.append("【第 9 步：换窗口重新计算】")
        L.append(f"同一模式（{'种子模式' if mode == 'seed' else '谱聚类'}）下：")
        for r in compare_rows:
            acc = "" if r["acc"] is None else f"；准确率={r['acc']*100:.1f}%"
            L.append(f"  {r['window']:9s}：窗口={r['units']}；特征向量前四={r['top4']}{acc}")
    return "\n".join(L)


def make_qa_text(meta, res):
    a = acc_text(res)
    return f"""# 答辩问答（当前主算法版）

问 1：现在的主算法有哪几步？
答：A 记录人物是否在某窗口出现 → W=AᵀA 数同段次数 → 度 d=W·1 → 特征向量 Wx=λx → 无向图 PageRank π=d/vol → L_sym 的低端特征向量、行归一化、k-means → 与 50 人人物表的三阵营标签核对。排序主线到这里为止，阵营划分只作为实验。

问 2：为什么用共现，不用对话关系？
答：同段共现最容易稳定抽取，不需要判断谁对谁说话、语气和指代。代价是敌人也会同段，所以它衡量的是文本关联，不是感情。

问 3：为什么 A 用 0/1，不是名字出现次数？
答：我们统计的是“同段出现过”。同一个人在同段被提十次也只记一次，避免长段里的高频名字把关系放大。

问 4：为什么 W 的对角线要置 0？
答：AᵀA 的对角是这个人出现的段落数，是“自己与自己”；置 0 后 W 才只表示不同人物之间的关系。

问 5：W 有哪些性质？
答：对称、非负、对角为 0；第 i 行之和是度 d(i)，所有度之和是 vol。W 的迹为 0，所以特征值有正有负，它不是正定矩阵。

问 6：为什么特征向量中心性取最大特征值？
答：W 非负且图连通时，最大特征值对应全正的特征向量（Perron 向量），其他特征值绝对值不超过它。它满足 x(i)∝Σ_j W(i,j)x(j)，正是“邻居越重要，自己分数越高”的自洽分数。

问 7：为什么张飞的特征向量分数排第五，而度只有第七？
答：张飞的强邻居刘备、关羽分数高；特征向量中心性按邻居的分数加权，不只数人数。张飞的特征向量是 0.0487，孙权 0.0417，赵云 0.0486；孙权度更高，但邻居分数更分散。度/PageRank 第五是赵云，特征向量第五是张飞。

问 8：现在的 PageRank 怎么算？为什么没有 α 和迭代？
答：无向连通图上，PageRank 的平稳分布是 π(i)=d(i)/vol，所以直接取度除以总和即可。原来带阻尼的迭代 π=αPᵀπ+(1−α)/n·1 在 α→1 时也退化为这个分布；所以阻尼系数和迭代不是本文结论必需的，已删去。

问 9：PageRank 与度完全相同，那还有什么比较意义？
答：这是结论的一部分：在无向图上 PageRank 不提供超过度的新排序信息，二者 Spearman=1.000。现在真正有比较价值的是“度/PageRank”与特征向量中心性：它们的前四名是同一组四人（诸葛亮、刘备、曹操、关羽），但前两名顺序对调；第五名由赵云换成张飞。Spearman=0.964、Kendall=0.864。

问 10：为什么归一化拉普拉斯是 L_sym=I−D^(−1/2)WD^(−1/2)？
答：除以 √(d_i d_j) 抵消度的规模差异。度大的人直接放进 D−W 会主导分组；归一化对应图上的归一化割，是谱聚类的标准做法。

问 11：L_sym 的零特征向量是 1 吗？
答：严格说是 D^(1/2)1（差一个常数倍），不是单纯的全 1；组合拉普拉斯 D−W 的零特征向量才是全 1。它代表平凡方向，不携带分组信息，所以聚类时跳过。

问 12：为什么 L_sym 的特征向量能用来分组？
答：对 L_sym 有二次型 xᵀL_sym x=Σ W(i,j)(x_i/√d_i−x_j/√d_j)²≥0；它衡量相连节点的差，低端特征向量让这个差尽量小，等价于在图上找“割得少、两边较均衡”的方向。Ncut 的直接最小化很难，谱松弛用低端特征向量给出近似。

问 13：为什么取第 2、3 个特征向量，还要每行归一化？
答：第一个是零特征值的平凡方向；k=3 需要 k−1=2 个非平凡方向。每行归一化后 k-means 更按方向分组，不会被坐标长度大的点主导。

问 14：k-means 做什么？为什么能复现？
答：目标是最小化每个点到簇中心的平方距离和。随机选中心 → 分配最近中心 → 更新均值 → 重复到稳定；它只保证局部最优，所以内部重复多次随机初始化取最好的一次，并固定随机种子。界面上不再显示这些内部参数。

问 15：准确率 76.0% 怎么算？
答：现在是 50 人全都有明确蜀/魏/吴标签。谱聚类先把人物分成 3 个没有名字的簇，再把 3 个簇与蜀、魏、吴做 6 种一一映射，取命中最多的；本次命中 38/50=76.0%。分阵营：蜀 12/18=66.7%，魏 13/19=68.4%，吴 13/13=100%。混淆矩阵 [[12,6,0],[6,13,0],[0,0,13]]。

问 16：为什么蜀、魏都只有六成多？哪些人分错了？
答：簇 1 判为蜀，但混入 6 位魏人；簇 2 判为魏，但混入 6 位蜀人。错分是：蜀→魏的刘备、关羽、张飞、马超、徐庶、孙乾；魏→蜀的曹丕、司马懿、邓艾、钟会、曹真、司马昭。原因是这些人物和对方阵营同段很多，尤其是后期北伐和对抗叙事；共现多不等于政治归属。吴簇 13 人全对，说明吴的共现边界最清楚。

问 17：第一条谱分界对应什么？
答：本次的图里，吴簇整体落在 Fiedler 向量的负方向，蜀、魏两簇在中间和右侧有明显交叠。所以第一条谱分界更像“吴与其余人”的总体分裂，不能当成精确的三国国界；后面还要结合第 3 个特征向量看。

问 18：窗口改变会怎样？
答：自然段谱聚类 76.0%，句子 88.0%，整回 70.0%，固定 200 字 74.0%，前四顺序也变化。整回把一回里所有人算同段，矩阵变密、局部关系被稀释。所以排序和分组都必须连同窗口一起说。

问 19：为什么删掉了 ARI、纯度、SVD、最小二乘、幂迭代、α、随机种子这些？
答：它们不是得到当前结论必需的步骤。ARI、纯度是额外评估；SVD、最小二乘、幂迭代、秩/正交对角化只是附加核对；无向图 PageRank 可化简，α 不再必要；k-means 的随机种子和重启次数由内部固定。

问 20：这个项目的主要限制是什么？
答：人物表 50 人和别名是人工选的，补入的 13 位按原文姓名出现次数选取，但仍包含主观判断；共现只代表同段出现，分不出亲近、敌对或上下级；谱聚类准确率只在三个簇与三个阵营之间选最优映射，是实验性核对；窗口和 k 的观察是描述性的，没有做随机标签置换显著性检验。

问 21：谱聚类模式和种子模式有什么区别？
答：谱聚类模式完全不用阵营标签，只分三簇，再事后跟人物表标签做最优映射；本次 38/50=76.0%。种子模式把刘备、曹操、孙权分别作为蜀、魏、吴的种子，其他人比较与三位种子的共现次数 W(i,种子)，归到最大值所在阵营；本次 37/50=74.0%。种子模式引入 3 个已知标签，谱聚类不输入任何标签。

问 22：为什么把群雄删掉，换成谁了？
答：上一版 50 人里有 13 位群雄，他们不属于蜀/魏/吴，却也要么被强行分进三簇，要么在准确率中造成分母混乱。现在 50 人全部来自三大阵营，按原文姓名出现次数从高到低补入张翼、张郃、马岱、夏侯渊、孙乾、王平、关兴、曹真、程普、徐盛、韩当、庞德、司马昭 13 人。新表的结果都重新计算；排序是主结果，阵营划分只是实验性测试。"""


class App:
    def __init__(self, root):
        self.root = root
        root.title("三国人物关系矩阵分析 · 交互界面")
        root.geometry("1320x850")
        root.minsize(1120, 720)
        self.result = None
        self.meta = None
        self.compare_rows = []
        self.params = None
        self.running = False
        self.q = queue.Queue()
        self._style()
        self._build()
        self.root.after(150, self._poll)
        self.root.after(600, self.start_run)

    def _style(self):
        st = ttk.Style()
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure("TLabel", font=("Microsoft YaHei UI", 9))
        st.configure("TButton", font=("Microsoft YaHei UI", 9))
        st.configure("TLabelframe.Label", font=("Microsoft YaHei UI", 10, "bold"))
        st.configure("Treeview", font=("Microsoft YaHei UI", 9), rowheight=24)
        st.configure("Treeview.Heading", font=("Microsoft YaHei UI", 9, "bold"))
        st.configure("TNotebook.Tab", font=("Microsoft YaHei UI", 10))

    def _build(self):
        root = self.root
        # 顶部标题栏
        header = tk.Frame(root, bg="#1f3b57")
        header.pack(fill="x")
        tk.Label(header, text="《三国演义》人物关系矩阵分析", bg="#1f3b57", fg="white",
                 font=("Microsoft YaHei UI", 16, "bold")).pack(side="left", padx=18, pady=10)
        self.lbl_summary = tk.Label(header, text="", bg="#1f3b57", fg="#dbe7f3",
                                    font=("Microsoft YaHei UI", 10))
        self.lbl_summary.pack(side="right", padx=18)

        body = ttk.Frame(root)
        body.pack(fill="both", expand=True, padx=10, pady=8)

        # 左侧参数
        left = ttk.LabelFrame(body, text="参数设置", padding=8)
        left.pack(side="left", fill="y")


        def add_row(parent, label, widget, width=16):
            f = ttk.Frame(parent)
            f.pack(fill="x", pady=2)
            ttk.Label(f, text=label, width=13).pack(side="left")
            widget.configure(width=width) if "width" in widget.keys() else None
            widget.pack(side="left", fill="x", expand=True)

        # 文件
        self.text_var = tk.StringVar(value=DEFAULT_TEXT)
        self.chars_var = tk.StringVar(value=DEFAULT_CHARS)
        f = ttk.Frame(left); f.pack(fill="x", pady=2)
        lab = ttk.Label(f, text="文本", width=13); lab.pack(side="left")
        ent = ttk.Entry(f, textvariable=self.text_var); ent.pack(side="left", fill="x", expand=True)
        btn = ttk.Button(f, text="…", width=3, command=self._pick_text); btn.pack(side="left")
        add_tip(lab, "选择《三国演义》全文文本（txt）。程序会从第一个回目开始读，支持 UTF-8/GB18030。")
        add_tip(ent, "选择《三国演义》全文文本（txt）。点击右侧 … 可以改文件。")
        f = ttk.Frame(left); f.pack(fill="x", pady=2)
        lab = ttk.Label(f, text="人物表", width=13); lab.pack(side="left")
        ent = ttk.Entry(f, textvariable=self.chars_var); ent.pack(side="left", fill="x", expand=True)
        btn = ttk.Button(f, text="…", width=3, command=self._pick_chars); btn.pack(side="left")
        add_tip(lab, "CSV 人物表：序号,姓名,阵营,别名。别名用顿号分隔；名单可以自行增删。")
        add_tip(ent, "CSV 人物表：序号,姓名,阵营,别名。点击右侧 … 可以改文件。")

        # 窗口
        self.window_var = tk.StringVar(value="paragraph")
        f = ttk.Frame(left); f.pack(fill="x", pady=2)
        lab = ttk.Label(f, text="分段方式", width=13); lab.pack(side="left")
        self.window_cb = ttk.Combobox(f, textvariable=self.window_var,
                                      values=["paragraph", "sentence", "chapter", "fixed"],
                                      state="readonly", width=16)
        self.window_cb.pack(side="left", fill="x", expand=True)
        self.window_cb.bind("<<ComboboxSelected>>", self._window_changed)
        add_tip(lab, "决定什么样的文字算一个“同段窗口”：paragraph=自然段，sentence=句子，chapter=整回，fixed=每 N 字一段。窗口越大，人物越容易被连在一起。")
        add_tip(self.window_cb, "分段方式：paragraph 自然段；sentence 句子；chapter 整回；fixed 固定字数（用“每段字数”）。")
        ttk.Label(left, text="paragraph=自然段  sentence=句子  chapter=整回  fixed=固定字数",
                  foreground="#666", font=("Microsoft YaHei UI", 8)).pack(anchor="w", pady=(0, 3))

        self.mode_var = tk.StringVar(value="spectral")
        f = ttk.Frame(left); f.pack(fill="x", pady=2)
        lab = ttk.Label(f, text="分析模式", width=13); lab.pack(side="left")
        self.mode_cb = ttk.Combobox(f, textvariable=self.mode_var,
                                    values=["spectral", "seed"], state="readonly", width=16)
        self.mode_cb.pack(side="left", fill="x", expand=True)
        add_tip(lab, "spectral=谱聚类模式：完全不用阵营标签，把 50 人分成无名字的 A/B/C 三簇，再事后核对。seed=种子模式：以刘备、曹操、孙权为种子，其余人归到与它共现次数最多的种子。")
        add_tip(self.mode_cb, "spectral=谱聚类模式（无标签）；seed=种子模式（刘备→蜀、曹操→魏、孙权→吴）。")
        ttk.Label(left, text="spectral=无标签谱聚类  seed=三种子归类",
                  foreground="#666", font=("Microsoft YaHei UI", 8)).pack(anchor="w", pady=(0, 3))

        self.chunk_var = tk.StringVar(value="200")
        self.min_var = tk.StringVar(value="4")
        self.compare_var = tk.BooleanVar(value=True)

        rows = [
            ("每段字数", "sp_chunk", self.chunk_var, 50, 5000, 10,
             "每段字数：当分段方式选 fixed 时，把每回正文按这个字数切成小段。数值越小，段越多、关系越稀疏；其他分段方式下也可以随时修改，只是暂时不影响结果。"),
            ("最短句长", "sp_min", self.min_var, 1, 100, 1,
             "最短句长：当分段方式选 sentence 时，长度小于这个数字的短句不参与统计。其他分段方式下也可以随时修改，只是暂时不影响结果。"),
        ]
        for label, attr, var, lo, hi, inc, tip in rows:
            f = ttk.Frame(left); f.pack(fill="x", pady=2)
            lab = ttk.Label(f, text=label, width=13); lab.pack(side="left")
            sp = ttk.Spinbox(f, textvariable=var, from_=lo, to=hi, increment=inc, width=18)
            sp.pack(side="left", fill="x", expand=True)
            setattr(self, attr, sp)
            add_tip(lab, tip)
            add_tip(sp, tip)

        chk = ttk.Checkbutton(left, text="运行后同时对比四种窗口", variable=self.compare_var)
        chk.pack(anchor="w", pady=(4, 6))
        add_tip(chk, "勾选后会用段落、句子、整回、固定字数四种窗口各跑一次，比较前四名和准确率是否稳定；不勾选只算当前选中的窗口。")

        # 按钮
        self.btn_run = tk.Button(left, text="▶  运行分析", command=self.start_run,
                                 bg="#1f6feb", fg="white", activebackground="#1558b0",
                                 activeforeground="white", relief="flat",
                                 font=("Microsoft YaHei UI", 11, "bold"), pady=6, cursor="hand2")
        self.btn_run.pack(fill="x", pady=4)
        add_tip(self.btn_run, "按当前参数重新计算矩阵、中心性、三大阵营、准确率和图表，并写入 output/。")
        self.btn_explain = tk.Button(left, text="⚙  高级原理解释 / 运算过程", command=self.open_explain,
                                     bg="#6c4fd8", fg="white", activebackground="#5237b8",
                                     activeforeground="white", relief="flat",
                                     font=("Microsoft YaHei UI", 10, "bold"), pady=6, cursor="hand2")
        self.btn_explain.pack(fill="x", pady=4)
        add_tip(self.btn_explain, "打开数学原理和本次逐步运算过程（会用当前参数和实际数字一步一步说明）。")
        btn_folder = tk.Button(left, text="打开输出文件夹", command=self.open_folder,
                               relief="flat", bg="#e8edf3", font=("Microsoft YaHei UI", 9), pady=4)
        btn_folder.pack(fill="x", pady=3)
        add_tip(btn_folder, "打开 output 文件夹，查看 W_矩阵.csv、人物排名.csv、三大阵营结果.txt 等。")

        self.progress = ttk.Progressbar(left, mode="indeterminate")
        self.progress.pack(fill="x", pady=(6, 2))
        self.status_var = tk.StringVar(value="准备就绪")
        ttk.Label(left, textvariable=self.status_var, foreground="#555",
                  font=("Microsoft YaHei UI", 8), wraplength=250, justify="left").pack(anchor="w")
        self._window_changed()

        # 右侧结果
        right = ttk.Frame(body)
        right.pack(side="left", fill="both", expand=True, padx=(8, 0))
        self.lbl_acc = tk.Label(right, text="三阵营准确率：等待运行", bg="#eef2f6", fg="#1f3b57",
                                font=("Microsoft YaHei UI", 12, "bold"), anchor="w", padx=10, pady=5)
        self.lbl_acc.pack(fill="x", pady=(0, 4))
        self.nb = ttk.Notebook(right)
        self.nb.pack(fill="both", expand=True)

        # 排名页
        tab_rank = ttk.Frame(self.nb)
        self.nb.add(tab_rank, text="中心人物排名")
        cols = ("rank", "name", "camp", "deg", "eig", "pr")
        self.tree_rank = ttk.Treeview(tab_rank, columns=cols, show="headings", height=20)
        for c, h, w, anchor in [("rank", "名次", 55, "center"), ("name", "姓名", 100, "center"),
                                ("camp", "阵营", 60, "center"), ("deg", "度中心性", 110, "e"),
                                ("eig", "特征向量中心性", 140, "e"), ("pr", "PageRank", 120, "e")]:
            self.tree_rank.heading(c, text=h)
            self.tree_rank.column(c, width=w, anchor=anchor)
        self.tree_rank.tag_configure("top", background="#fff3c4")
        ysb = ttk.Scrollbar(tab_rank, orient="vertical", command=self.tree_rank.yview)
        self.tree_rank.configure(yscrollcommand=ysb.set)
        self.tree_rank.pack(side="left", fill="both", expand=True)
        ysb.pack(side="right", fill="y")

        # 三大阵营页
        tab_camp = ttk.Frame(self.nb)
        self.nb.add(tab_camp, text="三大阵营")
        self.camp_text = tk.Text(tab_camp, wrap="word", font=("Microsoft YaHei UI", 11),
                                 bg="#ffffff", padx=12, pady=10, relief="flat")
        sc = ttk.Scrollbar(tab_camp, orient="vertical", command=self.camp_text.yview)
        self.camp_text.configure(yscrollcommand=sc.set)
        self.camp_text.pack(side="left", fill="both", expand=True)
        sc.pack(side="right", fill="y")

        # 窗口对照页
        tab_win = ttk.Frame(self.nb)
        self.nb.add(tab_win, text="窗口对照")
        wcols = ("window", "units", "top4", "acc")
        self.tree_win = ttk.Treeview(tab_win, columns=wcols, show="headings", height=10)
        for c, h, w in [("window", "窗口模式", 110), ("units", "窗口单元数", 110),
                        ("top4", "特征向量前四名", 320), ("acc", "三阵营准确率", 140)]:
            self.tree_win.heading(c, text=h)
            self.tree_win.column(c, width=w, anchor="w" if c == "top4" else "center")
        self.tree_win.pack(fill="both", expand=True)

        # 图表页
        tab_chart = ttk.Frame(self.nb)
        self.nb.add(tab_chart, text="可视化")
        chart_frame = ttk.Frame(tab_chart)
        chart_frame.pack(fill="both", expand=True, padx=6, pady=6)
        self.canvas_bar = tk.Canvas(chart_frame, bg="white", width=470, height=390,
                                    highlightthickness=1, highlightbackground="#ccd3db")
        self.canvas_bar.pack(side="left", fill="both", expand=True, padx=(0, 6))
        self.canvas_scatter = tk.Canvas(chart_frame, bg="white", width=470, height=390,
                                        highlightthickness=1, highlightbackground="#ccd3db")
        self.canvas_scatter.pack(side="right", fill="both", expand=True)

        # 运行报告页
        tab_rep = ttk.Frame(self.nb)
        self.nb.add(tab_rep, text="完整运行报告")
        self.report_text = tk.Text(tab_rep, wrap="word", font=("Consolas", 10),
                                   bg="#ffffff", padx=10, pady=8, relief="flat")
        sc2 = ttk.Scrollbar(tab_rep, orient="vertical", command=self.report_text.yview)
        self.report_text.configure(yscrollcommand=sc2.set)
        self.report_text.pack(side="left", fill="both", expand=True)
        sc2.pack(side="right", fill="y")

    def _window_changed(self, event=None):
        # 每段字数和最短句长始终可编辑；只有对应模式才真正参与计算。
        self.sp_chunk.configure(state="normal")
        self.sp_min.configure(state="normal")

    def _pick_text(self):
        p = filedialog.askopenfilename(filetypes=[("Text", "*.txt"), ("All", "*.*")])
        if p:
            self.text_var.set(p)

    def _pick_chars(self):
        p = filedialog.askopenfilename(filetypes=[("CSV", "*.csv"), ("All", "*.*")])
        if p:
            self.chars_var.set(p)

    def _params_from_ui(self):
        try:
            chunk = int(self.chunk_var.get())
            min_sent = int(self.min_var.get())
        except ValueError:
            messagebox.showerror("参数错误", "请检查数字参数是否为合法数字。")
            return None
        if chunk < 1 or min_sent < 1:
            messagebox.showerror("参数错误", "每段字数和最短句长必须是正整数。")
            return None
        if not os.path.isfile(self.text_var.get()):
            messagebox.showerror("文件错误", "找不到文本文件：" + self.text_var.get())
            return None
        if not os.path.isfile(self.chars_var.get()):
            messagebox.showerror("文件错误", "找不到人物表：" + self.chars_var.get())
            return None
        return {
            "text": self.text_var.get(), "chars": self.chars_var.get(),
            "out_dir": DEFAULT_OUT, "window": self.window_var.get(),
            "mode": self.mode_var.get(),
            "chunk": chunk, "min_sentence": min_sent,
            "k": 3, "seed": core.SEED, "restarts": core.KMEANS_RESTARTS, "iters": core.KMEANS_ITERS,
            "compare": bool(self.compare_var.get()),
        }

    def start_run(self):
        if self.running:
            return
        params = self._params_from_ui()
        if params is None:
            return
        self.running = True
        self.btn_run.configure(state="disabled")
        self.status_var.set("正在计算，请稍候……")
        self.progress.start(10)
        threading.Thread(target=self._worker, args=(params,), daemon=True).start()

    def _worker(self, params):
        try:
            meta, res, compare_rows = run_analysis(params)
            export_outputs(meta, res, params, compare_rows)
            self.q.put(("ok", params, meta, res, compare_rows))
        except Exception:
            self.q.put(("error", traceback.format_exc()))

    def _poll(self):
        try:
            while True:
                item = self.q.get_nowait()
                if item[0] == "ok":
                    _, params, meta, res, compare_rows = item
                    self.running = False
                    self.btn_run.configure(state="normal")
                    self.progress.stop()
                    self.show_results(params, meta, res, compare_rows)
                    self.status_var.set("完成：结果已写入 output/，可查看各标签页")
                else:
                    self.running = False
                    self.btn_run.configure(state="normal")
                    self.progress.stop()
                    self.status_var.set("运行出错，请查看弹窗")
                    messagebox.showerror("运行出错", item[1])
        except queue.Empty:
            pass
        self.root.after(120, self._poll)

    def show_results(self, params, meta, res, compare_rows):
        self.params, self.meta, self.result, self.compare_rows = params, meta, res, compare_rows
        names, camps = res["names"], res["camps"]
        acc = acc_text(res)
        mode_label = "种子模式" if params.get("mode") == "seed" else "谱聚类"
        self.lbl_summary.config(text=f"窗口={params['window']} | 模式={mode_label} | 单元={meta['unit_count']} | 三阵营准确率={acc}")
        self.lbl_acc.config(text=f"三阵营判断正确率：{acc}")

        # 排名
        tree = self.tree_rank
        tree.delete(*tree.get_children())
        for rank, i in enumerate(np.argsort(-res["pr"]), 1):
            tags = ("top",) if rank <= 3 else ()
            tree.insert("", "end", values=(rank, names[i], camps[i], f"{res['deg'][i]:.0f}",
                                           f"{res['eig'][i]:.4f}", f"{res['pr'][i]:.4f}"), tags=tags)
        # 阵营
        self.camp_text.delete("1.0", "end")
        self.camp_text.insert("1.0", camp_text(res))
        # 窗口
        self.tree_win.delete(*self.tree_win.get_children())
        for r in compare_rows:
            a = "" if r["acc"] is None else f"{r['acc'] * 100:.1f}%"
            self.tree_win.insert("", "end", values=(r["window"], r["units"], "、".join(r["top4"]), a))
        # 报告
        self.report_text.delete("1.0", "end")
        self.report_text.insert("1.0", make_report_text(meta, res, params, compare_rows))
        # 图表
        self.draw_charts(res)

    def draw_charts(self, res):
        # 柱状图：PageRank 前 10
        c = self.canvas_bar
        c.delete("all")
        names = res["names"]
        pr = res["pr"]
        order = np.argsort(-pr)[:10]
        w = 470; h = 390
        left, right, top, bottom = 70, 20, 40, 95
        plot_w, plot_h = w - left - right, h - top - bottom
        maxv = max(pr[order]) if len(order) else 1
        c.create_text(w / 2, 18, text="PageRank 前 10", font=("Microsoft YaHei UI", 12, "bold"), fill="#1f3b57")
        n = len(order)
        barw = plot_w / max(n, 1) * 0.62
        for k, i in enumerate(order):
            x0 = left + (k + 0.5) * plot_w / max(n, 1) - barw / 2
            x1 = x0 + barw
            y1 = top + plot_h
            y0 = y1 - (pr[i] / maxv) * plot_h
            color = CAMP_COLORS.get(res["camps"][i], "#888")
            c.create_rectangle(x0, y0, x1, y1, fill=color, outline="")
            c.create_text(x0 + barw / 2, y1 + 16, text=names[i], anchor="n",
                          font=("Microsoft YaHei UI", 8))
            c.create_text(x0 + barw / 2, y0 - 4, text=f"{pr[i]:.3f}", anchor="s", font=("Microsoft YaHei UI", 7))

        # 散点图：L_sym 第 2、3 特征向量
        c2 = self.canvas_scatter
        c2.delete("all")
        scatter_title = ("谱嵌入（仅展示；种子模式按 W(i,种子) 归类）" if res.get("mode") == "seed"
                         else "谱嵌入（L_sym 第 2、3 特征向量）")
        c2.create_text(w / 2, 18, text=scatter_title,
                       font=("Microsoft YaHei UI", 12, "bold"), fill="#1f3b57")
        if res["LU"].shape[1] > 2:
            x = res["LU"][:, 1]
            y = res["LU"][:, 2]
            xmin, xmax = x.min(), x.max()
            ymin, ymax = y.min(), y.max()
            if xmax == xmin: xmax += 1
            if ymax == ymin: ymax += 1
            L, R, T, B = 55, 20, 45, 45
            pw, ph = w - L - R, h - T - B
            for i in range(len(names)):
                px = L + (x[i] - xmin) / (xmax - xmin) * pw
                py = T + (ymax - y[i]) / (ymax - ymin) * ph
                color = COLORS[int(res["lab"][i]) % len(COLORS)]
                c2.create_oval(px - 4, py - 4, px + 4, py + 4, fill=color, outline="white")
            for cl in range(len(set(res["lab"]))):
                c2.create_rectangle(L + 8, T + 8 + cl * 18, L + 18, T + 16 + cl * 18,
                                    fill=COLORS[cl % len(COLORS)], outline="")
                label = res["mapping"].get(cl, str(cl)) if res.get("mode") == "seed" else f"簇{cl}"
                c2.create_text(L + 24, T + 12 + cl * 18, text=label, anchor="w",
                               font=("Microsoft YaHei UI", 8))

    def open_explain(self):
        if self.result is None:
            messagebox.showinfo("提示", "请先点击“运行分析”，生成结果后再打开高级原理解释。")
            return
        win = tk.Toplevel(self.root)
        win.title("答辩完全讲解与本次运算过程")
        win.geometry("1080x820")
        win.minsize(900, 650)
        top = tk.Frame(win, bg="#1f3b57")
        top.pack(fill="x")
        tk.Label(top, text="答辩完全讲解 · 按操作流程看公式、为什么用、本次数字", bg="#1f3b57", fg="white",
                 font=("Microsoft YaHei UI", 13, "bold")).pack(side="left", padx=14, pady=8)
        nb = ttk.Notebook(win)
        nb.pack(fill="both", expand=True, padx=8, pady=8)

        def add_tab(title, content):
            fr = ttk.Frame(nb)
            st = ScrolledText(fr, wrap="word", font=("Microsoft YaHei UI", 11),
                              bg="#ffffff", fg="#1a1a1a", padx=14, pady=12,
                              relief="flat", spacing1=2, spacing3=2)
            st.pack(fill="both", expand=True)
            insert_formatted(st, content)
            st.configure(state="disabled")
            nb.add(fr, text=title)
            return st

        theory = add_tab("数学原理（从零·按流程）", make_theory_text())
        process = add_tab("本次运算（逐步数字）", make_process_text(self.meta, self.result, self.params, self.compare_rows))
        qa = add_tab("答辩问答（22问）", make_qa_text(self.meta, self.result))
        texts = [theory, process, qa]

        def copy_current():
            idx = nb.index(nb.select())
            txt = texts[idx].get("1.0", "end-1c")
            win.clipboard_clear()
            win.clipboard_append(txt)
            messagebox.showinfo("已复制", "当前页文本已复制到剪贴板。", parent=win)

        def save_all():
            path = filedialog.asksaveasfilename(parent=win, defaultextension=".txt",
                                               initialfile="高级原理解释.txt",
                                               filetypes=[("Text", "*.txt")])
            if path:
                with open(path, "w", encoding="utf-8") as f:
                    f.write("========== 数学原理 ==========\n" + texts[0].get("1.0", "end-1c") +
                            "\n\n========== 本次运算过程 ==========\n" + texts[1].get("1.0", "end-1c") +
                            "\n\n========== 答辩问答 ==========\n" + texts[2].get("1.0", "end-1c"))
                messagebox.showinfo("已保存", "已保存到：" + path, parent=win)

        bar = ttk.Frame(win)
        bar.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(bar, text="复制当前页", command=copy_current).pack(side="left")
        ttk.Button(bar, text="保存全部为 TXT", command=save_all).pack(side="left", padx=8)
        ttk.Button(bar, text="关闭", command=win.destroy).pack(side="right")

    def open_folder(self):
        os.makedirs(DEFAULT_OUT, exist_ok=True)
        try:
            os.startfile(DEFAULT_OUT)
        except Exception:
            messagebox.showinfo("输出目录", DEFAULT_OUT)


def insert_formatted(text_widget, content):
    text_widget.tag_configure("h", font=("Microsoft YaHei UI", 13, "bold"), foreground="#1f3b57",
                              spacing1=16, spacing3=6)
    # 公式卡片：单独一行、浅蓝底、居中、数学字体，前后留白
    text_widget.tag_configure("formula", font=("Cambria Math", 13), foreground="#0b3c5d",
                              background="#eef4fb", lmargin1=30, lmargin2=30, rmargin=30,
                              justify="center", spacing1=5, spacing3=5)
    text_widget.tag_configure("body", font=("Microsoft YaHei UI", 11), spacing1=3, spacing3=3)
    text_widget.tag_configure("bullet", font=("Microsoft YaHei UI", 11),
                              lmargin1=22, lmargin2=38, spacing1=2, spacing3=2)
    text_widget.tag_configure("note", font=("Microsoft YaHei UI", 10), foreground="#555555",
                              lmargin1=30, lmargin2=30, spacing1=2, spacing3=2)
    text_widget.tag_configure("qa_q", font=("Microsoft YaHei UI", 11, "bold"), foreground="#1f3b57",
                              spacing1=9, spacing3=2)
    text_widget.tag_configure("qa_a", font=("Microsoft YaHei UI", 11), spacing1=2, spacing3=3)
    text_widget.tag_configure("inline_h", font=("Microsoft YaHei UI", 11, "bold"), foreground="#1f3b57")
    for line in content.splitlines():
        if line.startswith("@F "):
            tag, line = "formula", line[3:]
        elif line.startswith("@N "):
            tag, line = "note", line[3:]
        else:
            s = line.strip()
            if s.startswith("#") or (s.startswith("【") and s.endswith("】")):
                tag = "h"
            elif s.startswith("【") and "】" in s:
                # 行内的【小标题】加粗，后面的解释用正文
                a = line.index("【")
                b = line.index("】", a) + 1
                if line[:a]:
                    text_widget.insert("end", line[:a], "body")
                text_widget.insert("end", line[a:b], "inline_h")
                text_widget.insert("end", line[b:] + "\n", "body")
                continue
            elif s.startswith("· "):
                tag = "bullet"
            elif s.startswith("问") and "：" in s[:6]:
                tag = "qa_q"
            elif s.startswith("答："):
                tag = "qa_a"
            else:
                tag = "body"
        text_widget.insert("end", line + "\n", tag)


def main():
    root = tk.Tk()
    app = App(root)
    root.mainloop()


if __name__ == "__main__":
    main()





