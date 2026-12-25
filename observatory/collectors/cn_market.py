"""China A-Share market data collector: Official CSIndex + CNI + Sina/Tencent failover + AKShare Macro/Sentiment."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import re
import socket
import time
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional

import akshare as ak
import pandas as pd
import requests

from observatory.config import CN_INDICES, CN_STYLE_FACTORS, DATA_DIR
from observatory.collectors.us_market import _make_yahoo_session, fetch_yahoo_chart
from observatory.metrics_math import (
    compute_factor_row,
    compute_technical_profile,
    downsample_series,
    pct_return,
    percentile_rank,
    safe_float,
    zscore_stats,
)

CN_CACHE_DIR = DATA_DIR / "cache" / "cn"
CN_CACHE_DIR.mkdir(parents=True, exist_ok=True)
CN_MACRO_TTL = 3600 * 6  # 6 hours cache for daily/monthly macro & valuation series
CN_INDEX_TTL = 3600 * 2  # 2 hours cache for 7-year index daily history


def _probe_legulegu(session: requests.Session) -> bool:
    """Fast 4-second circuit breaker for legulegu.com so a 504 outage doesn't stall 6 sequential endpoints."""
    try:
        r = session.get("https://legulegu.com/stockdata/equity-bond-spread", timeout=4)
        return r.status_code == 200
    except Exception:
        return False


def _cached_df(
    name: str,
    loader: Callable[[], pd.DataFrame],
    ttl: int = CN_MACRO_TTL,
    allow_live: bool = True,
    force: bool = False,
) -> Optional[pd.DataFrame]:
    """Fetch an AKShare DataFrame with disk CSV cache + stale fallback."""
    cpath = CN_CACHE_DIR / f"{name}.csv"
    if not force and cpath.exists() and (time.time() - cpath.stat().st_mtime) < ttl:
        try:
            df = pd.read_csv(cpath)
            if not df.empty:
                return df
        except Exception:
            pass
    if allow_live:
        try:
            df = loader()
            if df is not None and not df.empty:
                try:
                    tmp = cpath.with_suffix(".csv.tmp")
                    df.to_csv(tmp, index=False)
                    tmp.replace(cpath)
                except Exception:
                    pass
                return df
        except Exception:
            pass
    if cpath.exists():
        try:
            df = pd.read_csv(cpath)
            if not df.empty:
                return df
        except Exception:
            pass
    return None


def _direct_session() -> requests.Session:
    """Domestic CN HTTP session bypassing local proxy to avoid proxy drops on Tencent/Eastmoney."""
    s = requests.Session()
    s.trust_env = False
    s.proxies = {"http": None, "https": None}
    s.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        )
    })
    return s


def _is_fresh(df: Optional[pd.DataFrame], max_age_days: int = 45) -> bool:
    if df is None or df.empty or "date" not in df.columns:
        return False
    try:
        last_dt = datetime.strptime(str(df["date"].iloc[-1])[:10], "%Y-%m-%d")
        return (datetime.now() - last_dt).days <= max_age_days
    except Exception:
        return True


def _fetch_csindex_hist(code: str) -> Optional[pd.DataFrame]:
    """Official China Securities Index (中证指数公司) 7-year OHLCV + Turnover + Rolling PE."""
    try:
        end_str = (datetime.now() + timedelta(days=5)).strftime("%Y%m%d")
        raw = ak.index_hist_csindex(symbol=code, start_date="20200101", end_date=end_str)
        if raw is None or raw.empty:
            return None
        df = pd.DataFrame({
            "date": raw["日期"].astype(str).str[:10],
            "open": pd.to_numeric(raw["开盘"], errors="coerce"),
            "high": pd.to_numeric(raw["最高"], errors="coerce"),
            "low": pd.to_numeric(raw["最低"], errors="coerce"),
            "close": pd.to_numeric(raw["收盘"], errors="coerce"),
            "volume": pd.to_numeric(raw["成交量"], errors="coerce"),
            "amount_yi": pd.to_numeric(raw["成交金额"], errors="coerce"),
            "pe_ttm": pd.to_numeric(raw["滚动市盈率"], errors="coerce") if "滚动市盈率" in raw.columns else pd.NA,
        }).dropna(subset=["close"]).drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
        return df if _is_fresh(df) else None
    except Exception:
        return None


def _fetch_cni_hist(code: str) -> Optional[pd.DataFrame]:
    """Official CNI (国证指数) 7-year OHLCV + Turnover."""
    try:
        end_str = (datetime.now() + timedelta(days=5)).strftime("%Y%m%d")
        raw = ak.index_hist_cni(symbol=code, start_date="20200101", end_date=end_str)
        if raw is None or raw.empty:
            return None
        df = pd.DataFrame({
            "date": raw["日期"].astype(str).str[:10],
            "open": pd.to_numeric(raw["开盘价"], errors="coerce"),
            "high": pd.to_numeric(raw["最高价"], errors="coerce"),
            "low": pd.to_numeric(raw["最低价"], errors="coerce"),
            "close": pd.to_numeric(raw["收盘价"], errors="coerce"),
            "volume": pd.to_numeric(raw["成交量"], errors="coerce"),
            "amount_yi": pd.to_numeric(raw["成交额"], errors="coerce") if "成交额" in raw.columns else pd.NA,
        }).dropna(subset=["close"]).drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
        return df if _is_fresh(df) else None
    except Exception:
        return None


def _fetch_sina_hist(sina_code: str, bars: int = 1600) -> Optional[pd.DataFrame]:
    try:
        raw = ak.index_zh_daily_sina(symbol=sina_code)
        if raw is None or raw.empty:
            return None
        df = raw.copy()
        df["date"] = df["date"].astype(str).str[:10]
        cols = [c for c in ["date", "open", "high", "low", "close", "volume"] if c in df.columns]
        df = df[cols].tail(bars).drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
        return df if _is_fresh(df) else None
    except Exception:
        return None


def _fetch_tencent_hist(session: requests.Session, tx_code: str, bars: int = 1500) -> Optional[pd.DataFrame]:
    try:
        r = session.get("https://web.ifzq.gtimg.cn/appstock/app/fqkline/get", params={"param": f"{tx_code},day,,,{bars},qfq"}, timeout=10)
        if r.status_code != 200 or not r.text.strip().startswith("{"):
            return None
        node = (r.json().get("data") or {}).get(tx_code) or {}
        rows = node.get("qfqday") or node.get("day") or []
        if not rows:
            return None
        parsed = [{
            "date": str(row[0])[:10],
            "open": float(row[1]),
            "close": float(row[2]),
            "high": float(row[3]),
            "low": float(row[4]),
            "volume": float(row[5]) if len(row) > 5 and row[5] not in ("", None) else 0.0,
        } for row in rows if len(row) >= 5]
        df = pd.DataFrame(parsed).drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
        return df if _is_fresh(df) else None
    except Exception:
        return None


def fetch_cn_index_daily(
    cn_session: Optional[requests.Session],
    yf_session: Optional[requests.Session],
    key: str,
    cfg: Dict[str, Any],
    force: bool = False,
) -> Optional[pd.DataFrame]:
    """Multi-source official-first daily history fetcher (CSIndex/CNI -> Yahoo -> Sina -> Tencent) + CSV cache."""
    cpath = CN_CACHE_DIR / f"idx_{key}.csv"
    if not force and cpath.exists() and (time.time() - cpath.stat().st_mtime) < CN_INDEX_TTL:
        try:
            cached = pd.read_csv(cpath)
            if _is_fresh(cached):
                return cached
        except Exception:
            pass

    local_cn = cn_session or _direct_session()
    local_yf = yf_session or _make_yahoo_session()

    df = None
    if cfg.get("csindex"):
        df = _fetch_csindex_hist(cfg["csindex"])
    elif cfg.get("cni"):
        df = _fetch_cni_hist(cfg["cni"])
    elif cfg.get("yahoo"):
        df, _ = fetch_yahoo_chart(local_yf, cfg["yahoo"], range_str="5y", interval="1d", force=force)
        if not _is_fresh(df):
            df = None

    if df is None and cfg.get("sina_code"):
        df = _fetch_sina_hist(cfg["sina_code"])
    if df is None and cfg.get("tx_code"):
        df = _fetch_tencent_hist(local_cn, cfg["tx_code"])

    if df is not None and not df.empty:
        try:
            tmp = cpath.with_suffix(".csv.tmp")
            df.to_csv(tmp, index=False)
            tmp.replace(cpath)
        except Exception:
            pass
        return df

    if cpath.exists():
        try:
            cached = pd.read_csv(cpath)
            if not cached.empty:
                return cached
        except Exception:
            pass
    return None


def fetch_cn_realtime_turnover(session: requests.Session) -> Dict[str, Any]:
    """Fetch Shanghai + Shenzhen + Beijing live index turnover (亿元) via Tencent realtime quote."""
    try:
        r = session.get("https://qt.gtimg.cn/q=sh000001,sz399001,bj899050", timeout=8)
        r.encoding = "gbk"
        total_yi = 0.0
        parts = {}
        for line in r.text.strip().splitlines():
            m = re.match(r'v_([a-z0-9]+)="(.*)";', line.strip())
            if not m:
                continue
            code, body = m.group(1), m.group(2)
            fields = body.split("~")
            if len(fields) > 37:
                amt_wan = safe_float(fields[37], 2) or 0.0
                amt_yi = round(amt_wan / 10000.0, 2)
                parts[code] = {
                    "name": fields[1],
                    "price": safe_float(fields[3], 2),
                    "pct": safe_float(fields[32], 2),
                    "turnover_yi": amt_yi,
                }
                total_yi += amt_yi
        return {"ok": total_yi > 0, "total_yi": round(total_yi, 2), "parts": parts}
    except Exception:
        return {"ok": False, "total_yi": None, "parts": {}}


def _parse_cn_month(text: str) -> str:
    m = re.search(r"(\d{4})\D+(\d{1,2})", str(text))
    if m:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}"
    return str(text)


def collect_cn_market(progress_cb=None, force: bool = False) -> Dict[str, Any]:
    """Collect A-share indices, valuation, macro, sentiment, breadth, industry heatmap, and style factors."""
    socket.setdefaulttimeout(20)
    cn_session = _direct_session()
    dfs_indices: Dict[str, pd.DataFrame] = {}
    ok_count = 0
    total_count = 0

    # 1. Parallel fetch of all A-share & HK daily K-lines via Official CSIndex + CNI + Yahoo (7-year history!)
    if progress_cb:
        progress_cb("并发采集大A与港股 15 只核心宽基/风格指数（中证/国证官方7年日线）", 12)

    def _pull_one_idx(item):
        k, cfg = item
        return k, fetch_cn_index_daily(None, None, k, cfg, force=force)

    total_count += len(CN_INDICES)
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(_pull_one_idx, item) for item in CN_INDICES.items()]
        for fut in as_completed(futs):
            try:
                k, df = fut.result()
                if df is not None and not df.empty:
                    dfs_indices[k] = df
                    ok_count += 1
            except Exception:
                pass

    # Technical profiles for core CN & HK indices
    tech_profiles: List[Dict[str, Any]] = []
    for key in ["sh000001", "sh000300", "sh000016", "sh000905", "sh000852", "csi932000", "sz399006", "sh000688", "sh000922", "csiH30269", "hkHSI", "hkHSTECH"]:
        if key in dfs_indices:
            cfg = CN_INDICES[key]
            mkt = "港股" if key.startswith("hk") else "A股"
            tech_profiles.append(compute_technical_profile(dfs_indices[key], key, cfg["name"], mkt, cfg["group"]))

    # A-share Style Factors benchmarked against CSI All-Share (sh000985)
    bench_df = dfs_indices.get("sh000985") if "sh000985" in dfs_indices else dfs_indices.get("sh000300")
    cn_factors: List[Dict[str, Any]] = []
    for item in CN_STYLE_FACTORS:
        row = compute_factor_row(dfs_indices.get(item["key"]), bench_df, item, "A股")
        if row:
            cn_factors.append(row)

    # 2. Long-term Valuation & Macro
    valuation: Dict[str, Any] = {}
    if progress_cb:
        progress_cb("采集中国 M1-M2 剪刀差、中美国债收益率与两融余额", 22)

    # 2a. China & US Bond Yields FIRST (so we can synthesize CSI300 ERP reliably if legulegu 504s!)
    total_count += 1
    bond_bundle: Dict[str, Any] = {}
    cn_bond_df: Optional[pd.DataFrame] = None
    try:
        bdf = _cached_df("bond_zh_us_yield", lambda: ak.bond_zh_us_yield_em(start_date="20200101"), force=force)
        if bdf is not None and not bdf.empty:
            bdf = bdf.copy()
            bdf["date"] = bdf["日期"].astype(str).str[:10]
            bdf = bdf.sort_values("date")
            for col in ["中国国债收益率2年", "中国国债收益率10年", "中国国债收益率10年-2年", "美国国债收益率2年", "美国国债收益率10年", "美国国债收益率10年-2年"]:
                if col in bdf.columns:
                    bdf[col] = pd.to_numeric(bdf[col], errors="coerce")
            cn_clean = bdf.dropna(subset=["中国国债收益率10年"])
            us_clean = bdf.dropna(subset=["美国国债收益率10年"])
            both = bdf.dropna(subset=["中国国债收益率10年", "美国国债收益率10年"]).copy()
            both["cn_us_10y"] = both["中国国债收益率10年"] - both["美国国债收益率10年"]
            cn_bond_df = cn_clean[["date", "中国国债收益率10年"]].rename(columns={"中国国债收益率10年": "cn10y"})

            if not cn_clean.empty:
                cn10_latest = safe_float(cn_clean["中国国债收益率10年"].iloc[-1], 3)
                valuation["cn10y"] = {
                    "name": "中国10年期国债收益率",
                    "date": str(cn_clean["date"].iloc[-1]),
                    "latest": cn10_latest,
                    "cn2y": safe_float(cn_clean["中国国债收益率2年"].iloc[-1], 3),
                    "spread_10_2": safe_float(cn_clean["中国国债收益率10年-2年"].iloc[-1], 3),
                    "percentile": percentile_rank(cn_clean["中国国债收益率10年"]),
                    "series": downsample_series(cn_clean["date"].tolist(), cn_clean["中国国债收益率10年"].tolist(), max_points=500),
                }
            if not us_clean.empty:
                bond_bundle["us_10y_2y"] = {
                    "name": "美债 10Y - 2Y 收益率利差",
                    "date": str(us_clean["date"].iloc[-1]),
                    "latest": safe_float(us_clean["美国国债收益率10年-2年"].iloc[-1], 2),
                    "us2y": safe_float(us_clean["美国国债收益率2年"].iloc[-1], 2),
                    "us10y": safe_float(us_clean["美国国债收益率10年"].iloc[-1], 2),
                    "percentile": percentile_rank(us_clean["美国国债收益率10年-2年"]),
                    "series": downsample_series(us_clean["date"].tolist(), us_clean["美国国债收益率10年-2年"].tolist(), max_points=500),
                }
            if not both.empty:
                bond_bundle["cn_us_10y"] = {
                    "name": "中美 10年期国债利差 (中 - 美)",
                    "date": str(both["date"].iloc[-1]),
                    "latest": safe_float(both["cn_us_10y"].iloc[-1], 2),
                    "percentile": percentile_rank(both["cn_us_10y"]),
                    "series": downsample_series(both["date"].tolist(), both["cn_us_10y"].tolist(), max_points=500),
                }
            ok_count += 1
    except Exception:
        pass

    # 2b. China M1-M2 Money Supply Scissors
    total_count += 1
    try:
        mdf = _cached_df("money_supply_em", ak.macro_china_money_supply_em, force=force)
        if mdf is not None and not mdf.empty:
            mdf = mdf.copy()
            mdf["ym"] = mdf["月份"].map(_parse_cn_month)
            mdf["m1"] = pd.to_numeric(mdf["货币(M1)-同比增长"], errors="coerce")
            mdf["m2"] = pd.to_numeric(mdf["货币和准货币(M2)-同比增长"], errors="coerce")
            mdf["scissors"] = mdf["m1"] - mdf["m2"]
            mdf = mdf.dropna(subset=["m1", "m2"]).sort_values("ym").tail(120)
            last = mdf.iloc[-1]
            valuation["m1_m2"] = {
                "name": "中国 M1 - M2 剪刀差",
                "date": str(last["ym"]),
                "latest": safe_float(last["scissors"], 2),
                "m1": safe_float(last["m1"], 2),
                "m2": safe_float(last["m2"], 2),
                "percentile": percentile_rank(mdf["scissors"]),
                "series": downsample_series(mdf["ym"].tolist(), mdf["scissors"].tolist(), max_points=120),
                "m1_series": downsample_series(mdf["ym"].tolist(), mdf["m1"].tolist(), max_points=120),
                "m2_series": downsample_series(mdf["ym"].tolist(), mdf["m2"].tolist(), max_points=120),
            }
            ok_count += 1
    except Exception:
        pass

    # 2c. Margin Financing Balance & Maintenance Collateral Ratio (Primary: CSFC stock_margin_account_info, up-to-date!)
    total_count += 1
    margin_done = False
    try:
        maf = _cached_df("margin_account_info", ak.stock_margin_account_info, ttl=3600 * 4, force=force)
        if maf is not None and not maf.empty and "融资余额" in maf.columns:
            maf = maf.copy()
            maf["date"] = maf["日期"].astype(str).str[:10]
            maf["rz_yi"] = pd.to_numeric(maf["融资余额"], errors="coerce")
            maf["rq_yi"] = pd.to_numeric(maf["融券余额"], errors="coerce") if "融券余额" in maf.columns else 0.0
            maf["collateral"] = pd.to_numeric(maf["平均维持担保比例"], errors="coerce") if "平均维持担保比例" in maf.columns else pd.NA
            maf = maf.dropna(subset=["rz_yi"]).drop_duplicates("date", keep="last").sort_values("date").tail(750)
            if not maf.empty and _is_fresh(maf, max_age_days=25):
                latest_yi = safe_float(maf["rz_yi"].iloc[-1], 1)
                chg_5d_yi = round(float(maf["rz_yi"].iloc[-1] - maf["rz_yi"].iloc[-6]), 1) if len(maf) >= 6 else None
                coll_clean = maf.dropna(subset=["collateral"])
                coll_latest = safe_float(coll_clean["collateral"].iloc[-1], 1) if not coll_clean.empty else None
                valuation["margin"] = {
                    "name": "全市场融资余额 (亿元)",
                    "date": str(maf["date"].iloc[-1]),
                    "latest": latest_yi,
                    "rq_yi": safe_float(maf["rq_yi"].iloc[-1], 2),
                    "collateral_ratio": coll_latest,
                    "collateral_pct": percentile_rank(coll_clean["collateral"]) if len(coll_clean) > 10 else None,
                    "chg_5d_yi": chg_5d_yi,
                    "chg_20d_pct": pct_return(maf["rz_yi"], 20),
                    "percentile": percentile_rank(maf["rz_yi"]),
                    "source": "中证金融 (官方日频)",
                    "series": downsample_series(maf["date"].tolist(), maf["rz_yi"].tolist(), max_points=400),
                    "collateral_series": downsample_series(coll_clean["date"].tolist(), coll_clean["collateral"].tolist(), max_points=400) if not coll_clean.empty else [],
                }
                margin_done = True
                ok_count += 1
    except Exception:
        pass

    if not margin_done:
        try:
            sh_m = _cached_df("margin_sse_js", ak.stock_margin_sse_js, force=force)
            sz_m = _cached_df("margin_szse_js", ak.stock_margin_szse_js, force=force)
            if sh_m is not None and sz_m is not None:
                sh_m = sh_m.copy()
                sz_m = sz_m.copy()
                sh_m["date"] = sh_m["日期"].astype(str).str[:10]
                sz_m["date"] = sz_m["日期"].astype(str).str[:10]
                sh_m["sh_rz"] = pd.to_numeric(sh_m["融资余额"], errors="coerce") / 1e8
                sz_m["sz_rz"] = pd.to_numeric(sz_m["融资余额"], errors="coerce") / 1e8
                mg = pd.merge(sh_m[["date", "sh_rz"]], sz_m[["date", "sz_rz"]], on="date", how="inner").sort_values("date")
                mg["total_yi"] = mg["sh_rz"] + mg["sz_rz"]
                mg = mg.dropna(subset=["total_yi"]).tail(750)
                if not mg.empty:
                    latest_yi = safe_float(mg["total_yi"].iloc[-1], 1)
                    chg_5d_yi = round(float(mg["total_yi"].iloc[-1] - mg["total_yi"].iloc[-6]), 1) if len(mg) >= 6 else None
                    valuation["margin"] = {
                        "name": "沪深两市融资余额 (亿元)",
                        "date": str(mg["date"].iloc[-1]),
                        "latest": latest_yi,
                        "chg_5d_yi": chg_5d_yi,
                        "chg_20d_pct": pct_return(mg["total_yi"], 20),
                        "percentile": percentile_rank(mg["total_yi"]),
                        "source": "上交所/深交所",
                        "series": downsample_series(mg["date"].tolist(), mg["total_yi"].tolist(), max_points=400),
                    }
                    ok_count += 1
        except Exception:
            pass

    # 2d. Equity Risk Premium (Primary: Legulegu 10Y; Built-in Official Fallback: CSIndex CSI300 PE + CN10Y 7Y!)
    if progress_cb:
        progress_cb("计算与采集大A股债性价比 (ERP)、巴菲特指标、破净率与估值矩阵", 30)
    legu_alive = _probe_legulegu(cn_session)
    total_count += 1
    erp_done = False
    try:
        df = _cached_df("ebs_lg", ak.stock_ebs_lg, allow_live=legu_alive, force=force)
        if df is not None and "股债利差" in df.columns:
            df = df.dropna(subset=["股债利差"]).copy()
            df["date"] = df["日期"].astype(str).str[:10]
            df["erp_pct"] = pd.to_numeric(df["股债利差"], errors="coerce") * 100.0
            df["ma_pct"] = pd.to_numeric(df["股债利差均线"], errors="coerce") * 100.0
            df = df.dropna(subset=["erp_pct"]).sort_values("date")
            recent_10y = df.tail(2450)
            st = zscore_stats(recent_10y["erp_pct"])
            valuation["erp"] = {
                "name": "沪深300 股债性价比 (ERP)",
                "date": str(df["date"].iloc[-1]),
                "latest": safe_float(df["erp_pct"].iloc[-1], 2),
                "ma": safe_float(df["ma_pct"].iloc[-1], 2),
                "percentile": percentile_rank(recent_10y["erp_pct"]),
                "percentile_all": percentile_rank(df["erp_pct"]),
                "zscore": st["zscore"],
                "mean": st["mean"],
                "std": st["std"],
                "source": "乐咕乐股 (10年)",
                "series": downsample_series(recent_10y["date"].tolist(), recent_10y["erp_pct"].tolist(), max_points=550),
                "ma_series": downsample_series(recent_10y["date"].tolist(), recent_10y["ma_pct"].tolist(), max_points=550),
                "index_series": downsample_series(recent_10y["date"].tolist(), pd.to_numeric(recent_10y["沪深300指数"], errors="coerce").tolist(), max_points=550),
            }
            erp_done = True
            ok_count += 1
    except Exception:
        pass

    # Built-in Official CSIndex + Chinabond ERP synthesis when legulegu temporarily 504s!
    if not erp_done and "sh000300" in dfs_indices and cn_bond_df is not None:
        try:
            hs = dfs_indices["sh000300"][["date", "close", "pe_ttm"]].dropna(subset=["pe_ttm"]).copy()
            hs = hs[hs["pe_ttm"] > 1.0]
            m = pd.merge(hs, cn_bond_df, on="date", how="inner").sort_values("date")
            if len(m) > 60:
                m["erp_pct"] = (100.0 / m["pe_ttm"]) - m["cn10y"]
                m["ma_pct"] = m["erp_pct"].rolling(60, min_periods=10).mean()
                st = zscore_stats(m["erp_pct"])
                valuation["erp"] = {
                    "name": "沪深300 股债性价比 (ERP)",
                    "date": str(m["date"].iloc[-1]),
                    "latest": safe_float(m["erp_pct"].iloc[-1], 2),
                    "ma": safe_float(m["ma_pct"].iloc[-1], 2),
                    "percentile": percentile_rank(m["erp_pct"]),
                    "percentile_all": percentile_rank(m["erp_pct"]),
                    "zscore": st["zscore"],
                    "mean": st["mean"],
                    "std": st["std"],
                    "source": "中证指数 PE + 中债10Y 自算 (7年)",
                    "series": downsample_series(m["date"].tolist(), m["erp_pct"].tolist(), max_points=550),
                    "ma_series": downsample_series(m["date"].tolist(), m["ma_pct"].tolist(), max_points=550),
                    "index_series": downsample_series(m["date"].tolist(), m["close"].tolist(), max_points=550),
                }
                ok_count += 1
        except Exception:
            pass

    # 2e. Buffett Indicator, Below Net Asset, Congestion, High-Low (Legulegu with cache + official turnover-share fallback)
    total_count += 1
    try:
        df = _cached_df("buffett_lg", ak.stock_buffett_index_lg, allow_live=legu_alive, force=force)
        if df is not None and "总市值" in df.columns:
            df = df.dropna(subset=["总市值", "GDP"]).copy()
            df["date"] = df["日期"].astype(str).str[:10]
            df["ratio"] = pd.to_numeric(df["总市值"], errors="coerce") / pd.to_numeric(df["GDP"], errors="coerce") * 100.0
            df = df.dropna(subset=["ratio"]).sort_values("date")
            recent_10y = df.tail(2450)
            st = zscore_stats(recent_10y["ratio"])
            valuation["buffett"] = {
                "name": "A股巴菲特指标 (总市值/GDP)",
                "date": str(df["date"].iloc[-1]),
                "latest": safe_float(df["ratio"].iloc[-1], 2),
                "total_mkt_cap_yi": safe_float(df["总市值"].iloc[-1], 1),
                "gdp_yi": safe_float(df["GDP"].iloc[-1], 1),
                "percentile": percentile_rank(recent_10y["ratio"]),
                "percentile_all": percentile_rank(df["ratio"]),
                "zscore": st["zscore"],
                "mean": st["mean"],
                "series": downsample_series(recent_10y["date"].tolist(), recent_10y["ratio"].tolist(), max_points=550),
            }
            ok_count += 1
    except Exception:
        pass

    total_count += 1
    try:
        df = _cached_df("below_net_lg", lambda: ak.stock_a_below_net_asset_statistics(symbol="全部A股"), allow_live=legu_alive, force=force)
        if df is not None and "below_net_asset_ratio" in df.columns:
            df = df.dropna(subset=["below_net_asset_ratio"]).copy()
            df["date"] = df["date"].astype(str).str[:10]
            df["ratio_pct"] = pd.to_numeric(df["below_net_asset_ratio"], errors="coerce") * 100.0
            df = df.dropna(subset=["ratio_pct"]).sort_values("date")
            recent_10y = df.tail(2450)
            valuation["below_net"] = {
                "name": "全A破净率 (PB < 1)",
                "date": str(df["date"].iloc[-1]),
                "latest": safe_float(df["ratio_pct"].iloc[-1], 2),
                "below_count": int(df["below_net_asset"].iloc[-1]),
                "total_count": int(df["total_company"].iloc[-1]),
                "percentile": percentile_rank(recent_10y["ratio_pct"]),
                "series": downsample_series(recent_10y["date"].tolist(), recent_10y["ratio_pct"].tolist(), max_points=550),
            }
            ok_count += 1
    except Exception:
        pass

    total_count += 1
    cong_done = False
    try:
        df = _cached_df("congestion_lg", ak.stock_a_congestion_lg, allow_live=legu_alive, force=force)
        if df is not None and "congestion" in df.columns:
            df = df.dropna(subset=["congestion"]).copy()
            df["date"] = df["date"].astype(str).str[:10]
            df["cong_pct"] = pd.to_numeric(df["congestion"], errors="coerce") * 100.0
            df = df.dropna(subset=["cong_pct"]).sort_values("date")
            if not df.empty and _is_fresh(df, max_age_days=21):
                recent_5y = df.tail(1250)
                valuation["congestion"] = {
                    "name": "A股大盘拥挤度 (头部5%成交占比)",
                    "date": str(df["date"].iloc[-1]),
                    "latest": safe_float(df["cong_pct"].iloc[-1], 2),
                    "percentile": percentile_rank(recent_5y["cong_pct"]),
                    "source": "乐咕乐股",
                    "series": downsample_series(recent_5y["date"].tolist(), recent_5y["cong_pct"].tolist(), max_points=500),
                }
                cong_done = True
                ok_count += 1
    except Exception:
        pass

    # Official CSIndex fallback when legulegu congestion stops updating (>21d stale): 沪深300 / 中证全指 成交额占比
    if not cong_done and "sh000300" in dfs_indices and "sh000985" in dfs_indices:
        try:
            a3 = dfs_indices["sh000300"][["date", "amount_yi"]].dropna().rename(columns={"amount_yi": "a300"})
            aa = dfs_indices["sh000985"][["date", "amount_yi"]].dropna().rename(columns={"amount_yi": "aall"})
            m = pd.merge(a3, aa, on="date", how="inner").sort_values("date")
            m = m[m["aall"] > 0]
            if len(m) > 60:
                m["pct"] = m["a300"] / m["aall"] * 100.0
                recent_5y = m.tail(1250)
                valuation["congestion"] = {
                    "name": "大盘成交拥挤度 (沪深300/全A成交比)",
                    "date": str(m["date"].iloc[-1]),
                    "latest": safe_float(m["pct"].iloc[-1], 2),
                    "percentile": percentile_rank(recent_5y["pct"]),
                    "source": "中证指数官方 (沪深300/中证全指)",
                    "series": downsample_series(recent_5y["date"].tolist(), recent_5y["pct"].tolist(), max_points=500),
                }
                ok_count += 1
        except Exception:
            pass

    total_count += 1
    try:
        df = _cached_df("high_low_lg", lambda: ak.stock_a_high_low_statistics(symbol="all"), ttl=3600, allow_live=legu_alive, force=force)
        if df is not None and "high20" in df.columns:
            df = df.dropna(subset=["high20", "low20"]).copy()
            df["date"] = df["date"].astype(str).str[:10]
            df = df.sort_values("date")
            df["net60"] = pd.to_numeric(df["high60"], errors="coerce") - pd.to_numeric(df["low60"], errors="coerce")
            df["ratio20"] = pd.to_numeric(df["high20"], errors="coerce") / (
                pd.to_numeric(df["high20"], errors="coerce") + pd.to_numeric(df["low20"], errors="coerce")
            ).replace(0, pd.NA) * 100.0
            last = df.iloc[-1]
            valuation["high_low"] = {
                "name": "A股创新高/新低市场宽度",
                "date": str(last["date"]),
                "high20": int(last["high20"]),
                "low20": int(last["low20"]),
                "high60": int(last["high60"]),
                "low60": int(last["low60"]),
                "high120": int(last["high120"]),
                "low120": int(last["low120"]),
                "ratio20": safe_float(last["ratio20"], 1),
                "percentile": percentile_rank(df["ratio20"]),
                "high20_series": downsample_series(df["date"].tolist(), df["high20"].tolist(), max_points=300),
                "low20_series": downsample_series(df["date"].tolist(), df["low20"].tolist(), max_points=300),
                "net60_series": downsample_series(df["date"].tolist(), df["net60"].tolist(), max_points=300),
            }
            ok_count += 1
    except Exception:
        pass

    # 2f. Index Valuation Matrix: Official CSIndex 7Y PE Percentiles + ALL 10 CSIndex Dividend Yields + Legulegu PB!
    cs_div_specs = [
        ("000922", "中证红利"),
        ("H30269", "红利低波"),
        ("000688", "科创50"),
        ("000300", "沪深300"),
        ("000016", "上证50"),
        ("000905", "中证500"),
        ("000852", "中证1000"),
        ("932000", "中证2000"),
        ("000985", "中证全指"),
        ("000001", "上证指数"),
    ]
    cs_div_cache: Dict[str, Dict[str, Any]] = {}
    total_count += len(cs_div_specs)

    def _pull_cs_div(pair):
        code, cname = pair
        cdf = _cached_df(f"csindex_val_{code}", lambda c=code: ak.index_value_csindex(symbol=c), force=force)
        if cdf is not None and not cdf.empty:
            last = cdf.iloc[-1]
            return code, {
                "name": cname,
                "code": code,
                "date": str(last["日期"])[:10],
                "pe": safe_float(last.get("市盈率1"), 2),
                "div_yield": safe_float(last.get("股息率1"), 2),
            }
        return code, None

    with ThreadPoolExecutor(max_workers=4) as pool:
        for fut in as_completed([pool.submit(_pull_cs_div, pair) for pair in cs_div_specs]):
            try:
                code, info = fut.result()
                if info:
                    cs_div_cache[code] = info
                    ok_count += 1
            except Exception:
                pass

    # Dividend Yield - CN10Y spread
    zzhl_div = (cs_div_cache.get("000922") or {}).get("div_yield")
    cn10_latest = (valuation.get("cn10y") or {}).get("latest")
    if zzhl_div is not None and cn10_latest is not None:
        valuation["dividend_bond_spread"] = {
            "name": "中证红利股息率 - 中债10Y 利差",
            "date": (valuation.get("cn10y") or {}).get("date", ""),
            "latest": round(zzhl_div - cn10_latest, 2),
            "div_yield": zzhl_div,
            "cn10y": cn10_latest,
        }

    # Legulegu PB enrichment (cached)
    pb_map: Dict[str, Dict[str, Any]] = {}
    for lg_name in ["沪深300", "上证50", "中证500", "中证1000"]:
        try:
            pb_df = _cached_df(f"pb_lg_{lg_name}", lambda n=lg_name: ak.stock_index_pb_lg(symbol=n), allow_live=legu_alive, force=force)
            if pb_df is not None and "市净率" in pb_df.columns:
                pb_s = pd.to_numeric(pb_df["市净率"], errors="coerce").dropna()
                if len(pb_s) > 10:
                    pb_map[lg_name] = {"pb": safe_float(pb_s.iloc[-1], 2), "pb_pct": percentile_rank(pb_s)}
        except Exception:
            pass

    # Build rich 10-index valuation table directly from Official CSIndex 7-year rolling PE & dividend yields!
    index_val_table: List[Dict[str, Any]] = []
    val_specs = [
        ("sh000300", "沪深300", "000300"),
        ("sh000016", "上证50", "000016"),
        ("sh000905", "中证500", "000905"),
        ("sh000852", "中证1000", "000852"),
        ("csi932000", "中证2000", "932000"),
        ("sh000922", "中证红利", "000922"),
        ("csiH30269", "红利低波", "H30269"),
        ("sh000688", "科创50", "000688"),
        ("sh000985", "中证全指", "000985"),
        ("sh000001", "上证指数", "000001"),
    ]
    for idx_key, label, cs_code in val_specs:
        df = dfs_indices.get(idx_key)
        if df is None or "pe_ttm" not in df.columns:
            continue
        pe_s = pd.to_numeric(df["pe_ttm"], errors="coerce").dropna()
        pe_s = pe_s[pe_s > 0]
        if pe_s.empty:
            continue
        pe_now = safe_float(pe_s.iloc[-1], 2)
        pe_pct = percentile_rank(pe_s)
        pb_info = pb_map.get(label, {})
        div_y = (cs_div_cache.get(cs_code or "") or {}).get("div_yield")
        ref_pct = pe_pct if pb_info.get("pb_pct") is None else round((pe_pct + pb_info["pb_pct"]) / 2.0, 1)
        zone = "低估机会" if (ref_pct or 50) <= 25 else ("高估偏贵" if (ref_pct or 50) >= 75 else "合理区间")
        index_val_table.append({
            "name": label,
            "date": str(df["date"].iloc[-1]),
            "pe_ttm": pe_now,
            "pe_pct": pe_pct,
            "pb": pb_info.get("pb"),
            "pb_pct": pb_info.get("pb_pct"),
            "div_yield": div_y,
            "zone": zone,
        })
    valuation["index_table"] = index_val_table

    # 2g. Official CSIndex 7-year All-A PE(TTM) curve + Viral Style Turnover Share (科创50/中证红利/中证2000 占全A成交额比)
    if "sh000985" in dfs_indices:
        all_df = dfs_indices["sh000985"]
        if "pe_ttm" in all_df.columns:
            pe_df = all_df[["date", "pe_ttm"]].dropna()
            pe_df = pe_df[pe_df["pe_ttm"] > 0]
            if len(pe_df) > 60:
                valuation["all_a_pe"] = {
                    "name": "中证全指 (全A) 滚动市盈率 PE-TTM",
                    "date": str(pe_df["date"].iloc[-1]),
                    "latest": safe_float(pe_df["pe_ttm"].iloc[-1], 2),
                    "percentile": percentile_rank(pe_df["pe_ttm"]),
                    "series": downsample_series(pe_df["date"].tolist(), pe_df["pe_ttm"].tolist(), max_points=550),
                }
        if "amount_yi" in all_df.columns:
            base_amt = all_df[["date", "amount_yi"]].dropna().rename(columns={"amount_yi": "all_amt"})
            base_amt = base_amt[base_amt["all_amt"] > 0]
            shares: Dict[str, Any] = {
                "date": str(base_amt["date"].iloc[-1]) if not base_amt.empty else "",
                "all_a_turnover_yi": safe_float(base_amt["all_amt"].iloc[-1], 1) if not base_amt.empty else None,
            }
            for k, field in [("sh000688", "star50"), ("sh000922", "dividend"), ("csi932000", "csi2000")]:
                sub = dfs_indices.get(k)
                if sub is not None and "amount_yi" in sub.columns:
                    mg = pd.merge(base_amt, sub[["date", "amount_yi"]].dropna().rename(columns={"amount_yi": "sub_amt"}), on="date", how="inner").sort_values("date")
                    if len(mg) > 60:
                        mg["share"] = mg["sub_amt"] / mg["all_amt"] * 100.0
                        shares[field] = {
                            "latest": safe_float(mg["share"].iloc[-1], 2),
                            "percentile": percentile_rank(mg["share"]),
                            "series": downsample_series(mg["date"].tolist(), mg["share"].tolist(), max_points=450),
                        }
            valuation["style_turnover_share"] = shares

    # 3. Short-term A-Share Sentiment
    if progress_cb:
        progress_cb("采集大A实时赚钱效应、涨跌停/连板与90行业资金热力", 42)
    sentiment: Dict[str, Any] = {}

    # 3a. Legulegu Market Activity (live adv/dec/limit counts)
    total_count += 1
    try:
        adf = ak.stock_market_activity_legu() if legu_alive else None
        if adf is not None and not adf.empty:
            kv = dict(zip(adf["item"].astype(str), adf["value"]))
            up = int(float(kv.get("上涨", 0)))
            down = int(float(kv.get("下跌", 0)))
            flat = int(float(kv.get("平盘", 0)))
            total_act = up + down + flat
            if total_act > 0:
                sentiment["market_activity"] = {
                    "timestamp": str(kv.get("统计日期", "")),
                    "up": up,
                    "down": down,
                    "flat": flat,
                    "up_ratio_pct": round(up / total_act * 100.0, 1),
                    "real_zt": int(float(kv.get("真实涨停", kv.get("涨停", 0)))),
                    "real_dt": int(float(kv.get("真实跌停", kv.get("跌停", 0)))),
                    "st_zt": int(float(kv.get("st st*涨停", 0))),
                    "st_dt": int(float(kv.get("st st*跌停", 0))),
                    "activity": str(kv.get("活跃度", "")),
                }
                ok_count += 1
    except Exception:
        pass

    # 3b. Realtime SH+SZ+BJ Turnover (亿元)
    turnover_rt = fetch_cn_realtime_turnover(cn_session)
    sentiment["turnover"] = turnover_rt

    # 3c. ZT / DT / ZB Limit-up Pools
    total_count += 1
    today = datetime.now()
    for delta in range(0, 6):
        d_str = (today - timedelta(days=delta)).strftime("%Y%m%d")
        try:
            zt = ak.stock_zt_pool_em(date=d_str)
            if zt is not None and len(zt) > 0:
                dt_df = ak.stock_zt_pool_dtgc_em(date=d_str)
                zb_df = ak.stock_zt_pool_zbgc_em(date=d_str)
                zt_cnt = len(zt)
                dt_cnt = len(dt_df) if dt_df is not None else 0
                zb_cnt = len(zb_df) if zb_df is not None else 0
                seal_rate = round(zt_cnt / (zt_cnt + zb_cnt) * 100.0, 1) if (zt_cnt + zb_cnt) > 0 else None

                lb_col = pd.to_numeric(zt["连板数"], errors="coerce").fillna(1).astype(int) if "连板数" in zt.columns else pd.Series([1] * zt_cnt)
                max_lb = int(lb_col.max()) if len(lb_col) else 0
                ladder = {f"{int(b)}板": int((lb_col == b).sum()) for b in sorted(lb_col.unique())}

                top_lb = []
                if "连板数" in zt.columns:
                    high_zt = zt.assign(_lb=lb_col).sort_values(["_lb", "成交额"], ascending=[False, False]).head(10)
                    for _, row in high_zt.iterrows():
                        top_lb.append({
                            "code": str(row.get("代码", "")),
                            "name": str(row.get("名称", "")),
                            "boards": int(row["_lb"]),
                            "industry": str(row.get("所属行业", "")),
                            "turnover_yi": safe_float(float(row.get("成交额", 0)) / 1e8, 2),
                        })

                top_sectors = []
                if "所属行业" in zt.columns:
                    vc = zt["所属行业"].value_counts().head(8)
                    top_sectors = [{"industry": str(k), "count": int(v)} for k, v in vc.items()]

                sentiment.update({
                    "date": f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:]}",
                    "zt_count": zt_cnt,
                    "dt_count": dt_cnt,
                    "zb_count": zb_cnt,
                    "seal_rate": seal_rate,
                    "max_lb": max_lb,
                    "ladder": ladder,
                    "top_lb_stocks": top_lb,
                    "zt_top_sectors": top_sectors,
                })
                ok_count += 1
                break
        except Exception:
            continue

    # 3d. THS 90 Industry Sectors Heatmap + fallback advance/decline breadth
    total_count += 1
    industries: List[Dict[str, Any]] = []
    try:
        idf = ak.stock_board_industry_summary_ths()
        if idf is not None and not idf.empty:
            for _, row in idf.iterrows():
                up_n = int(safe_float(row.get("上涨家数"), 0) or 0)
                dn_n = int(safe_float(row.get("下跌家数"), 0) or 0)
                tot_n = up_n + dn_n
                industries.append({
                    "name": str(row.get("板块", "")),
                    "pct": safe_float(row.get("涨跌幅"), 2),
                    "turnover_yi": safe_float(row.get("总成交额"), 2),
                    "net_inflow_yi": safe_float(row.get("净流入"), 2),
                    "up": up_n,
                    "down": dn_n,
                    "up_ratio": round(up_n / tot_n * 100.0, 1) if tot_n > 0 else 50.0,
                    "leader": str(row.get("领涨股", "")),
                    "leader_pct": safe_float(row.get("领涨股-涨跌幅"), 2),
                })
            industries.sort(key=lambda x: x["pct"] if x["pct"] is not None else -999, reverse=True)
            ok_count += 1
            if "market_activity" not in sentiment and industries:
                tot_up = sum(x["up"] for x in industries)
                tot_dn = sum(x["down"] for x in industries)
                tot_all = tot_up + tot_dn
                if tot_all > 0:
                    sentiment["market_activity"] = {
                        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
                        "up": tot_up,
                        "down": tot_dn,
                        "flat": 0,
                        "up_ratio_pct": round(tot_up / tot_all * 100.0, 1),
                        "real_zt": sentiment.get("zt_count", 0),
                        "real_dt": sentiment.get("dt_count", 0),
                        "st_zt": 0,
                        "st_dt": 0,
                        "activity": f"{round(tot_up / tot_all * 100.0, 1)}% (同花顺90行业汇总)",
                    }
    except Exception:
        pass

    return {
        "dfs_indices": dfs_indices,
        "tech_profiles": tech_profiles,
        "factors": cn_factors,
        "valuation": valuation,
        "bond_bundle": bond_bundle,
        "sentiment": sentiment,
        "industries": industries,
        "stats": {"ok": ok_count, "total": total_count},
    }
