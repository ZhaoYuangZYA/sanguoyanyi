/* 《三国演义》人物关系矩阵分析 · 前端逻辑
   数据全部来自本地 Python 服务：POST /api/analyze、GET /api/compare */
(function () {
  "use strict";

  const $ = (s, root = document) => root.querySelector(s);
  const $$ = (s, root = document) => Array.from(root.querySelectorAll(s));

  const CAMP_COLOR = { 蜀: "#b23a2b", 魏: "#2f5d7c", 吴: "#2f7d5f" };
  const CAMP_CLASS = { 蜀: "c-shu", 魏: "c-wei", 吴: "c-wu" };
  const CAMPS = ["蜀", "魏", "吴"];
  const DEFAULT_SEEDS = ["刘备", "曹操", "孙权"];
  const WIN_SHORT = { paragraph: "自然段", sentence: "句子", fixed100: "100 字", fixed200: "200 字", fixed400: "400 字", chapter: "整回" };
  const WIN_HINT = {
    paragraph: "默认口径：一个自然段是一个窗口，共 1445 个单元。",
    sentence: "按句号、叹号、问号、分号切句，最稀疏（32531 个单元）。",
    fixed100: "每回正文拼接后按 100 字切块，共 5979 块。",
    fixed200: "每回正文拼接后按 200 字切块，共 3015 块。",
    fixed400: "每回正文拼接后按 400 字切块，共 1539 块。",
    chapter: "每回算一个窗口（120 单元），最稠密，局部关系被稀释。"
  };

  const state = {
    mode: "seed",
    window: "paragraph",
    seeds: DEFAULT_SEEDS.slice(),
    seedPresets: [],
    data: null,
    compare: null,
    compareFor: null,
    search: "",
    showAll: false,
    selected: null,
    rankView: "dumbbell",
    rankTop: 20,
    customChunk: null,
    reqSeq: 0,
    compareSeq: 0
  };

  const PRESET_WINDOWS = ["paragraph", "sentence", "fixed100", "fixed200", "fixed400", "chapter"];
  function isCustomWindow(key) { return /^fixed\d+$/.test(key) && PRESET_WINDOWS.indexOf(key) < 0; }
  function compareTag() {
    return state.mode + "|" + (state.customChunk || "") + "|" + (state.mode === "seed" ? state.seeds.join(",") : "");
  }
  function winShort(r) {
    if (WIN_SHORT[r.window]) return WIN_SHORT[r.window];
    const m = /^fixed(\d+)$/.exec(r.window);
    return m ? m[1] + " 字" : r.label;
  }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  const fmtInt = (n) => Math.round(Number(n)).toLocaleString("en-US");
  const pct = (x, d = 1) => (Number(x) * 100).toFixed(d) + "%";

  async function fetchJSON(url, opts) {
    const res = await fetch(url, opts);
    let json;
    try { json = await res.json(); } catch (_) { throw new Error("服务返回异常（HTTP " + res.status + "）"); }
    if (!res.ok || json.error) throw new Error(json.error || "HTTP " + res.status);
    return json;
  }

  /* ------------------------------------------------------------ 请求 */
  async function runAnalysis() {
    const seq = ++state.reqSeq;
    setBusy(true, "正在计算…");
    try {
      const res = await fetchJSON("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: state.mode, window: state.window, seeds: state.seeds })
      });
      if (seq !== state.reqSeq) return;
      state.data = res;
      if (!state.selected || !res.ranking.some((r) => r.name === state.selected)) {
        state.selected = res.ranking[0].name;
      }
      renderAll();
      setBusy(false, "完成 · " + res.meta.windowLabel + " · " + res.meta.elapsed + "s（" + (state.mode === "seed" ? "种子归类" : "谱聚类") + "）", "ok");
      if (state.compareFor !== compareTag()) loadCompare();
    } catch (err) {
      if (seq !== state.reqSeq) return;
      setBusy(false, "计算出错：" + err.message, "err");
      console.error(err);
    }
  }

  function setBusy(busy, text, cls) {
    const results = $("#results");
    const btn = $("#runBtn");
    const status = $("#status");
    if (busy) {
      results.classList.add("is-refreshing");
      btn.disabled = true;
      status.className = "status";
    } else {
      results.classList.remove("is-refreshing");
      btn.disabled = false;
      status.className = "status" + (cls ? " " + cls : "");
    }
    if (text != null) status.textContent = text;
  }

  async function loadCompare() {
    const mode = state.mode;
    const chunk = state.customChunk;
    const tag = compareTag();
    const seq = ++state.compareSeq;
    state.compareFor = null;
    $("#compContent").hidden = true;
    $("#compLoading").hidden = false;
    $("#compLoading").textContent = "正在计算窗口对照结果（首次需要几秒）…";
    try {
      const qs = "mode=" + mode + (chunk ? "&chunk=" + chunk : "") +
        (mode === "seed" ? "&seeds=" + encodeURIComponent(state.seeds.join(",")) : "");
      const res = await fetchJSON("/api/compare?" + qs);
      if (seq !== state.compareSeq || compareTag() !== tag) return;
      state.compare = res;
      state.compareFor = tag;
      $("#compLoading").hidden = true;
      $("#compContent").hidden = false;
      renderCompare();
    } catch (err) {
      if (seq !== state.compareSeq) return;
      $("#compLoading").hidden = false;
      $("#compContent").hidden = true;
      $("#compLoading").textContent = "对照计算失败：" + err.message;
    }
  }

  /* ------------------------------------------------------------ 控制 */
  function setMode(mode) {
    if (state.mode === mode) return;
    state.mode = mode;
    updateModeUI();
    runAnalysis();
  }

  function setWindow(key, scroll) {
    if (state.window === key) return;
    state.window = key;
    updateWindowUI();
    runAnalysis();
    if (scroll) $("#rankPanel").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function updateModeUI() {
    $$("#modeSeg button").forEach((b) => {
      const on = b.dataset.mode === state.mode;
      b.classList.toggle("on", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
    $("#modeHint").textContent = state.mode === "seed"
      ? "用 " + state.seeds.join("、") + " 作蜀、魏、吴的种子：其余 47 人归到与它同段共现最多的种子；种子锁定各自槽位。半监督，可手算。"
      : "完全不用标签：L_sym 的第 2、3 小特征向量当坐标 + k-means 分 3 簇，再与三阵营做 6 种最优映射。";
    const sf = $("#seedField");
    if (sf) sf.hidden = state.mode !== "seed";
  }

  function updateWindowUI() {
    $$("#winGrid button").forEach((b) => {
      const on = b.dataset.window === state.window;
      b.classList.toggle("on", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
    const custom = isCustomWindow(state.window);
    $('#customWinBox') && $('#customWinBox').classList.toggle("active", custom);
    $$("#extraPresets button").forEach((b) => b.classList.toggle("on", state.window === "fixed" + b.dataset.chunk));
    if (custom) {
      const n = state.window.slice(5);
      $("#windowHint").textContent = "自定义固定字数：" + n + " 字切块（已同时加入下方窗口对照）。";
      $("#customHint").textContent = "当前按 " + n + " 字切块；拖动滑块或改数字后按“应用”可再换一个字数。";
    } else {
      $("#windowHint").textContent = WIN_HINT[state.window] || "";
      $("#customHint").textContent = state.customChunk
        ? "自定义的固定 " + state.customChunk + " 字仍保留在下方窗口对照中；改字数后按“应用”切换。"
        : "拖动滑块或输入字数，按“应用”即按该字数切块重算。";
    }
  }

  /* ------------------------------------------------------------ 种子选择 */
  function seedKey(list) { return list.join("|"); }

  function currentPreset() {
    const k = seedKey(state.seeds);
    return (state.seedPresets || []).find((p) => seedKey(p.seeds) === k) || null;
  }

  function renderSeedPresets() {
    const box = $("#seedPresets");
    if (!box) return;
    box.innerHTML = (state.seedPresets || []).map((p) =>
      '<button type="button" data-preset="' + esc(p.id) + '" data-tip="' + esc(p.note || "") + '">' +
        "<span>" + esc(p.label) + "</span><small>" + esc(p.seeds.join("·")) + "</small></button>"
    ).join("");
  }

  function fillSeedSelects(chars) {
    const idMap = { 蜀: "#seedShu", 魏: "#seedWei", 吴: "#seedWu" };
    CAMPS.forEach((camp) => {
      const el = $(idMap[camp]);
      if (!el) return;
      el.innerHTML = chars.filter((c) => c.camp === camp)
        .map((c) => '<option value="' + esc(c.name) + '">' + esc(c.name) + "</option>").join("");
    });
  }

  function renderSeedUI() {
    $$("#seedPresets button").forEach((b) => {
      const p = (state.seedPresets || []).find((x) => x.id === b.dataset.preset);
      const on = !!p && seedKey(p.seeds) === seedKey(state.seeds);
      b.classList.toggle("on", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
    ["#seedShu", "#seedWei", "#seedWu"].forEach((sel, i) => {
      const el = $(sel);
      if (el && el.value !== state.seeds[i]) el.value = state.seeds[i];
    });
    const hint = $("#seedHint");
    if (hint) {
      const p = currentPreset();
      hint.innerHTML = "当前种子：蜀＝<b>" + esc(state.seeds[0]) + "</b>、魏＝<b>" + esc(state.seeds[1]) +
        "</b>、吴＝<b>" + esc(state.seeds[2]) + "</b>（" +
        (p ? esc(p.label) : "自定义组合") +
        "）。换种子只改变归类与命中率，不改变三种中心性的排名。";
    }
  }

  function setSeeds(next) {
    if (!next || next.length !== 3) return;
    const changed = seedKey(next) !== seedKey(state.seeds);
    state.seeds = next.slice();
    renderSeedUI();
    updateModeUI();
    if (changed) runAnalysis();
  }

  async function loadMeta() {
    try {
      const meta = await fetchJSON("/api/meta");
      state.seedPresets = meta.seedPresets || [];
      if (Array.isArray(meta.seeds) && meta.seeds.length === 3) state.seeds = meta.seeds.slice();
      renderSeedPresets();
      fillSeedSelects(meta.chars || []);
      renderSeedUI();
    } catch (err) {
      console.error("读取 /api/meta 失败：", err);
    }
  }

  /* ------------------------------------------------------------ 渲染总入口 */
  function renderAll() {
    renderKPIs();
    renderCorr();
    renderRankChart();
    renderRankTable();
    renderProfile();
    renderCamp();
    if (state.compare && state.compare.mode === state.mode) renderCompare();
  }

  function renderKPIs() {
    const d = state.data, m = d.meta, c = d.camp, sp = d.spearman;
    $("#kpiEdges").textContent = fmtInt(m.edges);
    $("#kpiEdgesSub").textContent = "权重 " + fmtInt(m.weight_sum) + " · vol " + fmtInt(m.vol) + " · 密度 " + m.density.toFixed(3);
    $("#kpiMode").textContent = m.mode === "seed" ? "种子归类" : "谱聚类";
    $("#kpiModeSub").textContent = m.windowLabel + " · " + fmtInt(m.n_units) + " 个单元";
    $("#kpiAcc").textContent = pct(c.acc);
    $("#kpiAccSub").textContent = c.hits + "/" + c.n + " 命中" + (c.acc_ns != null ? " · 剔种子 " + pct(c.acc_ns) : " · 6 映射取最优");
    const top = d.ranking[0];
    $("#kpiTop").textContent = top.name;
    $("#kpiTopSub").textContent = "度 " + fmtInt(top.deg) + " · 特征向量第 " + top.reig + " 名";
    $("#kpiRho").textContent = sp.deg_eig.toFixed(3);
  }

  function renderCorr() {
    const d = state.data, sp = d.spearman, kt = d.kendall;
    const pairs = [
      { label: "度 ↔ 特征向量", rho: sp.deg_eig, tau: kt.deg_eig },
      { label: "度 ↔ PageRank", rho: sp.deg_pr, tau: kt.deg_pr, full: sp.deg_pr > 0.9999 },
      { label: "特征向量 ↔ PageRank", rho: sp.eig_pr, tau: kt.eig_pr }
    ];
    $("#corrRow").innerHTML = pairs.map((p) =>
      '<div class="corr-card' + (p.full ? " full" : "") + '">' +
        '<span class="pair">' + p.label + "</span>" +
        '<div class="vals"><span class="rho">' + p.rho.toFixed(3) + "</span>" +
        '<span class="tau">Kendall τ<sub>b</sub> = <b>' + p.tau.toFixed(3) + "</b></span></div>" +
      "</div>"
    ).join("");
  }

  /* ------------------------------------------------------------ 排名图 */
  function renderRankChart() {
    const d = state.data;
    const n = Math.min(state.rankTop, d.ranking.length);
    const rows = d.ranking.slice(0, n);
    const legend = $("#rankLegend");
    if (legend) {
      legend.innerHTML = state.rankView === "share"
        ? '<span class="swatch blue"></span>度份额 d/vol（= PageRank）　<span class="swatch red"></span>特征向量份额 x'
        : '<span class="swatch blue"></span>度 / PageRank　<span class="swatch red"></span>特征向量中心性';
    }
    if (state.rankView === "share") { renderShareChart(rows, n); return; }

    const W = 760, top = 32, bottom = 10;
    const compact = n > 20;
    const rowH = n <= 10 ? 33 : n <= 20 ? 28 : 15;
    const fs = n <= 10 ? 13.2 : n <= 20 ? 12.4 : 10.4;
    const left = compact ? 74 : 106, right = 26;
    const rDot = n <= 20 ? 5.2 : 3.3, sq = n <= 20 ? 9.2 : 6.2;
    const H = top + rows.length * rowH + bottom;
    const ranks = rows.flatMap((r) => [r.rdeg, r.reig]);
    const maxRank = Math.max.apply(null, ranks.concat([6]));
    const x = (rk) => left + (rk - 1) / (maxRank - 1) * (W - left - right);
    const tickSet = new Set([1]);
    const step = maxRank <= 12 ? 1 : maxRank <= 24 ? 2 : 5;
    for (let t = 1; t <= maxRank; t += step) tickSet.add(t);
    const lastTick = Math.max.apply(null, Array.from(tickSet));
    if (maxRank - lastTick >= step * 0.6) tickSet.add(maxRank);
    const ticks = Array.from(tickSet).sort((a, b) => a - b);

    let s = '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="人物排名名次对比">';
    ticks.forEach((t) => {
      const xt = x(t);
      s += '<line x1="' + xt.toFixed(1) + '" y1="' + (top - 4) + '" x2="' + xt.toFixed(1) + '" y2="' + (H - bottom + 2) + '" stroke="#e2d8c4" stroke-width="1" stroke-dasharray="2 4"/>';
      s += '<text x="' + xt.toFixed(1) + '" y="' + (top - 13) + '" text-anchor="middle" font-size="10.5" fill="#9c907d">' + t + "</text>";
    });
    s += '<text x="' + left + '" y="10" font-size="10" fill="#9c907d">名次（1 = 最高，越靠左越好）</text>';

    rows.forEach((r, i) => {
      const y = top + i * rowH + rowH / 2;
      const xd = x(r.rdeg), xe = x(r.reig);
      const sel = r.name === state.selected;
      const tip = r.name + "（判定 " + r.pred + (r.correct ? "" : "，史实 " + r.camp) + "）\n度第 " + r.rdeg + " · 特征向量第 " + r.reig + "\n度=" + fmtInt(r.deg) + " · x=" + r.eig.toFixed(4);
      s += '<g data-char="' + esc(r.name) + '" data-tip="' + esc(tip) + '" style="cursor:pointer">';
      if (sel) s += '<rect x="0" y="' + (y - rowH / 2 + 1) + '" width="' + W + '" height="' + (rowH - 2) + '" rx="7" fill="rgba(178,58,43,0.08)"/>';
      s += '<rect x="0" y="' + (y - rowH / 2) + '" width="' + W + '" height="' + rowH + '" fill="transparent"/>';
      s += '<circle cx="' + (compact ? 13 : 17) + '" cy="' + y + '" r="' + (compact ? 3.2 : 4) + '" fill="' + CAMP_COLOR[r.pred] + '"/>';
      s += '<text x="' + (compact ? 21 : 27) + '" y="' + (y + fs * 0.34) + '" font-size="' + fs + '" font-weight="' + (sel ? 700 : 600) + '" fill="#221e18">' + esc(r.name) + "</text>";
      if (Math.abs(xd - xe) > 1) {
        s += '<line x1="' + xd.toFixed(1) + '" y1="' + y + '" x2="' + xe.toFixed(1) + '" y2="' + y + '" stroke="#d2c6b0" stroke-width="' + (compact ? 2.2 : 3) + '" stroke-linecap="round"/>';
      }
      if (r.rdeg === r.reig) {
        s += '<circle cx="' + (xd - rDot - 1) + '" cy="' + y + '" r="' + rDot + '" fill="#2f5d7c" stroke="#fbf7ee" stroke-width="1.4"/>';
        s += '<rect x="' + (xe + 1).toFixed(1) + '" y="' + (y - sq / 2) + '" width="' + sq + '" height="' + sq + '" rx="1.4" fill="#b23a2b" stroke="#fbf7ee" stroke-width="1.2"/>';
      } else {
        s += '<circle cx="' + xd.toFixed(1) + '" cy="' + y + '" r="' + rDot + '" fill="#2f5d7c" stroke="#fbf7ee" stroke-width="1.5"/>';
        s += '<rect x="' + (xe - sq / 2).toFixed(1) + '" y="' + (y - sq / 2) + '" width="' + sq + '" height="' + sq + '" rx="1.4" fill="#b23a2b" stroke="#fbf7ee" stroke-width="1.3"/>';
      }
      s += "</g>";
    });
    s += "</svg>";
    $("#rankChart").innerHTML = s;
    renderRankNote(rows);
  }

  function renderRankNote(rows) {
    const d = state.data;
    const byDeg = d.ranking.slice(0, 4).map((r) => r.name);
    const byEig = d.ranking.slice().sort((a, b) => a.reig - b.reig).slice(0, 4).map((r) => r.name);
    const sameSet = byDeg.slice().sort().join("|") === byEig.slice().sort().join("|");
    const diff = d.ranking.filter((r) => r.rdeg !== r.reig).sort((a, b) => Math.min(a.rdeg, a.reig) - Math.min(b.rdeg, b.reig))[0];
    const fifthDeg = d.ranking.find((r) => r.rdeg === 5);
    const fifthEig = d.ranking.find((r) => r.reig === 5);
    let html = "";
    if (sameSet) {
      html += "前四名是同一组四人：<b>" + esc(byDeg.join("、")) + "</b>。";
    } else {
      html += "前四名不是同一组：度/PageRank 为 <b>" + esc(byDeg.join("、")) + "</b>；特征向量为 <b>" + esc(byEig.join("、")) + "</b>。";
    }
    if (fifthDeg && fifthEig && fifthDeg.name !== fifthEig.name) {
      html += " 第 5 名起分歧：度/PageRank 是 <b>" + esc(fifthDeg.name) + "</b>，特征向量是 <b>" + esc(fifthEig.name) + "</b>。";
    } else if (fifthDeg) {
      html += " 第 5 名两种口径都是 <b>" + esc(fifthDeg.name) + "</b>。";
    }
    if (diff && sameSet) {
      const hi = diff.reig < diff.rdeg ? "升" : "降";
      html += " 例如" + esc(diff.name) + "：度第 " + diff.rdeg + "，特征向量第 " + diff.reig + "（" + hi + " " + Math.abs(diff.rdeg - diff.reig) + " 位）。";
    }
    html += "<br><br>PageRank 在无向图上恒等于 <b>度 ÷ vol</b>（ρ = 1.000）——真正的比较是“数人头”与“邻居质量加权”之间的差别。";
    $("#rankNote").innerHTML = html;
  }

  function renderShareChart(rows, n) {
    const d = state.data;
    const vol = d.meta.vol;
    const W = 760, top = 30, bottom = 22;
    const compact = n > 20;
    const rowH = n <= 10 ? 33 : n <= 20 ? 28 : 15;
    const fs = n <= 10 ? 12.8 : n <= 20 ? 12 : 10.2;
    const left = compact ? 74 : 106, right = 46;
    const H = top + rows.length * rowH + bottom;
    const vals = [];
    rows.forEach((r) => { vals.push(r.deg / vol, r.eig); });
    const maxVal = Math.max.apply(null, vals.concat([0.01]));
    const step = maxVal > 0.12 ? 0.05 : 0.02;
    const axisMax = Math.ceil(maxVal * 1.12 / step) * step;
    const x = (v) => left + v / axisMax * (W - left - right);
    const barH = compact ? 3.2 : 6.5;
    let s = '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="中心性份额条形图">';
    for (let t = 0; t <= axisMax + 1e-9; t += step) {
      const xt = x(t);
      s += '<line x1="' + xt.toFixed(1) + '" y1="' + (top - 4) + '" x2="' + xt.toFixed(1) + '" y2="' + (H - bottom + 2) + '" stroke="#e2d8c4" stroke-width="1" stroke-dasharray="2 4"/>';
      s += '<text x="' + xt.toFixed(1) + '" y="' + (top - 13) + '" text-anchor="middle" font-size="10.5" fill="#9c907d">' + Math.round(t * 100) + "%</text>";
    }
    s += '<text x="' + left + '" y="10" font-size="10" fill="#9c907d">份额（全网络之和 = 1）</text>';

    rows.forEach((r, i) => {
      const y = top + i * rowH + rowH / 2;
      const ds = r.deg / vol, es = r.eig;
      const sel = r.name === state.selected;
      const tip = r.name + "（判定 " + r.pred + (r.correct ? "" : "，史实 " + r.camp) + "）\n度份额 " + (ds * 100).toFixed(2) + "%（第 " + r.rdeg + "）\n特征向量份额 " + (es * 100).toFixed(2) + "%（第 " + r.reig + "）";
      s += '<g data-char="' + esc(r.name) + '" data-tip="' + esc(tip) + '" style="cursor:pointer">';
      if (sel) s += '<rect x="0" y="' + (y - rowH / 2 + 1) + '" width="' + W + '" height="' + (rowH - 2) + '" rx="7" fill="rgba(178,58,43,0.08)"/>';
      s += '<rect x="0" y="' + (y - rowH / 2) + '" width="' + W + '" height="' + rowH + '" fill="transparent"/>';
      s += '<circle cx="' + (compact ? 13 : 17) + '" cy="' + y + '" r="' + (compact ? 3.2 : 4) + '" fill="' + CAMP_COLOR[r.pred] + '"/>';
      s += '<text x="' + (compact ? 21 : 27) + '" y="' + (y + fs * 0.34) + '" font-size="' + fs + '" font-weight="' + (sel ? 700 : 600) + '" fill="#221e18">' + esc(r.name) + "</text>";
      const w1 = Math.max(1, x(ds) - left), w2 = Math.max(1, x(es) - left);
      s += '<rect x="' + left + '" y="' + (y - barH - 1).toFixed(1) + '" width="' + w1.toFixed(1) + '" height="' + barH + '" rx="2" fill="#2f5d7c"/>';
      s += '<rect x="' + left + '" y="' + (y + 1).toFixed(1) + '" width="' + w2.toFixed(1) + '" height="' + barH + '" rx="2" fill="#b23a2b"/>';
      if (!compact) {
        s += '<text x="' + (left + w1 + 4).toFixed(1) + '" y="' + (y - 1.5).toFixed(1) + '" font-size="9.4" fill="#2f5d7c">' + (ds * 100).toFixed(1) + "%</text>";
        s += '<text x="' + (left + w2 + 4).toFixed(1) + '" y="' + (y + barH + 1.5).toFixed(1) + '" font-size="9.4" fill="#b23a2b">' + (es * 100).toFixed(1) + "%</text>";
      }
      s += "</g>";
    });
    s += "</svg>";
    $("#rankChart").innerHTML = s;
    const byDeg = d.ranking.slice(0, 4).map((r) => r.name);
    const fifthDeg = d.ranking.find((r) => r.rdeg === 5);
    const fifthEig = d.ranking.find((r) => r.reig === 5);
    let html = "条形长度是<strong>份额</strong>：度份额 = d/vol（与 PageRank 相同），特征向量份额 = x（已归一化）。";
    html += " 前四名为 <b>" + esc(byDeg.join("、")) + "</b>";
    if (fifthDeg && fifthEig && fifthDeg.name !== fifthEig.name) {
      html += "；第 5 名度/PageRank 是 <b>" + esc(fifthDeg.name) + "</b>，特征向量是 <b>" + esc(fifthEig.name) + "</b>。";
    } else {
      html += "。";
    }
    html += "<br><br>两条条形长短不同，说明同一个人在“共现总量”和“邻居质量加权”两种尺子下分量不同。";
    $("#rankNote").innerHTML = html;
  }

  /* ------------------------------------------------------------ 排名表 */
  function renderRankTable() {
    const d = state.data;
    const q = state.search.trim();
    const filtered = d.ranking.filter((r) => !q || r.name.indexOf(q) >= 0 || r.camp.indexOf(q) >= 0 || r.pred.indexOf(q) >= 0);
    const limit = state.showAll || q ? 50 : 12;
    const list = filtered.slice(0, limit);
    const tbody = $("#rankTbody");
    if (!list.length) {
      tbody.innerHTML = '<tr><td colspan="6" style="text-align:center;color:var(--muted);padding:18px">没有找到人物</td></tr>';
    } else {
      tbody.innerHTML = list.map((r) => {
        const sel = r.name === state.selected ? " selected" : "";
        const diff = r.reig !== r.rdeg ? " diff" : "";
        const judge = r.correct ? "判定 " + r.pred + "，与史实一致" : "判定 " + r.pred + "，错分；史实为 " + r.camp;
        return '<tr class="clickable' + sel + '" data-char="' + esc(r.name) + '">' +
          '<td class="num rank-no">' + r.rdeg + "</td>" +
          '<td class="name-cell"><span class="dot ' + CAMP_CLASS[r.pred] + '" title="' + esc(judge) + '"></span>' + esc(r.name) + "</td>" +
          '<td title="' + esc(judge) + '"><span class="chip ' + CAMP_CLASS[r.pred] + (r.correct ? "" : " wrong") + '">' + r.pred + "</span>" +
          (r.correct ? "" : '<span class="miss-note">史实' + esc(r.camp) + "</span>") + "</td>" +
          '<td class="num">' + fmtInt(r.deg) + "</td>" +
          '<td class="num">' + r.eig.toFixed(4) + '<span class="subrank' + diff + '">#' + r.reig + "</span></td>" +
          '<td class="num">' + r.pr.toFixed(4) + "</td>" +
          "</tr>";
      }).join("");
    }
    const n = d.ranking.length;
    const rule = "阵营列与图中人名前的色点按当前模式（" + (d.meta.mode === "seed" ? "种子归类" : "谱聚类") + "）的判定阵营着色，红虚线＝错分并旁注史实。";
    $("#rankFoot").textContent = (q
      ? "搜索到 " + filtered.length + " 位人物；点击任意行查看档案。"
      : state.showAll
        ? "全部 " + n + " 位人物。度中心性与 PageRank 同序；特征向量后的小字是它在该指标下的名次，红色表示与度名次不同。"
        : "显示度中心性前 " + list.length + " 位（共 " + n + " 位）。勾选“显示全部 50 人”查看完整榜单；点击任意行查看档案。") + " " + rule;
  }

  /* ------------------------------------------------------------ 人物档案 */
  function renderProfile() {
    const d = state.data;
    const name = state.selected;
    const r = name ? d.ranking.find((x) => x.name === name) : null;
    const card = $("#profileCard");
    if (!r) {
      card.hidden = true;
      $("#clickTip").hidden = false;
      return;
    }
    card.hidden = false;
    $("#clickTip").hidden = true;
    $("#pfDot").style.background = CAMP_COLOR[r.camp];
    $("#pfName").textContent = r.name;
    $("#pfCamp").textContent = "史实阵营：" + r.camp;
    $("#pfJudge").innerHTML = r.correct
      ? '判定为 <b>' + r.pred + '</b> · <span class="good">✓ 与史实一致</span>'
      : '判定为 <b>' + r.pred + '</b> · <span class="bad">✗ 史实为 ' + r.camp + "</span>";
    $("#pfMetrics").innerHTML =
      '<div class="pf-metric"><small>度中心性</small><b>' + fmtInt(r.deg) + '</b><span>第 ' + r.rdeg + " 名</span></div>" +
      '<div class="pf-metric"><small>特征向量</small><b>' + r.eig.toFixed(4) + '</b><span>第 ' + r.reig + " 名</span></div>" +
      '<div class="pf-metric"><small>PageRank</small><b>' + r.pr.toFixed(4) + '</b><span>第 ' + r.rpr + " 名</span></div>";

    const box = $("#pfScores");
    if (d.meta.mode === "seed") {
      const sc = d.camp.seed_scores[r.name] || [0, 0, 0];
      const sd = (d.seeds || []).map((s) => s.name);
      const mx = Math.max.apply(null, sc.concat([1]));
      let h = '<p class="pf-note">与三位种子的同段共现次数（最大者即判定）</p>';
      sc.forEach((v, i) => {
        const isMax = v === mx && sc.filter((x) => x === mx).length === 1;
        h += '<div class="pf-score-row' + (isMax ? " max" : "") + '"><span>' + esc(sd[i] || DEFAULT_SEEDS[i]) + '</span>' +
          '<div class="bar-track"><div class="bar-fill" style="width:' + (mx ? (v / mx * 100) : 0) + '%"></div></div><b>' + v + "</b></div>";
      });
      box.innerHTML = h;
    } else {
      box.innerHTML = '<p class="pf-note">谱聚类只用 W 的低端谱，不使用阵营标签：该人物落在簇 ' + r.cluster +
        "，按 6 种映射中最优的一种换算为 <b>" + r.pred + "</b>。</p>";
    }
  }

  /* ------------------------------------------------------------ 阵营面板 */
  function renderCamp() {
    const d = state.data, c = d.camp, m = d.meta;
    const mode = m.mode;
    const sd = d.seeds || [];
    $("#campModeNote").textContent = mode === "seed"
      ? "种子：" + sd.map((s) => s.name + "→" + s.camp).join(" · ") + "；其余 " + c.n_ns + " 人各归共现最多的种子"
      : "无标签：L_sym 第 2、3 特征向量 + k-means；λ₂(L_sym) = " + (m.lambda2_Lsym != null ? m.lambda2_Lsym.toFixed(4) : "—");

    const conf = c.conf;
    const rowTotal = conf.map((row) => row.reduce((a, b) => a + b, 0));
    const maxCount = Math.max.apply(null, conf.flat().concat([1]));
    let html = '<div class="conf-head">真实 ＼ 判定</div>';
    CAMPS.forEach((camp) => {
      html += '<div class="conf-head"><span class="dot ' + CAMP_CLASS[camp] + '"></span>' + camp + "</div>";
    });
    CAMPS.forEach((camp, i) => {
      html += '<div class="conf-head conf-rowhead"><span class="dot ' + CAMP_CLASS[camp] + '"></span>真实 ' + camp + "</div>";
      CAMPS.forEach((pred, j) => {
        const v = conf[i][j];
        const frac = rowTotal[i] ? v / rowTotal[i] : 0;
        const alpha = v === 0 ? 0.045 : 0.10 + 0.62 * (v / maxCount);
        const rgb = CAMP_COLOR[pred] === "#b23a2b" ? "178,58,43" : CAMP_COLOR[pred] === "#2f5d7c" ? "47,93,124" : "47,125,95";
        const dark = alpha > 0.46;
        html += '<div class="conf-cell ' + (dark ? "" : "light") + '" style="background:rgba(' + rgb + "," + alpha.toFixed(2) + ");color:" + (dark ? "#fffaf0" : "#221e18") +
          '" title="真实' + camp + " → 判" + pred + "：" + v + ' 人">' + v + "<small>" + Math.round(frac * 100) + "%</small></div>";
      });
    });
    $("#confMatrix").innerHTML = html;

    $("#recallBars").innerHTML = CAMPS.map((camp, i) => {
      const total = rowTotal[i], hit = conf[i][i];
      const frac = total ? hit / total : 0;
      return '<div class="recall-item"><span><span class="dot ' + CAMP_CLASS[camp] + '"></span>' + camp + " 召回</span>" +
        '<div class="recall-track"><div class="recall-fill" style="width:' + (frac * 100).toFixed(1) + "%;background:" + CAMP_COLOR[camp] + '"></div></div>' +
        "<span><b>" + hit + "/" + total + "</b>（" + pct(frac) + "）</span></div>";
    }).join("");

    $("#groupSizesNote").textContent = CAMPS.map((x) => "判" + x + " " + c.sizes[x] + " 人").join(" · ");
    const byName = {};
    d.ranking.forEach((r) => { byName[r.name] = r; });
    $("#campGroups").innerHTML = CAMPS.map((camp) => {
      const members = c.groups[camp] || [];
      const chips = members.map((nm) => {
        const r = byName[nm];
        const wrong = r && !r.correct;
        const tip = nm + "：判定 " + camp + " · 史实 " + (r ? r.camp : "?") + (wrong ? "（错分）" : "（正确）");
        return '<button type="button" class="chip-btn' + (wrong ? " wrong" : "") + '" data-char="' + esc(nm) + '" data-tip="' + esc(tip) + '">' +
          '<span class="mini-dot ' + CAMP_CLASS[r ? r.camp : camp] + '"></span>' + esc(nm) + "</button>";
      }).join("");
      return '<div class="camp-group"><div class="group-head"><strong style="color:' + CAMP_COLOR[camp] + '">判定为' + camp + "</strong><span>" + members.length + " 人</span></div>" +
        '<div class="group-chips">' + chips + "</div></div>";
    }).join("");

    const errs = c.errors || [];
    $("#errorTitle").textContent = "错分人物（" + errs.length + " 人）";
    $("#errorList").innerHTML = errs.length
      ? errs.map((e) => '<span class="err-chip"><b>' + esc(e.name) + "</b> " + e.true + "→" + e.pred + "</span>").join("")
      : '<span class="fine" style="margin:0">全部命中。</span>';

    let foot;
    if (mode === "seed") {
      foot = "种子 3 人锁定本阵营、必然算对；剔除后其余 " + c.n_ns + " 人命中 " + c.hits_ns + "/" + c.n_ns +
        "（" + pct(c.acc_ns) + "）。" + (c.acc_cos != null ? "度归一化（余弦）变体整体命中 " + pct(c.acc_cos) + "。" : "");
    } else {
      foot = "簇编号 0/1/2 本身没有含义：这里枚举 6 种“簇→阵营”映射，取命中最多的一种后换算成蜀/魏/吴。它是事后对齐，不是有监督预测准确率。";
    }
    $("#campFoot").textContent = foot;
  }

  /* ------------------------------------------------------------ 六窗口对照 */
  function renderCompare() {
    const res = state.compare;
    if (!res || res.mode !== state.mode) return;
    if (state.mode === "seed" && res.seeds && res.seeds.join(",") !== state.seeds.join(",")) return;
    const rows = res.rows;
    const cur = state.window;
    const mode = state.mode;

    /* --- 折线图 --- */
    (function lineChart() {
      const W = 620, H = 270, L = 46, R = 18, T = 34, B = 40;
      const yMin = 0.84, yMax = 1.01;
      const ticks = [0.85, 0.90, 0.95, 1.00];
      const x = (i) => L + (i + 0.5) * (W - L - R) / rows.length;
      const y = (v) => T + (1 - (v - yMin) / (yMax - yMin)) * (H - T - B);
      const slot = (W - L - R) / rows.length;
      let s = '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="六窗口排序一致性折线图">';
      // 图例
      s += '<line x1="' + L + '" y1="14" x2="' + (L + 18) + '" y2="14" stroke="#2f5d7c" stroke-width="2.2"/><circle cx="' + (L + 9) + '" cy="14" r="4" fill="#2f5d7c"/>';
      s += '<text x="' + (L + 24) + '" y="18" font-size="10.5" fill="#3a332a">ρ(度/PR, 特征向量)</text>';
      s += '<line x1="' + (L + 190) + '" y1="14" x2="' + (L + 208) + '" y2="14" stroke="#b23a2b" stroke-width="1.6" stroke-dasharray="4 3"/>';
      s += '<text x="' + (L + 214) + '" y="18" font-size="10.5" fill="#3a332a">度–PageRank 恒为 1.000</text>';
      ticks.forEach((t) => {
        s += '<line x1="' + L + '" y1="' + y(t).toFixed(1) + '" x2="' + (W - R) + '" y2="' + y(t).toFixed(1) + '" stroke="#e2d8c4" stroke-width="1" stroke-dasharray="2 4"/>';
        s += '<text x="' + (L - 7) + '" y="' + (y(t) + 3.5).toFixed(1) + '" text-anchor="end" font-size="10" fill="#9c907d">' + t.toFixed(2) + "</text>";
      });
      rows.forEach((r, i) => {
        if (r.window === cur) {
          s += '<rect x="' + (x(i) - slot / 2 + 2).toFixed(1) + '" y="' + (T - 4) + '" width="' + (slot - 4).toFixed(1) + '" height="' + (H - T - B + 8) + '" rx="7" fill="rgba(178,58,43,0.07)"/>';
        }
      });
      // 1.000 虚线
      s += '<line x1="' + L + '" y1="' + y(1).toFixed(1) + '" x2="' + (W - R) + '" y2="' + y(1).toFixed(1) + '" stroke="#b23a2b" stroke-width="1.5" stroke-dasharray="5 4" opacity="0.8"/>';
      // 折线
      const pts = rows.map((r, i) => x(i).toFixed(1) + "," + y(r.rho_deg_eig).toFixed(1)).join(" ");
      s += '<polyline points="' + pts + '" fill="none" stroke="#2f5d7c" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>';
      rows.forEach((r, i) => {
        const cx = x(i), cy = y(r.rho_deg_eig);
        const active = r.window === cur;
        s += '<circle cx="' + cx.toFixed(1) + '" cy="' + cy.toFixed(1) + '" r="' + (active ? 6.4 : 4.6) + '" fill="' + (active ? "#b23a2b" : "#2f5d7c") + '" stroke="#fbf7ee" stroke-width="1.8"/>';
        s += '<text x="' + cx.toFixed(1) + '" y="' + (cy - 11).toFixed(1) + '" text-anchor="middle" font-size="10.5" font-weight="600" fill="' + (active ? "#b23a2b" : "#3a332a") + '">' + r.rho_deg_eig.toFixed(3) + "</text>";
        s += '<text x="' + cx.toFixed(1) + '" y="' + (H - 16) + '" text-anchor="middle" font-size="10.8" fill="' + (active ? "#b23a2b" : "#5b5347") + '" font-weight="' + (active ? 700 : 400) + '">' + winShort(r) + "</text>";
      });
      // 点击区
      rows.forEach((r, i) => {
        const tip = r.label + "\nρ = " + r.rho_deg_eig.toFixed(3) + " · 命中率 " + pct(r.acc);
        s += '<rect x="' + (x(i) - slot / 2).toFixed(1) + '" y="' + T + '" width="' + slot.toFixed(1) + '" height="' + (H - T - B) + '" fill="transparent" data-window-pick="' + r.window + '" data-tip="' + esc(tip) + '" style="cursor:pointer"/>';
      });
      s += "</svg>";
      $("#compLine").innerHTML = s;
    })();

    /* --- 柱状图 --- */
    (function barChart() {
      const W = 620, H = 270, L = 44, R = 14, T = 34, B = 40;
      const yMin = 40, yMax = 92;
      const ticks = [40, 50, 60, 70, 80, 90];
      const slot = (W - L - R) / rows.length;
      const xc = (i) => L + (i + 0.5) * slot;
      const y = (v) => T + (1 - (v - yMin) / (yMax - yMin)) * (H - T - B);
      const hasAlt = mode === "seed";
      const barW = hasAlt ? Math.min(17, slot * 0.26) : Math.min(26, slot * 0.42);
      let s = '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="六窗口阵营命中率柱状图">';
      if (hasAlt) {
        s += '<rect x="' + L + '" y="9" width="9" height="9" rx="2" fill="#2f5d7c"/><text x="' + (L + 13) + '" y="18" font-size="10.5" fill="#3a332a">直接种子归类</text>';
        s += '<rect x="' + (L + 110) + '" y="9" width="9" height="9" rx="2" fill="#2f7d5f"/><text x="' + (L + 124) + '" y="18" font-size="10.5" fill="#3a332a">度归一化变体</text>';
      } else {
        s += '<rect x="' + L + '" y="9" width="9" height="9" rx="2" fill="#2f5d7c"/><text x="' + (L + 13) + '" y="18" font-size="10.5" fill="#3a332a">谱聚类命中率（无标签）</text>';
      }
      ticks.forEach((t) => {
        s += '<line x1="' + L + '" y1="' + y(t).toFixed(1) + '" x2="' + (W - R) + '" y2="' + y(t).toFixed(1) + '" stroke="#e2d8c4" stroke-width="1" stroke-dasharray="2 4"/>';
        s += '<text x="' + (L - 7) + '" y="' + (y(t) + 3.5).toFixed(1) + '" text-anchor="end" font-size="10" fill="#9c907d">' + t + "%</text>";
      });
      rows.forEach((r, i) => {
        const active = r.window === cur;
        if (active) {
          s += '<rect x="' + (xc(i) - slot / 2 + 2).toFixed(1) + '" y="' + (T - 4) + '" width="' + (slot - 4).toFixed(1) + '" height="' + (H - T - B + 8) + '" rx="7" fill="rgba(178,58,43,0.07)"/>';
        }
        const v1 = r.acc * 100;
        const y1 = y(v1);
        if (hasAlt) {
          const v2 = (r.acc_alt != null ? r.acc_alt : 0) * 100;
          const y2 = y(v2);
          const x1 = xc(i) - barW - 1.5, x2 = xc(i) + 1.5;
          s += '<rect x="' + x1.toFixed(1) + '" y="' + y1.toFixed(1) + '" width="' + barW.toFixed(1) + '" height="' + Math.max(1, y(yMin) - y1).toFixed(1) + '" rx="3" fill="#2f5d7c"/>';
          s += '<rect x="' + x2.toFixed(1) + '" y="' + y2.toFixed(1) + '" width="' + barW.toFixed(1) + '" height="' + Math.max(1, y(yMin) - y2).toFixed(1) + '" rx="3" fill="#2f7d5f"/>';
          s += '<text x="' + (x1 + barW / 2).toFixed(1) + '" y="' + (y1 - 4).toFixed(1) + '" text-anchor="middle" font-size="9.8" fill="#2f5d7c">' + v1.toFixed(0) + "</text>";
          s += '<text x="' + (x2 + barW / 2).toFixed(1) + '" y="' + (y2 - 4).toFixed(1) + '" text-anchor="middle" font-size="9.8" fill="#2f7d5f">' + v2.toFixed(0) + "</text>";
        } else {
          const bw = Math.min(26, slot * 0.42);
          s += '<rect x="' + (xc(i) - bw / 2).toFixed(1) + '" y="' + y1.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="' + Math.max(1, y(yMin) - y1).toFixed(1) + '" rx="3" fill="' + (active ? "#b23a2b" : "#2f5d7c") + '"/>';
          s += '<text x="' + xc(i).toFixed(1) + '" y="' + (y1 - 5).toFixed(1) + '" text-anchor="middle" font-size="10" font-weight="600" fill="' + (active ? "#b23a2b" : "#2f5d7c") + '">' + v1.toFixed(0) + "</text>";
        }
        s += '<text x="' + xc(i).toFixed(1) + '" y="' + (H - 16) + '" text-anchor="middle" font-size="10.8" fill="' + (active ? "#b23a2b" : "#5b5347") + '" font-weight="' + (active ? 700 : 400) + '">' + winShort(r) + "</text>";
      });
      rows.forEach((r, i) => {
        const tip = r.label + "\n直接 " + pct(r.acc) + (hasAlt && r.acc_alt != null ? " · 余弦 " + pct(r.acc_alt) : "");
        s += '<rect x="' + (xc(i) - slot / 2).toFixed(1) + '" y="' + T + '" width="' + slot.toFixed(1) + '" height="' + (H - T - B) + '" fill="transparent" data-window-pick="' + r.window + '" data-tip="' + esc(tip) + '" style="cursor:pointer"/>';
      });
      s += "</svg>";
      $("#compBar").innerHTML = s;
      $("#compBarTitle").textContent = hasAlt ? "阵营命中率（直接 vs 度归一化）" : "阵营命中率（谱聚类）";
    })();

    /* --- 对照表 --- */
    const hasAlt = mode === "seed";
    const head = "<tr><th>窗口</th><th class='num'>单元</th><th class='num'>边</th><th class='num'>密度</th><th class='num'>命中率</th>" +
      (hasAlt ? "<th class='num'>余弦变体</th>" : "") + "<th>前四（特征向量）</th></tr>";
    const body = rows.map((r) =>
      '<tr class="clickable' + (r.window === cur ? " current-window" : "") + '" data-window-pick="' + r.window + '">' +
      "<td>" + r.label + "</td>" +
      '<td class="num">' + fmtInt(r.units) + "</td>" +
      '<td class="num">' + fmtInt(r.edges) + "</td>" +
      '<td class="num">' + r.density.toFixed(3) + "</td>" +
      '<td class="num">' + pct(r.acc) + "</td>" +
      (hasAlt ? '<td class="num">' + (r.acc_alt != null ? pct(r.acc_alt) : "—") + "</td>" : "") +
      "<td>" + esc(r.top4.join("、")) + "</td></tr>"
    ).join("");
    $("#compTable").innerHTML = "<thead>" + head + "</thead><tbody>" + body + "</tbody>";
  }

  function applyCustomChunk(n) {
    if (!isFinite(n)) n = 300;
    n = Math.max(20, Math.min(3000, Math.round(n)));
    $("#chunkInput").value = n;
    $("#chunkRange").value = Math.min(2000, Math.max(20, n));
    state.customChunk = n;
    const key = "fixed" + n;
    if (state.window === key) {
      updateWindowUI();
      if (state.compareFor !== compareTag()) loadCompare();
      return;
    }
    state.window = key;
    updateWindowUI();
    runAnalysis();
  }

  /* ------------------------------------------------------------ 事件 */
  function bindEvents() {
    $("#modeSeg").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-mode]");
      if (b) setMode(b.dataset.mode);
    });
    if ($("#seedPresets")) {
      $("#seedPresets").addEventListener("click", (e) => {
        const b = e.target.closest("button[data-preset]");
        if (!b) return;
        const p = (state.seedPresets || []).find((x) => x.id === b.dataset.preset);
        if (p) setSeeds(p.seeds);
      });
    }
    [["#seedShu", 0], ["#seedWei", 1], ["#seedWu", 2]].forEach(([sel, i]) => {
      const el = $(sel);
      if (el) el.addEventListener("change", (e) => {
        const next = state.seeds.slice();
        next[i] = e.target.value;
        setSeeds(next);
      });
    });
    $("#winGrid").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-window]");
      if (b) setWindow(b.dataset.window);
    });
    $("#runBtn").addEventListener("click", () => runAnalysis());
    $("#searchInput").addEventListener("input", (e) => {
      state.search = e.target.value;
      renderRankTable();
    });
    $("#showAll").addEventListener("change", (e) => {
      state.showAll = e.target.checked;
      renderRankTable();
    });
    $("#profileClose").addEventListener("click", () => {
      state.selected = null;
      renderProfile();
      renderRankChart();
      renderRankTable();
    });

    $("#rankViewSeg").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-view]");
      if (!b || b.dataset.view === state.rankView) return;
      state.rankView = b.dataset.view;
      $$("#rankViewSeg button").forEach((x) => x.classList.toggle("on", x === b));
      renderRankChart();
    });
    $("#rankTopSeg").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-top]");
      if (!b) return;
      state.rankTop = parseInt(b.dataset.top, 10);
      $$("#rankTopSeg button").forEach((x) => x.classList.toggle("on", x === b));
      renderRankChart();
    });

    const chunkRange = $("#chunkRange"), chunkInput = $("#chunkInput");
    chunkRange.addEventListener("input", () => { chunkInput.value = chunkRange.value; });
    chunkRange.addEventListener("change", () => applyCustomChunk(parseInt(chunkRange.value, 10)));
    chunkInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); applyCustomChunk(parseInt(chunkInput.value, 10)); }
    });
    $("#chunkApply").addEventListener("click", () => applyCustomChunk(parseInt(chunkInput.value, 10)));
    $("#extraPresets").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-chunk]");
      if (b) applyCustomChunk(parseInt(b.dataset.chunk, 10));
    });

    document.addEventListener("click", (e) => {
      const pick = e.target.closest("[data-window-pick]");
      if (pick) {
        setWindow(pick.getAttribute("data-window-pick"), true);
        return;
      }
      const charEl = e.target.closest("[data-char]");
      if (charEl) {
        selectProfile(charEl.getAttribute("data-char"));
      }
    });

    // tooltip（只有带 data-tip 的元素）
    const tip = $("#tooltip");
    document.addEventListener("pointermove", (e) => {
      const el = e.target.closest ? e.target.closest("[data-tip]") : null;
      if (!el) { tip.classList.remove("show"); return; }
      tip.textContent = el.getAttribute("data-tip");
      tip.classList.add("show");
      const pad = 14;
      const r = tip.getBoundingClientRect();
      let x = e.clientX + pad, y = e.clientY + pad;
      if (x + r.width > window.innerWidth - 8) x = e.clientX - r.width - pad;
      if (y + r.height > window.innerHeight - 8) y = e.clientY - r.height - pad;
      tip.style.left = Math.max(4, x) + "px";
      tip.style.top = Math.max(4, y) + "px";
    });
    document.addEventListener("pointerleave", () => tip.classList.remove("show"));
    window.addEventListener("scroll", () => tip.classList.remove("show"), { passive: true });
  }

  function selectProfile(name) {
    state.selected = name;
    renderRankTable();
    renderProfile();
    renderRankChart();
    if (window.innerWidth < 900) {
      $("#profileCard").scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  }

  /* ------------------------------------------------------------ 启动 */
  document.addEventListener("DOMContentLoaded", async () => {
    bindEvents();
    updateModeUI();
    updateWindowUI();
    await loadMeta();
    renderSeedUI();
    runAnalysis();
  });
})();
