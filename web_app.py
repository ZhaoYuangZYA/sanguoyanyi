# -*- coding: utf-8 -*-
"""《三国演义》人物关系矩阵分析 · 交互式网页工作台

用法：
    python web_app.py                # 启动后自动打开浏览器
    python web_app.py --no-open      # 只启动服务，不打开浏览器
    python web_app.py --port 8010    # 指定端口
    python web_app.py --host 0.0.0.0 # 允许局域网访问

只依赖 Python 标准库 + numpy，直接复用 analyze.py 的算法函数与同一份数据。
"""
import argparse
import json
import os
import re
import threading
import time
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import numpy as np

import analyze as core

BASE = os.path.dirname(os.path.abspath(__file__))
TEXT_PATH = os.path.join(BASE, "data", "三国演义_原始.txt")
CHAR_PATH = os.path.join(BASE, "人物表.csv")
WEB_DIR = os.path.join(BASE, "web")
EVAL_CAMPS = ("蜀", "魏", "吴")
SEED_NAMES = ("刘备", "曹操", "孙权")   # 默认种子（论文口径：三国君主）
SEED_PRESETS = [
    {"id": "monarch", "label": "三国君主", "seeds": ["刘备", "曹操", "孙权"],
     "note": "蜀汉先主、曹魏奠基者、东吴大帝（论文默认口径）"},
    {"id": "strategist", "label": "军师谋臣", "seeds": ["诸葛亮", "司马懿", "周瑜"],
     "note": "蜀汉丞相、曹魏后期执政、东吴大都督"},
    {"id": "general", "label": "核心名将", "seeds": ["张飞", "许褚", "周瑜"],
     "note": "刘备、曹操、孙权身边最核心的将领圈"},
    {"id": "late", "label": "后期支柱", "seeds": ["姜维", "邓艾", "陆逊"],
     "note": "三国中后期各自阵营的顶梁柱"},
]

WINDOWS = [
    ("paragraph", "自然段", "paragraph", None),
    ("sentence", "句子", "sentence", None),
    ("fixed100", "固定 100 字", "fixed", 100),
    ("fixed200", "固定 200 字", "fixed", 200),
    ("fixed400", "固定 400 字", "fixed", 400),
    ("chapter", "整回", "chapter", None),
]
WKEY = {k: {"label": label, "mode": mode, "chunk": chunk} for k, label, mode, chunk in WINDOWS}
CUSTOM_MIN, CUSTOM_MAX = 20, 3000


def window_info(wkey):
    """把窗口键解析成配置。支持 preset（fixed100）与自定义（fixed300）。"""
    if wkey in WKEY:
        return dict(WKEY[wkey])
    m = re.fullmatch(r"fixed(\d+)", str(wkey))
    if m:
        c = int(m.group(1))
        if CUSTOM_MIN <= c <= CUSTOM_MAX:
            return {"label": "固定 %d 字" % c, "mode": "fixed", "chunk": c}
    raise KeyError("未知窗口：" + str(wkey))


def resolve_window(window=None, chunk=None):
    """把前端参数（window + chunk）解析成规范窗口键。"""
    if chunk not in (None, "", "none"):
        c = int(chunk)
        if not (CUSTOM_MIN <= c <= CUSTOM_MAX):
            raise ValueError("固定字数需在 %d–%d 之间" % (CUSTOM_MIN, CUSTOM_MAX))
        return "fixed%d" % c
    if window in (None, ""):
        return "paragraph"
    if window == "fixed":
        raise ValueError("window=fixed 时需同时传入 chunk 字数")
    wkey = str(window)
    m = re.fullmatch(r"fixed(\d+)", wkey)
    if m:
        c = int(m.group(1))
        if CUSTOM_MIN <= c <= CUSTOM_MAX:
            return wkey
        raise ValueError("固定字数需在 %d–%d 之间" % (CUSTOM_MIN, CUSTOM_MAX))
    if wkey not in WKEY:
        raise KeyError("未知窗口：" + wkey)
    return wkey

_lock = threading.RLock()
_data = {}
_W_cache = {}
_analysis_cache = {}
_compare_cache = {}


# ---------------------------------------------------------------- 数据与计算
def ensure_data():
    if _data:
        return _data
    with _lock:
        if _data:
            return _data
        chars = core.load_chars(CHAR_PATH)
        lines, dropped = core.clean_lines(core.read_decoded(TEXT_PATH))
        chapters = core.split_chapters(lines)
        _data.update({
            "chars": chars,
            "names": [c["name"] for c in chars],
            "camps": [c["camp"] for c in chars],
            "chapters": chapters,
            "n_lines": len(lines),
            "dropped": dropped,
            "n_chapters": len(chapters),
        })
    return _data


def get_W(wkey):
    """按窗口键取 W（带缓存）。返回 (W, n_units)。"""
    with _lock:
        if wkey in _W_cache:
            return _W_cache[wkey]
        d = ensure_data()
        info = window_info(wkey)
        chunk = info["chunk"] if info["chunk"] else 200
        units = core.make_units(d["chapters"], info["mode"], chunk, 4)
        W, _A = core.build_matrix(units, d["chars"])
        _W_cache[wkey] = (W, len(units))
        return _W_cache[wkey]


def min_ranks(values):
    """竞赛式名次（并列取最小名次），返回每人名次（与输入同序）。"""
    v = np.asarray(values, dtype=float)
    order = np.argsort(-v, kind="stable")
    out = np.zeros(len(v), dtype=int)
    rank = 0
    prev = None
    for pos, i in enumerate(order):
        if prev is None or v[i] != prev:
            rank = pos + 1
            prev = v[i]
        out[i] = rank
    return out


def eig_spectrum(W):
    vals, vecs = np.linalg.eigh(W)
    order = np.argsort(-vals)
    vals = vals[order]
    vecs = vecs[:, order]
    perron = vecs[:, 0].copy()
    if perron.sum() < 0:
        perron = -perron
    perron = perron / perron.sum()
    return vals, perron


def normalize_seeds(seeds):
    """把前端传入的种子解析成 (蜀种子, 魏种子, 吴种子)。None/空 → 默认君主组合。

    接受 "刘备,曹操,孙权" 字符串、["刘备","曹操","孙权"] 数组或 None。
    校验：恰 3 位、互不相同、都在人物表内。
    """
    if seeds in (None, "", "none"):
        return SEED_NAMES
    if isinstance(seeds, str):
        parts = [s.strip() for s in re.split(r"[,，]", seeds) if s.strip()]
    elif isinstance(seeds, (list, tuple)):
        parts = [str(s).strip() for s in seeds if str(s).strip()]
    else:
        raise ValueError("seeds 需为“蜀种子,魏种子,吴种子”或长度为 3 的数组")
    if len(parts) != 3:
        raise ValueError("seeds 需按 蜀、魏、吴 顺序给出 3 位人物")
    if len(set(parts)) != 3:
        raise ValueError("三位种子不能重复")
    d = ensure_data()
    unknown = [s for s in parts if s not in d["names"]]
    if unknown:
        raise ValueError("种子人物不在人物表中：" + "、".join(unknown))
    return tuple(parts)


def seed_cos_assign(W, chars, deg, seed_names=SEED_NAMES):
    """度归一化（余弦式）种子归类变体：得分 W(i,s)/sqrt(d_i d_s)。"""
    names = [c["name"] for c in chars]
    idx = [names.index(s) for s in seed_names]
    S = W[:, idx] / np.sqrt(np.outer(deg, deg[idx]) + 1e-12)
    lab = S.argmax(axis=1)
    for k, s in enumerate(idx):
        lab[s] = k
    acc = float(np.mean([EVAL_CAMPS[int(lab[i])] == chars[i]["camp"]
                         for i in range(len(chars))]))
    return lab, acc


def analyze(wkey, mode, seeds=SEED_NAMES):
    # 谱聚类不使用种子：统一按默认口径走缓存，避免换种子时重复重算
    seed_names = tuple(seeds) if mode == "seed" else SEED_NAMES
    key = (wkey, mode, seed_names)
    with _lock:
        if key in _analysis_cache:
            return _analysis_cache[key]
        t0 = time.time()
        d = ensure_data()
        chars, names, camps = d["chars"], d["names"], d["camps"]
        n = len(chars)
        W, n_units = get_W(wkey)
        deg = W.sum(1)
        vol = float(deg.sum())
        vals, perron = eig_spectrum(W)
        pr = deg / vol if vol > 0 else np.full(n, 1.0 / n)
        edges = int((W > 0).sum() // 2)
        weighthalf = float(W.sum() / 2)
        density = edges / (n * (n - 1) / 2)
        resid = float(np.linalg.norm(W @ perron - vals[0] * perron))

        rdeg = min_ranks(deg)
        reig = min_ranks(perron)
        rpr = min_ranks(pr)
        sp = {
            "deg_eig": float(core.spearman(deg, perron)),
            "deg_pr": float(core.spearman(deg, pr)),
            "eig_pr": float(core.spearman(perron, pr)),
        }
        kt = {
            "deg_eig": float(core.kendall_tau_b(deg, perron)),
            "deg_pr": float(core.kendall_tau_b(deg, pr)),
            "eig_pr": float(core.kendall_tau_b(perron, pr)),
        }

        # ----- 阵营划分 -----
        mapping = None
        cluster = None
        seed_scores = None
        acc_cos = None
        if mode == "seed":
            seed_dict = {EVAL_CAMPS[k]: seed_names[k] for k in range(3)}
            pred, acc, mapping, conf = core.seed_assign(W, chars, seed_dict)
            pred = [int(x) for x in pred]
            _lab_cos, acc_cos = seed_cos_assign(W, chars, deg, seed_names)
            seed_idx = [names.index(s) for s in seed_names]
            seed_scores = {names[i]: [int(v) for v in W[i, seed_idx]] for i in range(n)}
            lv2 = None
        else:
            lab, lv, _LU = core.spectral_cluster(
                W, 3, core.KMEANS_RESTARTS, core.KMEANS_ITERS, core.SEED)
            acc, mapping, conf = core.three_camp_accuracy(lab, chars, 3)
            pred = [EVAL_CAMPS.index(mapping[int(x)]) for x in lab]
            cluster = [int(x) for x in lab]
            lv2 = float(np.asarray(lv)[1])

        pred_camp = [EVAL_CAMPS[k] for k in pred]
        seed_set = set(names.index(s) for s in seed_names) if mode == "seed" else set()
        nonseed = [i for i in range(n) if i not in seed_set]
        hits_ns = int(sum(1 for i in nonseed if pred_camp[i] == camps[i]))
        sizes = {c: int(sum(1 for x in pred_camp if x == c)) for c in EVAL_CAMPS}
        groups = {c: [names[i] for i in range(n) if pred_camp[i] == c] for c in EVAL_CAMPS}
        errors = [{"name": names[i], "true": camps[i], "pred": pred_camp[i]}
                  for i in range(n) if pred_camp[i] != camps[i]]
        hits = int(sum(1 for i in range(n) if pred_camp[i] == camps[i]))

        order = sorted(range(n), key=lambda i: (-deg[i], i))
        ranking = [{
            "name": names[i], "camp": camps[i],
            "deg": float(deg[i]), "eig": float(perron[i]), "pr": float(pr[i]),
            "rdeg": int(rdeg[i]), "reig": int(reig[i]), "rpr": int(rpr[i]),
            "pred": pred_camp[i], "correct": bool(pred_camp[i] == camps[i]),
            "cluster": cluster[i] if cluster is not None else None,
        } for i in order]

        res = {
            "ok": True,
            "meta": {
                "mode": mode, "window": wkey, "windowLabel": window_info(wkey)["label"],
                "chunk": window_info(wkey)["chunk"],
                "n_units": n_units, "n_chars": n, "edges": edges,
                "weight_sum": weighthalf, "vol": vol, "density": density,
                "lam1": float(vals[0]), "lam2": float(vals[1]), "lam_min": float(vals[-1]),
                "eig_resid": resid, "lambda2_Lsym": lv2,
                "elapsed": round(time.time() - t0, 2),
            },
            "spearman": sp, "kendall": kt,
            "seeds": [{"camp": EVAL_CAMPS[k], "name": seed_names[k]} for k in range(3)],
            "ranking": ranking,
            "camp": {
                "mode": mode,
                "acc": float(acc), "hits": hits, "n": n,
                "acc_ns": (hits_ns / len(nonseed)) if nonseed else None,
                "hits_ns": hits_ns if nonseed else None, "n_ns": len(nonseed) if nonseed else None,
                "acc_cos": acc_cos,
                "conf": [list(map(int, row)) for row in conf],
                "mapping": ({str(k): v for k, v in mapping.items()} if mapping else None),
                "sizes": sizes, "groups": groups, "errors": errors,
                "seed_scores": seed_scores,
            },
        }
        _analysis_cache[key] = res
        return res


def compare(mode, custom_chunk=None, seeds=SEED_NAMES):
    """窗口稳健性对照（默认六种；若给了自定义固定字数则加入其中）。按 (mode, chunk, seeds) 缓存。"""
    seed_names = tuple(seeds) if mode == "seed" else SEED_NAMES
    extra = None
    if custom_chunk not in (None, "", 0):
        c = int(custom_chunk)
        if not (CUSTOM_MIN <= c <= CUSTOM_MAX):
            raise ValueError("固定字数需在 %d–%d 之间" % (CUSTOM_MIN, CUSTOM_MAX))
        if c not in (100, 200, 400):
            extra = c
    ck = (mode, extra, seed_names)
    with _lock:
        if ck in _compare_cache:
            return _compare_cache[ck]
    d = ensure_data()
    chars, names, camps = d["chars"], d["names"], d["camps"]
    n = len(chars)
    rows = []
    seed_dict = {EVAL_CAMPS[k]: seed_names[k] for k in range(3)} if mode == "seed" else None
    fixed_chunks = sorted(set([100, 200, 400] + ([extra] if extra else [])))
    plan = [("paragraph", window_info("paragraph")),
            ("sentence", window_info("sentence"))]
    plan += [("fixed%d" % c, window_info("fixed%d" % c)) for c in fixed_chunks]
    plan += [("chapter", window_info("chapter"))]
    for key, info in plan:
        label = info["label"]
        W, n_units = get_W(key)
        deg = W.sum(1)
        vals, perron = eig_spectrum(W)
        edges = int((W > 0).sum() // 2)
        weighthalf = float(W.sum() / 2)
        density = edges / (n * (n - 1) / 2)
        top_idx = np.argsort(-perron)[:4]
        top4 = [names[int(i)] for i in top_idx]
        top_idx_d = np.argsort(-deg)[:4]
        top4_deg = [names[int(i)] for i in top_idx_d]
        rho = float(core.spearman(deg, perron))
        if mode == "seed":
            _, acc, _, _ = core.seed_assign(W, chars, seed_dict)
            _, acc_cos = seed_cos_assign(W, chars, deg, seed_names)
            rows.append({
                "window": key, "label": label, "units": n_units, "edges": edges,
                "weight_sum": weighthalf, "density": density, "lam1": float(vals[0]),
                "rho_deg_eig": rho, "rho_deg_pr": 1.0, "top4": top4, "top4_deg": top4_deg,
                "acc": float(acc), "acc_alt": float(acc_cos), "acc_alt_label": "度归一化变体",
            })
        else:
            lab, _lv, _LU = core.spectral_cluster(
                W, 3, core.KMEANS_RESTARTS, core.KMEANS_ITERS, core.SEED)
            acc, _map, _conf = core.three_camp_accuracy(lab, chars, 3)
            rows.append({
                "window": key, "label": label, "units": n_units, "edges": edges,
                "weight_sum": weighthalf, "density": density, "lam1": float(vals[0]),
                "rho_deg_eig": rho, "rho_deg_pr": 1.0, "top4": top4, "top4_deg": top4_deg,
                "acc": float(acc), "acc_alt": None, "acc_alt_label": None,
            })
    out = {"mode": mode, "custom_chunk": extra, "seeds": list(seed_names), "rows": rows}
    with _lock:
        _compare_cache[ck] = out
    return out


# ---------------------------------------------------------------- HTTP 服务
MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
}


class Handler(BaseHTTPRequestHandler):
    server_version = "ThreeKingdomsMatrix/1.0"

    def log_message(self, fmt, *args):
        pass

    def _send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, rel):
        path = os.path.normpath(os.path.join(WEB_DIR, rel))
        if not path.startswith(os.path.normpath(WEB_DIR) + os.sep) or not os.path.isfile(path):
            self.send_error(404)
            return
        with open(path, "rb") as f:
            body = f.read()
        ctype = MIME.get(os.path.splitext(path)[1].lower(), "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path in ("/", "/index.html"):
                self._send_file("index.html")
            elif path == "/style.css":
                self._send_file("style.css")
            elif path == "/app.js":
                self._send_file("app.js")
            elif path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
            elif path == "/api/meta":
                d = ensure_data()
                self._send_json(200, {
                    "n_chars": len(d["chars"]),
                    "n_chapters": d["n_chapters"],
                    "n_lines": d["n_lines"],
                    "chars": [{"name": c["name"], "camp": c["camp"]} for c in d["chars"]],
                    "windows": [{"key": k, "label": lab} for k, lab, _m, _c in WINDOWS],
                    "chunkMin": CUSTOM_MIN, "chunkMax": CUSTOM_MAX,
                    "camps": list(EVAL_CAMPS),
                    "seeds": list(SEED_NAMES), "seedPresets": SEED_PRESETS,
                })
            elif path == "/api/compare":
                qs = parse_qs(parsed.query)
                mode = (qs.get("mode") or ["seed"])[0]
                if mode not in ("seed", "spectral"):
                    self._send_json(400, {"error": "mode 只能是 seed 或 spectral"})
                    return
                chunk = (qs.get("chunk") or [None])[0]
                seeds = normalize_seeds((qs.get("seeds") or [None])[0])
                self._send_json(200, compare(mode, chunk, seeds))
            elif path == "/api/analyze":
                qs = parse_qs(parsed.query)
                mode = (qs.get("mode") or ["seed"])[0]
                if mode not in ("seed", "spectral"):
                    self._send_json(400, {"error": "mode 只能是 seed 或 spectral"})
                    return
                wkey = resolve_window((qs.get("window") or [None])[0], (qs.get("chunk") or [None])[0])
                seeds = normalize_seeds((qs.get("seeds") or [None])[0])
                self._send_json(200, analyze(wkey, mode, seeds))
            else:
                self.send_error(404)
        except (ValueError, KeyError) as e:
            self._send_json(400, {"error": str(e)})
        except Exception:
            self._send_json(500, {"error": traceback.format_exc()})

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            if parsed.path != "/api/analyze":
                self._send_json(404, {"error": "not found"})
                return
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length) or b"{}")
            mode = payload.get("mode", "seed")
            if mode not in ("seed", "spectral"):
                self._send_json(400, {"error": "mode 只能是 seed 或 spectral"})
                return
            wkey = resolve_window(payload.get("window", "paragraph"), payload.get("chunk"))
            seeds = normalize_seeds(payload.get("seeds"))
            self._send_json(200, analyze(wkey, mode, seeds))
        except (ValueError, KeyError) as e:
            self._send_json(400, {"error": str(e)})
        except Exception:
            self._send_json(500, {"error": traceback.format_exc()})


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def main():
    ap = argparse.ArgumentParser(description="《三国演义》人物关系矩阵分析 · 网页工作台")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-open", action="store_true", help="启动后不自动打开浏览器")
    ap.add_argument("--warm", action="store_true", help="启动时先预热默认（自然段）矩阵")
    args = ap.parse_args()

    ensure_data()
    if args.warm:
        get_W("paragraph")

    httpd = None
    port = args.port
    for _ in range(11):
        try:
            httpd = Server((args.host, port), Handler)
            break
        except OSError:
            port += 1
    if httpd is None:
        raise SystemExit("端口 %d~%d 均被占用，请用 --port 指定其他端口" % (args.port, port))

    url = "http://%s:%d/" % ("127.0.0.1" if args.host in ("0.0.0.0", "127.0.0.1") else args.host, port)
    print("=" * 58)
    print("《三国演义》人物关系矩阵分析 · 交互式网页工作台")
    print("  地址：", url)
    print("  数据：", os.path.relpath(TEXT_PATH, BASE), "| 人物表：", os.path.basename(CHAR_PATH))
    print("  按 Ctrl+C 停止服务")
    print("=" * 58)
    if not args.no_open:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
