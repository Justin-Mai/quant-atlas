"""Master pipeline orchestrating CN + US collectors, viral ratios, factor matrices, thermometers, and reports."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import threading
import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from observatory.collectors.cn_market import collect_cn_market
from observatory.collectors.us_market import collect_us_market
from observatory.config import (
    CORRELATION_ASSETS,
    HISTORY_DIR,
    LATEST_JSON,
    RATIO_DEFINITIONS,
    REPORTS_DIR,
    ROOT_DIR,
)
from observatory.encyclopedia import ENCYCLOPEDIA
from observatory.metrics_math import (
    compute_correlation_matrix,
    compute_ratio_series,
    compute_regime_diagnosis,
    safe_float,
    synthesize_temperature,
)
from observatory.report_gen import export_encyclopedia_markdown, generate_daily_markdown


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return round(max(lo, min(hi, val)), 1)


def _build_cn_temperature(cn: Dict[str, Any]) -> Dict[str, Any]:
    """Build transparent 0-100 China A-share market temperature (0=ice/opportunity, 100=overheated/risk)."""
    val = cn.get("valuation", {})
    sent = cn.get("sentiment", {})
    comps: List[Dict[str, Any]] = []

    # 1. ERP (Higher ERP = cheaper = LOWER temperature!)
    erp = val.get("erp") or {}
    if erp.get("percentile") is not None:
        comps.append({
            "name": "沪深300 股债性价比 (ERP)",
            "raw": f"{erp['latest']}% (分位 {erp['percentile']}%)",
            "score": _clamp(100.0 - float(erp["percentile"])),
            "weight": 26,
            "dimension": "长线估值",
            "encyclopedia_id": "cn_erp",
        })

    # 2. Buffett Indicator (Higher ratio = hotter)
    buf = val.get("buffett") or {}
    if buf.get("percentile") is not None:
        comps.append({
            "name": "A股巴菲特指标 (市值/GDP)",
            "raw": f"{buf['latest']}% (分位 {buf['percentile']}%)",
            "score": _clamp(float(buf["percentile"])),
            "weight": 18,
            "dimension": "长线估值",
            "encyclopedia_id": "cn_buffett",
        })

    # 3. Below Net Asset Ratio (Higher below-net = colder/cheaper!)
    bn = val.get("below_net") or {}
    if bn.get("percentile") is not None:
        comps.append({
            "name": "全A破净率 (PB<1)",
            "raw": f"{bn['latest']}% (分位 {bn['percentile']}%)",
            "score": _clamp(100.0 - float(bn["percentile"])),
            "weight": 14,
            "dimension": "长线估值",
            "encyclopedia_id": "cn_below_net",
        })

    # 4. High-Low 20D Market Breadth
    hl = val.get("high_low") or {}
    if hl.get("ratio20") is not None:
        comps.append({
            "name": "20日新高/新低市场宽度",
            "raw": f"新高 {hl['high20']} / 新低 {hl['low20']} ({hl['ratio20']}%)",
            "score": _clamp(float(hl["ratio20"])),
            "weight": 16,
            "dimension": "市场宽度",
            "encyclopedia_id": "cn_breadth_adv_dec",
        })

    # 5. Live Advance Ratio / Short-term Activity
    act = sent.get("market_activity") or {}
    if act.get("up_ratio_pct") is not None:
        comps.append({
            "name": "实时全市场上涨家数占比",
            "raw": f"涨 {act['up']} / 跌 {act['down']} ({act['up_ratio_pct']}%)",
            "score": _clamp(float(act["up_ratio_pct"])),
            "weight": 14,
            "dimension": "短线情绪",
            "encyclopedia_id": "cn_breadth_adv_dec",
        })

    # 6. Limit-up Seal Rate & Breadth
    if sent.get("seal_rate") is not None:
        zt = sent.get("zt_count") or 0
        dt = sent.get("dt_count") or 0
        # Blend seal rate and limit up/down balance
        ud_score = (zt / max(1, zt + dt)) * 100.0
        s_score = 0.5 * float(sent["seal_rate"]) + 0.5 * ud_score
        comps.append({
            "name": "涨跌停与封板情绪",
            "raw": f"涨停 {zt} / 跌停 {dt} / 封板率 {sent['seal_rate']}%",
            "score": _clamp(s_score),
            "weight": 12,
            "dimension": "短线情绪",
            "encyclopedia_id": "cn_sentiment_limit",
        })

    return synthesize_temperature(comps)


def _build_us_temperature(us: Dict[str, Any], ratios_by_id: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """Build transparent 0-100 US market temperature (0=panic/opportunity, 100=euphoria/risk)."""
    mac = us.get("macro", {})
    fg = us.get("fear_greed", {})
    sb = us.get("sector_breadth", {})
    comps: List[Dict[str, Any]] = []

    # 1. CNN Fear & Greed (direct 0-100)
    if fg.get("score") is not None:
        comps.append({
            "name": "CNN 恐慌与贪婪指数",
            "raw": f"{fg['score']} ({fg.get('rating_cn', '')})",
            "score": _clamp(float(fg["score"])),
            "weight": 26,
            "dimension": "短线情绪",
            "encyclopedia_id": "us_fear_greed",
        })

    # 2. VIX Volatility (Lower VIX = hotter/more complacent; Higher VIX = colder/fearful)
    vix = mac.get("vix") or {}
    if vix.get("percentile") is not None:
        comps.append({
            "name": "CBOE VIX 波动率位置",
            "raw": f"{vix['latest']} (5年分位 {vix['percentile']}%)",
            "score": _clamp(100.0 - float(vix["percentile"])),
            "weight": 20,
            "dimension": "短线情绪",
            "encyclopedia_id": "us_vix_term",
        })

    # 3. 11 GICS Sectors MA50 Breadth
    if sb.get("above_ma50_pct") is not None:
        comps.append({
            "name": "美股11大板块 MA50 宽度",
            "raw": f"{sb['above_ma50']}/{sb['total']} 板块站上 MA50 ({sb['above_ma50_pct']}%)",
            "score": _clamp(float(sb["above_ma50_pct"])),
            "weight": 18,
            "dimension": "市场宽度",
            "encyclopedia_id": "us_sector_breadth",
        })

    # 4. Credit Risk Proxy (HYG/IEF percentile)
    hyg_ief = ratios_by_id.get("ratio_hyg_ief")
    if hyg_ief and hyg_ief.get("percentile_all") is not None:
        comps.append({
            "name": "信用风险偏好 (HYG/IEF)",
            "raw": f"{hyg_ief['latest']} (5年分位 {hyg_ief['percentile_all']}%)",
            "score": _clamp(float(hyg_ief["percentile_all"])),
            "weight": 16,
            "dimension": "宏观信用",
            "encyclopedia_id": "us_credit_spread",
        })

    # 5. US S&P 500 Valuation / ERP (Lower ERP = more expensive = hotter)
    us_erp = mac.get("us_erp") or {}
    if us_erp.get("latest") is not None:
        # Map ERP from +5% (score 10) to -1% (score 95)
        erp_val = float(us_erp["latest"])
        erp_heat = _clamp(80.0 - erp_val * 14.0)
        comps.append({
            "name": "标普500 股债性价比 (ERP)",
            "raw": f"{erp_val:+.2f}% (PE {us_erp.get('spx_pe')} vs 10Y {us_erp.get('us10y')}%)",
            "score": erp_heat,
            "weight": 20,
            "dimension": "长线估值",
            "encyclopedia_id": "us_erp",
        })
    else:
        # Fallback to SPX 3Y price percentile if PE scrape blocked
        spx_prof = next((p for p in us.get("tech_profiles", []) if p["key"] == "SPX"), None)
        if spx_prof and spx_prof.get("pct_3y") is not None:
            comps.append({
                "name": "标普500 三年价格分位",
                "raw": f"{spx_prof['close']} (3年分位 {spx_prof['pct_3y']}%)",
                "score": _clamp(float(spx_prof["pct_3y"])),
                "weight": 20,
                "dimension": "趋势位置",
                "encyclopedia_id": "us_erp",
            })

    return synthesize_temperature(comps)


def _build_alerts(cn: Dict[str, Any], us: Dict[str, Any], ratios: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Automatically surface extreme percentiles, inversions, and notable signals."""
    alerts: List[Dict[str, Any]] = []
    cn_val = cn.get("valuation", {})
    cn_sent = cn.get("sentiment", {})
    us_mac = us.get("macro", {})
    fg = us.get("fear_greed", {})

    # Check A-share valuation extremes
    erp = cn_val.get("erp") or {}
    if erp.get("percentile") is not None and (erp["percentile"] >= 80 or erp["percentile"] <= 20):
        hi = erp["percentile"] >= 80
        alerts.append({
            "market": "A股",
            "name": "沪深300 股债性价比 (ERP)",
            "value_text": f"{erp['latest']}%",
            "badge": f"历史分位 {erp['percentile']}%",
            "severity": "opportunity" if hi else "warning",
            "note": "权益相对国债性价比处于历史极高区（左侧机会）" if hi else "股债性价比偏低，权益估值偏贵",
            "encyclopedia_id": "cn_erp",
        })

    bn = cn_val.get("below_net") or {}
    if bn.get("latest") is not None and bn["latest"] >= 10.0:
        alerts.append({
            "market": "A股",
            "name": "全A破净率",
            "value_text": f"{bn['latest']}% ({bn.get('below_count')}家)",
            "badge": "超过10%大底警戒线",
            "severity": "opportunity",
            "note": "全市场超一成个股跌破净资产，具备显著长期安全边际",
            "encyclopedia_id": "cn_below_net",
        })

    act = cn_sent.get("market_activity") or {}
    if act.get("up_ratio_pct") is not None and (act["up_ratio_pct"] <= 22 or act["up_ratio_pct"] >= 80):
        cold = act["up_ratio_pct"] <= 22
        alerts.append({
            "market": "A股",
            "name": "全市场实时普跌/普涨极值",
            "value_text": f"涨 {act['up']} / 跌 {act['down']}",
            "badge": f"上涨占比 {act['up_ratio_pct']}%",
            "severity": "opportunity" if cold else "warning",
            "note": "短线情绪陷入普跌冰点，关注超跌修复与抗跌主线" if cold else "短线全面普涨高潮，警惕次日分歧",
            "encyclopedia_id": "cn_breadth_adv_dec",
        })

    # US SKEW / VIX Term / Fear & Greed / Yield Curve
    skew = us_mac.get("skew") or {}
    if skew.get("latest") is not None and skew["latest"] >= 145:
        alerts.append({
            "market": "美股",
            "name": "CBOE SKEW 黑天鹅尾部风险",
            "value_text": f"{skew['latest']}",
            "badge": f"5年分位 {skew.get('percentile')}%",
            "severity": "warning",
            "note": "SKEW 突破 145 高位，机构对深度虚值看跌期权对冲需求升温",
            "encyclopedia_id": "us_skew",
        })

    vterm = us_mac.get("vix_term") or {}
    if vterm.get("latest") is not None and vterm["latest"] >= 1.0:
        alerts.append({
            "market": "美股",
            "name": "VIX / VIX3M 期限结构倒挂",
            "value_text": f"{vterm['latest']}x",
            "badge": "Backwardation 恐慌倒挂",
            "severity": "warning",
            "note": "近月波动率高于远月，反映短期恐慌抛售极致释放",
            "encyclopedia_id": "us_vix_term",
        })

    us_erp = us_mac.get("us_erp") or {}
    if us_erp.get("latest") is not None and us_erp["latest"] <= 0.5:
        alerts.append({
            "market": "美股",
            "name": "标普500 股债性价比极低",
            "value_text": f"{us_erp['latest']:+.2f}%",
            "badge": f"10Y美债 {us_erp.get('us10y')}%",
            "severity": "warning",
            "note": "美股盈利收益率接近或低于无风险10Y美债，高利率下估值容错率偏低",
            "encyclopedia_id": "us_erp",
        })

    if fg.get("score") is not None and (fg["score"] <= 25 or fg["score"] >= 75):
        fear = fg["score"] <= 25
        alerts.append({
            "market": "美股",
            "name": "CNN 恐慌与贪婪指数",
            "value_text": f"{fg['score']} ({fg.get('rating_cn')})",
            "badge": "极度恐慌" if fear else "极度贪婪",
            "severity": "opportunity" if fear else "warning",
            "note": "美股逆向情绪进入极度恐慌区，关注左侧机会" if fear else "情绪高度亢奋，防范短期获利回吐",
            "encyclopedia_id": "us_fear_greed",
        })

    # Viral Ratios at extreme percentiles (<=15% or >=85%)
    for r in ratios:
        p = r.get("percentile_all")
        if p is not None and (p <= 15 or p >= 85):
            alerts.append({
                "market": r["market"],
                "name": r["name"],
                "value_text": f"{r['latest']} (Z={r['zscore']:+.2f}σ)" if r.get("zscore") is not None else str(r["latest"]),
                "badge": f"历史分位 {p}% · {r['regime']}",
                "severity": "info",
                "note": r["interpretation"],
                "encyclopedia_id": r["encyclopedia_id"],
                "ratio_id": r["id"],
            })

    return alerts


def _atomic_write_text(path, content: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def run_pipeline(
    progress_cb: Optional[Callable[[str, int], None]] = None,
    force: bool = False,
) -> Dict[str, Any]:
    """Execute complete CN + US data collection concurrently, calculation, persistence, and report generation."""
    t0 = time.time()
    prog_lock = threading.Lock()
    max_pct = [0]

    def _emit(stage: str, pct: int) -> None:
        if not progress_cb:
            return
        with prog_lock:
            eff = max(max_pct[0], pct)
            max_pct[0] = eff
            progress_cb(stage, eff)

    _emit("并行启动大A与美股全景数据引擎" + ("（强制实时拉取）" if force else ""), 2)

    # Run CN and US data collection concurrently!
    with ThreadPoolExecutor(max_workers=2) as pool:
        cn_fut = pool.submit(collect_cn_market, _emit, force)
        us_fut = pool.submit(collect_us_market, _emit, force)
        cn_raw = cn_fut.result()
        us_raw = us_fut.result()

    # Merge bond_bundle (US 10Y-2Y & CN-US 10Y spread) into us_raw["macro"]
    bond_bundle = cn_raw.get("bond_bundle") or {}
    if "us_10y_2y" in bond_bundle:
        us_raw["macro"]["spread_10y_2y"] = bond_bundle["us_10y_2y"]
    if "cn_us_10y" in bond_bundle:
        us_raw["macro"]["cn_us_10y"] = bond_bundle["cn_us_10y"]

    _emit(f"计算 {len(RATIO_DEFINITIONS)} 组网红跨资产/风格比值、通道与历史分位", 80)

    # Compute all Viral & Cross-Asset Ratios
    source_map = {
        "cn": cn_raw["dfs_indices"],
        "us": us_raw["dfs_indices"],
        "macro": us_raw["dfs_macro"],
    }
    ratios: List[Dict[str, Any]] = []
    ratios_by_id: Dict[str, Dict[str, Any]] = {}
    for rdef in RATIO_DEFINITIONS:
        num_df = source_map.get(rdef["num_source"], {}).get(rdef["num_key"])
        den_df = source_map.get(rdef["den_source"], {}).get(rdef["den_key"])
        if (den_df is None or den_df.empty) and rdef.get("fallback_den_key"):
            den_df = source_map.get(rdef["den_source"], {}).get(rdef["fallback_den_key"])
        # Allow HYG/IEF from dfs_macro if not in dfs_indices
        if num_df is None and rdef["num_source"] == "us":
            num_df = us_raw["dfs_macro"].get(rdef["num_key"])
        if den_df is None and rdef["den_source"] == "us":
            den_df = us_raw["dfs_macro"].get(rdef["den_key"])
        res = compute_ratio_series(num_df, den_df, rdef)
        if res:
            ratios.append(res)
            ratios_by_id[res["id"]] = res

    # Compute 60D & 250D Cross-Asset Correlation Matrices
    _emit("计算全球 14 大核心资产 60日/250日 收益率相关性矩阵", 86)
    corr_items = [
        {
            "key": c["key"],
            "label": c["label"],
            "market": c["market"],
            "df": source_map.get(c["source"], {}).get(c["key"]),
        }
        for c in CORRELATION_ASSETS
    ]
    correlations = {
        "d60": compute_correlation_matrix(corr_items, lookback=60),
        "d250": compute_correlation_matrix(corr_items, lookback=250),
    }

    # Preserve valid cached valuation/sentiment entries from previous latest.json if an upstream site temporarily 504s
    if LATEST_JSON.exists():
        try:
            prev = json.loads(LATEST_JSON.read_text(encoding="utf-8"))
            prev_cn_val = (prev.get("cn") or {}).get("valuation") or {}
            for k, v in prev_cn_val.items():
                if k not in cn_raw["valuation"] and v:
                    cn_raw["valuation"][k] = v
            prev_cn_sent = (prev.get("cn") or {}).get("sentiment") or {}
            for k, v in prev_cn_sent.items():
                if k not in cn_raw["sentiment"] and v:
                    cn_raw["sentiment"][k] = v
        except Exception:
            pass

    _emit("合成大A & 美股双市场温度计、跨市场共振诊断与极值雷达", 91)

    cn_temp = _build_cn_temperature(cn_raw)
    us_temp = _build_us_temperature(us_raw, ratios_by_id)
    alerts = _build_alerts(cn_raw, us_raw, ratios)
    regime = compute_regime_diagnosis(
        cn_temp,
        us_temp,
        cn_raw["valuation"],
        us_raw["macro"],
        ratios,
        cn_raw["factors"],
        us_raw["factors"],
    )

    now = datetime.now()
    date_str = now.strftime("%Y-%m-%d")
    report_path = REPORTS_DIR / f"{date_str}.md"
    history_path = HISTORY_DIR / f"{date_str}.json"
    guide_path = ROOT_DIR / "docs" / "INDICATORS_GUIDE.md"

    ok_sources = cn_raw["stats"]["ok"] + us_raw["stats"]["ok"]
    total_sources = cn_raw["stats"]["total"] + us_raw["stats"]["total"]

    # Clean compact JSON-serializable payload (strip raw DataFrames)
    payload: Dict[str, Any] = {
        "meta": {
            "app": "Quant Atlas · 大A + 美股全景指标与因子观测台",
            "version": "2.0.0",
            "date": date_str,
            "generated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
            "duration_sec": round(time.time() - t0, 1),
            "force_refresh": force,
            "ok_sources": ok_sources,
            "total_sources": total_sources,
            "latest_json": "data/latest.json",
            "report_path": f"data/reports/{date_str}.md",
        },
        "temperatures": {
            "cn": cn_temp,
            "us": us_temp,
        },
        "regime": regime,
        "alerts": alerts,
        "cn": {
            "valuation": cn_raw["valuation"],
            "sentiment": cn_raw["sentiment"],
            "industries": cn_raw["industries"],
            "tech_profiles": cn_raw["tech_profiles"],
        },
        "us": {
            "macro": us_raw["macro"],
            "fear_greed": us_raw["fear_greed"],
            "sector_breadth": us_raw["sector_breadth"],
            "tech_profiles": us_raw["tech_profiles"],
        },
        "ratios": ratios,
        "factors": {
            "cn": cn_raw["factors"],
            "us": us_raw["factors"],
        },
        "correlations": correlations,
        "encyclopedia_count": len(ENCYCLOPEDIA),
    }

    _emit("原子化持久化紧凑 JSON 快照并导出每日 Markdown 复盘报告", 96)

    serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    _atomic_write_text(LATEST_JSON, serialized)
    _atomic_write_text(history_path, serialized)
    generate_daily_markdown(payload, report_path)
    export_encyclopedia_markdown(guide_path)

    _emit("全部指标统计与日报生成完成", 100)

    return payload
