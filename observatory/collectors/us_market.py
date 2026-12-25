"""US & Global market collector: Yahoo Finance v8 Chart API + CNN Fear & Greed (with 7 sub-indicators)."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import requests
from curl_cffi import requests as creq

from observatory.config import (
    DATA_DIR,
    US_FACTOR_ETFS,
    US_INDICES,
    US_MACRO_ASSETS,
    US_SECTOR_ETFS,
)

YAHOO_CACHE_DIR = DATA_DIR / "cache" / "yahoo"
YAHOO_CACHE_DIR.mkdir(parents=True, exist_ok=True)
CACHE_TTL_SEC = 3600 * 3  # 3 hours fresh cache to avoid Yahoo 429 on rapid re-runs
from observatory.metrics_math import (
    compute_factor_row,
    compute_technical_profile,
    downsample_series,
    pct_return,
    percentile_rank,
    safe_float,
    zscore_stats,
)

YAHOO_HOSTS = ["query1.finance.yahoo.com", "query2.finance.yahoo.com"]

RATING_CN_MAP = {
    "extreme fear": "极度恐慌",
    "fear": "恐慌",
    "neutral": "中性",
    "greed": "贪婪",
    "extreme greed": "极度贪婪",
}

CNN_SUB_META = [
    ("market_momentum_sp500", "标普500 动量 (vs MA125)", "标普500相对125日均线偏离度"),
    ("stock_price_strength", "股价强度 (52周新高 vs 新低)", "纽交所创52周新高与新低股票差值"),
    ("stock_price_breadth", "市场宽度 (McClellan 成交量广度)", "上涨股与下跌股成交量广度累积"),
    ("put_call_options", "期权 Put/Call 比率", "CBOE 5日看跌/看涨期权成交比"),
    ("market_volatility_vix", "波动率 VIX (vs 50日均值)", "VIX 相对其50日均线的偏离水平"),
    ("junk_bond_demand", "垃圾债需求 (信用利差)", "高收益债与投资级债收益率之差"),
    ("safe_haven_demand", "避险需求 (股债20日收益差)", "近20日股票与美债回报率之差"),
]


def _make_yahoo_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json,text/plain,*/*",
    })
    return s


def _cache_path(symbol: str, range_str: str):
    safe = symbol.replace("^", "IDX_").replace("=", "_").replace("-", "_")
    return YAHOO_CACHE_DIR / f"{safe}_{range_str}.csv"


def fetch_yahoo_chart(
    session: requests.Session,
    symbol: str,
    range_str: str = "5y",
    interval: str = "1d",
) -> Tuple[Optional[pd.DataFrame], Dict[str, Any]]:
    """Fetch OHLCV daily history from Yahoo Finance v8 chart API with disk cache + 429 backoff."""
    cpath = _cache_path(symbol, range_str)
    if cpath.exists() and (time.time() - cpath.stat().st_mtime) < CACHE_TTL_SEC:
        try:
            cached = pd.read_csv(cpath)
            if not cached.empty and "close" in cached.columns:
                return cached, {"cached": True}
        except Exception:
            pass

    last_err = ""
    for attempt in range(4):
        host = YAHOO_HOSTS[attempt % len(YAHOO_HOSTS)]
        url = f"https://{host}/v8/finance/chart/{symbol}"
        try:
            r = session.get(url, params={"range": range_str, "interval": interval}, timeout=12)
            if r.status_code == 429:
                last_err = "HTTP 429"
                time.sleep(1.5 * (attempt + 1))
                continue
            if r.status_code != 200:
                last_err = f"HTTP {r.status_code}"
                time.sleep(0.5)
                continue
            payload = r.json()
            results = (payload.get("chart") or {}).get("result") or []
            if not results:
                last_err = "empty result"
                continue
            res = results[0]
            meta = res.get("meta") or {}
            timestamps = res.get("timestamp") or []
            quote = ((res.get("indicators") or {}).get("quote") or [{}])[0]
            adj_list = ((res.get("indicators") or {}).get("adjclose") or [{}])[0].get("adjclose")
            closes = quote.get("close") or []
            opens = quote.get("open") or [None] * len(timestamps)
            highs = quote.get("high") or [None] * len(timestamps)
            lows = quote.get("low") or [None] * len(timestamps)
            vols = quote.get("volume") or [None] * len(timestamps)

            # Use adjclose for ETFs (dividends affect HYG/SCHD/SPY/RSP ratios), raw close for indices/futures/yields
            use_adj = (
                adj_list is not None
                and len(adj_list) == len(timestamps)
                and not symbol.startswith("^")
                and "=" not in symbol
                and not symbol.endswith("-USD")
            )

            rows = []
            for i, ts in enumerate(timestamps):
                c_raw = closes[i] if i < len(closes) else None
                c_adj = adj_list[i] if (use_adj and i < len(adj_list)) else None
                c = c_adj if c_adj is not None else c_raw
                if c is None:
                    continue
                dt = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
                rows.append({
                    "date": dt,
                    "open": opens[i] if i < len(opens) else c,
                    "high": highs[i] if i < len(highs) else c,
                    "low": lows[i] if i < len(lows) else c,
                    "close": float(c),
                    "raw_close": float(c_raw) if c_raw is not None else float(c),
                    "volume": vols[i] if i < len(vols) else 0,
                })
            if not rows:
                continue
            df = pd.DataFrame(rows).drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
            try:
                df.to_csv(cpath, index=False)
            except Exception:
                pass
            return df, meta
        except Exception as exc:
            last_err = str(exc)
            time.sleep(0.5)

    # Stale cache fallback if live Yahoo rate-limits temporarily
    if cpath.exists():
        try:
            cached = pd.read_csv(cpath)
            if not cached.empty and "close" in cached.columns:
                return cached, {"stale_cache": True, "error": last_err}
        except Exception:
            pass
    return None, {"error": last_err}


def fetch_cnn_fear_greed() -> Dict[str, Any]:
    """Fetch live CNN Fear & Greed Index + all 7 sub-indicators via curl_cffi, with GitHub CSV fallback."""
    try:
        resp = creq.get(
            "https://production.dataviz.cnn.io/index/fearandgreed/graphdata",
            impersonate="chrome",
            timeout=15,
        )
        if resp.status_code == 200:
            data = resp.json()
            fg = data.get("fear_and_greed") or {}
            hist_raw = (data.get("fear_and_greed_historical") or {}).get("data") or []
            dates, vals = [], []
            for pt in hist_raw:
                x_ms = pt.get("x")
                y = pt.get("y")
                if x_ms is not None and y is not None:
                    dt = datetime.fromtimestamp(x_ms / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
                    dates.append(dt)
                    vals.append(float(y))

            sub_items = []
            for key, cn_name, desc in CNN_SUB_META:
                node = data.get(key) or {}
                score = safe_float(node.get("score"), 1)
                rating = str(node.get("rating") or "").lower()
                sub_hist = node.get("data") or []
                latest_raw = safe_float(sub_hist[-1].get("y"), 3) if sub_hist else None
                sub_items.append({
                    "key": key,
                    "name": cn_name,
                    "desc": desc,
                    "score": score,
                    "rating": rating,
                    "rating_cn": RATING_CN_MAP.get(rating, rating or "—"),
                    "latest_raw": latest_raw,
                })

            ts_str = str(fg.get("timestamp") or "")[:10]
            rating = str(fg.get("rating") or "").lower()
            return {
                "ok": True,
                "source": "CNN Business Live",
                "date": ts_str or (dates[-1] if dates else ""),
                "score": safe_float(fg.get("score"), 1),
                "rating": rating,
                "rating_cn": RATING_CN_MAP.get(rating, rating or "中性"),
                "previous_close": safe_float(fg.get("previous_close"), 1),
                "previous_1_week": safe_float(fg.get("previous_1_week"), 1),
                "previous_1_month": safe_float(fg.get("previous_1_month"), 1),
                "previous_1_year": safe_float(fg.get("previous_1_year"), 1),
                "series": downsample_series(dates, vals, max_points=300),
                "sub_indicators": sub_items,
            }
    except Exception:
        pass

    # Fallback: GitHub daily archived CSV (whit3rabbit/fear-greed-data)
    try:
        r = requests.get(
            "https://raw.githubusercontent.com/whit3rabbit/fear-greed-data/main/fear-greed.csv",
            timeout=12,
        )
        if r.status_code == 200 and "," in r.text:
            from io import StringIO
            df = pd.read_csv(StringIO(r.text)).dropna()
            if not df.empty:
                dcol = df.columns[0]
                vcol = df.columns[1]
                df[vcol] = pd.to_numeric(df[vcol], errors="coerce")
                df = df.dropna().tail(300)
                score = safe_float(df[vcol].iloc[-1], 1) or 50.0
                rating = (
                    "extreme fear" if score < 25 else
                    "fear" if score < 45 else
                    "neutral" if score <= 55 else
                    "greed" if score <= 75 else
                    "extreme greed"
                )
                return {
                    "ok": True,
                    "source": "GitHub Archive (CNN)",
                    "date": str(df[dcol].iloc[-1])[:10],
                    "score": score,
                    "rating": rating,
                    "rating_cn": RATING_CN_MAP.get(rating, "中性"),
                    "previous_close": safe_float(df[vcol].iloc[-2], 1) if len(df) >= 2 else None,
                    "previous_1_week": safe_float(df[vcol].iloc[-6], 1) if len(df) >= 6 else None,
                    "previous_1_month": safe_float(df[vcol].iloc[-22], 1) if len(df) >= 22 else None,
                    "previous_1_year": safe_float(df[vcol].iloc[0], 1),
                    "series": downsample_series(df[dcol].astype(str).tolist(), df[vcol].tolist(), max_points=300),
                    "sub_indicators": [],
                }
    except Exception:
        pass

    return {"ok": False, "source": "unavailable", "score": None, "series": [], "sub_indicators": []}


def fetch_spy_valuation(session: requests.Session) -> Dict[str, Optional[float]]:
    """Fetch live SPY trailing PE and dividend yield via Yahoo Finance cookie+crumb quoteSummary."""
    import json
    cpath = YAHOO_CACHE_DIR / "_spy_valuation.json"
    if cpath.exists() and (time.time() - cpath.stat().st_mtime) < CACHE_TTL_SEC:
        try:
            return json.loads(cpath.read_text(encoding="utf-8"))
        except Exception:
            pass

    out: Dict[str, Optional[float]] = {"pe": None, "yield_pct": None}
    try:
        session.get("https://fc.yahoo.com", timeout=8)
        cr = session.get("https://query1.finance.yahoo.com/v1/test/getcrumb", timeout=8)
        if cr.status_code != 200 or not cr.text.strip():
            return out
        crumb = cr.text.strip()
        r = session.get(
            "https://query1.finance.yahoo.com/v10/finance/quoteSummary/SPY",
            params={"modules": "summaryDetail", "crumb": crumb},
            timeout=10,
        )
        if r.status_code == 200:
            sd = (((r.json().get("quoteSummary") or {}).get("result") or [{}])[0]).get("summaryDetail") or {}
            pe_raw = (sd.get("trailingPE") or {}).get("raw")
            yld_raw = (sd.get("yield") or {}).get("raw")
            if pe_raw and 6.0 < float(pe_raw) < 90.0:
                out["pe"] = round(float(pe_raw), 2)
            if yld_raw is not None:
                out["yield_pct"] = round(float(yld_raw) * 100.0, 2)
            if out["pe"] is not None:
                cpath.write_text(json.dumps(out), encoding="utf-8")
                return out
    except Exception:
        pass
    if cpath.exists():
        try:
            return json.loads(cpath.read_text(encoding="utf-8"))
        except Exception:
            pass
    return out


def collect_us_market(progress_cb=None) -> Dict[str, Any]:
    """Collect all US indices, macro assets, 11 GICS sectors, Smart Beta factors, and CNN Fear & Greed."""
    session = _make_yahoo_session()
    dfs_indices: Dict[str, pd.DataFrame] = {}
    dfs_macro: Dict[str, pd.DataFrame] = {}
    dfs_factors: Dict[str, pd.DataFrame] = {}
    dfs_sectors: Dict[str, pd.DataFrame] = {}

    ok_count = 0
    total_count = 0

    def _pull_dict(mapping: Dict[str, Dict[str, Any]], target: Dict[str, pd.DataFrame]) -> None:
        nonlocal ok_count, total_count
        for key, cfg in mapping.items():
            total_count += 1
            df, meta = fetch_yahoo_chart(session, cfg["symbol"], range_str="5y", interval="1d")
            if df is not None and not df.empty:
                target[key] = df
                ok_count += 1
            if not meta.get("cached"):
                time.sleep(0.25)

    if progress_cb:
        progress_cb("采集美股核心宽基与风格 ETF（5年日线）", 48)
    _pull_dict(US_INDICES, dfs_indices)

    if progress_cb:
        progress_cb("采集美债收益率、VIX期限、信用债与大宗商品", 58)
    _pull_dict(US_MACRO_ASSETS, dfs_macro)

    if progress_cb:
        progress_cb("采集美股 Smart Beta 量化因子与 11 大行业板块", 68)
    for item in US_FACTOR_ETFS:
        total_count += 1
        sym = item["symbol"]
        if item["key"] in dfs_indices:
            dfs_factors[item["key"]] = dfs_indices[item["key"]]
            ok_count += 1
        else:
            df, meta = fetch_yahoo_chart(session, sym, range_str="5y", interval="1d")
            if df is not None and not df.empty:
                dfs_factors[item["key"]] = df
                ok_count += 1
            if not meta.get("cached"):
                time.sleep(0.25)

    for sec in US_SECTOR_ETFS:
        total_count += 1
        df, meta = fetch_yahoo_chart(session, sec["symbol"], range_str="2y", interval="1d")
        if df is not None and not df.empty:
            dfs_sectors[sec["symbol"]] = df
            ok_count += 1
        if not meta.get("cached"):
            time.sleep(0.25)

    # CNN Fear & Greed
    if progress_cb:
        progress_cb("采集 CNN 美股恐慌与贪婪指数及 7 大情绪分项", 75)
    total_count += 1
    fear_greed = fetch_cnn_fear_greed()
    if fear_greed.get("ok"):
        ok_count += 1

    # Live S&P 500 PE & Dividend Yield (Yahoo crumb)
    total_count += 1
    spy_val = fetch_spy_valuation(session)
    spx_pe = spy_val.get("pe")
    spy_yield = spy_val.get("yield_pct")
    if spx_pe is not None:
        ok_count += 1

    # Build Technical Profiles for core US indices
    tech_profiles: List[Dict[str, Any]] = []
    for key in ["SPX", "NDX", "DJI", "RUT", "RSP", "SMH", "KWEB", "ASHR"]:
        if key in dfs_indices:
            cfg = US_INDICES[key]
            tech_profiles.append(compute_technical_profile(dfs_indices[key], key, cfg["name"], "美股", cfg["group"]))

    # Build US 11 Sector Breadth Matrix
    sector_rows: List[Dict[str, Any]] = []
    for sec in US_SECTOR_ETFS:
        sym = sec["symbol"]
        df = dfs_sectors.get(sym)
        if df is None or df.empty:
            continue
        prof = compute_technical_profile(df, sym, f"{sec['name']} ({sym})", "美股", sec["en"])
        prof["en"] = sec["en"]
        prof["cn_name"] = sec["name"]
        sector_rows.append(prof)

    n_sec = len(sector_rows)
    sector_breadth = {
        "total": n_sec,
        "above_ma20": sum(1 for r in sector_rows if r["above_ma20"]),
        "above_ma50": sum(1 for r in sector_rows if r["above_ma50"]),
        "above_ma200": sum(1 for r in sector_rows if r["above_ma200"]),
        "above_ma20_pct": round(sum(1 for r in sector_rows if r["above_ma20"]) / n_sec * 100.0, 1) if n_sec else None,
        "above_ma50_pct": round(sum(1 for r in sector_rows if r["above_ma50"]) / n_sec * 100.0, 1) if n_sec else None,
        "above_ma200_pct": round(sum(1 for r in sector_rows if r["above_ma200"]) / n_sec * 100.0, 1) if n_sec else None,
        "sectors": sorted(sector_rows, key=lambda x: (x.get("chg_20d") if x.get("chg_20d") is not None else -999), reverse=True),
    }

    # Build US Smart Beta Factor Rows (benchmarked vs SPY)
    spy_df = dfs_indices.get("SPY")
    factor_rows: List[Dict[str, Any]] = []
    for item in US_FACTOR_ETFS:
        fdf = dfs_factors.get(item["key"])
        row = compute_factor_row(fdf, spy_df, item, "美股")
        if row:
            factor_rows.append(row)

    # Macro & Volatility Series Summary
    def _macro_card(key: str, digits: int = 2) -> Optional[Dict[str, Any]]:
        df = dfs_macro.get(key)
        if df is None or df.empty:
            return None
        s = df["close"]
        st = zscore_stats(s)
        return {
            "key": key,
            "name": US_MACRO_ASSETS[key]["name"],
            "date": str(df["date"].iloc[-1]),
            "latest": safe_float(s.iloc[-1], digits),
            "chg_1d": pct_return(s, 1),
            "chg_20d": pct_return(s, 20),
            "chg_60d": pct_return(s, 60),
            "percentile": percentile_rank(s),
            "zscore": st["zscore"],
            "mean": st["mean"],
            "min": st["min"],
            "max": st["max"],
            "series": downsample_series(df["date"].tolist(), s.tolist(), max_points=500),
        }

    macro: Dict[str, Any] = {}
    for k in ["VIX", "VIX3M", "SKEW", "US10Y", "US5Y", "US3M", "US30Y", "DXY", "USDCNY", "GOLD", "SILVER", "COPPER", "OIL", "BTC"]:
        card = _macro_card(k, digits=3 if k in ("COPPER", "USDCNY") else 2)
        if card:
            macro[k.lower()] = card

    # VIX / VIX3M Term Structure
    if "VIX" in dfs_macro and "VIX3M" in dfs_macro:
        m = pd.merge(
            dfs_macro["VIX"][["date", "close"]].rename(columns={"close": "vix"}),
            dfs_macro["VIX3M"][["date", "close"]].rename(columns={"close": "vix3m"}),
            on="date", how="inner",
        ).sort_values("date")
        m["ratio"] = m["vix"] / m["vix3m"].replace(0, pd.NA)
        m = m.dropna()
        if not m.empty:
            latest_r = safe_float(m["ratio"].iloc[-1], 3)
            macro["vix_term"] = {
                "name": "VIX / VIX3M 期限结构",
                "date": str(m["date"].iloc[-1]),
                "latest": latest_r,
                "status": "倒挂恐慌 (Backwardation)" if (latest_r or 0) >= 1.0 else "正常升水 (Contango)",
                "percentile": percentile_rank(m["ratio"]),
                "series": downsample_series(m["date"].tolist(), m["ratio"].tolist(), max_points=500),
            }

    # US 10Y - 3M Yield Curve Spread
    if "US10Y" in dfs_macro and "US3M" in dfs_macro:
        m = pd.merge(
            dfs_macro["US10Y"][["date", "close"]].rename(columns={"close": "y10"}),
            dfs_macro["US3M"][["date", "close"]].rename(columns={"close": "y3m"}),
            on="date", how="inner",
        ).sort_values("date")
        m["spread"] = m["y10"] - m["y3m"]
        m = m.dropna()
        if not m.empty:
            latest_sp = safe_float(m["spread"].iloc[-1], 2)
            macro["spread_10y_3m"] = {
                "name": "美债 10Y - 3M 收益率利差",
                "date": str(m["date"].iloc[-1]),
                "latest": latest_sp,
                "status": "倒挂 (衰退预警)" if (latest_sp or 0) < 0 else "正斜率",
                "percentile": percentile_rank(m["spread"]),
                "series": downsample_series(m["date"].tolist(), m["spread"].tolist(), max_points=500),
            }

    # US S&P 500 ERP Estimate (1 / SPX_PE - US10Y)
    if spx_pe and "us10y" in macro and macro["us10y"].get("latest") is not None:
        ey = 100.0 / spx_pe
        y10 = macro["us10y"]["latest"]
        erp_val = round(ey - y10, 2)
        macro["us_erp"] = {
            "name": "标普500 股债性价比 (ERP)",
            "date": macro["us10y"]["date"],
            "latest": erp_val,
            "spx_pe": spx_pe,
            "earnings_yield": round(ey, 2),
            "us10y": y10,
            "div_yield": spy_yield,
        }

    return {
        "dfs_indices": dfs_indices,
        "dfs_macro": dfs_macro,
        "tech_profiles": tech_profiles,
        "sector_breadth": sector_breadth,
        "factors": factor_rows,
        "macro": macro,
        "fear_greed": fear_greed,
        "stats": {"ok": ok_count, "total": total_count},
    }
