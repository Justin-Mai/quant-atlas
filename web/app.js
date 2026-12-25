/* ==========================================================================
   Quant Atlas v2.0 — Interactive Quantitative Observatory Engine
   Features: Lazy Tab Charting, URL Hash Routing, Custom Ratio Synthesizer,
   Cross-Asset Correlation Matrix, Global Command Palette (Ctrl+K),
   Modern Accessible Sortable Tables, Historical Time-Travel, Full Color Sync
   ========================================================================== */

const STORAGE_KEYS = {
  theme: "qa_theme",
  colorMode: "qa_color_mode",
  pinnedRatios: "qa_pinned_custom_ratios_v1",
};

const TAB_SLUGS = {
  overview: "panel-overview",
  valuation: "panel-valuation",
  ratios: "panel-ratios",
  sentiment: "panel-sentiment",
  factors: "panel-factors",
  encyclopedia: "panel-encyclopedia",
};
const PANEL_TO_SLUG = Object.fromEntries(Object.entries(TAB_SLUGS).map(([k, v]) => [v, k]));

const STATE = {
  data: null,
  encyclopedia: [],
  encyById: {},
  assets: [],
  historyDates: [],
  activeHistoryDate: "latest",
  activeTab: "panel-overview",
  dirtyCharts: new Set(["panel-overview", "panel-valuation", "panel-ratios", "panel-sentiment", "panel-factors"]),
  selectedRatioId: "ratio_div_star50",
  activeCustomRatio: null,
  pinnedCustomSpecs: [], // [{num, den, scale}]
  pinnedRatiosData: [],  // resolved ratio objects from /api/custom-ratio
  ratioMarketFilter: "ALL",
  ratioViewMode: "raw",       // "raw" | "zscore"
  ratioRangeBars: 0,          // 0 = ALL, 126 = 6M, 252 = 1Y, 756 = 3Y
  ratioLogScale: false,
  cnValMode: "buffett",       // "buffett" | "below_net" | "all_a_pe"
  cnBreadthMode: "turnover_share", // "turnover_share" | "high_low"
  bondMode: "us_spread",      // "us_spread" | "cn_us" | "dxy"
  cnSentChartMode: "congestion", // "congestion" | "margin" | "collateral"
  cnIndSort: "pct",           // "pct" | "net_inflow_yi" | "up_ratio"
  cnIndQuery: "",
  usVolMode: "vix_term",      // "vix_term" | "skew"
  corrWindow: "d60",          // "d60" | "d250"
  factorMarketFilter: "ALL",
  techMarketFilter: "ALL",
  encyCategory: "ALL",
  encyQuery: "",
  cmdItems: [],
  cmdActiveIdx: 0,
  charts: {},
  refreshTimer: null,
  currentReportMd: "",
};

// ---------------------------------------------------------------------------
// Utility Helpers
// ---------------------------------------------------------------------------
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

function esc(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function fmt(val, digits = 2, suffix = "") {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
  return `${Number(val).toFixed(digits)}${suffix}`;
}

function fmtSigned(val, digits = 2, suffix = "%") {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
  const n = Number(val);
  return `${n >= 0 ? "+" : ""}${n.toFixed(digits)}${suffix}`;
}

function signClass(val) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "muted";
  return Number(val) >= 0 ? "up" : "down";
}

function scoreColor(score) {
  if (score === null || score === undefined) return "#9ba5b5";
  const s = Number(score);
  if (s <= 25) return "#38bdf8";
  if (s <= 45) return "#2ec486";
  if (s <= 65) return "#d8a956";
  if (s <= 80) return "#e8a838";
  return "#ec5b5b";
}

function mktClass(mkt) {
  if (mkt === "A股") return "cn";
  if (mkt === "美股") return "us";
  return "global";
}

function chartPalette() {
  const isLight = document.documentElement.dataset.theme === "light";
  const isUs = document.documentElement.dataset.colorMode === "us";
  const red = isLight ? "#cf3434" : "#ec5b5b";
  const green = isLight ? "#148f5c" : "#2ec486";
  return {
    isLight,
    isUs,
    text: isLight ? "#4e5868" : "#9ba5b5",
    ink: isLight ? "#171c24" : "#efeae0",
    grid: isLight ? "rgba(23,28,36,0.09)" : "rgba(224,212,188,0.09)",
    accent: isLight ? "#9b6c1d" : "#d8a956",
    blue: isLight ? "#1d6fa5" : "#4fa8e8",
    green,
    red,
    up: isUs ? green : red,
    down: isUs ? red : green,
    upArea: isUs ? "rgba(46,196,134,0.14)" : "rgba(236,91,91,0.13)",
    downArea: isUs ? "rgba(236,91,91,0.13)" : "rgba(46,196,134,0.14)",
    amber: isLight ? "#b9770e" : "#e8a838",
    purple: isLight ? "#7c4dff" : "#a78bfa",
    teal: isLight ? "#0e8a8a" : "#2dd4bf",
    bgTip: isLight ? "rgba(255,253,249,0.96)" : "rgba(15,20,28,0.95)",
    borderTip: isLight ? "rgba(23,28,36,0.18)" : "rgba(216,169,86,0.35)",
  };
}

function getChart(domId) {
  const el = document.getElementById(domId);
  if (!el || el.offsetParent === null || typeof window.echarts === "undefined") return null;
  let inst = STATE.charts[domId];
  if (!inst || inst.isDisposed()) {
    inst = window.echarts.init(el, null, { renderer: "canvas" });
    STATE.charts[domId] = inst;
  }
  return inst;
}

function markAllChartsDirty() {
  STATE.dirtyCharts = new Set(["panel-overview", "panel-valuation", "panel-ratios", "panel-sentiment", "panel-factors"]);
}

function resizeVisibleCharts() {
  for (const [id, inst] of Object.entries(STATE.charts)) {
    const el = document.getElementById(id);
    if (el && el.offsetParent !== null && !inst.isDisposed()) {
      inst.resize();
    }
  }
}

function renderSparkSVG(points, isUp) {
  if (!points || points.length < 2) return "";
  const vals = points.map((p) => Number(p[1]));
  const min = Math.min(...vals);
  const max = Math.max(...vals);
  const span = max - min || 1;
  const w = 160;
  const h = 32;
  const coords = vals.map((v, i) => {
    const x = (i / (vals.length - 1)) * w;
    const y = h - 3 - ((v - min) / span) * (h - 6);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });
  const stroke = isUp ? "var(--color-up)" : "var(--color-down)";
  return `<svg class="spark-svg" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">
    <polyline fill="none" stroke="${stroke}" stroke-width="1.6" points="${coords.join(" ")}" />
  </svg>`;
}

// ---------------------------------------------------------------------------
// Modern Web Guidance Compliant Sortable Table Engine
// ---------------------------------------------------------------------------
const _collator = new Intl.Collator("zh-CN", { numeric: true, sensitivity: "base" });

function reorderRowsDOM(tbody, orderedRows) {
  for (const row of orderedRows) {
    if (typeof tbody.moveBefore === "function") tbody.moveBefore(row, null);
    else tbody.appendChild(row);
  }
}

function sortTableByButton(table, button) {
  const th = button.closest("th");
  const tbody = table.tBodies[0];
  if (!th || !tbody) return;

  const colIdx = th.cellIndex;
  const colType = th.dataset.type || "text";
  const prev = th.getAttribute("aria-sort");
  // Numeric columns default to descending on first click (highest first); text ascending
  let nextDir;
  if (!prev) nextDir = colType === "number" ? "descending" : "ascending";
  else nextDir = prev === "ascending" ? "descending" : "ascending";

  for (const header of table.tHead.rows[0].cells) header.removeAttribute("aria-sort");
  th.setAttribute("aria-sort", nextDir);

  const factor = nextDir === "ascending" ? 1 : -1;
  const rows = Array.from(tbody.rows).map((row) => {
    const cell = row.cells[colIdx];
    const raw = cell?.dataset.value ?? cell?.textContent?.trim() ?? "";
    const num = colType === "number" ? Number(raw) : NaN;
    return { row, raw, num, missing: raw === "" || raw === "—" || (colType === "number" && Number.isNaN(num)) };
  });

  rows.sort((a, b) => {
    if (a.missing && b.missing) return 0;
    if (a.missing) return 1;
    if (b.missing) return -1;
    if (colType === "number") return factor * (a.num - b.num);
    return factor * _collator.compare(a.raw, b.raw);
  });

  reorderRowsDOM(tbody, rows.map((x) => x.row));
  const statusEl = $("#a11y-status");
  if (statusEl) {
    const dirLabel = nextDir === "ascending" ? "升序" : "降序";
    statusEl.textContent = `已按${button.textContent.trim()}${dirLabel}排列，共 ${rows.length} 行`;
  }
}

function wireSortableTables() {
  const hasInvoker = "commandForElement" in HTMLButtonElement.prototype;
  for (const table of $$("table.sortable")) {
    table.addEventListener("command", (event) => {
      if (event.command === "--sort" && event.source) {
        sortTableByButton(table, event.source);
      }
    });
    if (!hasInvoker) {
      for (const btn of $$('thead button[command="--sort"]', table)) {
        btn.addEventListener("click", () => sortTableByButton(table, btn));
      }
    }
  }
}

// ---------------------------------------------------------------------------
// Dialog Fallbacks & Native <dialog> Inspector
// ---------------------------------------------------------------------------
function installDialogOutsideClickFallback() {
  if (!("closedBy" in HTMLDialogElement.prototype)) {
    const outside = (e, dialog) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    for (const dialog of $$('dialog[closedby="any"]')) {
      let pressedOutside = false;
      dialog.addEventListener("pointerdown", (e) => { pressedOutside = outside(e, dialog); });
      dialog.addEventListener("pointerup", (e) => { if (pressedOutside && outside(e, dialog)) dialog.close(); });
    }
  }
}

function getAllRatios() {
  const base = STATE.data?.ratios || [];
  const pinned = STATE.pinnedRatiosData || [];
  const out = [...base];
  const seen = new Set(base.map((r) => r.id));
  for (const p of pinned) {
    if (!seen.has(p.id)) {
      out.push(p);
      seen.add(p.id);
    }
  }
  if (STATE.activeCustomRatio && !seen.has(STATE.activeCustomRatio.id)) {
    out.unshift(STATE.activeCustomRatio);
  }
  return out;
}

function getLiveReadingForEncyclopedia(id) {
  const d = STATE.data;
  if (!d) return null;
  const cnVal = d.cn?.valuation || {};
  const cnSent = d.cn?.sentiment || {};
  const usMac = d.us?.macro || {};
  const fg = d.us?.fear_greed || {};

  const ratio = (d.ratios || []).find((r) => r.encyclopedia_id === id || r.id === id);
  if (ratio) {
    return {
      value: `${fmt(ratio.latest, 4)} (Z=${fmtSigned(ratio.zscore, 2, "σ")})`,
      extra: `历史分位 ${fmt(ratio.percentile_all, 1, "%")} · ${ratio.regime} (${ratio.latest_date})`,
      ratioId: ratio.id,
    };
  }
  if (id === "cn_erp" && cnVal.erp) {
    return { value: `${fmt(cnVal.erp.latest, 2, "%")}`, extra: `10年历史分位 ${fmt(cnVal.erp.percentile, 1, "%")} (${cnVal.erp.date})` };
  }
  if (id === "cn_buffett" && cnVal.buffett) {
    return { value: `${fmt(cnVal.buffett.latest, 2, "%")}`, extra: `10年历史分位 ${fmt(cnVal.buffett.percentile, 1, "%")} (${cnVal.buffett.date})` };
  }
  if (id === "cn_below_net" && cnVal.below_net) {
    return { value: `${fmt(cnVal.below_net.latest, 2, "%")} (${cnVal.below_net.below_count}家)`, extra: `10年历史分位 ${fmt(cnVal.below_net.percentile, 1, "%")}` };
  }
  if (id === "cn_m1_m2" && cnVal.m1_m2) {
    return { value: `${fmtSigned(cnVal.m1_m2.latest, 2, "%")}`, extra: `M1 ${fmt(cnVal.m1_m2.m1, 2, "%")} vs M2 ${fmt(cnVal.m1_m2.m2, 2, "%")} (${cnVal.m1_m2.date})` };
  }
  if (id === "cn_bond_10y" && cnVal.cn10y) {
    return { value: `${fmt(cnVal.cn10y.latest, 3, "%")}`, extra: `2Y ${fmt(cnVal.cn10y.cn2y, 3, "%")} · 10Y-2Y ${fmtSigned(cnVal.cn10y.spread_10_2, 2, "%")}` };
  }
  if (id === "cn_turnover_amount" && cnVal.congestion) {
    return { value: `拥挤度 ${fmt(cnVal.congestion.latest, 2, "%")}`, extra: `5年分位 ${fmt(cnVal.congestion.percentile, 1, "%")} · 实时成交额 ${fmt(cnSent.turnover?.total_yi, 0, "亿")}` };
  }
  if (id === "cn_margin" && cnVal.margin) {
    return { value: `${fmt(cnVal.margin.latest, 0, " 亿元")}`, extra: `5日变动 ${fmtSigned(cnVal.margin.chg_5d_yi, 1, "亿")} (${cnVal.margin.date})` };
  }
  if (id === "cn_margin_collateral" && cnVal.margin?.collateral_ratio !== undefined) {
    return { value: `${fmt(cnVal.margin.collateral_ratio, 1, "%")}`, extra: `融资余额 ${fmt(cnVal.margin.latest, 0, "亿")} (${cnVal.margin.date})` };
  }
  if (id === "cn_sentiment_limit" && cnSent.zt_count !== undefined) {
    return { value: `涨停 ${cnSent.zt_count} / 跌停 ${cnSent.dt_count}`, extra: `封板率 ${fmt(cnSent.seal_rate, 1, "%")} · 最高 ${cnSent.max_lb} 连板 (${cnSent.date})` };
  }
  if (id === "cn_breadth_adv_dec" && cnSent.market_activity) {
    const a = cnSent.market_activity;
    return { value: `涨 ${a.up} / 跌 ${a.down}`, extra: `上涨占比 ${a.up_ratio_pct}% (${a.timestamp})` };
  }
  if (id === "us_fear_greed" && fg.score !== undefined) {
    return { value: `${fmt(fg.score, 1)} (${fg.rating_cn})`, extra: `昨日 ${fmt(fg.previous_close, 1)} · 1月前 ${fmt(fg.previous_1_month, 1)}` };
  }
  if (id === "us_vix_term" && usMac.vix) {
    return { value: `VIX ${fmt(usMac.vix.latest, 2)} · 期限比 ${fmt(usMac.vix_term?.latest, 3, "x")}`, extra: usMac.vix_term?.status || "" };
  }
  if (id === "us_skew" && usMac.skew) {
    return { value: `${fmt(usMac.skew.latest, 2)}`, extra: `5年分位 ${fmt(usMac.skew.percentile, 1, "%")}` };
  }
  if (id === "us_yield_curve" && usMac.spread_10y_2y) {
    return { value: `10Y-2Y: ${fmtSigned(usMac.spread_10y_2y.latest, 2, "%")}`, extra: `10Y-3M: ${fmtSigned(usMac.spread_10y_3m?.latest, 2, "%")}` };
  }
  if (id === "us_dxy" && usMac.dxy) {
    return { value: `DXY ${fmt(usMac.dxy.latest, 2)}`, extra: `中美10Y利差 ${fmtSigned(usMac.cn_us_10y?.latest, 2, "%")}` };
  }
  if (id === "us_erp" && usMac.us_erp) {
    return {
      value: usMac.us_erp.latest !== null ? `${fmtSigned(usMac.us_erp.latest, 2, "%")}` : "—",
      extra: usMac.us_erp.spx_pe ? `标普PE ${usMac.us_erp.spx_pe} vs 美债10Y ${usMac.us_erp.us10y}%` : "",
    };
  }
  return null;
}

function openEncyclopediaModal(id) {
  const item = STATE.encyById[id];
  if (!item) return;
  const dialog = $("#ency-dialog");
  $("#ency-dialog-tags").innerHTML = `
    <span class="mkt-tag ${mktClass(item.market)}">${esc(item.market)}</span>
    <span class="mkt-tag">${esc(item.category)}</span>
    <span class="mkt-tag">${esc(item.horizon)}</span>
  `;
  $("#ency-dialog-title").textContent = item.name;
  $("#ency-dialog-en").textContent = item.en_name || "";

  const live = getLiveReadingForEncyclopedia(id);
  const liveHtml = live ? `
    <div class="stat-cell" style="border-color: var(--accent-border); background: var(--accent-soft);">
      <span class="ency-sec-title">当前实时观测读数</span>
      <div style="display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:0.5rem;">
        <div>
          <strong class="mono" style="font-size:1.1rem; color:var(--ink-primary);">${esc(live.value)}</strong>
          <div class="mono" style="font-size:0.78rem; color:var(--ink-secondary);">${esc(live.extra)}</div>
        </div>
        ${live.ratioId ? `<button type="button" class="primary-btn" data-jump-ratio="${esc(live.ratioId)}">前往比值大图 →</button>` : ""}
      </div>
    </div>
  ` : "";

  const sig = item.signals || {};
  $("#ency-dialog-body").innerHTML = `
    ${liveHtml}
    <div>
      <h2 class="ency-sec-title">一句话精要</h2>
      <p style="margin:0; font-size:0.92rem; color:var(--ink-primary);">${esc(item.summary)}</p>
    </div>
    <div>
      <h2 class="ency-sec-title">计算公式</h2>
      <div class="ency-formula">${esc(item.formula)}</div>
    </div>
    <div>
      <h2 class="ency-sec-title">底层逻辑与市场传导机制</h2>
      <p style="margin:0; color:var(--ink-secondary);">${esc(item.interpretation)}</p>
    </div>
    <div>
      <h2 class="ency-sec-title">多空极值与信号参考区间</h2>
      <div class="signal-box-grid">
        <div class="signal-box bull"><strong style="color:var(--sig-cool);">偏多 / 机会区</strong><p style="margin:0.3rem 0 0;">${esc(sig.bullish || "—")}</p></div>
        <div class="signal-box neut"><strong>中性均衡区</strong><p style="margin:0.3rem 0 0;">${esc(sig.neutral || "—")}</p></div>
        <div class="signal-box bear"><strong style="color:var(--sig-hot);">偏空 / 风险警示</strong><p style="margin:0.3rem 0 0;">${esc(sig.bearish || "—")}</p></div>
      </div>
    </div>
    <div class="pitfall-box">
      <strong style="color:var(--sig-warm);">⚠ 常见陷阱与失效场景：</strong>
      <span>${esc(item.pitfalls)}</span>
    </div>
    <div style="font-size:0.76rem; color:var(--ink-muted);">数据来源：${esc(item.data_source)}</div>
  `;

  const jumpBtn = $("#ency-dialog-body [data-jump-ratio]");
  if (jumpBtn) {
    jumpBtn.addEventListener("click", () => {
      const rid = jumpBtn.dataset.jumpRatio;
      dialog.close();
      jumpToRatio(rid);
    });
  }
  dialog.showModal();
}

// ---------------------------------------------------------------------------
// Global Command Palette (Ctrl+K / /)
// ---------------------------------------------------------------------------
function buildCommandItems(query) {
  const q = query.trim().toLowerCase();
  const items = [];

  // 1. Navigation tabs
  const navSpecs = [
    ["panel-overview", "全景驾驶舱", "双市场温度计 · 中美周期诊断 · 极值雷达"],
    ["panel-valuation", "长线估值与宏观", "ERP · 巴菲特指标 · 破净率 · M1-M2 · 美债利差"],
    ["panel-ratios", "网红比值实验室", "18组比值 + 55资产自定义合成器"],
    ["panel-sentiment", "短线情绪与宽度", "涨跌停连板 · 两融维持担保比 · 90行业热力 · CNN恐慌贪婪"],
    ["panel-factors", "量化因子与技术", "中美16因子 · 相关性矩阵 · 技术共振扫描"],
    ["panel-encyclopedia", "指标因子百科", `检索全部 ${STATE.encyclopedia.length} 条中文指标与因子详解`],
  ];
  for (const [panel, title, sub] of navSpecs) {
    items.push({ type: "tab", badge: "分区", title, sub, key: panel, hay: `${title} ${sub}`.toLowerCase() });
  }

  // 2. Ratios
  for (const r of getAllRatios()) {
    items.push({
      type: "ratio",
      badge: `${r.market}比值`,
      title: r.name,
      sub: `最新 ${fmt(r.latest, 4)} · 分位 ${fmt(r.percentile_all, 1, "%")} · Z=${fmtSigned(r.zscore, 2, "σ")}`,
      key: r.id,
      hay: `${r.name} ${r.en_name} ${r.market} ${r.group}`.toLowerCase(),
    });
  }

  // 3. Encyclopedia entries
  for (const e of STATE.encyclopedia) {
    items.push({
      type: "ency",
      badge: "百科",
      title: e.name,
      sub: `${e.market} · ${e.category} — ${e.summary}`,
      key: e.id,
      hay: `${e.name} ${e.en_name} ${e.market} ${e.category} ${e.summary} ${e.formula}`.toLowerCase(),
    });
  }

  const filtered = q ? items.filter((it) => it.hay.includes(q)) : items.slice(0, 18);
  return filtered.slice(0, 24);
}

function renderCommandResults() {
  const q = $("#cmd-input")?.value || "";
  STATE.cmdItems = buildCommandItems(q);
  STATE.cmdActiveIdx = Math.min(STATE.cmdActiveIdx, Math.max(0, STATE.cmdItems.length - 1));
  $("#cmd-count").textContent = `${STATE.cmdItems.length} 条匹配`;

  $("#cmd-results").innerHTML = STATE.cmdItems.length
    ? STATE.cmdItems.map((it, i) => `
        <button type="button" class="cmd-item ${i === STATE.cmdActiveIdx ? "selected" : ""}" role="option" aria-selected="${i === STATE.cmdActiveIdx}" data-cmd-idx="${i}">
          <div>
            <span class="cmd-item-title">${esc(it.title)}</span>
            <span class="cmd-item-sub">${esc(it.sub).slice(0, 74)}</span>
          </div>
          <span class="mkt-tag">${esc(it.badge)}</span>
        </button>
      `).join("")
    : `<div class="muted" style="padding:1rem; text-align:center;">未找到匹配项，试试搜索「红利」「创业板」「VIX」「相关性」「ERP」</div>`;
}

function executeCommandItem(item) {
  if (!item) return;
  $("#cmd-dialog")?.close();
  if (item.type === "tab") activateTab(item.key);
  else if (item.type === "ratio") jumpToRatio(item.key);
  else if (item.type === "ency") openEncyclopediaModal(item.key);
}

function openCommandPalette() {
  const dlg = $("#cmd-dialog");
  const input = $("#cmd-input");
  if (!dlg || !input) return;
  input.value = "";
  STATE.cmdActiveIdx = 0;
  renderCommandResults();
  dlg.showModal();
  input.focus();
}

// ---------------------------------------------------------------------------
// Simple Markdown -> HTML for Daily Report Modal
// ---------------------------------------------------------------------------
function renderBasicMarkdown(md) {
  const lines = md.split(/\r?\n/);
  const out = [];
  let inTable = false;
  let inList = false;

  const inline = (s) => esc(s)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>");

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].trim();
    if (!line) {
      if (inTable) { out.push("</tbody></table>"); inTable = false; }
      if (inList) { out.push("</ul>"); inList = false; }
      continue;
    }
    if (line.startsWith("|") && line.endsWith("|")) {
      const cells = line.slice(1, -1).split("|").map((c) => c.trim());
      if (cells.every((c) => /^:?-+:?$/.test(c))) continue;
      if (!inTable) {
        out.push("<table><thead><tr>" + cells.map((c) => `<th>${inline(c)}</th>`).join("") + "</tr></thead><tbody>");
        inTable = true;
      } else {
        out.push("<tr>" + cells.map((c) => `<td>${inline(c)}</td>`).join("") + "</tr>");
      }
      continue;
    }
    if (inTable) { out.push("</tbody></table>"); inTable = false; }
    if (line.startsWith("- ")) {
      if (!inList) { out.push("<ul>"); inList = true; }
      out.push(`<li>${inline(line.slice(2))}</li>`);
      continue;
    }
    if (inList) { out.push("</ul>"); inList = false; }
    if (line.startsWith("### ")) out.push(`<h3>${inline(line.slice(4))}</h3>`);
    else if (line.startsWith("## ")) out.push(`<h2>${inline(line.slice(3))}</h2>`);
    else if (line.startsWith("# ")) out.push(`<h1>${inline(line.slice(2))}</h1>`);
    else if (line.startsWith("> ")) out.push(`<blockquote style="margin:0.5rem 0;padding:0.4rem 0.8rem;border-inline-start:3px solid var(--accent);background:var(--bg-well);">${inline(line.slice(2))}</blockquote>`);
    else if (line === "---") out.push("<hr style='border:none;border-block-start:1px solid var(--border-subtle);margin:1rem 0;' />");
    else out.push(`<p style="margin:0.4rem 0;">${inline(line)}</p>`);
  }
  if (inTable) out.push("</tbody></table>");
  if (inList) out.push("</ul>");
  return out.join("\n");
}

async function openReportModal() {
  const dialog = $("#report-dialog");
  const select = $("#report-select");
  const body = $("#report-dialog-body");
  dialog.showModal();
  body.textContent = "加载每日简报中…";
  try {
    const res = await fetch("/api/reports");
    const json = await res.json();
    const reports = json.reports || [];
    if (!reports.length) {
      body.textContent = "暂无已生成的 Markdown 日报，请先点击刷新数据。";
      return;
    }
    select.innerHTML = reports.map((f) => `<option value="${esc(f)}">${esc(f.replace(".md", ""))}</option>`).join("");
    const loadOne = async (fname) => {
      const r = await fetch(`/api/reports/${encodeURIComponent(fname)}`);
      const text = await r.text();
      STATE.currentReportMd = text;
      body.innerHTML = renderBasicMarkdown(text);
    };
    select.onchange = () => loadOne(select.value);
    const copyBtn = $("#btn-copy-report");
    if (copyBtn) {
      copyBtn.onclick = async () => {
        if (!STATE.currentReportMd) return;
        try {
          await navigator.clipboard.writeText(STATE.currentReportMd);
          copyBtn.textContent = "已复制 ✓";
          setTimeout(() => { copyBtn.textContent = "复制 Markdown"; }, 1800);
        } catch {
          copyBtn.textContent = "复制失败";
        }
      };
    }
    await loadOne(reports[0]);
  } catch (err) {
    body.textContent = `加载日报失败：${err}`;
  }
}

// ---------------------------------------------------------------------------
// Tab Navigation & URL Hash Routing (Lazy Chart Hydration)
// ---------------------------------------------------------------------------
function updateUrlHash() {
  const slug = PANEL_TO_SLUG[STATE.activeTab] || "overview";
  const nextHash = STATE.activeTab === "panel-ratios" && STATE.selectedRatioId && !STATE.selectedRatioId.startsWith("custom__")
    ? `#${slug}/${STATE.selectedRatioId}`
    : `#${slug}`;
  if (window.location.hash !== nextHash) {
    history.replaceState(null, "", nextHash);
  }
}

function syncFromHash() {
  const raw = (window.location.hash || "").replace(/^#/, "");
  if (!raw) return;
  const [slug, sub] = raw.split("/");
  const panel = TAB_SLUGS[slug];
  if (sub && slug === "ratios") {
    STATE.selectedRatioId = sub;
  }
  if (panel) {
    activateTab(panel, { skipHash: true });
  }
}

function activateTab(panelId, opts = {}) {
  STATE.activeTab = panelId;
  for (const tab of $$("#main-tablist .nav-tab")) {
    const active = tab.dataset.panel === panelId;
    tab.setAttribute("aria-selected", active ? "true" : "false");
    if (active) tab.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
  for (const panel of $$(".tab-panel")) {
    panel.hidden = panel.id !== panelId;
  }
  if (!opts.skipHash) updateUrlHash();
  requestAnimationFrame(() => {
    renderActiveTabChartsIfNeeded();
    resizeVisibleCharts();
  });
}

function jumpToRatio(ratioId) {
  STATE.selectedRatioId = ratioId;
  STATE.ratioMarketFilter = "ALL";
  for (const b of $$("#ratio-market-filter .pill")) {
    b.classList.toggle("active", b.dataset.market === "ALL");
  }
  STATE.dirtyCharts.add("panel-ratios");
  activateTab("panel-ratios");
  renderRatioLabDOM();
  updateUrlHash();
}

// ---------------------------------------------------------------------------
// TAB 1: Overview, Regime Diagnosis & Dual Market Thermometers
// ---------------------------------------------------------------------------
function renderThermometerGauge(domId, tempData) {
  const chart = getChart(domId);
  if (!chart || !tempData) return;
  const pal = chartPalette();
  const score = Number(tempData.score ?? 50);

  chart.setOption({
    series: [
      {
        type: "gauge",
        startAngle: 205,
        endAngle: -25,
        min: 0,
        max: 100,
        radius: "88%",
        center: ["50%", "58%"],
        progress: { show: false },
        axisLine: {
          roundCap: true,
          lineStyle: {
            width: 12,
            color: [
              [0.25, "#38bdf8"],
              [0.45, "#2ec486"],
              [0.65, "#d8a956"],
              [0.82, "#e8a838"],
              [1.0, "#ec5b5b"],
            ],
          },
        },
        pointer: {
          length: "54%",
          width: 4,
          itemStyle: { color: pal.ink },
        },
        anchor: {
          show: true,
          size: 8,
          itemStyle: { color: pal.ink, borderColor: scoreColor(score), borderWidth: 2 },
        },
        axisTick: { distance: -12, length: 4, lineStyle: { color: "rgba(255,255,255,0.22)", width: 1 } },
        splitLine: { distance: -12, length: 9, lineStyle: { color: "rgba(255,255,255,0.34)", width: 1.4 } },
        axisLabel: {
          distance: 20,
          color: pal.text,
          fontSize: 10,
          fontFamily: "JetBrains Mono",
          formatter: (v) => (v === 0 || v === 50 || v === 100 ? String(v) : ""),
        },
        detail: {
          valueAnimation: true,
          offsetCenter: [0, "34%"],
          fontSize: 27,
          fontWeight: 700,
          fontFamily: "JetBrains Mono",
          color: scoreColor(score),
          formatter: "{value}°",
        },
        data: [{ value: score }],
      },
    ],
  }, true);
}

function renderThermometerComponents(containerId, tempData) {
  const el = $(`#${containerId}`);
  if (!el || !tempData) return;
  el.innerHTML = (tempData.components || []).map((c) => {
    const col = scoreColor(c.score);
    return `
      <div class="comp-row" data-ency="${esc(c.encyclopedia_id || "")}" title="${esc(c.name)}：${esc(c.raw)}（点击查看百科）">
        <div class="comp-name">
          <span>${esc(c.name)} <span class="muted" style="font-size:0.7rem;">(${c.norm_weight}%)</span></span>
          <span class="comp-raw">${esc(c.raw)}</span>
        </div>
        <div class="mini-bar-track">
          <div class="mini-bar-fill" style="inline-size:${Math.min(100, Math.max(0, c.score))}%; background:${col};"></div>
        </div>
        <span class="comp-score" style="color:${col};">${fmt(c.score, 0)}°</span>
      </div>
    `;
  }).join("");
}

function renderOverviewDOM() {
  const d = STATE.data;
  if (!d) return;

  // Cross-Market Regime Verdict Strip
  const reg = d.regime;
  const regCard = $("#regime-banner");
  if (regCard && reg?.headline) {
    regCard.hidden = false;
    $("#regime-headline").textContent = reg.headline;
    $("#regime-stance").textContent = reg.stance;
    $("#regime-pillars").innerHTML = (reg.pillars || []).map((p) => `
      <div class="regime-pillar" title="${esc(p.label)}：${esc(p.detail)}">
        <span class="regime-pillar-k">${esc(p.label)}</span>
        <span class="regime-pillar-v">${esc(p.value)}</span>
        <span class="regime-pillar-d">${esc(p.detail)}</span>
      </div>
    `).join("");
  } else if (regCard) {
    regCard.hidden = true;
  }

  // Dual Thermometers
  const cnT = d.temperatures?.cn || {};
  const usT = d.temperatures?.us || {};

  const cnBadge = $("#cn-temp-grade");
  cnBadge.textContent = cnT.grade || "—";
  cnBadge.dataset.tone = cnT.tone || "neutral";
  $("#cn-temp-summary").textContent = cnT.summary || "";
  renderThermometerComponents("cn-temp-components", cnT);

  const usBadge = $("#us-temp-grade");
  usBadge.textContent = usT.grade || "—";
  usBadge.dataset.tone = usT.tone || "neutral";
  $("#us-temp-summary").textContent = usT.summary || "";
  renderThermometerComponents("us-temp-components", usT);

  // Alerts Radar
  const alerts = d.alerts || [];
  $("#alerts-grid").innerHTML = alerts.length
    ? alerts.map((a) => `
        <article class="alert-card" data-severity="${esc(a.severity || "info")}" data-ency="${esc(a.encyclopedia_id || "")}" data-ratio="${esc(a.ratio_id || "")}">
          <div class="alert-top">
            <span class="mkt-tag ${mktClass(a.market)}">${esc(a.market)}</span>
            <span class="alert-badge">${esc(a.badge)}</span>
          </div>
          <div class="alert-name">${esc(a.name)}</div>
          <div class="alert-val">${esc(a.value_text)}</div>
          <p class="alert-note">${esc(a.note)}</p>
        </article>
      `).join("")
    : `<div class="card muted">当前所有监控指标均处于历史温和区间，暂无极端警报。</div>`;

  // Featured 6 Signature Ratios (3x2 grid)
  const featIds = [
    "ratio_div_star50",
    "ratio_div_chinext",
    "ratio_divlow_micro",
    "ratio_hstech_ndx",
    "ratio_qqq_iwm",
    "ratio_copper_gold",
  ];
  const totalRatios = (d.ratios || []).length;
  const gotoBtn = $("#btn-goto-ratios");
  if (gotoBtn && totalRatios) gotoBtn.textContent = `查看全部 ${totalRatios} 组比值 →`;
  const allPill = $("#btn-ratio-all-pill");
  if (allPill && totalRatios) allPill.textContent = `全部 (${totalRatios})`;
  const rankTitle = $("#ratio-ranking-title");
  if (rankTitle && totalRatios) rankTitle.textContent = `全部 ${totalRatios} 组比值历史分位数全景排行（红/绿极端值一目了然）`;

  const featRatios = featIds
    .map((id) => (d.ratios || []).find((r) => r.id === id))
    .filter(Boolean);

  $("#featured-ratios-grid").innerHTML = featRatios.map((r) => `
    <article class="feat-ratio-card" data-jump-ratio="${esc(r.id)}">
      <div class="alert-top">
        <span class="mkt-tag ${mktClass(r.market)}">${esc(r.market)} · ${esc(r.group)}</span>
        <span class="tag-pill ${r.percentile_all >= 80 ? "bear" : r.percentile_all <= 20 ? "bull" : ""}">分位 ${fmt(r.percentile_all, 1, "%")}</span>
      </div>
      <div class="alert-name">${esc(r.name)}</div>
      <div style="display:flex; justify-content:space-between; align-items:baseline;">
        <span class="kpi-value" style="font-size:1.15rem;">${fmt(r.latest, 4)}</span>
        <span class="mono" style="font-size:0.76rem;">Z=${fmtSigned(r.zscore, 2, "σ")} ｜ 20D <span class="${signClass(r.chg_20d)}">${fmtSigned(r.chg_20d)}</span></span>
      </div>
      <div class="pct-track">
        <div class="pct-marker" style="inset-inline-start:${Math.min(98, Math.max(2, r.percentile_all ?? 50))}%;"></div>
      </div>
      <div style="font-size:0.75rem; color:var(--ink-secondary);">${esc(r.regime)} — ${esc(r.interpretation).slice(0, 56)}…</div>
    </article>
  `).join("");

  // Cross-Market Snapshot Strip
  const cnProfs = d.cn?.tech_profiles || [];
  const usProfs = d.us?.tech_profiles || [];
  const usMac = d.us?.macro || {};
  const picks = [
    ...cnProfs.filter((p) => ["sh000001", "sh000300", "sh000852", "sh000688", "sh000922", "hkHSTECH"].includes(p.key)),
    ...usProfs.filter((p) => ["SPX", "NDX", "RUT", "SMH"].includes(p.key)),
  ];

  const macroSnaps = [
    { key: "us10y", name: "10年期美债 (%)", mkt: "美股", obj: usMac.us10y, ency: "us_yield_curve" },
    { key: "vix", name: "CBOE VIX", mkt: "美股", obj: usMac.vix, ency: "us_vix_term" },
    { key: "gold", name: "COMEX 黄金", mkt: "全球", obj: usMac.gold, ency: "ratio_copper_gold" },
    { key: "dxy", name: "美元指数 DXY", mkt: "全球", obj: usMac.dxy, ency: "us_dxy" },
  ].filter((m) => m.obj);

  const cardsHtml = picks.map((p) => `
    <article class="snap-card" data-ency="tech_ma_resonance" style="cursor:pointer;">
      <div class="snap-top">
        <span class="snap-name">${esc(p.name)}</span>
        <span class="mkt-tag ${mktClass(p.market)}">${esc(p.market)}</span>
      </div>
      <div class="snap-price">${fmt(p.close, 2)}</div>
      <div class="snap-deltas">
        <span>日 <strong class="${signClass(p.chg_1d)}">${fmtSigned(p.chg_1d)}</strong></span>
        <span>20D <strong class="${signClass(p.chg_20d)}">${fmtSigned(p.chg_20d)}</strong></span>
        <span class="muted">RSI ${fmt(p.rsi14, 0)}</span>
      </div>
      ${renderSparkSVG(p.sparkline, (p.chg_20d ?? 0) >= 0)}
    </article>
  `);

  for (const m of macroSnaps) {
    const o = m.obj;
    cardsHtml.push(`
      <article class="snap-card" data-ency="${esc(m.ency)}" style="cursor:pointer;">
        <div class="snap-top">
          <span class="snap-name">${esc(m.name)}</span>
          <span class="mkt-tag ${mktClass(m.mkt)}">${esc(m.mkt)}</span>
        </div>
        <div class="snap-price">${fmt(o.latest, 2)}</div>
        <div class="snap-deltas">
          <span>日 <strong class="${signClass(o.chg_1d)}">${fmtSigned(o.chg_1d)}</strong></span>
          <span>20D <strong class="${signClass(o.chg_20d)}">${fmtSigned(o.chg_20d)}</strong></span>
          <span class="muted">分位 ${fmt(o.percentile, 0, "%")}</span>
        </div>
        ${renderSparkSVG((o.series || []).slice(-60), (o.chg_20d ?? 0) >= 0)}
      </article>
    `);
  }

  $("#snapshot-grid").innerHTML = cardsHtml.join("");
}

// ---------------------------------------------------------------------------
// TAB 2: Long-Term Valuation & Macro
// ---------------------------------------------------------------------------
function renderValuationDOM() {
  const d = STATE.data;
  if (!d) return;
  const cv = d.cn?.valuation || {};
  const um = d.us?.macro || {};

  const kpis = [
    {
      label: "沪深300 股债性价比 (ERP)",
      val: fmt(cv.erp?.latest, 2, "%"),
      sub: `10年分位 ${fmt(cv.erp?.percentile, 1, "%")} ｜ 均线 ${fmt(cv.erp?.ma, 2, "%")}`,
      ency: "cn_erp",
    },
    {
      label: "A股巴菲特指标 / 全A PE",
      val: cv.buffett?.latest ? fmt(cv.buffett.latest, 1, "%") : fmt(cv.all_a_pe?.latest, 2, "x"),
      sub: cv.buffett?.latest
        ? `10年分位 ${fmt(cv.buffett.percentile, 1, "%")} ｜ 总市值 ${fmt((cv.buffett.total_mkt_cap_yi || 0) / 10000, 1, "万亿")}`
        : `中证全指 7年PE分位 ${fmt(cv.all_a_pe?.percentile, 1, "%")} (${cv.all_a_pe?.date || "—"})`,
      ency: cv.buffett?.latest ? "cn_buffett" : "cn_index_valuation",
    },
    {
      label: "全A破净率 (PB < 1)",
      val: cv.below_net?.latest ? fmt(cv.below_net.latest, 2, "%") : fmt(cv.style_turnover_share?.star50?.latest, 2, "%"),
      sub: cv.below_net?.latest
        ? `${cv.below_net.below_count ?? "—"} / ${cv.below_net.total_count ?? "—"} 家 ｜ 分位 ${fmt(cv.below_net.percentile, 1, "%")}`
        : `中证红利成交占比 ${fmt(cv.style_turnover_share?.dividend?.latest, 2, "%")}`,
      ency: cv.below_net?.latest ? "cn_below_net" : "cn_turnover_amount",
    },
    {
      label: "中证红利股息率 - 中债10Y",
      val: fmtSigned(cv.dividend_bond_spread?.latest, 2, "%"),
      sub: `红利股息 ${fmt(cv.dividend_bond_spread?.div_yield, 2, "%")} vs 中债10Y ${fmt(cv.cn10y?.latest, 2, "%")}`,
      ency: "factor_dividend",
    },
    {
      label: "中国 M1 - M2 剪刀差",
      val: fmtSigned(cv.m1_m2?.latest, 2, "%"),
      sub: `M1 ${fmt(cv.m1_m2?.m1, 2, "%")} ｜ M2 ${fmt(cv.m1_m2?.m2, 2, "%")} (${cv.m1_m2?.date || "—"})`,
      ency: "cn_m1_m2",
    },
    {
      label: "标普500 股债性价比 (ERP)",
      val: um.us_erp?.latest !== null && um.us_erp?.latest !== undefined
        ? fmtSigned(um.us_erp.latest, 2, "%")
        : "—",
      sub: um.us_erp?.spx_pe
        ? `标普PE ${um.us_erp.spx_pe} (盈利回报 ${um.us_erp.earnings_yield}%) vs 美债10Y ${um.us_erp.us10y}%`
        : `10Y美债 ${fmt(um.us10y?.latest, 2, "%")}`,
      ency: "us_erp",
    },
    {
      label: "美债 10Y - 2Y / 10Y - 3M 利差",
      val: fmtSigned(um.spread_10y_2y?.latest ?? um.spread_10y_3m?.latest, 2, "%"),
      sub: `10Y ${fmt(um.us10y?.latest, 2, "%")} ｜ 2Y ${fmt(um.spread_10y_2y?.us2y, 2, "%")} ｜ 3M ${fmt(um.us3m?.latest, 2, "%")}`,
      ency: "us_yield_curve",
    },
    {
      label: "中美 10年期国债利差",
      val: fmtSigned(um.cn_us_10y?.latest, 2, "%"),
      sub: `中债10Y ${fmt(cv.cn10y?.latest, 2, "%")} vs 美债10Y ${fmt(um.us10y?.latest, 2, "%")}`,
      ency: "us_dxy",
    },
  ];

  $("#valuation-kpi-grid").innerHTML = kpis.map((k) => `
    <article class="kpi-card">
      <div class="kpi-head">
        <span class="kpi-label">${esc(k.label)}</span>
        <button type="button" class="info-chip" data-ency="${esc(k.ency)}" style="padding:0.12rem 0.42rem;">ⓘ</button>
      </div>
      <div class="kpi-value">${esc(k.val)}</div>
      <div class="kpi-sub">${esc(k.sub)}</div>
    </article>
  `).join("");

  // A-Share Index Valuation Matrix Table (with raw data-value attributes for sorting)
  const tbody = $("#table-cn-valuation tbody");
  tbody.innerHTML = (cv.index_table || []).map((row) => {
    const pctBar = (pct) => {
      if (pct === null || pct === undefined) return `<span class="muted">—</span>`;
      const col = scoreColor(pct);
      return `<div class="pct-inline">
        <div class="mini-bar-track" style="inline-size:66px;"><div class="mini-bar-fill" style="inline-size:${pct}%;background:${col};"></div></div>
        <span class="mono" style="color:${col};">${fmt(pct, 1, "%")}</span>
      </div>`;
    };
    const tone = row.zone.includes("低估") ? "bull" : row.zone.includes("高估") ? "bear" : "";
    return `
      <tr>
        <td data-value="${esc(row.name)}"><strong>${esc(row.name)}</strong></td>
        <td class="num" data-value="${row.pe_ttm ?? ""}">${fmt(row.pe_ttm, 2)}</td>
        <td data-value="${row.pe_pct ?? ""}">${pctBar(row.pe_pct)}</td>
        <td class="num" data-value="${row.pb ?? ""}">${fmt(row.pb, 2)}</td>
        <td data-value="${row.pb_pct ?? ""}">${pctBar(row.pb_pct)}</td>
        <td class="num" data-value="${row.div_yield ?? ""}">${row.div_yield !== null && row.div_yield !== undefined ? fmt(row.div_yield, 2, "%") : "—"}</td>
        <td><span class="tag-pill ${tone}">${esc(row.zone)}</span></td>
        <td class="num muted">${esc(row.date)}</td>
      </tr>
    `;
  }).join("");
}

function renderValuationCharts() {
  const d = STATE.data;
  if (!d) return;
  const cv = d.cn?.valuation || {};
  const um = d.us?.macro || {};
  const pal = chartPalette();

  // Chart 1: A-Share ERP vs CSI 300
  const cErp = getChart("chart-cn-erp");
  if (cErp && cv.erp?.series?.length) {
    cErp.setOption({
      tooltip: { trigger: "axis", backgroundColor: pal.bgTip, borderColor: pal.borderTip, textStyle: { color: pal.ink, fontSize: 12 } },
      legend: { top: 2, textStyle: { color: pal.text, fontSize: 11 } },
      grid: { left: 50, right: 56, top: 54, bottom: 52 },
      dataZoom: [{ type: "inside" }, { type: "slider", height: 18, bottom: 8 }],
      xAxis: { type: "category", data: cv.erp.series.map((p) => p[0]), axisLabel: { color: pal.text, fontSize: 10 }, axisLine: { lineStyle: { color: pal.grid } } },
      yAxis: [
        { type: "value", name: "ERP (%)", nameGap: 10, nameTextStyle: { color: pal.text, fontSize: 10 }, axisLabel: { color: pal.text, fontSize: 10 }, splitLine: { lineStyle: { color: pal.grid } } },
        { type: "value", name: "沪深300", nameGap: 10, scale: true, nameTextStyle: { color: pal.text, fontSize: 10 }, axisLabel: { color: pal.text, fontSize: 10 }, splitLine: { show: false } },
      ],
      series: [
        {
          name: "股债性价比 ERP (%)",
          type: "line",
          showSymbol: false,
          lineStyle: { width: 2, color: pal.accent },
          areaStyle: { color: "rgba(216,169,86,0.12)" },
          data: cv.erp.series.map((p) => p[1]),
          markLine: {
            silent: true,
            symbol: "none",
            lineStyle: { type: "dashed", width: 1 },
            data: [
              { yAxis: 6.0, name: "机会线 6%", lineStyle: { color: pal.green }, label: { position: "insideEndTop", formatter: "机会区 6.0%", color: pal.green, fontSize: 10 } },
              { yAxis: 3.0, name: "警戒线 3%", lineStyle: { color: pal.red }, label: { position: "insideEndTop", formatter: "过热区 3.0%", color: pal.red, fontSize: 10 } },
            ],
          },
        },
        {
          name: "ERP 均线",
          type: "line",
          showSymbol: false,
          lineStyle: { width: 1.2, type: "dashed", color: pal.teal },
          data: (cv.erp.ma_series || []).map((p) => p[1]),
        },
        {
          name: "沪深300指数",
          type: "line",
          yAxisIndex: 1,
          showSymbol: false,
          lineStyle: { width: 1.5, color: pal.blue, opacity: 0.85 },
          data: (cv.erp.index_series || []).map((p) => p[1]),
        },
      ],
    }, true);
  }

  // Chart 2: Buffett Indicator OR Below Net Asset Ratio OR All-A PE(TTM)
  const cBuf = getChart("chart-cn-buffett");
  if (cBuf) {
    let mode = STATE.cnValMode;
    if (mode === "buffett" && !cv.buffett?.series?.length && cv.all_a_pe?.series?.length) mode = "all_a_pe";
    if (mode === "below_net" && !cv.below_net?.series?.length && cv.all_a_pe?.series?.length) mode = "all_a_pe";
    $$("#seg-cn-val-mode .seg-btn").forEach((b) => b.classList.toggle("active", b.dataset.val === mode));

    const obj = mode === "buffett" ? cv.buffett : (mode === "below_net" ? cv.below_net : cv.all_a_pe);
    $("#info-cn-val-mode").dataset.ency = mode === "buffett" ? "cn_buffett" : (mode === "below_net" ? "cn_below_net" : "cn_index_valuation");
    if (obj?.series?.length) {
      const yName = mode === "buffett" ? "总市值/GDP (%)" : (mode === "below_net" ? "破净率 (%)" : "PE-TTM (倍)");
      const color = mode === "buffett" ? pal.blue : (mode === "below_net" ? pal.green : pal.accent);
      const area = mode === "buffett" ? "rgba(79,168,232,0.14)" : (mode === "below_net" ? "rgba(46,196,134,0.14)" : "rgba(216,169,86,0.14)");
      cBuf.setOption({
        tooltip: { trigger: "axis", backgroundColor: pal.bgTip, borderColor: pal.borderTip, textStyle: { color: pal.ink, fontSize: 12 } },
        grid: { left: 52, right: 24, top: 30, bottom: 52 },
        dataZoom: [{ type: "inside" }, { type: "slider", height: 18, bottom: 8 }],
        xAxis: { type: "category", data: obj.series.map((p) => p[0]), axisLabel: { color: pal.text, fontSize: 10 } },
        yAxis: { type: "value", name: yName, scale: mode !== "below_net", nameTextStyle: { color: pal.text, fontSize: 10 }, axisLabel: { color: pal.text, fontSize: 10 }, splitLine: { lineStyle: { color: pal.grid } } },
        series: [
          {
            name: obj.name,
            type: "line",
            showSymbol: false,
            lineStyle: { width: 2, color },
            areaStyle: { color: area },
            data: obj.series.map((p) => p[1]),
            markLine: mode === "below_net"
              ? { silent: true, symbol: "none", data: [{ yAxis: 10, lineStyle: { color: pal.green, type: "dashed" }, label: { position: "insideEndTop", formatter: "10% 历史大底线", color: pal.green, fontSize: 10 } }] }
              : { silent: true, symbol: "none", data: [{ type: "average", name: "历史均值", lineStyle: { color: pal.accent, type: "dashed" }, label: { position: "insideEndTop", formatter: "历史均值 {c}", color: pal.accent, fontSize: 10 } }] },
          },
        ],
      }, true);
    }
  }

  // Chart 3: China M1 - M2 Scissors (synced to active color convention)
  const cM12 = getChart("chart-cn-m1m2");
  if (cM12 && cv.m1_m2?.series?.length) {
    cM12.setOption({
      tooltip: { trigger: "axis", backgroundColor: pal.bgTip, borderColor: pal.borderTip, textStyle: { color: pal.ink, fontSize: 12 } },
      legend: { top: 2, textStyle: { color: pal.text, fontSize: 11 } },
      grid: { left: 46, right: 20, top: 52, bottom: 32 },
      xAxis: { type: "category", data: cv.m1_m2.series.map((p) => p[0]), axisLabel: { color: pal.text, fontSize: 10 } },
      yAxis: { type: "value", name: "%", nameTextStyle: { color: pal.text, fontSize: 10 }, axisLabel: { color: pal.text, fontSize: 10 }, splitLine: { lineStyle: { color: pal.grid } } },
      series: [
        {
          name: "M1-M2 剪刀差",
          type: "bar",
          data: cv.m1_m2.series.map((p) => ({
            value: p[1],
            itemStyle: { color: p[1] >= 0 ? pal.up : pal.down, opacity: 0.62 },
          })),
        },
        { name: "M1 同比%", type: "line", showSymbol: false, lineStyle: { width: 2, color: pal.accent }, data: (cv.m1_m2.m1_series || []).map((p) => p[1]) },
        { name: "M2 同比%", type: "line", showSymbol: false, lineStyle: { width: 1.6, color: pal.blue }, data: (cv.m1_m2.m2_series || []).map((p) => p[1]) },
      ],
    }, true);
  }

  // Chart 4: US Yield Spread / CN-US 10Y / DXY
  const cBond = getChart("chart-bond-macro");
  if (cBond) {
    if (STATE.bondMode === "us_spread" && (um.spread_10y_2y?.series?.length || um.spread_10y_3m?.series?.length)) {
      const sp2 = um.spread_10y_2y?.series || [];
      const sp3 = um.spread_10y_3m?.series || [];
      const primary = sp2.length ? sp2 : sp3;
      cBond.setOption({
        tooltip: { trigger: "axis", backgroundColor: pal.bgTip, borderColor: pal.borderTip, textStyle: { color: pal.ink, fontSize: 12 } },
        legend: { top: 4, textStyle: { color: pal.text, fontSize: 11 } },
        grid: { left: 46, right: 20, top: 36, bottom: 32 },
        xAxis: { type: "category", data: primary.map((p) => p[0]), axisLabel: { color: pal.text, fontSize: 10 } },
        yAxis: { type: "value", name: "%", nameTextStyle: { color: pal.text, fontSize: 10 }, axisLabel: { color: pal.text, fontSize: 10 }, splitLine: { lineStyle: { color: pal.grid } } },
        series: [
          {
            name: sp2.length ? "美债 10Y - 2Y 利差 (%)" : "美债 10Y - 3M 利差 (%)",
            type: "line",
            showSymbol: false,
            lineStyle: { width: 2, color: pal.blue },
            areaStyle: { color: "rgba(79,168,232,0.14)" },
            data: primary.map((p) => p[1]),
            markLine: { silent: true, symbol: "none", data: [{ yAxis: 0, lineStyle: { color: pal.red, type: "dashed", width: 1.5 }, label: { position: "insideEndTop", formatter: "0% 倒挂线", color: pal.red, fontSize: 10 } }] },
          },
        ],
      }, true);
    } else if (STATE.bondMode === "cn_us" && um.cn_us_10y?.series?.length) {
      cBond.setOption({
        tooltip: { trigger: "axis", backgroundColor: pal.bgTip, borderColor: pal.borderTip, textStyle: { color: pal.ink, fontSize: 12 } },
        legend: { top: 4, textStyle: { color: pal.text, fontSize: 11 } },
        grid: { left: 46, right: 20, top: 36, bottom: 32 },
        xAxis: { type: "category", data: um.cn_us_10y.series.map((p) => p[0]), axisLabel: { color: pal.text, fontSize: 10 } },
        yAxis: { type: "value", name: "%", nameTextStyle: { color: pal.text, fontSize: 10 }, axisLabel: { color: pal.text, fontSize: 10 }, splitLine: { lineStyle: { color: pal.grid } } },
        series: [
          {
            name: "中美 10Y 国债利差 (中 - 美)",
            type: "line",
            showSymbol: false,
            lineStyle: { width: 2, color: pal.accent },
            areaStyle: { color: "rgba(216,169,86,0.14)" },
            data: um.cn_us_10y.series.map((p) => p[1]),
            markLine: { silent: true, symbol: "none", data: [{ yAxis: 0, lineStyle: { color: pal.text, type: "dashed" } }] },
          },
        ],
      }, true);
    } else if (STATE.bondMode === "dxy" && um.dxy?.series?.length) {
      cBond.setOption({
        tooltip: { trigger: "axis", backgroundColor: pal.bgTip, borderColor: pal.borderTip, textStyle: { color: pal.ink, fontSize: 12 } },
        legend: { top: 4, textStyle: { color: pal.text, fontSize: 11 } },
        grid: { left: 46, right: 20, top: 36, bottom: 32 },
        xAxis: { type: "category", data: um.dxy.series.map((p) => p[0]), axisLabel: { color: pal.text, fontSize: 10 } },
        yAxis: { type: "value", scale: true, axisLabel: { color: pal.text, fontSize: 10 }, splitLine: { lineStyle: { color: pal.grid } } },
        series: [
          {
            name: "美元指数 DXY",
            type: "line",
            showSymbol: false,
            lineStyle: { width: 2, color: pal.purple },
            areaStyle: { color: "rgba(167,139,250,0.14)" },
            data: um.dxy.series.map((p) => p[1]),
            markLine: { silent: true, symbol: "none", data: [{ yAxis: 105, lineStyle: { color: pal.red, type: "dashed" }, label: { position: "insideEndTop", formatter: "强美元压制 105", color: pal.red, fontSize: 10 } }] },
          },
        ],
      }, true);
    }
  }
}

// ---------------------------------------------------------------------------
// TAB 3: Viral Ratios & Custom Ratio Synthesizer Lab
// ---------------------------------------------------------------------------
function populateAssetSelectors() {
  const numSel = $("#custom-num-select");
  const denSel = $("#custom-den-select");
  if (!numSel || !denSel || !STATE.assets.length) return;

  const grouped = new Map();
  for (const a of STATE.assets) {
    if (!grouped.has(a.group)) grouped.set(a.group, []);
    grouped.get(a.group).push(a);
  }
  const optionsHtml = Array.from(grouped.entries()).map(([grp, list]) =>
    `<optgroup label="${esc(grp)}">${list.map((a) => `<option value="${esc(a.id)}">${esc(a.name)}</option>`).join("")}</optgroup>`
  ).join("");

  numSel.innerHTML = optionsHtml;
  denSel.innerHTML = optionsHtml;
  if (STATE.assets.some((a) => a.id === "cn:sh000922")) numSel.value = "cn:sh000922";
  if (STATE.assets.some((a) => a.id === "cn:sz399006")) denSel.value = "cn:sz399006";
}

function loadPinnedSpecs() {
  try {
    const raw = localStorage.getItem(STORAGE_KEYS.pinnedRatios);
    const parsed = raw ? JSON.parse(raw) : [];
    STATE.pinnedCustomSpecs = Array.isArray(parsed) ? parsed : [];
  } catch {
    STATE.pinnedCustomSpecs = [];
  }
}

function savePinnedSpecs() {
  try {
    localStorage.setItem(STORAGE_KEYS.pinnedRatios, JSON.stringify(STATE.pinnedCustomSpecs));
  } catch { /* ignore storage quota */ }
}

async function fetchCustomRatioFromApi(num, den, scale = 1) {
  const url = `/api/custom-ratio?num=${encodeURIComponent(num)}&den=${encodeURIComponent(den)}&scale=${encodeURIComponent(scale)}`;
  const res = await fetch(url);
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

async function hydratePinnedCustomRatios() {
  loadPinnedSpecs();
  if (!STATE.pinnedCustomSpecs.length) {
    STATE.pinnedRatiosData = [];
    return;
  }
  const results = await Promise.allSettled(
    STATE.pinnedCustomSpecs.map((s) => fetchCustomRatioFromApi(s.num, s.den, s.scale || 1))
  );
  STATE.pinnedRatiosData = results
    .filter((r) => r.status === "fulfilled" && r.value)
    .map((r) => ({ ...r.value, is_pinned: true }));
}

async function buildCustomRatioInteractive() {
  const num = $("#custom-num-select")?.value;
  const den = $("#custom-den-select")?.value;
  const scale = Number($("#custom-scale-select")?.value || 1);
  const status = $("#custom-ratio-status");
  if (!num || !den) return;
  if (num === den) {
    status.textContent = "分子与分母不能相同，请重新选择";
    return;
  }
  status.textContent = "正在实时计算比值与通道…";
  try {
    const ratio = await fetchCustomRatioFromApi(num, den, scale);
    STATE.activeCustomRatio = ratio;
    STATE.selectedRatioId = ratio.id;
    STATE.ratioMarketFilter = "ALL";
    $$("#ratio-market-filter .pill").forEach((b) => b.classList.toggle("active", b.dataset.market === "ALL"));
    status.textContent = `已合成：${ratio.name}（${ratio.sample_days} 交易日 · 历史分位 ${fmt(ratio.percentile_all, 1, "%")}）`;
    renderRatioLabDOM();
    renderRatioLabCharts();
  } catch (err) {
    status.textContent = `合成失败：${err.message}`;
  }
}

function pinCurrentCustomRatio() {
  const cur = getAllRatios().find((r) => r.id === STATE.selectedRatioId);
  const status = $("#custom-ratio-status");
  if (!cur || !cur.is_custom) {
    status.textContent = "请先点击「合成比值」生成自定义组合后再收藏";
    return;
  }
  const exists = STATE.pinnedCustomSpecs.some((s) => s.num === cur.num_spec && s.den === cur.den_spec);
  if (!exists) {
    STATE.pinnedCustomSpecs.push({ num: cur.num_spec, den: cur.den_spec, scale: cur.scale || 1 });
    savePinnedSpecs();
    STATE.pinnedRatiosData.push({ ...cur, is_pinned: true });
    status.textContent = `已收藏「${cur.name}」到本地浏览器自选列表 ★`;
    renderRatioLabDOM();
  } else {
    status.textContent = `「${cur.name}」已在自选收藏列表中`;
  }
}

function removePinnedCustomRatio(ratioId) {
  const target = STATE.pinnedRatiosData.find((r) => r.id === ratioId);
  if (!target) return;
  STATE.pinnedCustomSpecs = STATE.pinnedCustomSpecs.filter(
    (s) => !(s.num === target.num_spec && s.den === target.den_spec)
  );
  savePinnedSpecs();
  STATE.pinnedRatiosData = STATE.pinnedRatiosData.filter((r) => r.id !== ratioId);
  if (STATE.activeCustomRatio?.id === ratioId) STATE.activeCustomRatio = null;
  if (STATE.selectedRatioId === ratioId) STATE.selectedRatioId = "ratio_div_star50";
  renderRatioLabDOM();
  renderRatioLabCharts();
}

function renderRatioLabDOM() {
  const d = STATE.data;
  if (!d) return;
  const allRatios = getAllRatios();
  const filtered = STATE.ratioMarketFilter === "ALL"
    ? allRatios
    : allRatios.filter((r) => r.market === STATE.ratioMarketFilter);

  if (!filtered.some((r) => r.id === STATE.selectedRatioId) && filtered.length) {
    STATE.selectedRatioId = filtered[0].id;
  }

  // Left List
  $("#ratio-list").innerHTML = filtered.map((r) => {
    const active = r.id === STATE.selectedRatioId ? "active" : "";
    const pctCol = scoreColor(r.percentile_all);
    const pinBadge = r.is_pinned ? `<button type="button" class="ratio-pin-del" data-del-pin="${esc(r.id)}" title="移出自选收藏" aria-label="移出自选收藏">✕</button>` : "";
    return `
      <div class="ratio-item ${active}" role="button" tabindex="0" data-select-ratio="${esc(r.id)}">
        <div class="ratio-item-head">
          <span class="mkt-tag ${mktClass(r.market)}">${r.is_custom ? "★ 自选" : `${esc(r.market)} · ${esc(r.group)}`}</span>
          <span style="display:inline-flex; align-items:center; gap:0.25rem;">
            <span class="mono" style="font-size:0.74rem; font-weight:600; color:${pctCol};">分位 ${fmt(r.percentile_all, 1, "%")}</span>
            ${pinBadge}
          </span>
        </div>
        <div class="ratio-item-name">${esc(r.name)}</div>
        <div class="ratio-item-metrics">
          <span>最新 <strong>${fmt(r.latest, 4)}</strong></span>
          <span>Z=${fmtSigned(r.zscore, 2, "σ")}</span>
          <span class="${signClass(r.chg_20d)}">20D ${fmtSigned(r.chg_20d)}</span>
        </div>
      </div>
    `;
  }).join("");

  const current = allRatios.find((r) => r.id === STATE.selectedRatioId) || filtered[0];
  if (current) {
    $("#ratio-stage-en").textContent = `${current.market} · ${current.group} · ${current.en_name}`;
    $("#ratio-stage-title").textContent = current.name;
    $("#btn-ratio-ency").dataset.ency = current.encyclopedia_id;

    $("#ratio-stats-bar").innerHTML = [
      ["最新比值", fmt(current.latest, 4)],
      ["全样本分位", fmt(current.percentile_all, 1, "%")],
      ["近3年分位", fmt(current.percentile_3y, 1, "%")],
      ["Z / 对数Z", `${fmtSigned(current.zscore, 2, "σ")} / ${fmtSigned(current.log_zscore, 2, "σ")}`],
      ["20日变化", `<span class="${signClass(current.chg_20d)}">${fmtSigned(current.chg_20d)}</span>`],
      ["60日变化", `<span class="${signClass(current.chg_60d)}">${fmtSigned(current.chg_60d)}</span>`],
      ["MA60 位置", current.ma60 ? `${current.above_ma60 ? "站上" : "低于"} (${fmt(current.ma60, 3)})` : "—"],
      ["当前状态", `<span style="color:${scoreColor(current.percentile_all)}">${esc(current.regime)}</span>`],
    ].map(([k, v]) => `<div class="stat-cell"><span class="stat-cell-k">${k}</span><span class="stat-cell-v">${v}</span></div>`).join("");

    $("#ratio-interpretation").innerHTML = `
      <strong style="color:var(--accent);">当前区间研判（${esc(current.latest_date)}，样本 ${current.sample_days} 交易日）：</strong>
      ${esc(current.interpretation)}
      <div style="margin-top:0.45rem; font-size:0.78rem; color:var(--ink-muted);">
        <strong>高位含义：</strong>${esc(current.high_meaning)} &nbsp;｜&nbsp; <strong>低位含义：</strong>${esc(current.low_meaning)}
      </div>
    `;
  }
}

function renderRatioLabCharts() {
  const d = STATE.data;
  if (!d) return;
  const allRatios = getAllRatios();
  const current = allRatios.find((r) => r.id === STATE.selectedRatioId) || allRatios[0];
  if (current) renderSelectedRatioMainChart(current);
  renderRatioRankingChart(d.ratios || []);
}

function renderSelectedRatioMainChart(r) {
  const chart = getChart("chart-ratio-main");
  if (!chart) return;
  const pal = chartPalette();

  const slicePts = (arr) => {
    if (!arr || !arr.length) return [];
    if (!STATE.ratioRangeBars || STATE.ratioRangeBars <= 0) return arr;
    const monthsMap = { 126: 6, 252: 12, 756: 36 };
    const months = monthsMap[STATE.ratioRangeBars] || 12;
    const lastDate = new Date(arr[arr.length - 1][0]);
    if (Number.isNaN(lastDate.getTime())) return arr;
    const cutoff = new Date(lastDate);
    cutoff.setMonth(cutoff.getMonth() - months);
    const cutoffStr = cutoff.toISOString().slice(0, 10);
    const sliced = arr.filter((p) => p[0] >= cutoffStr);
    return sliced.length >= 10 ? sliced : arr.slice(-30);
  };

  if (STATE.ratioViewMode === "zscore") {
    const pts = slicePts(r.zscore_series);
    chart.setOption({
      tooltip: { trigger: "axis", backgroundColor: pal.bgTip, borderColor: pal.borderTip, textStyle: { color: pal.ink, fontSize: 12 } },
      grid: { left: 52, right: 32, top: 28, bottom: 54 },
      dataZoom: [{ type: "inside" }, { type: "slider", height: 18, bottom: 8 }],
      xAxis: { type: "category", data: pts.map((p) => p[0]), axisLabel: { color: pal.text, fontSize: 10 } },
      yAxis: { type: "value", name: "Z-Score (σ)", nameTextStyle: { color: pal.text, fontSize: 10 }, axisLabel: { color: pal.text, fontSize: 10 }, splitLine: { lineStyle: { color: pal.grid } } },
      series: [
        {
          name: `${r.name} Z-Score`,
          type: "line",
          showSymbol: false,
          lineStyle: { width: 2.2, color: pal.accent },
          areaStyle: { color: "rgba(216,169,86,0.13)" },
          data: pts.map((p) => p[1]),
          markLine: {
            silent: true,
            symbol: "none",
            data: [
              { yAxis: 2, lineStyle: { color: pal.red, type: "dashed" }, label: { position: "insideEndTop", formatter: "+2σ 极高", color: pal.red, fontSize: 10 } },
              { yAxis: 1, lineStyle: { color: pal.amber, type: "dotted" }, label: { position: "insideEndTop", formatter: "+1σ", color: pal.amber, fontSize: 10 } },
              { yAxis: 0, lineStyle: { color: pal.text, type: "solid", width: 1 }, label: { position: "insideEndTop", formatter: "均值 0", color: pal.text, fontSize: 10 } },
              { yAxis: -1, lineStyle: { color: pal.teal, type: "dotted" }, label: { position: "insideEndBottom", formatter: "-1σ", color: pal.teal, fontSize: 10 } },
              { yAxis: -2, lineStyle: { color: pal.green, type: "dashed" }, label: { position: "insideEndBottom", formatter: "-2σ 极低", color: pal.green, fontSize: 10 } },
            ],
          },
        },
      ],
    }, true);
  } else {
    const pts = slicePts(r.series);
    const maPts = slicePts(r.ma60_series);
    const maMap = new Map(maPts.map((p) => [p[0], p[1]]));
    const useLog = STATE.ratioLogScale && pts.every((p) => p[1] > 0);
    chart.setOption({
      tooltip: { trigger: "axis", backgroundColor: pal.bgTip, borderColor: pal.borderTip, textStyle: { color: pal.ink, fontSize: 12 } },
      legend: { top: 2, textStyle: { color: pal.text, fontSize: 11 } },
      grid: { left: 56, right: 24, top: 44, bottom: 54 },
      dataZoom: [{ type: "inside" }, { type: "slider", height: 18, bottom: 8 }],
      xAxis: { type: "category", data: pts.map((p) => p[0]), axisLabel: { color: pal.text, fontSize: 10 } },
      yAxis: { type: useLog ? "log" : "value", scale: true, axisLabel: { color: pal.text, fontSize: 10 }, splitLine: { lineStyle: { color: pal.grid } } },
      series: [
        {
          name: r.name,
          type: "line",
          showSymbol: false,
          lineStyle: { width: 2.3, color: pal.accent },
          areaStyle: useLog ? undefined : { color: "rgba(216,169,86,0.12)" },
          data: pts.map((p) => p[1]),
          markLine: {
            silent: true,
            symbol: "none",
            data: [
              { yAxis: r.plus_2s, lineStyle: { color: pal.red, type: "dashed", width: 1 }, label: { position: "insideEndTop", formatter: `+2σ (${fmt(r.plus_2s, 3)})`, color: pal.red, fontSize: 10 } },
              { yAxis: r.plus_1s, lineStyle: { color: pal.amber, type: "dotted", width: 1 }, label: { position: "insideEndTop", formatter: "+1σ", color: pal.amber, fontSize: 10 } },
              { yAxis: r.mean, lineStyle: { color: pal.text, type: "dashed", width: 1 }, label: { position: "insideEndTop", formatter: `均值 (${fmt(r.mean, 3)})`, color: pal.text, fontSize: 10 } },
              { yAxis: r.minus_1s, lineStyle: { color: pal.teal, type: "dotted", width: 1 }, label: { position: "insideEndBottom", formatter: "-1σ", color: pal.teal, fontSize: 10 } },
              { yAxis: r.minus_2s, lineStyle: { color: pal.green, type: "dashed", width: 1 }, label: { position: "insideEndBottom", formatter: `-2σ (${fmt(r.minus_2s, 3)})`, color: pal.green, fontSize: 10 } },
            ].filter((m) => m.yAxis !== null && m.yAxis !== undefined && m.yAxis > 0),
          },
        },
        {
          name: "60日均线 (MA60)",
          type: "line",
          showSymbol: false,
          lineStyle: { width: 1.5, color: pal.blue, type: "dashed" },
          data: pts.map((p) => maMap.get(p[0]) ?? null),
        },
      ],
    }, true);
  }
}

function renderRatioRankingChart(ratios) {
  const chart = getChart("chart-ratio-ranking");
  if (!chart || !ratios.length) return;
  const pal = chartPalette();
  const sorted = [...ratios].sort((a, b) => (a.percentile_all ?? 50) - (b.percentile_all ?? 50));

  chart.off("click");
  chart.on("click", (params) => {
    const item = sorted[params.dataIndex];
    if (item) {
      STATE.selectedRatioId = item.id;
      renderRatioLabDOM();
      renderSelectedRatioMainChart(item);
      updateUrlHash();
    }
  });

  chart.setOption({
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      backgroundColor: pal.bgTip,
      borderColor: pal.borderTip,
      textStyle: { color: pal.ink, fontSize: 12 },
      formatter: (params) => {
        const it = sorted[params[0].dataIndex];
        return `<strong>${esc(it.name)}</strong><br/>历史分位：${fmt(it.percentile_all, 1, "%")}<br/>最新值：${fmt(it.latest, 4)} (Z=${fmtSigned(it.zscore, 2, "σ")})<br/>状态：${esc(it.regime)}`;
      },
    },
    grid: { left: 220, right: 48, top: 18, bottom: 26 },
    xAxis: { type: "value", min: 0, max: 100, axisLabel: { color: pal.text, formatter: "{value}%", fontSize: 10 }, splitLine: { lineStyle: { color: pal.grid } } },
    yAxis: { type: "category", data: sorted.map((r) => `[${r.market}] ${r.name.split(" (")[0]}`), axisLabel: { color: pal.ink, fontSize: 11 } },
    series: [
      {
        type: "bar",
        barMaxWidth: 16,
        data: sorted.map((r) => ({
          value: r.percentile_all ?? 50,
          itemStyle: { color: scoreColor(r.percentile_all), borderRadius: [0, 4, 4, 0] },
        })),
        label: { show: true, position: "right", color: pal.text, fontFamily: "JetBrains Mono", fontSize: 10, formatter: "{c}%" },
        markLine: {
          silent: true,
          symbol: "none",
          data: [
            { xAxis: 15, lineStyle: { color: pal.green, type: "dashed" } },
            { xAxis: 50, lineStyle: { color: pal.text, type: "dotted" } },
            { xAxis: 85, lineStyle: { color: pal.red, type: "dashed" } },
          ],
        },
      },
    ],
  }, true);
}

// ---------------------------------------------------------------------------
// TAB 4: Short-Term Sentiment, Breadth & Congestion
// ---------------------------------------------------------------------------
function renderSentimentDOM() {
  const d = STATE.data;
  if (!d) return;
  const cs = d.cn?.sentiment || {};
  const cv = d.cn?.valuation || {};
  const act = cs.market_activity || {};

  const cnKpis = [
    { label: "实时上涨 / 下跌家数", val: `${act.up ?? "—"} / ${act.down ?? "—"}`, sub: `上涨占比 ${act.up_ratio_pct ?? "—"}% ｜ 活跃度 ${act.activity || "—"}`, ency: "cn_breadth_adv_dec" },
    { label: "涨停 / 跌停 / 炸板", val: `${cs.zt_count ?? "—"} / ${cs.dt_count ?? "—"} / ${cs.zb_count ?? "—"}`, sub: `封板率 ${fmt(cs.seal_rate, 1, "%")} ｜ 最高 ${cs.max_lb ?? "—"} 连板 (${cs.date || "—"})`, ency: "cn_sentiment_limit" },
    { label: "沪深京实时成交额", val: cs.turnover?.total_yi ? `${fmt(cs.turnover.total_yi, 0, " 亿")}` : "—", sub: `上证 ${fmt(cs.turnover?.parts?.sh000001?.turnover_yi, 0, "亿")} ｜ 深证 ${fmt(cs.turnover?.parts?.sz399001?.turnover_yi, 0, "亿")}`, ency: "cn_turnover_amount" },
    {
      label: cv.high_low?.high20 !== undefined ? "20日新高 / 新低家数" : "风格成交占比 (科创/红利)",
      val: cv.high_low?.high20 !== undefined
        ? `${cv.high_low.high20} / ${cv.high_low.low20}`
        : `${fmt(cv.style_turnover_share?.star50?.latest, 1, "%")} / ${fmt(cv.style_turnover_share?.dividend?.latest, 1, "%")}`,
      sub: cv.high_low?.high20 !== undefined
        ? `60日新高 ${cv.high_low.high60} vs 新低 ${cv.high_low.low60}`
        : `中证2000微盘占比 ${fmt(cv.style_turnover_share?.csi2000?.latest, 1, "%")}`,
      ency: cv.high_low?.high20 !== undefined ? "cn_breadth_adv_dec" : "cn_turnover_amount",
    },
    {
      label: cv.congestion?.name || "大盘成交拥挤度",
      val: fmt(cv.congestion?.latest, 2, "%"),
      sub: `5年分位 ${fmt(cv.congestion?.percentile, 1, "%")} · ${cv.congestion?.source || ""} (${cv.congestion?.date || "—"})`,
      ency: "cn_turnover_amount",
    },
    {
      label: "两融余额 & 维持担保比例",
      val: cv.margin?.latest ? `${fmt(cv.margin.latest, 0, " 亿")}` : "—",
      sub: cv.margin?.collateral_ratio
        ? `担保比 ${fmt(cv.margin.collateral_ratio, 1, "%")} ｜ 5日 ${fmtSigned(cv.margin.chg_5d_yi, 1, "亿")} (${cv.margin.date})`
        : `5日变动 ${fmtSigned(cv.margin?.chg_5d_yi, 1, "亿")} (${cv.margin?.date || "—"})`,
      ency: cv.margin?.collateral_ratio ? "cn_margin_collateral" : "cn_margin",
    },
  ];
  $("#cn-sentiment-kpis").innerHTML = cnKpis.map((k) => `
    <article class="kpi-card">
      <div class="kpi-head">
        <span class="kpi-label">${esc(k.label)}</span>
        <button type="button" class="info-chip" data-ency="${esc(k.ency)}" style="padding:0.12rem 0.42rem;">ⓘ</button>
      </div>
      <div class="kpi-value">${esc(k.val)}</div>
      <div class="kpi-sub">${esc(k.sub)}</div>
    </article>
  `).join("");

  // Limit-up Ladder & Top Stocks
  $("#cn-zt-date-label").textContent = cs.date ? `涨停池日期：${cs.date}` : "";
  const ladderEntries = Object.entries(cs.ladder || {});
  $("#cn-ladder-wrap").innerHTML = ladderEntries.length
    ? ladderEntries.map(([b, cnt]) => `<span class="ladder-pill">${esc(b)} <strong>${cnt}家</strong></span>`).join("")
    : `<span class="muted">暂无连板统计</span>`;

  $("#table-cn-ladder tbody").innerHTML = (cs.top_lb_stocks || []).map((s) => `
    <tr>
      <td><strong>${esc(s.name)}</strong> <span class="mono muted">${esc(s.code)}</span></td>
      <td class="num"><span class="tag-pill ${s.boards >= 3 ? "bear" : ""}">${s.boards} 连板</span></td>
      <td>${esc(s.industry)}</td>
      <td class="num">${fmt(s.turnover_yi, 2)}</td>
    </tr>
  `).join("");

  renderCnIndustryHeatmap();

  // CNN Fear & Greed sub-indicators
  const fg = d.us?.fear_greed || {};
  const fgBadge = $("#us-fg-badge");
  fgBadge.textContent = fg.score !== undefined ? `${fmt(fg.score, 1)} · ${fg.rating_cn || fg.rating}` : "—";
  fgBadge.dataset.tone = (fg.score ?? 50) <= 30 ? "cool" : (fg.score ?? 50) >= 70 ? "hot" : "neutral";

  $("#cnn-sub-grid").innerHTML = (fg.sub_indicators || []).map((s) => {
    const col = scoreColor(s.score);
    return `
      <div class="cnn-sub-item">
        <div class="cnn-sub-top">
          <span style="font-weight:600;">${esc(s.name)}</span>
          <strong class="mono" style="color:${col};">${fmt(s.score, 0)} (${esc(s.rating_cn)})</strong>
        </div>
        <div class="mini-bar-track"><div class="mini-bar-fill" style="inline-size:${Math.min(100, Math.max(0, s.score ?? 50))}%;background:${col};"></div></div>
        <span style="font-size:0.7rem;color:var(--ink-muted);">${esc(s.desc)}</span>
      </div>
    `;
  }).join("");

  // US 11 GICS Sectors Breadth Matrix
  const sb = d.us?.sector_breadth || {};
  $("#us-breadth-summary").textContent = sb.total
    ? `MA20 ${sb.above_ma20}/${sb.total} (${sb.above_ma20_pct}%) ｜ MA50 ${sb.above_ma50}/${sb.total} (${sb.above_ma50_pct}%) ｜ MA200 ${sb.above_ma200}/${sb.total} (${sb.above_ma200_pct}%)`
    : "—";

  $("#us-sector-grid").innerHTML = (sb.sectors || []).map((sec) => `
    <article class="sec-card">
      <div class="snap-top">
        <span class="snap-name">${esc(sec.cn_name)} <span class="mono muted">${esc(sec.key)}</span></span>
        <strong class="mono ${signClass(sec.chg_20d)}">${fmtSigned(sec.chg_20d)}</strong>
      </div>
      <div class="snap-deltas">
        <span>日 <strong class="${signClass(sec.chg_1d)}">${fmtSigned(sec.chg_1d)}</strong></span>
        <span>60D <strong class="${signClass(sec.chg_60d)}">${fmtSigned(sec.chg_60d)}</strong></span>
        <span class="muted">RSI ${fmt(sec.rsi14, 0)}</span>
      </div>
      <div class="ma-dots">
        <span class="ma-dot ${sec.above_ma20 ? "above" : "below"}">MA20 ${sec.above_ma20 ? "✓" : "✕"}</span>
        <span class="ma-dot ${sec.above_ma50 ? "above" : "below"}">MA50 ${sec.above_ma50 ? "✓" : "✕"}</span>
        <span class="ma-dot ${sec.above_ma200 ? "above" : "below"}">MA200 ${sec.above_ma200 ? "✓" : "✕"}</span>
      </div>
    </article>
  `).join("");
}

function renderCnIndustryHeatmap() {
  const all = [...(STATE.data?.cn?.industries || [])];
  const q = STATE.cnIndQuery.trim().toLowerCase();
  const inds = q ? all.filter((x) => `${x.name} ${x.leader}`.toLowerCase().includes(q)) : all;

  const k = STATE.cnIndSort;
  inds.sort((a, b) => (b[k] ?? -9999) - (a[k] ?? -9999));

  const upCnt = all.filter((x) => (x.pct ?? 0) > 0).length;
  const dnCnt = all.filter((x) => (x.pct ?? 0) < 0).length;
  const sumEl = $("#cn-ind-summary");
  if (sumEl) {
    sumEl.textContent = `显示 ${inds.length}/${all.length} 行业 ｜ 涨 ${upCnt} / 跌 ${dnCnt}`;
  }

  const isUsColor = document.documentElement.dataset.colorMode === "us";
  $("#cn-industry-heatmap").innerHTML = inds.length
    ? inds.map((ind) => {
        const pct = ind.pct ?? 0;
        const intensity = Math.min(0.45, Math.abs(pct) / 7.5 + 0.08);
        const upRgb = isUsColor ? "46,196,134" : "236,91,91";
        const dnRgb = isUsColor ? "236,91,91" : "46,196,134";
        const bg = pct >= 0 ? `rgba(${upRgb},${intensity.toFixed(2)})` : `rgba(${dnRgb},${intensity.toFixed(2)})`;
        return `
          <div class="heat-tile" style="background:${bg};" title="${esc(ind.name)}｜涨跌 ${fmtSigned(ind.pct)}｜净流入 ${fmtSigned(ind.net_inflow_yi, 1, '亿')}｜上涨占比 ${ind.up_ratio}%｜领涨 ${esc(ind.leader)}">
            <span class="heat-name">${esc(ind.name)}</span>
            <span class="heat-val ${signClass(ind.pct)}">${fmtSigned(ind.pct)}</span>
            <span class="heat-sub">流 ${fmtSigned(ind.net_inflow_yi, 1, "亿")} · 涨${ind.up_ratio}%</span>
          </div>
        `;
      }).join("")
    : `<div class="muted" style="grid-column:1/-1;padding:1rem;text-align:center;">未匹配到相关行业板块</div>`;
}

function renderSentimentCharts() {
  const d = STATE.data;
  if (!d) return;
  const cv = d.cn?.valuation || {};
  const um = d.us?.macro || {};
  const fg = d.us?.fear_greed || {};
  const pal = chartPalette();

  // Chart 1: A-share Style Turnover Share OR High20 vs Low20 Breadth
  const cHl = getChart("chart-cn-highlow");
  if (cHl) {
    let bMode = STATE.cnBreadthMode;
    if (bMode === "high_low" && !cv.high_low?.high20_series?.length) bMode = "turnover_share";
    $$("#seg-cn-breadth-mode .seg-btn").forEach((b) => b.classList.toggle("active", b.dataset.val === bMode));

    if (bMode === "high_low" && cv.high_low?.high20_series?.length) {
      cHl.setOption({
        tooltip: { trigger: "axis", backgroundColor: pal.bgTip, borderColor: pal.borderTip, textStyle: { color: pal.ink, fontSize: 12 } },
        legend: { top: 0, textStyle: { color: pal.text, fontSize: 11 } },
        grid: { left: 50, right: 20, top: 54, bottom: 48 },
        dataZoom: [{ type: "inside" }, { type: "slider", height: 16, bottom: 6 }],
        xAxis: { type: "category", data: cv.high_low.high20_series.map((p) => p[0]), axisLabel: { color: pal.text, fontSize: 10 } },
        yAxis: { type: "value", name: "股票家数", nameGap: 10, nameTextStyle: { color: pal.text, fontSize: 10 }, axisLabel: { color: pal.text, fontSize: 10 }, splitLine: { lineStyle: { color: pal.grid } } },
        series: [
          { name: "创20日新高家数", type: "line", showSymbol: false, lineStyle: { width: 1.8, color: pal.up }, areaStyle: { color: pal.upArea }, data: cv.high_low.high20_series.map((p) => p[1]) },
          { name: "创20日新低家数", type: "line", showSymbol: false, lineStyle: { width: 1.8, color: pal.down }, areaStyle: { color: pal.downArea }, data: (cv.high_low.low20_series || []).map((p) => p[1]) },
        ],
      }, true);
    } else if (cv.style_turnover_share?.star50?.series?.length) {
      const sh = cv.style_turnover_share;
      const dates = sh.star50.series.map((p) => p[0]);
      const divMap = new Map((sh.dividend?.series || []).map((p) => [p[0], p[1]]));
      const c2000Map = new Map((sh.csi2000?.series || []).map((p) => [p[0], p[1]]));
      cHl.setOption({
        tooltip: { trigger: "axis", backgroundColor: pal.bgTip, borderColor: pal.borderTip, textStyle: { color: pal.ink, fontSize: 12 } },
        legend: { top: 0, type: "scroll", textStyle: { color: pal.text, fontSize: 11 } },
        grid: { left: 50, right: 20, top: 56, bottom: 48 },
        dataZoom: [{ type: "inside" }, { type: "slider", height: 16, bottom: 6 }],
        xAxis: { type: "category", data: dates, axisLabel: { color: pal.text, fontSize: 10 } },
        yAxis: { type: "value", name: "占全A成交比 (%)", nameGap: 10, nameTextStyle: { color: pal.text, fontSize: 10 }, axisLabel: { color: pal.text, fontSize: 10 }, splitLine: { lineStyle: { color: pal.grid } } },
        series: [
          { name: "中证2000(微盘)成交占比%", type: "line", showSymbol: false, lineStyle: { width: 1.8, color: pal.blue }, data: dates.map((dt) => c2000Map.get(dt) ?? null) },
          { name: "科创50 成交占比%", type: "line", showSymbol: false, lineStyle: { width: 1.9, color: pal.red }, data: sh.star50.series.map((p) => p[1]) },
          { name: "中证红利 成交占比%", type: "line", showSymbol: false, lineStyle: { width: 1.9, color: pal.accent }, data: dates.map((dt) => divMap.get(dt) ?? null) },
        ],
      }, true);
    }
  }

  // Chart 2: A-share Congestion OR Margin Balance OR Maintenance Collateral Ratio
  const cCg = getChart("chart-cn-congestion");
  if (cCg) {
    const mode = STATE.cnSentChartMode;
    let pts = [];
    let seriesName = "";
    let yName = "";
    let col = pal.amber;
    let area = "rgba(232,168,56,0.14)";
    let markLines = [];

    if (mode === "congestion" && cv.congestion?.series?.length) {
      pts = cv.congestion.series;
      seriesName = cv.congestion.name;
      yName = "拥挤度 (%)";
    } else if (mode === "collateral" && cv.margin?.collateral_series?.length) {
      pts = cv.margin.collateral_series;
      seriesName = "全市场平均维持担保比例 (%)";
      yName = "担保比例 (%)";
      col = pal.teal;
      area = "rgba(45,212,191,0.13)";
      markLines = [
        { yAxis: 230, lineStyle: { color: pal.green, type: "dashed" }, label: { position: "insideEndBottom", formatter: "230% 杠杆出清警戒", color: pal.green, fontSize: 10 } },
        { yAxis: 285, lineStyle: { color: pal.red, type: "dashed" }, label: { position: "insideEndTop", formatter: "285% 杠杆亢奋区", color: pal.red, fontSize: 10 } },
      ];
    } else if (cv.margin?.series?.length) {
      pts = cv.margin.series;
      seriesName = cv.margin.name;
      yName = "融资余额 (亿)";
      col = pal.blue;
      area = "rgba(79,168,232,0.14)";
    }

    if (pts.length) {
      cCg.setOption({
        tooltip: { trigger: "axis", backgroundColor: pal.bgTip, borderColor: pal.borderTip, textStyle: { color: pal.ink, fontSize: 12 } },
        grid: { left: 58, right: 22, top: 32, bottom: 48 },
        dataZoom: [{ type: "inside" }, { type: "slider", height: 16, bottom: 6 }],
        xAxis: { type: "category", data: pts.map((p) => p[0]), axisLabel: { color: pal.text, fontSize: 10 } },
        yAxis: { type: "value", scale: true, name: yName, nameGap: 10, nameTextStyle: { color: pal.text, fontSize: 10 }, axisLabel: { color: pal.text, fontSize: 10 }, splitLine: { lineStyle: { color: pal.grid } } },
        series: [
          {
            name: seriesName,
            type: "line",
            showSymbol: false,
            lineStyle: { width: 2, color: col },
            areaStyle: { color: area },
            data: pts.map((p) => p[1]),
            markLine: markLines.length ? { silent: true, symbol: "none", data: markLines } : undefined,
          },
        ],
      }, true);
    }
  }

  // Chart 3: CNN Fear & Greed Historical Curve
  const cFg = getChart("chart-us-fg");
  if (cFg && fg.series?.length) {
    cFg.setOption({
      tooltip: { trigger: "axis", backgroundColor: pal.bgTip, borderColor: pal.borderTip, textStyle: { color: pal.ink, fontSize: 12 } },
      grid: { left: 42, right: 22, top: 24, bottom: 28 },
      xAxis: { type: "category", data: fg.series.map((p) => p[0]), axisLabel: { color: pal.text, fontSize: 10 } },
      yAxis: { type: "value", min: 0, max: 100, axisLabel: { color: pal.text, fontSize: 10 }, splitLine: { lineStyle: { color: pal.grid } } },
      series: [
        {
          name: "CNN Fear & Greed",
          type: "line",
          showSymbol: false,
          lineStyle: { width: 2.2, color: pal.accent },
          areaStyle: { color: "rgba(216,169,86,0.14)" },
          data: fg.series.map((p) => p[1]),
          markLine: {
            silent: true,
            symbol: "none",
            data: [
              { yAxis: 75, lineStyle: { color: pal.red, type: "dashed" }, label: { position: "insideEndTop", formatter: "极度贪婪 75", color: pal.red, fontSize: 10 } },
              { yAxis: 25, lineStyle: { color: pal.green, type: "dashed" }, label: { position: "insideEndBottom", formatter: "极度恐慌 25", color: pal.green, fontSize: 10 } },
            ],
          },
        },
      ],
    }, true);
  }

  // Chart 4: US VIX & Term Structure OR SKEW
  const cVix = getChart("chart-us-vix");
  if (cVix) {
    if (STATE.usVolMode === "vix_term" && um.vix?.series?.length) {
      const termMap = new Map((um.vix_term?.series || []).map((p) => [p[0], p[1]]));
      cVix.setOption({
        tooltip: { trigger: "axis", backgroundColor: pal.bgTip, borderColor: pal.borderTip, textStyle: { color: pal.ink, fontSize: 12 } },
        legend: { top: 0, textStyle: { color: pal.text, fontSize: 11 } },
        grid: { left: 44, right: 48, top: 54, bottom: 52 },
        dataZoom: [{ type: "inside" }, { type: "slider", height: 18, bottom: 8 }],
        xAxis: { type: "category", data: um.vix.series.map((p) => p[0]), axisLabel: { color: pal.text, fontSize: 10 } },
        yAxis: [
          { type: "value", name: "VIX", nameGap: 10, nameTextStyle: { color: pal.text, fontSize: 10 }, axisLabel: { color: pal.text, fontSize: 10 }, splitLine: { lineStyle: { color: pal.grid } } },
          { type: "value", name: "VIX/VIX3M", nameGap: 10, scale: true, nameTextStyle: { color: pal.text, fontSize: 10 }, axisLabel: { color: pal.text, fontSize: 10 }, splitLine: { show: false } },
        ],
        series: [
          { name: "CBOE VIX", type: "line", showSymbol: false, lineStyle: { width: 1.8, color: pal.red }, areaStyle: { color: "rgba(236,91,91,0.12)" }, data: um.vix.series.map((p) => p[1]) },
          {
            name: "VIX / VIX3M 期限比",
            type: "line",
            yAxisIndex: 1,
            showSymbol: false,
            lineStyle: { width: 1.6, color: pal.blue },
            data: um.vix.series.map((p) => termMap.get(p[0]) ?? null),
            markLine: { silent: true, symbol: "none", data: [{ yAxis: 1.0, lineStyle: { color: pal.amber, type: "dashed", width: 1.4 }, label: { position: "insideEndTop", formatter: "1.0 倒挂警戒线", color: pal.amber, fontSize: 10 } }] },
          },
        ],
      }, true);
    } else if (um.skew?.series?.length) {
      cVix.setOption({
        tooltip: { trigger: "axis", backgroundColor: pal.bgTip, borderColor: pal.borderTip, textStyle: { color: pal.ink, fontSize: 12 } },
        grid: { left: 46, right: 24, top: 28, bottom: 52 },
        dataZoom: [{ type: "inside" }, { type: "slider", height: 18, bottom: 8 }],
        xAxis: { type: "category", data: um.skew.series.map((p) => p[0]), axisLabel: { color: pal.text, fontSize: 10 } },
        yAxis: { type: "value", scale: true, name: "SKEW", nameTextStyle: { color: pal.text, fontSize: 10 }, axisLabel: { color: pal.text, fontSize: 10 }, splitLine: { lineStyle: { color: pal.grid } } },
        series: [
          {
            name: "CBOE SKEW 黑天鹅指数",
            type: "line",
            showSymbol: false,
            lineStyle: { width: 2, color: pal.purple },
            areaStyle: { color: "rgba(167,139,250,0.14)" },
            data: um.skew.series.map((p) => p[1]),
            markLine: { silent: true, symbol: "none", data: [{ yAxis: 145, lineStyle: { color: pal.red, type: "dashed" }, label: { position: "insideEndTop", formatter: "145 尾部风险高位", color: pal.red, fontSize: 10 } }] },
          },
        ],
      }, true);
    }
  }
}

// ---------------------------------------------------------------------------
// TAB 5: Quant Factors, Cross-Asset Correlation Matrix & Technical Resonance
// ---------------------------------------------------------------------------
function renderFactorCharts() {
  const d = STATE.data;
  if (!d) return;
  const pal = chartPalette();
  const colors = [pal.accent, pal.blue, pal.green, pal.red, pal.purple, pal.teal, pal.amber, "#f472b6", "#38bdf8"];

  const plotMulti = (domId, rows) => {
    const chart = getChart(domId);
    if (!chart || !rows.length) return;
    const dates = rows[0].rel_curve_1y?.map((p) => p[0]) || [];
    chart.setOption({
      tooltip: { trigger: "axis", backgroundColor: pal.bgTip, borderColor: pal.borderTip, textStyle: { color: pal.ink, fontSize: 11 } },
      legend: { top: 0, type: "scroll", textStyle: { color: pal.text, fontSize: 11 } },
      grid: { left: 50, right: 20, top: 62, bottom: 28 },
      xAxis: { type: "category", data: dates, axisLabel: { color: pal.text, fontSize: 10 } },
      yAxis: { type: "value", scale: true, name: "相对强弱 (基准=100)", nameGap: 12, nameTextStyle: { color: pal.text, fontSize: 10 }, axisLabel: { color: pal.text, fontSize: 10 }, splitLine: { lineStyle: { color: pal.grid } } },
      series: rows.map((row, idx) => {
        const map = new Map((row.rel_curve_1y || []).map((p) => [p[0], p[1]]));
        return {
          name: row.name,
          type: "line",
          showSymbol: false,
          lineStyle: { width: 1.9, color: colors[idx % colors.length] },
          data: dates.map((dt) => map.get(dt) ?? null),
          markLine: idx === 0 ? { silent: true, symbol: "none", data: [{ yAxis: 100, lineStyle: { color: pal.text, type: "dashed", width: 1 }, label: { position: "insideEndTop", formatter: "基准 100", color: pal.text, fontSize: 10 } }] } : undefined,
        };
      }),
    }, true);
  };

  plotMulti("chart-us-factors", d.factors?.us || []);
  plotMulti("chart-cn-factors", d.factors?.cn || []);

  // Risk-Return Efficiency Quadrant Scatter Chart (smart cross-series anti-overlap label placement!)
  const cScat = getChart("chart-factor-scatter");
  if (cScat) {
    const cnRows = (d.factors?.cn || []).filter((r) => r.ann_vol !== null && r.ret_250d !== null);
    const usRows = (d.factors?.us || []).filter((r) => r.ann_vol !== null && r.ret_250d !== null);
    const allPts = [...cnRows, ...usRows];
    const xs = allPts.map((r) => r.ann_vol);
    const ys = allPts.map((r) => r.ret_250d);
    const xSpan = Math.max(1, Math.max(...xs) - Math.min(...xs));
    const ySpan = Math.max(1, Math.max(...ys) - Math.min(...ys));
    const xMax = Math.max(...xs);

    // Assign non-colliding label directions across ALL 16 points jointly
    const placedPos = new Map();
    const sortedAll = [...allPts].sort((a, b) => a.ann_vol - b.ann_vol || b.ret_250d - a.ret_250d);
    for (let i = 0; i < sortedAll.length; i++) {
      const p = sortedAll[i];
      let pos = p.ann_vol > xMax - xSpan * 0.14 ? "left" : "top";
      // Check close neighbors already placed
      for (let j = 0; j < i; j++) {
        const q = sortedAll[j];
        const dx = Math.abs(p.ann_vol - q.ann_vol) / xSpan;
        const dy = Math.abs(p.ret_250d - q.ret_250d) / ySpan;
        if (dx < 0.16 && dy < 0.14) {
          const qPos = placedPos.get(q.key);
          if (p.ret_250d <= q.ret_250d) {
            pos = qPos === "bottom" ? (p.ann_vol >= q.ann_vol ? "right" : "left") : "bottom";
          } else {
            pos = qPos === "top" ? (p.ann_vol >= q.ann_vol ? "right" : "left") : "top";
          }
        }
      }
      placedPos.set(p.key, pos);
    }

    const toPts = (rows) => rows.map((r) => ({
      value: [r.ann_vol, r.ret_250d, r.sharpe_1y ?? 0],
      name: r.name.split(" (")[0],
      fullName: r.name,
      market: r.market,
      dd: r.max_dd_1y,
      excess: r.excess_250d,
      sortino: r.sortino_1y,
      label: { position: placedPos.get(r.key) || "top", distance: 5 },
    }));
    cScat.setOption({
      tooltip: {
        backgroundColor: pal.bgTip,
        borderColor: pal.borderTip,
        textStyle: { color: pal.ink, fontSize: 12 },
        formatter: (p) => {
          const dt = p.data;
          return `<strong>[${esc(dt.market)}] ${esc(dt.fullName)}</strong><br/>1年收益：${fmtSigned(dt.value[1])} ｜ 超额：${fmtSigned(dt.excess)}<br/>年化波动：${fmt(dt.value[0], 1, "%")} ｜ 最大回撤：${fmt(dt.dd, 1, "%")}<br/>夏普：${fmt(dt.value[2], 2)} ｜ 索提诺：${fmt(dt.sortino, 2)}`;
        },
      },
      legend: { top: 4, textStyle: { color: pal.text, fontSize: 11 } },
      grid: { left: 52, right: 34, top: 42, bottom: 44 },
      xAxis: {
        type: "value",
        scale: true,
        name: "年化波动率 (%)  ← 越低越稳",
        nameLocation: "middle",
        nameGap: 25,
        nameTextStyle: { color: pal.text, fontSize: 11 },
        axisLabel: { color: pal.text, fontSize: 10 },
        splitLine: { lineStyle: { color: pal.grid } },
      },
      yAxis: {
        type: "value",
        scale: true,
        name: "1年收益率 (%)",
        nameTextStyle: { color: pal.text, fontSize: 11 },
        axisLabel: { color: pal.text, fontSize: 10 },
        splitLine: { lineStyle: { color: pal.grid } },
      },
      series: [
        {
          name: "中国大A 风格因子",
          type: "scatter",
          symbolSize: (v) => Math.max(11, Math.min(24, 14 + (v[2] || 0) * 4.5)),
          itemStyle: { color: pal.accent, borderColor: "#fff", borderWidth: 1 },
          label: { show: true, formatter: (p) => p.data.name, color: pal.ink, fontSize: 10 },
          labelLayout: { moveOverlap: "shiftY" },
          data: toPts(cnRows),
          markLine: { silent: true, symbol: "none", data: [{ yAxis: 0, lineStyle: { color: pal.text, type: "dashed", width: 1 } }] },
        },
        {
          name: "美股 Smart Beta 因子",
          type: "scatter",
          symbolSize: (v) => Math.max(11, Math.min(24, 14 + (v[2] || 0) * 4.5)),
          itemStyle: { color: pal.blue, borderColor: "#fff", borderWidth: 1 },
          label: { show: true, formatter: (p) => p.data.name, color: pal.ink, fontSize: 10 },
          labelLayout: { moveOverlap: "shiftY" },
          data: toPts(usRows),
        },
      ],
    }, true);
  }

  renderCorrelationMatrix();
}

function renderCorrelationMatrix() {
  const corr = STATE.data?.correlations?.[STATE.corrWindow];
  const chart = getChart("chart-corr-matrix");
  const hl = $("#corr-highlights");

  if (!corr || !corr.labels?.length) {
    if (hl) hl.innerHTML = `<span class="muted">暂无相关性矩阵数据，请先刷新数据</span>`;
    return;
  }

  if (hl) {
    const posChips = (corr.top_pos || []).slice(0, 2).map((p) =>
      `<span class="corr-chip pos">最强共振：${esc(p.a)} × ${esc(p.b)} <strong>${p.corr >= 0 ? "+" : ""}${p.corr.toFixed(2)}</strong></span>`
    );
    const negChips = (corr.top_neg || []).slice(0, 2).map((p) =>
      `<span class="corr-chip neg">最佳对冲：${esc(p.a)} × ${esc(p.b)} <strong>${p.corr >= 0 ? "+" : ""}${p.corr.toFixed(2)}</strong></span>`
    );
    hl.innerHTML = [...posChips, ...negChips].join("");
  }

  if (!chart) return;
  const pal = chartPalette();
  const labels = corr.labels;
  const heatData = [];
  for (let i = 0; i < labels.length; i++) {
    for (let j = 0; j < labels.length; j++) {
      const v = corr.matrix?.[i]?.[j];
      if (v !== null && v !== undefined) heatData.push([j, i, v]);
    }
  }

  chart.setOption({
    tooltip: {
      backgroundColor: pal.bgTip,
      borderColor: pal.borderTip,
      textStyle: { color: pal.ink, fontSize: 12 },
      formatter: (p) => {
        const [x, y, v] = p.data;
        const tone = v >= 0.6 ? "强正相关" : v <= -0.25 ? "显著负相关/对冲" : "低相关分散";
        return `<strong>${esc(labels[y])} × ${esc(labels[x])}</strong><br/>相关系数 ρ = <strong>${v >= 0 ? "+" : ""}${Number(v).toFixed(2)}</strong> (${tone})<br/>窗口：近 ${corr.lookback} 交易日 (${corr.start_date} ~ ${corr.end_date})`;
      },
    },
    grid: { left: 72, right: 16, top: 10, bottom: 72 },
    xAxis: {
      type: "category",
      data: labels,
      axisLabel: { color: pal.text, fontSize: 9.5, rotate: 42, interval: 0 },
      splitArea: { show: false },
    },
    yAxis: {
      type: "category",
      data: labels,
      inverse: true,
      axisLabel: { color: pal.text, fontSize: 9.5, interval: 0 },
      splitArea: { show: false },
    },
    visualMap: {
      min: -1,
      max: 1,
      calculable: false,
      show: false,
      inRange: {
        color: pal.isLight
          ? ["#1d6fa5", "#6bb3e0", "#f4efe6", "#e6b46c", "#cf3434"]
          : ["#1d6fa5", "#244c72", "#161d29", "#a36c24", "#d94a4a"],
      },
    },
    series: [
      {
        type: "heatmap",
        data: heatData,
        label: {
          show: true,
          fontSize: 8.5,
          fontFamily: "JetBrains Mono",
          color: pal.isLight ? "#171c24" : "#efeae0",
          formatter: (p) => (p.data[0] === p.data[1] ? "1" : Number(p.data[2]).toFixed(1)),
        },
        itemStyle: { borderColor: pal.isLight ? "#fffdf9" : "#0a0d12", borderWidth: 1 },
      },
    ],
  }, true);
}

function renderFactorTable() {
  const d = STATE.data;
  if (!d) return;
  let rows = [...(d.factors?.cn || []), ...(d.factors?.us || [])];
  if (STATE.factorMarketFilter !== "ALL") {
    rows = rows.filter((r) => r.market === STATE.factorMarketFilter);
  }
  // Initial default sort by 1Y excess descending
  rows.sort((a, b) => (b.excess_250d ?? -9999) - (a.excess_250d ?? -9999));

  $("#table-factors tbody").innerHTML = rows.map((r) => `
    <tr>
      <td data-value="${esc(r.market)}"><span class="mkt-tag ${mktClass(r.market)}">${esc(r.market)}</span></td>
      <td data-value="${esc(r.name)}"><strong>${esc(r.name)}</strong></td>
      <td class="num ${signClass(r.ret_5d)}" data-value="${r.ret_5d ?? ""}">${fmtSigned(r.ret_5d)}</td>
      <td class="num ${signClass(r.ret_20d)}" data-value="${r.ret_20d ?? ""}">${fmtSigned(r.ret_20d)}</td>
      <td class="num ${signClass(r.ret_60d)}" data-value="${r.ret_60d ?? ""}">${fmtSigned(r.ret_60d)}</td>
      <td class="num ${signClass(r.ret_250d)}" data-value="${r.ret_250d ?? ""}">${fmtSigned(r.ret_250d)}</td>
      <td class="num ${signClass(r.excess_250d)}" data-value="${r.excess_250d ?? ""}"><strong>${fmtSigned(r.excess_250d)}</strong></td>
      <td class="num" data-value="${r.ann_vol ?? ""}">${fmt(r.ann_vol, 1, "%")}</td>
      <td class="num" data-value="${r.sharpe_1y ?? ""}">${fmt(r.sharpe_1y, 2)}</td>
      <td class="num" data-value="${r.sortino_1y ?? ""}">${fmt(r.sortino_1y, 2)}</td>
      <td class="num" data-value="${r.calmar_1y ?? ""}">${fmt(r.calmar_1y, 2)}</td>
      <td class="num down" data-value="${r.max_dd_1y ?? ""}">${fmt(r.max_dd_1y, 1, "%")}</td>
      <td><button type="button" class="info-chip" data-ency="${esc(r.encyclopedia_id)}">ⓘ 详解</button></td>
    </tr>
  `).join("");
}

function renderTechTable() {
  const d = STATE.data;
  if (!d) return;
  let rows = [...(d.cn?.tech_profiles || []), ...(d.us?.tech_profiles || [])];
  if (STATE.techMarketFilter !== "ALL") {
    rows = rows.filter((r) => r.market === STATE.techMarketFilter);
  }

  $("#table-technicals tbody").innerHTML = rows.map((r) => {
    const scoreTone = r.tech_score >= 65 ? "bull" : r.tech_score <= 35 ? "bear" : "";
    return `
      <tr>
        <td data-value="${esc(r.market)}"><span class="mkt-tag ${mktClass(r.market)}">${esc(r.market)}</span></td>
        <td data-value="${esc(r.name)}"><strong>${esc(r.name)}</strong> <span class="muted" style="font-size:0.74rem;">${esc(r.group)}</span></td>
        <td class="num" data-value="${r.close ?? ""}">${fmt(r.close, 2)}</td>
        <td class="num ${signClass(r.chg_1d)}" data-value="${r.chg_1d ?? ""}">${fmtSigned(r.chg_1d)}</td>
        <td class="num ${signClass(r.chg_20d)}" data-value="${r.chg_20d ?? ""}">${fmtSigned(r.chg_20d)}</td>
        <td class="num" data-value="${r.rsi14 ?? ""}">${fmt(r.rsi14, 1)}</td>
        <td data-value="${esc(r.macd_state)}">${esc(r.macd_state)}</td>
        <td class="num" data-value="${r.bb_pctb ?? ""}">${fmt(r.bb_pctb, 0, "%")}</td>
        <td class="num ${signClass(r.bias20)}" data-value="${r.bias20 ?? ""}">${fmtSigned(r.bias20)}</td>
        <td data-value="${esc(r.ma_trend)}">${esc(r.ma_trend)}</td>
        <td class="num" data-value="${r.tech_score ?? ""}"><span class="tag-pill ${scoreTone}">${fmt(r.tech_score, 0)} · ${esc(r.tech_signal)}</span></td>
      </tr>
    `;
  }).join("");
}

// ---------------------------------------------------------------------------
// TAB 6: Complete Indicator & Factor Encyclopedia
// ---------------------------------------------------------------------------
function renderEncyclopediaGrid() {
  const q = STATE.encyQuery.trim().toLowerCase();
  const cat = STATE.encyCategory;

  const list = STATE.encyclopedia.filter((item) => {
    if (cat !== "ALL" && item.category !== cat) return false;
    if (!q) return true;
    const blob = `${item.name} ${item.en_name} ${item.market} ${item.category} ${item.summary} ${item.formula} ${item.interpretation}`.toLowerCase();
    return blob.includes(q);
  });

  $("#ency-count-label").textContent = `当前显示 ${list.length} / ${STATE.encyclopedia.length} 个观察指标与量化因子`;

  $("#ency-grid").innerHTML = list.map((item) => {
    const live = getLiveReadingForEncyclopedia(item.id);
    return `
      <article class="ency-card" data-ency="${esc(item.id)}">
        <div class="alert-top">
          <div style="display:flex; gap:0.35rem; flex-wrap:wrap;">
            <span class="mkt-tag ${mktClass(item.market)}">${esc(item.market)}</span>
            <span class="mkt-tag">${esc(item.category)}</span>
          </div>
          <span class="muted" style="font-size:0.72rem;">${esc(item.horizon)}</span>
        </div>
        <h3 class="card-title" style="font-size:0.96rem;">${esc(item.name)}</h3>
        ${live ? `<div class="mono" style="font-size:0.78rem; color:var(--accent);">实盘：${esc(live.value)}</div>` : ""}
        <p style="margin:0; font-size:0.82rem; color:var(--ink-secondary);">${esc(item.summary)}</p>
        <div class="ency-formula">${esc(item.formula)}</div>
        <div style="display:flex; justify-content:space-between; align-items:center; font-size:0.74rem; color:var(--ink-muted); margin-top:auto;">
          <span>${esc(item.data_source).slice(0, 34)}</span>
          <span style="color:var(--accent);">展开完整详解 →</span>
        </div>
      </article>
    `;
  }).join("");
}

// ---------------------------------------------------------------------------
// Lazy Per-Tab Chart Dispatch & Theme/Color Redraw
// ---------------------------------------------------------------------------
function renderActiveTabChartsIfNeeded(force = false) {
  if (!STATE.data) return;
  const tab = STATE.activeTab;
  if (!force && !STATE.dirtyCharts.has(tab)) return;
  STATE.dirtyCharts.delete(tab);

  if (tab === "panel-overview") {
    renderThermometerGauge("chart-cn-gauge", STATE.data.temperatures?.cn);
    renderThermometerGauge("chart-us-gauge", STATE.data.temperatures?.us);
  } else if (tab === "panel-valuation") {
    renderValuationCharts();
  } else if (tab === "panel-ratios") {
    renderRatioLabCharts();
  } else if (tab === "panel-sentiment") {
    renderSentimentCharts();
  } else if (tab === "panel-factors") {
    renderFactorCharts();
  }
}

function renderAllViews() {
  if (!STATE.data) return;
  const meta = STATE.data.meta || {};
  const tsShort = (meta.generated_at || "—").replace(/^\d{4}-/, "").slice(0, 11);
  const pill = $("#data-timestamp");
  pill.textContent = `${tsShort} · ${meta.ok_sources}/${meta.total_sources}`;
  pill.title = `生成于 ${meta.generated_at} · 耗时 ${meta.duration_sec ?? "—"}s · 成功 ${meta.ok_sources}/${meta.total_sources} 数据源`;

  renderOverviewDOM();
  renderValuationDOM();
  renderRatioLabDOM();
  renderSentimentDOM();
  renderFactorTable();
  renderTechTable();
  renderEncyclopediaGrid();

  markAllChartsDirty();
  requestAnimationFrame(() => {
    renderActiveTabChartsIfNeeded(true);
    resizeVisibleCharts();
  });
}

// ---------------------------------------------------------------------------
// Live Data Loading, History Switcher & Background Refresh Polling
// ---------------------------------------------------------------------------
function renderHistorySelector() {
  const sel = $("#history-select");
  if (!sel) return;
  if (STATE.historyDates.length <= 1) {
    sel.hidden = true;
    return;
  }
  sel.hidden = false;
  sel.innerHTML = `<option value="latest">最新快照</option>` +
    STATE.historyDates.map((dt) => `<option value="${esc(dt)}">历史 ${esc(dt)}</option>`).join("");
  sel.value = STATE.activeHistoryDate;
}

async function switchHistorySnapshot(dateVal) {
  const banner = $("#status-banner");
  STATE.activeHistoryDate = dateVal;
  const url = dateVal === "latest" ? "/api/data" : `/api/history/${encodeURIComponent(dateVal)}`;
  try {
    const res = await fetch(url);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    STATE.data = await res.json();
    if (dateVal === "latest") {
      banner.hidden = true;
    } else {
      banner.hidden = false;
      banner.innerHTML = `正在回溯历史快照：<strong>${esc(dateVal)}</strong>（生成时间 ${esc(STATE.data.meta?.generated_at)}） &nbsp;<button type="button" class="link-btn" id="btn-back-latest">返回最新实盘 →</button>`;
      $("#btn-back-latest")?.addEventListener("click", () => {
        $("#history-select").value = "latest";
        switchHistorySnapshot("latest");
      });
    }
    renderAllViews();
  } catch (err) {
    banner.hidden = false;
    banner.textContent = `历史快照加载失败：${err}`;
  }
}

async function loadData() {
  const banner = $("#status-banner");
  try {
    const [dataRes, encyRes, assetRes, histRes] = await Promise.all([
      fetch("/api/data"),
      fetch("/api/encyclopedia"),
      fetch("/api/assets"),
      fetch("/api/history"),
    ]);
    if (encyRes.ok) {
      const ej = await encyRes.json();
      STATE.encyclopedia = ej.items || [];
      STATE.encyById = Object.fromEntries(STATE.encyclopedia.map((x) => [x.id, x]));
    }
    if (assetRes.ok) {
      const aj = await assetRes.json();
      STATE.assets = aj.assets || [];
      populateAssetSelectors();
    }
    if (histRes.ok) {
      const hj = await histRes.json();
      STATE.historyDates = hj.dates || [];
      renderHistorySelector();
    }
    if (!dataRes.ok) {
      banner.hidden = false;
      banner.textContent = "尚未检测到本地数据快照，请点击右上角「刷新数据」开始采集实时市场指标。";
      renderEncyclopediaGrid();
      return;
    }
    STATE.data = await dataRes.json();
    banner.hidden = true;
    await hydratePinnedCustomRatios();
    renderAllViews();
    syncFromHash();
  } catch (err) {
    banner.hidden = false;
    banner.textContent = `数据加载异常：${err}`;
  }
}

async function triggerRefresh() {
  const btn = $("#btn-refresh");
  const label = $("#refresh-label");
  const bar = $("#refresh-progress-bar");
  const fill = $("#refresh-progress-fill");
  const text = $("#refresh-progress-text");

  btn.disabled = true;
  btn.classList.add("is-running");
  label.textContent = "采集中…";
  bar.hidden = false;
  fill.style.inlineSize = "5%";
  text.textContent = "正在并发拉取最新大A与美股实时行情…";

  try {
    await fetch("/api/refresh?force=true", { method: "POST" });
  } catch (err) {
    text.textContent = `启动失败：${err}`;
    btn.disabled = false;
    btn.classList.remove("is-running");
    label.textContent = "刷新数据";
    return;
  }

  clearInterval(STATE.refreshTimer);
  STATE.refreshTimer = setInterval(async () => {
    try {
      const st = await (await fetch("/api/refresh/status")).json();
      fill.style.inlineSize = `${st.progress || 10}%`;
      text.textContent = `[${st.progress || 0}%] ${st.stage || "采集中"}`;
      if (!st.running) {
        clearInterval(STATE.refreshTimer);
        btn.disabled = false;
        btn.classList.remove("is-running");
        label.textContent = "刷新数据";
        if (st.last_error) {
          text.textContent = `刷新出错：${st.last_error}`;
        } else {
          text.textContent = `并发刷新完成（耗时 ${st.duration_sec}s），正在更新图表…`;
          STATE.activeHistoryDate = "latest";
          await loadData();
          setTimeout(() => { bar.hidden = true; }, 2200);
        }
      }
    } catch {
      clearInterval(STATE.refreshTimer);
      btn.disabled = false;
      btn.classList.remove("is-running");
      label.textContent = "刷新数据";
    }
  }, 1200);
}

// ---------------------------------------------------------------------------
// Wire Event Listeners & Init
// ---------------------------------------------------------------------------
function bindEvents() {
  // Tabs + Arrow-key roving support
  const tabs = $$("#main-tablist .nav-tab");
  for (const tab of tabs) {
    tab.addEventListener("click", () => activateTab(tab.dataset.panel));
    tab.addEventListener("keydown", (e) => {
      const idx = tabs.indexOf(tab);
      let next = -1;
      if (e.key === "ArrowRight") next = (idx + 1) % tabs.length;
      else if (e.key === "ArrowLeft") next = (idx - 1 + tabs.length) % tabs.length;
      else if (e.key === "Home") next = 0;
      else if (e.key === "End") next = tabs.length - 1;
      if (next >= 0) {
        e.preventDefault();
        tabs[next].focus();
        activateTab(tabs[next].dataset.panel);
      }
    });
  }

  for (const dlg of $$("dialog.inspector-dialog")) {
    dlg.addEventListener("close", () => { dlg.returnValue = ""; });
  }

  $("#btn-goto-ratios")?.addEventListener("click", () => activateTab("panel-ratios"));
  $("#btn-report")?.addEventListener("click", openReportModal);
  $("#btn-refresh")?.addEventListener("click", triggerRefresh);
  $("#btn-cmd")?.addEventListener("click", openCommandPalette);
  $("#history-select")?.addEventListener("change", (e) => switchHistorySnapshot(e.target.value));

  // Theme toggle (Dark Obsidian <-> Light Archival Paper)
  const savedTheme = localStorage.getItem(STORAGE_KEYS.theme) || "dark";
  document.documentElement.dataset.theme = savedTheme;
  $("#btn-theme")?.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem(STORAGE_KEYS.theme, next);
    markAllChartsDirty();
    renderActiveTabChartsIfNeeded(true);
  });

  // Color convention toggle (红涨绿跌 <-> 绿涨红跌) synced across heatmap AND all charts!
  const savedColor = localStorage.getItem(STORAGE_KEYS.colorMode) || "cn";
  document.documentElement.dataset.colorMode = savedColor;
  $("#btn-color-mode").textContent = savedColor === "cn" ? "红涨绿跌" : "绿涨红跌";
  $("#btn-color-mode")?.addEventListener("click", () => {
    const next = document.documentElement.dataset.colorMode === "cn" ? "us" : "cn";
    document.documentElement.dataset.colorMode = next;
    localStorage.setItem(STORAGE_KEYS.colorMode, next);
    $("#btn-color-mode").textContent = next === "cn" ? "红涨绿跌" : "绿涨红跌";
    renderCnIndustryHeatmap();
    markAllChartsDirty();
    renderActiveTabChartsIfNeeded(true);
  });

  // Global delegated clicks for encyclopedia modal, ratio selection & pin removal
  document.addEventListener("click", (e) => {
    const delPin = e.target.closest("[data-del-pin]");
    if (delPin) {
      e.stopPropagation();
      removePinnedCustomRatio(delPin.dataset.delPin);
      return;
    }
    const ratioJump = e.target.closest("[data-jump-ratio]");
    if (ratioJump) {
      jumpToRatio(ratioJump.dataset.jumpRatio);
      return;
    }
    const selectRatio = e.target.closest("[data-select-ratio]");
    if (selectRatio) {
      STATE.selectedRatioId = selectRatio.dataset.selectRatio;
      renderRatioLabDOM();
      renderRatioLabCharts();
      updateUrlHash();
      return;
    }
    const alertCard = e.target.closest(".alert-card");
    if (alertCard && alertCard.dataset.ratio) {
      jumpToRatio(alertCard.dataset.ratio);
      return;
    }
    const encyTrigger = e.target.closest("[data-ency]");
    if (encyTrigger && encyTrigger.dataset.ency) {
      openEncyclopediaModal(encyTrigger.dataset.ency);
    }
  });

  // Keyboard activation for ratio list items
  $("#ratio-list")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      const item = e.target.closest("[data-select-ratio]");
      if (item) {
        e.preventDefault();
        STATE.selectedRatioId = item.dataset.selectRatio;
        renderRatioLabDOM();
        renderRatioLabCharts();
        updateUrlHash();
      }
    }
  });

  // Custom Ratio Synthesizer events
  $("#btn-custom-swap")?.addEventListener("click", () => {
    const n = $("#custom-num-select");
    const d = $("#custom-den-select");
    if (!n || !d) return;
    const tmp = n.value;
    n.value = d.value;
    d.value = tmp;
  });
  $("#btn-custom-build")?.addEventListener("click", buildCustomRatioInteractive);
  $("#btn-custom-pin")?.addEventListener("click", pinCurrentCustomRatio);

  // Ratio Log Scale & PNG Export
  $("#btn-ratio-log")?.addEventListener("click", (e) => {
    STATE.ratioLogScale = !STATE.ratioLogScale;
    e.currentTarget.setAttribute("aria-pressed", STATE.ratioLogScale ? "true" : "false");
    renderRatioLabCharts();
  });
  $("#btn-ratio-png")?.addEventListener("click", () => {
    const inst = STATE.charts["chart-ratio-main"];
    if (!inst || inst.isDisposed()) return;
    const isLight = document.documentElement.dataset.theme === "light";
    const url = inst.getDataURL({ type: "png", pixelRatio: 2, backgroundColor: isLight ? "#fffdf9" : "#11161f" });
    const a = document.createElement("a");
    a.href = url;
    a.download = `quant_atlas_${STATE.selectedRatioId || "ratio"}.png`;
    a.click();
  });

  // Valuation sub-toggles
  $("#seg-cn-val-mode")?.addEventListener("click", (e) => {
    const btn = e.target.closest(".seg-btn");
    if (!btn) return;
    $$("#seg-cn-val-mode .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
    STATE.cnValMode = btn.dataset.val;
    renderValuationCharts();
  });

  $("#seg-bond-mode")?.addEventListener("click", (e) => {
    const btn = e.target.closest(".seg-btn");
    if (!btn) return;
    $$("#seg-bond-mode .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
    STATE.bondMode = btn.dataset.val;
    renderValuationCharts();
  });

  // Ratio Lab controls
  $("#ratio-market-filter")?.addEventListener("click", (e) => {
    const btn = e.target.closest(".pill");
    if (!btn) return;
    $$("#ratio-market-filter .pill").forEach((b) => b.classList.toggle("active", b === btn));
    STATE.ratioMarketFilter = btn.dataset.market;
    renderRatioLabDOM();
    renderRatioLabCharts();
  });

  $("#seg-ratio-view")?.addEventListener("click", (e) => {
    const btn = e.target.closest(".seg-btn");
    if (!btn) return;
    $$("#seg-ratio-view .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
    STATE.ratioViewMode = btn.dataset.mode;
    renderRatioLabCharts();
  });

  $("#seg-ratio-range")?.addEventListener("click", (e) => {
    const btn = e.target.closest(".seg-btn");
    if (!btn) return;
    $$("#seg-ratio-range .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
    STATE.ratioRangeBars = Number(btn.dataset.range || 0);
    renderRatioLabCharts();
  });

  // Sentiment controls
  $("#seg-cn-breadth-mode")?.addEventListener("click", (e) => {
    const btn = e.target.closest(".seg-btn");
    if (!btn) return;
    $$("#seg-cn-breadth-mode .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
    STATE.cnBreadthMode = btn.dataset.val;
    renderSentimentCharts();
  });

  $("#seg-cn-sent-chart")?.addEventListener("click", (e) => {
    const btn = e.target.closest(".seg-btn");
    if (!btn) return;
    $$("#seg-cn-sent-chart .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
    STATE.cnSentChartMode = btn.dataset.val;
    renderSentimentCharts();
  });

  $("#seg-cn-ind-sort")?.addEventListener("click", (e) => {
    const btn = e.target.closest(".seg-btn");
    if (!btn) return;
    $$("#seg-cn-ind-sort .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
    STATE.cnIndSort = btn.dataset.sort;
    renderCnIndustryHeatmap();
  });

  $("#cn-ind-search")?.addEventListener("input", (e) => {
    STATE.cnIndQuery = e.target.value;
    renderCnIndustryHeatmap();
  });

  $("#seg-us-vol-mode")?.addEventListener("click", (e) => {
    const btn = e.target.closest(".seg-btn");
    if (!btn) return;
    $$("#seg-us-vol-mode .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
    STATE.usVolMode = btn.dataset.val;
    renderSentimentCharts();
  });

  // Correlation Window Toggle
  $("#seg-corr-window")?.addEventListener("click", (e) => {
    const btn = e.target.closest(".seg-btn");
    if (!btn) return;
    $$("#seg-corr-window .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
    STATE.corrWindow = btn.dataset.win;
    renderCorrelationMatrix();
  });

  // Factors & Tech market filters
  $("#factor-market-filter")?.addEventListener("click", (e) => {
    const btn = e.target.closest(".pill");
    if (!btn) return;
    $$("#factor-market-filter .pill").forEach((b) => b.classList.toggle("active", b === btn));
    STATE.factorMarketFilter = btn.dataset.market;
    renderFactorTable();
  });

  $("#tech-market-filter")?.addEventListener("click", (e) => {
    const btn = e.target.closest(".pill");
    if (!btn) return;
    $$("#tech-market-filter .pill").forEach((b) => b.classList.toggle("active", b === btn));
    STATE.techMarketFilter = btn.dataset.market;
    renderTechTable();
  });

  // Encyclopedia search & category filter
  $("#ency-search")?.addEventListener("input", (e) => {
    STATE.encyQuery = e.target.value;
    renderEncyclopediaGrid();
  });

  $("#ency-cat-filter")?.addEventListener("click", (e) => {
    const btn = e.target.closest(".pill");
    if (!btn) return;
    $$("#ency-cat-filter .pill").forEach((b) => b.classList.toggle("active", b === btn));
    STATE.encyCategory = btn.dataset.cat;
    renderEncyclopediaGrid();
  });

  // Command Palette events
  $("#cmd-input")?.addEventListener("input", () => {
    STATE.cmdActiveIdx = 0;
    renderCommandResults();
  });
  $("#cmd-input")?.addEventListener("keydown", (e) => {
    if (!STATE.cmdItems.length) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      STATE.cmdActiveIdx = (STATE.cmdActiveIdx + 1) % STATE.cmdItems.length;
      renderCommandResults();
      $("#cmd-results .cmd-item.selected")?.scrollIntoView({ block: "nearest" });
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      STATE.cmdActiveIdx = (STATE.cmdActiveIdx - 1 + STATE.cmdItems.length) % STATE.cmdItems.length;
      renderCommandResults();
      $("#cmd-results .cmd-item.selected")?.scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") {
      e.preventDefault();
      executeCommandItem(STATE.cmdItems[STATE.cmdActiveIdx]);
    }
  });
  $("#cmd-results")?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-cmd-idx]");
    if (!btn) return;
    executeCommandItem(STATE.cmdItems[Number(btn.dataset.cmdIdx)]);
  });

  // Global keyboard shortcuts: Ctrl+K / Cmd+K / "/" opens Command Palette
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      openCommandPalette();
      return;
    }
    if (e.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName || "")) {
      e.preventDefault();
      openCommandPalette();
    }
  });

  window.addEventListener("hashchange", syncFromHash);
  window.addEventListener("resize", () => requestAnimationFrame(resizeVisibleCharts));
}

document.addEventListener("DOMContentLoaded", () => {
  installDialogOutsideClickFallback();
  wireSortableTables();
  bindEvents();
  loadData();
});
