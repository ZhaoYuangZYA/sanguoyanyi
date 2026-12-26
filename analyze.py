# -*- coding: utf-8 -*-
"""
《三国演义》人物关系矩阵分析（简化主算法版）
=========================================
主算法只用：
  ① 窗口 0/1 指示矩阵 A；② W = AᵀA 和度 d = W·1；
  ③ 特征向量中心性 Wx = λx；④ 无向图 PageRank：π(i)=d(i)/vol；
  ⑤ 归一化拉普拉斯 L_sym 的低端谱 + 行归一化 + k-means；⑥ 三阵营最优匹配准确率。

用法：
    python analyze.py
    python analyze.py --window sentence --k 3
    python analyze.py --window fixed --chunk 200
    python analyze.py --window chapter

所有参数也可以直接修改下面的“参数区”，改完重新运行即可。
"""
import argparse
import csv
import itertools
import os
import re
import sys

import numpy as np

BASE = os.path.dirname(os.path.abspath(__file__))

# ============================ 参数区（可修改） ============================
TEXT_PATH = os.path.join(BASE, "data", "三国演义_原始.txt")
CHAR_PATH = os.path.join(BASE, "人物表.csv")
OUT_DIR = os.path.join(BASE, "output")
CLEAN_PATH = os.path.join(BASE, "data", "三国演义_正文.txt")

# 分段方式：paragraph（自然段）/ sentence（句）/ chapter（整回）/ fixed（固定字数）
WINDOW_MODE = "paragraph"
CHUNK_CHARS = 200          # WINDOW_MODE="fixed" 时每段保留的字符数
MIN_SENTENCE_CHARS = 4     # 句子太短不参与统计

N_CLUSTERS = 3             # 谱聚类的簇数：三大阵营取 3
KMEANS_RESTARTS = 50
KMEANS_ITERS = 200
SEED = 0
MODE = "spectral"          # spectral=无标签谱聚类；seed=三种子归类
SEED_CHARS = {"蜀": "刘备", "魏": "曹操", "吴": "孙权"}

TOP_N = 50                 # 报告里展示前多少名（50=全部人物）
EVAL_CAMPS = ("蜀", "魏", "吴")   # 三大阵营准确率只评估这三类
COMPARE_WINDOWS = True     # 是否自动跑段落/句子/整回/固定字数窗口的对照
# 说明：对无向连通图，PageRank 的平稳分布正比于度，即 π(i)=d(i)/vol，
# 所以主算法直接用度归一化，不再使用阻尼系数、P 矩阵和迭代。
# ========================================================================


def parse_args():
    p = argparse.ArgumentParser(description="三国人物关系矩阵分析")
    p.add_argument("--text", default=None, help="原始全文 txt 路径")
    p.add_argument("--chars", default=None, help="人物表 csv 路径")
    p.add_argument("--out", default=None, help="输出目录")
    p.add_argument("--window", choices=["paragraph", "sentence", "chapter", "fixed"],
                   default=None, help="分段方式")
    p.add_argument("--chunk", type=int, default=None, help="fixed 窗口的字符数")
    p.add_argument("--k", type=int, default=None, help="谱聚类簇数")
    p.add_argument("--mode", choices=["spectral", "seed"], default=None,
                   help="spectral=无标签谱聚类；seed=以刘备/曹操/孙权为种子的归类")
    return p.parse_args()


# ============================ 读文本与清洗 ============================
CHAPTER_RE = re.compile(r"^第[一二三四五六七八九十百零]+回(?:\s|$|：|:|第)")


def read_decoded(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("无法解码文件：" + path)


def clean_lines(text):
    """只保留正文：从第一个回目开始，去掉标题/作者/广告/网址/空行。"""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    # 找到第一个回目，丢掉它前面的书名、作者、目录等
    start = 0
    for i, l in enumerate(lines):
        if CHAPTER_RE.match(l.strip()):
            start = i
            break
    lines = lines[start:]

    junk_start = re.compile(
        r"^(?:《?三国演义》?.*|三国演义.*|作者[:：].*|目录|版权.*|本书由.*|"
        r"更多.*|下载.*|www\..*|https?://.*)$"
    )
    junk_any = re.compile(r"^(?:www\.|https?://|更多精彩|免费阅读|本书由|"
                          r"版权归|下载地址|书籍下载)")
    out, dropped = [], 0
    for raw in lines:
        s = raw.strip()
        if not s:
            continue
        if not CHAPTER_RE.match(s):
            if junk_start.match(s) or junk_any.match(s):
                dropped += 1
                continue
            # 只有标点/空白/符号的行也丢掉
            if re.fullmatch(r"[^0-9A-Za-z\u4e00-\u9fff]+", s):
                dropped += 1
                continue
        out.append(s)
    return out, dropped


def split_chapters(lines):
    chapters, cur = [], None
    for s in lines:
        if CHAPTER_RE.match(s):
            cur = {"title": s, "paras": []}
            chapters.append(cur)
        else:
            if cur is None:
                cur = {"title": "（卷首）", "paras": []}
                chapters.append(cur)
            cur["paras"].append(s)
    return chapters


def make_units(chapters, mode, chunk_chars, min_sentence):
    units = []
    if mode == "paragraph":
        for ch in chapters:
            units.extend(ch["paras"])
    elif mode == "sentence":
        for ch in chapters:
            for p in ch["paras"]:
                for s in re.split(r"[。！？!?；;]", p):
                    s = s.strip()
                    if len(s) >= min_sentence:
                        units.append(s)
    elif mode == "chapter":
        for ch in chapters:
            text = "\n".join(ch["paras"]).strip()
            if text:
                units.append(text)
    elif mode == "fixed":
        for ch in chapters:
            text = "".join(ch["paras"])
            if chunk_chars <= 0:
                if text:
                    units.append(text)
            else:
                for i in range(0, len(text), chunk_chars):
                    if text[i:i + chunk_chars].strip():
                        units.append(text[i:i + chunk_chars])
    else:
        raise ValueError("未知窗口模式：" + mode)
    return units


# ============================ 人物表与矩阵 ============================
def load_chars(path):
    chars = []
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            name = (row.get("姓名") or "").strip()
            camp = (row.get("阵营") or "").strip()
            al = (row.get("别名") or "").strip()
            aliases = [a.strip() for a in re.split(r"[、,，;；/]", al) if a.strip()]
            if name and name not in aliases:
                aliases.insert(0, name)
            if name:
                chars.append({"name": name, "camp": camp, "aliases": aliases})
    return chars


def build_matrix(units, chars):
    """A[u, i]=1 当且仅当人物 i 在窗口 u 中出现；W = A^T A，对角线置 0。"""
    n = len(chars)
    A = np.zeros((len(units), n), dtype=np.int32)
    for ui, u in enumerate(units):
        for i, ch in enumerate(chars):
            if any(a in u for a in ch["aliases"]):
                A[ui, i] = 1
    W = (A.T @ A).astype(float)
    np.fill_diagonal(W, 0.0)
    return W, A


# ============================ Q1：中心性 ============================
def rankdata(a):
    a = np.asarray(a, float)
    order = np.argsort(a)
    ranks = np.empty(len(a))
    i = 0
    while i < len(a):
        j = i
        while j + 1 < len(a) and a[order[j + 1]] == a[order[i]]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2.0 + 1
        i = j + 1
    return ranks


def spearman(a, b):
    ra, rb = rankdata(a), rankdata(b)
    if ra.std() == 0 or rb.std() == 0:
        return float("nan")
    return float(np.corrcoef(ra, rb)[0, 1])


def kendall_tau_b(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    n = len(a)
    c = d = ta = tb = 0
    for i in range(n):
        for j in range(i + 1, n):
            da = np.sign(a[i] - a[j])
            db = np.sign(b[i] - b[j])
            if da == 0 and db == 0:
                continue
            if da == 0:
                ta += 1
            elif db == 0:
                tb += 1
            elif da * db > 0:
                c += 1
            else:
                d += 1
    denom = np.sqrt((c + d + ta) * (c + d + tb))
    return (c - d) / denom if denom else float("nan")


def centrality(W):
    """度中心性、特征向量中心性和无向图 PageRank。

    无向连通图上，PageRank 的平稳分布正比于度：π(i)=d(i)/vol。
    因此这里不需要阻尼系数、转移矩阵或迭代，直接取度归一化即可；
    它的排序与度中心性完全相同（度是总次数，PageRank 是它除以 vol）。
    """
    deg = W.sum(axis=1)
    vol = deg.sum()
    vals, vecs = np.linalg.eigh(W)
    order = np.argsort(-vals)
    vals, vecs = vals[order], vecs[:, order]
    perron = vecs[:, 0].copy()
    if perron.sum() < 0:
        perron = -perron
    perron = perron / perron.sum()
    pr = deg / vol if vol > 0 else np.full(len(deg), 1.0 / len(deg))
    return deg, perron, pr, vals


def power_convergence(W, vals, perron):
    n = W.shape[0]
    u = perron / np.linalg.norm(perron)
    v = np.ones(n) / np.sqrt(n)
    errs = []
    for _ in range(100):
        v2 = W @ v
        nrm = np.linalg.norm(v2)
        if nrm == 0:
            break
        v2 = v2 / nrm
        errs.append(float(np.linalg.norm(v2 - u * (u @ v2))))
        v = v2
    if len(vals) > 1:
        rho2 = np.sort(np.abs(vals))[-2] / np.abs(vals[0])
    else:
        rho2 = float("nan")
    obs = [errs[i + 1] / errs[i] for i in range(5, min(25, len(errs) - 1))
           if errs[i] > 1e-15]
    return rho2, float(np.median(obs)) if obs else float("nan")


# ============================ Q2：谱聚类与准确率 ============================
def kmeans(X, k, restarts, iters, seed):
    rng = np.random.default_rng(seed)
    best = None
    for _ in range(restarts):
        centers = X[rng.choice(len(X), k, replace=False)].copy()
        for _ in range(iters):
            d2 = ((X[:, None, :] - centers[None, :, :]) ** 2).sum(2)
            lab = d2.argmin(1)
            new = np.array([X[lab == j].mean(0) if np.any(lab == j) else centers[j]
                            for j in range(k)])
            if np.allclose(new, centers):
                break
            centers = new
        inertia = float(d2[np.arange(len(X)), lab].sum())
        if best is None or inertia < best[0]:
            best = (inertia, lab)
    return best[1]


def ari(a, b):
    from collections import Counter
    n = len(a)
    cont = Counter(zip(a, b))

    def c2(x):
        return x * (x - 1) / 2.0

    s = sum(c2(v) for v in cont.values())
    sa = sum(c2(v) for v in Counter(a).values())
    sb = sum(c2(v) for v in Counter(b).values())
    exp = sa * sb / c2(n)
    mx = (sa + sb) / 2.0
    return (s - exp) / (mx - exp) if mx != exp else 0.0


def purity(true_camps, cluster_labels):
    from collections import Counter
    total = 0
    for c in set(cluster_labels):
        sub = [t for t, l in zip(true_camps, cluster_labels) if l == c]
        total += max(Counter(sub).values())
    return total / len(true_camps)


def spectral_cluster(W, k, restarts, iters, seed):
    n = W.shape[0]
    deg = W.sum(1)
    Dm = np.diag(1.0 / np.sqrt(np.maximum(deg, 1e-12)))
    Lsym = np.eye(n) - Dm @ W @ Dm
    lv, LU = np.linalg.eigh(Lsym)
    U = LU[:, 1:k + 1]
    Un = U / np.maximum(np.linalg.norm(U, axis=1, keepdims=True), 1e-12)
    lab = kmeans(Un, k, restarts, iters, seed)
    return lab, lv, LU


def three_camp_accuracy(cluster_labels, chars, k):
    """把 k 个簇与蜀/魏/吴做最优一对一匹配，只统计三类标签人物。"""
    idx = [i for i, ch in enumerate(chars) if ch["camp"] in EVAL_CAMPS]
    if k != 3:
        return None, None, None
    best = (-1, None)
    for perm in itertools.permutations(EVAL_CAMPS):
        mapping = {c: perm[c] for c in range(3)}
        hit = sum(1 for i in idx
                  if mapping[int(cluster_labels[i])] == chars[i]["camp"])
        if hit > best[0]:
            best = (hit, mapping)
    hit, mapping = best
    conf = np.zeros((3, 3), dtype=int)
    for i in idx:
        conf[EVAL_CAMPS.index(chars[i]["camp"])][
            EVAL_CAMPS.index(mapping[int(cluster_labels[i])])] += 1
    return hit / len(idx), mapping, conf


# ============================ 报告 ============================
def seed_assign(W, chars, seeds=None):
    """种子模式：刘备/曹操/孙权分别作为蜀/魏/吴的种子。

    对除种子以外的人，比较他与三位种子的共现次数 W(i, seed)，
    把它归到共现最多的那位种子所在阵营；种子自己固定在本阵营。
    不使用谱聚类、k-means 或阵营标签。
    """
    if seeds is None:
        seeds = SEED_CHARS
    names = [c["name"] for c in chars]
    camps = [c["camp"] for c in chars]
    missing = [s for s in seeds.values() if s not in names]
    if missing:
        raise ValueError("种子人物不在人物表中：" + "、".join(missing))
    seed_idx = [names.index(seeds[c]) for c in EVAL_CAMPS]
    seed_person = {seeds[c]: i for i, c in enumerate(EVAL_CAMPS)}
    n = len(names)
    pred = np.zeros(n, dtype=int)
    for i, nm in enumerate(names):
        if nm in seed_person:
            pred[i] = seed_person[nm]
        else:
            scores = [W[i, seed_idx[j]] for j in range(3)]
            pred[i] = int(np.argmax(scores))
    conf = np.zeros((3, 3), dtype=int)
    for i, true_c in enumerate(camps):
        conf[EVAL_CAMPS.index(true_c), int(pred[i])] += 1
    acc = float(np.mean([camps[i] == EVAL_CAMPS[int(pred[i])] for i in range(n)]))
    return pred, acc, {i: EVAL_CAMPS[i] for i in range(3)}, conf


def analyze_matrix(W, chars, k=None, seed=None, mode="spectral"):
    """返回主结果：中心性排名、谱聚类/种子归类，以及阵营准确率。"""
    if k is None:
        k = N_CLUSTERS
    if seed is None:
        seed = SEED
    names = [c["name"] for c in chars]
    camps = [c["camp"] for c in chars]
    lab, lv, LU = spectral_cluster(W, k, KMEANS_RESTARTS, KMEANS_ITERS, seed)
    deg, perron, pr, vals = centrality(W)
    if mode == "seed":
        lab, acc, mapping, conf = seed_assign(W, chars)
    else:
        acc, mapping, conf = three_camp_accuracy(lab, chars, k)
    return {
        "names": names, "camps": camps, "deg": deg, "eig": perron, "pr": pr,
        "vals": vals, "lab": lab, "lv": lv, "LU": LU,
        "acc": acc, "mapping": mapping, "conf": conf, "mode": mode,
    }


def main():
    args = parse_args()
    text_path = args.text or TEXT_PATH
    char_path = args.chars or CHAR_PATH
    out_dir = args.out or OUT_DIR
    window = args.window or WINDOW_MODE
    chunk_chars = args.chunk if args.chunk is not None else CHUNK_CHARS
    k = args.k if args.k is not None else N_CLUSTERS
    seed = SEED
    mode = args.mode or MODE
    os.makedirs(out_dir, exist_ok=True)

    # ---- 读入并清洗 ----
    raw = read_decoded(text_path)
    lines, dropped = clean_lines(raw)
    chapters = split_chapters(lines)
    clean_path = os.path.join(out_dir, "三国演义_正文.txt")
    with open(clean_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    chars = load_chars(char_path)

    print(f"人物 {len(chars)} 位；回目 {len(chapters)} 章；清洗后行数 {len(lines)}；丢弃 {dropped} 行")

    # ---- 构建矩阵 ----
    units = make_units(chapters, window, chunk_chars, MIN_SENTENCE_CHARS)
    W, A = build_matrix(units, chars)
    deg = W.sum(1)
    vol = deg.sum()
    edges = int((W > 0).sum() // 2)
    print(f"窗口={window}" + (f"({chunk_chars}字)" if window == "fixed" else ""),
          f"单元={len(units)} 边={edges} 体积={vol:.0f}")

    # 写矩阵
    with open(os.path.join(out_dir, "W_矩阵.csv"), "w", encoding="utf-8-sig", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["人物"] + [c["name"] for c in chars])
        for i, ch in enumerate(chars):
            wr.writerow([ch["name"]] + [int(x) for x in W[i]])

    # ---- Q1 / Q2 ----
    res = analyze_matrix(W, chars, k, seed, mode)
    names = res["names"]
    camps = res["camps"]

    # 排名表
    with open(os.path.join(out_dir, "人物排名.csv"), "w", encoding="utf-8-sig", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["名次", "姓名", "阵营", "度中心性", "特征向量中心性", "PageRank"])
        order = np.argsort(-res["pr"])
        for rank, i in enumerate(order, 1):
            wr.writerow([rank, names[i], camps[i], f"{res['deg'][i]:.0f}",
                         f"{res['eig'][i]:.5f}", f"{res['pr'][i]:.5f}"])

    # 阵营划分表
    cluster_path = os.path.join(out_dir, f"阵营划分_k{k}.csv")
    with open(cluster_path, "w", encoding="utf-8-sig", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["姓名", "真实阵营", "簇编号", "判定阵营", "是否计入三阵营准确率"])
        mapping = res["mapping"]
        for i, (nm, cp) in enumerate(zip(names, camps)):
            cl = int(res["lab"][i])
            pred = mapping[cl] if (mapping and cl in mapping) else ""
            counted = "是" if cp in EVAL_CAMPS else "否"
            wr.writerow([nm, cp, cl, pred, counted])

    # ---- 报告 ----
    L = []
    L.append("《三国演义》人物关系矩阵分析 —— 运行报告")
    L.append("=" * 52)
    L.append(f"原始文本：{text_path}")
    L.append(f"清洗后正文：{clean_path}")
    L.append(f"回目数：{len(chapters)}；正文行数：{len(lines)}；清洗丢弃：{dropped}")
    L.append(f"人物数：{len(chars)}")
    L.append(f"窗口模式：{window}" + (f"（{chunk_chars} 字）" if window == "fixed" else ""))
    L.append(f"窗口单元数：{len(units)}；非零边：{edges}；权重合计：{vol / 2:.0f}")
    if mode == "seed":
        L.append("分析模式：种子模式（刘备→蜀、曹操→魏、孙权→吴；其他人归到与它共现最多的种子）")
    else:
        L.append(f"分析模式：谱聚类（无标签，k={k}；k-means 随机种子固定 {seed}）")
    L.append("")
    L.append("一、Q1 三种中心性")
    L.append(f"lambda_1 = {res['vals'][0]:.4f}；lambda_2 = {res['vals'][1]:.4f}；lambda_min = {res['vals'][-1]:.4f}")
    L.append(f"Spearman(度, 特征向量) = {spearman(res['deg'], res['eig']):.3f}")
    L.append(f"Spearman(度, PageRank) = {spearman(res['deg'], res['pr']):.3f}")
    L.append(f"Spearman(特征向量, PageRank) = {spearman(res['eig'], res['pr']):.3f}")
    L.append(f"Kendall(度, 特征向量) = {kendall_tau_b(res['deg'], res['eig']):.3f}")
    L.append(f"Kendall(度, PageRank) = {kendall_tau_b(res['deg'], res['pr']):.3f}")
    L.append("说明：在无向连通图上，PageRank 的平稳分布 π(i)=d(i)/vol，排序与度中心性完全相同，")
    L.append("      因此主算法直接使用该简化形式（不再使用阻尼系数、转移矩阵和迭代）。")
    L.append(f"全部 {len(chars)} 名（按 PageRank 排序）：")
    order_pr = np.argsort(-res["pr"])
    for rank, i in enumerate(order_pr, 1):
        L.append(f"  {rank:2d}. {names[i]:4s} {camps[i]:2s} 度={res['deg'][i]:6.0f} "
                 f"特征向量={res['eig'][i]:.4f} PageRank={res['pr'][i]:.4f}")
    L.append("")
    L.append("二、Q2 拉普拉斯谱与三大阵营")
    L.append(f"归一化拉普拉斯次小特征值 lambda_2 = {res['lv'][1]:.4f}")
    camp_lines = ["三大阵营判断结果", "=" * 40]
    if res["acc"] is not None:
        n_eval = len([c for c in camps if c in EVAL_CAMPS])
        n_hit = int(round(res["acc"] * n_eval))
        is_seed = res.get("mode") == "seed"
        label = "种子模式" if is_seed else "谱聚类，最优一对一匹配"
        L.append(f"三阵营判断正确率（{n_eval} 位蜀/魏/吴人物，{label}）= {res['acc'] * 100:.1f}%（{n_hit}/{n_eval}）")
        camp_lines.append(f"三阵营判断正确率（{label}）：{res['acc'] * 100:.1f}%（{n_hit}/{n_eval}）")
        if is_seed:
            L.append("种子：刘备→蜀、曹操→魏、孙权→吴；其他人归到与它共现次数最多的种子。")
            camp_lines.append("种子：刘备→蜀、曹操→魏、孙权→吴；其他人归到与它共现次数最多的种子。")
        L.append(f"簇/编号→阵营：{res['mapping']}")
        camp_lines.append(f"簇/编号→阵营：{res['mapping']}")
        L.append("混淆矩阵（行=真实 蜀/魏/吴，列=判定 蜀/魏/吴）：")
        camp_lines.append("混淆矩阵（行=真实 蜀/魏/吴，列=判定 蜀/魏/吴）：")
        for row in res["conf"]:
            s = "  " + " ".join(str(x) for x in row)
            L.append(s)
            camp_lines.append(s)
        for ci, cp in enumerate(EVAL_CAMPS):
            ok = int(res["conf"][ci][ci])
            tot = int(res["conf"][ci].sum())
            line = f"  真实为{cp}：{ok}/{tot} 正确（{ok / tot * 100:.1f}%）"
            L.append(line)
            camp_lines.append(line)
        mapping = res["mapping"]
        L.append("按判定阵营列出的成员（括号内为真实阵营，仅标出不一致者）：")
        camp_lines.append("按判定阵营列出的成员（括号内为真实阵营，仅标出不一致者）：")
        for c in range(3):
            pc = mapping[c]
            members = []
            for i in range(len(names)):
                if int(res["lab"][i]) == c:
                    if camps[i] == pc:
                        members.append(names[i])
                    else:
                        members.append(f"{names[i]}（真:{camps[i]}）")
            tag = "组" if res.get("mode") == "seed" else "簇"
            line = f"  判定为{pc}（{tag}{c}，{len(members)}人）：" + "、".join(members)
            L.append(line)
            camp_lines.append(line)
    else:
        L.append("（k != 3，跳过三阵营一对一准确率）")
        camp_lines.append("（k != 3，未计算三阵营一对一准确率）")
    if res.get("mode") != "seed":
        L.append("各簇成员：")
        for c in range(k):
            members = [names[i] for i in range(len(names)) if int(res["lab"][i]) == c]
            L.append(f"  簇{c}（{len(members)}人）：" + "、".join(members))
    with open(os.path.join(out_dir, "三大阵营结果.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(camp_lines))
    L.append("")
    if COMPARE_WINDOWS:
        L.append("三、窗口对照（相同人物表，改变分段方式）")
        for wmode in ("paragraph", "sentence", "chapter", "fixed"):
            if wmode == window:
                Wc = W
            else:
                uc = make_units(chapters, wmode, chunk_chars, MIN_SENTENCE_CHARS)
                Wc, _ = build_matrix(uc, chars)
            dc, pc, prc, vals_c = centrality(Wc)
            uc_n = len(uc) if wmode != window else len(units)
            top = [names[i] for i in np.argsort(-pc)[:4]]
            extra = ""
            if mode == "seed":
                _, acc_c, _, _ = seed_assign(Wc, chars)
                extra = f" 三阵营准确率（种子模式）={acc_c * 100:.1f}%"
            elif k == 3:
                labc, _, _ = spectral_cluster(Wc, 3, KMEANS_RESTARTS, KMEANS_ITERS, seed)
                acc_c, _, _ = three_camp_accuracy(labc, chars, 3)
                extra = f" 三阵营准确率（谱聚类）={acc_c * 100:.1f}%"
            L.append(f"  {wmode:9s} 单元={uc_n:6d} 前四={top}{extra}")
    with open(os.path.join(out_dir, "结果报告.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    print("\n".join(L))
    print("\n报告已写入：", os.path.join(out_dir, "结果报告.txt"))


if __name__ == "__main__":
    main()

