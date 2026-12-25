"""Quantitative math, statistical percentiles, Z-scores, technicals, ratios, and temperature synthesis."""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence

import numpy as np
import pandas as pd


def safe_float(val: Any, digits: int = 4) -> Optional[float]:
    """Convert to finite Python float or return None."""
    if val is None:
        return None
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return None
        return round(f, digits)
    except (TypeError, ValueError):
        return None


def percentile_rank(series: pd.Series, value: Optional[float] = None) -> Optional[float]:
    """Return 0-100 percentile rank of `value` (or latest value) inside `series`."""
    s = pd.to_numeric(series, errors="coerce").dropna()
    if len(s) < 2:
        return None
    target = float(s.iloc[-1]) if value is None else float(value)
    pct = float((s <= target).mean() * 100.0)
    return round(pct, 2)


def zscore_stats(series: pd.Series) -> Dict[str, Optional[float]]:
    """Compute mean, std, latest z-score, min, max, median."""
    s = pd.to_numeric(series, errors="coerce").dropna()
    if len(s) < 5:
        return {"mean": None, "std": None, "zscore": None, "min": None, "max": None, "median": None}
    mean = float(s.mean())
    std = float(s.std(ddof=0))
    latest = float(s.iloc[-1])
    z = (latest - mean) / std if std > 1e-12 else 0.0
    return {
        "mean": round(mean, 4),
        "std": round(std, 4),
        "zscore": round(z, 3),
        "min": round(float(s.min()), 4),
        "max": round(float(s.max()), 4),
        "median": round(float(s.median()), 4),
    }


def downsample_series(
    dates: Sequence[str],
    values: Sequence[Optional[float]],
    max_points: int = 500,
) -> List[List[Any]]:
    """Keep up to `max_points` evenly spaced points while always preserving the first and last valid points."""
    pairs = [[str(d), safe_float(v, 4)] for d, v in zip(dates, values) if safe_float(v, 4) is not None]
    n = len(pairs)
    if n <= max_points:
        return pairs
    idxs = np.linspace(0, n - 1, max_points, dtype=int)
    idxs = sorted(set(idxs.tolist() + [0, n - 1]))
    return [pairs[i] for i in idxs]


def pct_return(series: pd.Series, periods: int) -> Optional[float]:
    """Percentage return over `periods` trading bars."""
    s = pd.to_numeric(series, errors="coerce").dropna()
    if len(s) <= periods:
        return None
    prev = float(s.iloc[-1 - periods])
    curr = float(s.iloc[-1])
    if abs(prev) < 1e-12:
        return None
    return round((curr / prev - 1.0) * 100.0, 2)


def compute_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """Wilder's RSI(14)."""
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return rsi.fillna(50.0)


def compute_macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> Dict[str, pd.Series]:
    """Standard MACD (DIF, DEA, HIST = 2*(DIF-DEA))."""
    ema_fast = close.ewm(span=fast, adjust=False).mean()
    ema_slow = close.ewm(span=slow, adjust=False).mean()
    dif = ema_fast - ema_slow
    dea = dif.ewm(span=signal, adjust=False).mean()
    hist = (dif - dea) * 2.0
    return {"dif": dif, "dea": dea, "hist": hist}


def compute_max_drawdown(close: pd.Series, lookback: int = 252) -> Optional[float]:
    """Maximum drawdown (%) over `lookback` trading days."""
    s = pd.to_numeric(close, errors="coerce").dropna().tail(lookback)
    if len(s) < 5:
        return None
    roll_max = s.cummax()
    dd = (s / roll_max - 1.0) * 100.0
    return round(float(dd.min()), 2)


def compute_sharpe(close: pd.Series, lookback: int = 252, rf_annual: float = 0.025) -> Optional[float]:
    """Annualized Sharpe ratio over `lookback` trading days."""
    s = pd.to_numeric(close, errors="coerce").dropna().tail(lookback + 1)
    if len(s) < 20:
        return None
    rets = s.pct_change().dropna()
    std = float(rets.std(ddof=1))
    if std < 1e-12:
        return None
    ann_ret = float(rets.mean()) * 252.0
    ann_vol = std * math.sqrt(252.0)
    return round((ann_ret - rf_annual) / ann_vol, 2)


def compute_annual_vol(close: pd.Series, lookback: int = 252) -> Optional[float]:
    """Annualized realized volatility (%) over `lookback` trading days."""
    s = pd.to_numeric(close, errors="coerce").dropna().tail(lookback + 1)
    if len(s) < 20:
        return None
    rets = s.pct_change().dropna()
    return round(float(rets.std(ddof=1) * math.sqrt(252.0) * 100.0), 2)


def compute_technical_profile(df: pd.DataFrame, key: str, name: str, market: str, group: str) -> Dict[str, Any]:
    """Compute full technical resonance profile for a daily OHLCV DataFrame (columns: date, close, high, low, volume)."""
    df = df.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
    close = pd.to_numeric(df["close"], errors="coerce")
    latest = float(close.iloc[-1])
    latest_date = str(df["date"].iloc[-1])

    ma5 = close.rolling(5).mean()
    ma20 = close.rolling(20).mean()
    ma50 = close.rolling(50).mean()
    ma60 = close.rolling(60).mean()
    ma120 = close.rolling(120).mean()
    ma200 = close.rolling(200).mean()

    rsi = compute_rsi(close, 14)
    macd = compute_macd(close)
    bb_mid = close.rolling(20).mean()
    bb_std = close.rolling(20).std(ddof=0)
    bb_up = bb_mid + 2.0 * bb_std
    bb_dn = bb_mid - 2.0 * bb_std
    bb_width = (bb_up - bb_dn).replace(0.0, np.nan)
    bb_pctb = ((close - bb_dn) / bb_width) * 100.0

    bias20 = ((close - ma20) / ma20.replace(0.0, np.nan)) * 100.0
    bias60 = ((close - ma60) / ma60.replace(0.0, np.nan)) * 100.0

    atr_pct = None
    if "high" in df.columns and "low" in df.columns:
        high = pd.to_numeric(df["high"], errors="coerce")
        low = pd.to_numeric(df["low"], errors="coerce")
        prev_close = close.shift(1)
        tr = pd.concat([(high - low), (high - prev_close).abs(), (low - prev_close).abs()], axis=1).max(axis=1)
        atr14 = tr.rolling(14).mean()
        if pd.notna(atr14.iloc[-1]) and latest > 0:
            atr_pct = round(float(atr14.iloc[-1] / latest * 100.0), 2)

    above_ma20 = bool(pd.notna(ma20.iloc[-1]) and latest > float(ma20.iloc[-1]))
    above_ma50 = bool(pd.notna(ma50.iloc[-1]) and latest > float(ma50.iloc[-1]))
    above_ma60 = bool(pd.notna(ma60.iloc[-1]) and latest > float(ma60.iloc[-1]))
    above_ma200 = bool(pd.notna(ma200.iloc[-1]) and latest > float(ma200.iloc[-1]))

    # MA alignment status
    if pd.notna(ma200.iloc[-1]) and pd.notna(ma20.iloc[-1]) and pd.notna(ma60.iloc[-1]):
        if latest > ma20.iloc[-1] > ma60.iloc[-1] > ma200.iloc[-1]:
            ma_trend = "多头排列"
        elif latest < ma20.iloc[-1] < ma60.iloc[-1] < ma200.iloc[-1]:
            ma_trend = "空头排列"
        elif above_ma20 and above_ma200:
            ma_trend = "震荡偏多"
        elif not above_ma20 and not above_ma200:
            ma_trend = "震荡偏弱"
        else:
            ma_trend = "均线纠缠"
    else:
        ma_trend = "偏多" if above_ma20 else "偏弱"

    # MACD state
    dif_now = safe_float(macd["dif"].iloc[-1], 4)
    dea_now = safe_float(macd["dea"].iloc[-1], 4)
    hist_now = safe_float(macd["hist"].iloc[-1], 4)
    hist_prev = safe_float(macd["hist"].iloc[-2], 4) if len(close) >= 2 else None
    if dif_now is not None and dea_now is not None:
        if dif_now > dea_now and (hist_prev is not None and hist_now is not None and hist_now >= hist_prev):
            macd_state = "金叉放量"
        elif dif_now > dea_now:
            macd_state = "多头收敛"
        elif dif_now < dea_now and (hist_prev is not None and hist_now is not None and hist_now <= hist_prev):
            macd_state = "死叉扩散"
        else:
            macd_state = "空头收敛"
    else:
        macd_state = "中性"

    # Composite technical resonance score (0~100)
    score = 50.0
    score += 12.0 if above_ma20 else -12.0
    score += 10.0 if above_ma60 else -10.0
    score += 10.0 if above_ma200 else -10.0
    rsi_val = safe_float(rsi.iloc[-1], 2) or 50.0
    score += (rsi_val - 50.0) * 0.45
    if dif_now is not None and dea_now is not None:
        score += 8.0 if dif_now > dea_now else -8.0
    tech_score = round(max(0.0, min(100.0, score)), 1)

    if tech_score >= 70:
        tech_signal = "强势多头"
    elif tech_score >= 55:
        tech_signal = "温和偏多"
    elif tech_score >= 45:
        tech_signal = "中性震荡"
    elif tech_score >= 30:
        tech_signal = "弱势承压"
    else:
        tech_signal = "深度超卖"

    return {
        "key": key,
        "name": name,
        "market": market,
        "group": group,
        "date": latest_date,
        "close": safe_float(latest, 2),
        "chg_1d": pct_return(close, 1),
        "chg_5d": pct_return(close, 5),
        "chg_20d": pct_return(close, 20),
        "chg_60d": pct_return(close, 60),
        "chg_120d": pct_return(close, 120),
        "chg_250d": pct_return(close, 250),
        "ann_vol": compute_annual_vol(close, 252),
        "sharpe_1y": compute_sharpe(close, 252, rf_annual=0.02 if market == "A股" else 0.04),
        "max_dd_1y": compute_max_drawdown(close, 252),
        "rsi14": safe_float(rsi.iloc[-1], 2),
        "macd_dif": dif_now,
        "macd_dea": dea_now,
        "macd_hist": hist_now,
        "macd_state": macd_state,
        "bb_pctb": safe_float(bb_pctb.iloc[-1], 1),
        "bias20": safe_float(bias20.iloc[-1], 2),
        "bias60": safe_float(bias60.iloc[-1], 2),
        "atr14_pct": atr_pct,
        "above_ma20": above_ma20,
        "above_ma50": above_ma50,
        "above_ma60": above_ma60,
        "above_ma200": above_ma200,
        "ma_trend": ma_trend,
        "tech_score": tech_score,
        "tech_signal": tech_signal,
        "pct_3y": percentile_rank(close.tail(756)),
        "sparkline": downsample_series(df["date"].tail(90).tolist(), close.tail(90).tolist(), max_points=60),
    }


def compute_ratio_series(
    num_df: pd.DataFrame,
    den_df: pd.DataFrame,
    meta: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """Align two price DataFrames (`date`, `close`) and compute full ratio statistics & chart series."""
    if num_df is None or den_df is None or num_df.empty or den_df.empty:
        return None
    n = num_df[["date", "close"]].dropna().drop_duplicates("date").rename(columns={"close": "num"})
    d = den_df[["date", "close"]].dropna().drop_duplicates("date").rename(columns={"close": "den"})
    merged = pd.merge(n, d, on="date", how="inner").sort_values("date").reset_index(drop=True)
    merged["num"] = pd.to_numeric(merged["num"], errors="coerce")
    merged["den"] = pd.to_numeric(merged["den"], errors="coerce")
    merged = merged[(merged["num"] > 0) & (merged["den"] > 0)].dropna()
    if len(merged) < 30:
        return None

    scale = float(meta.get("scale", 1.0))
    merged["ratio"] = (merged["num"] / merged["den"]) * scale

    ratio_s = merged["ratio"]
    stats_all = zscore_stats(ratio_s)
    pct_all = percentile_rank(ratio_s)
    pct_3y = percentile_rank(ratio_s.tail(756))
    pct_1y = percentile_rank(ratio_s.tail(252))

    # Rolling 250-day percentile & z-score for normalized charting
    mean_all = stats_all["mean"] or 0.0
    std_all = stats_all["std"] or 1.0
    merged["zscore"] = (ratio_s - mean_all) / (std_all if std_all > 1e-12 else 1.0)
    merged["ma60"] = ratio_s.rolling(60, min_periods=10).mean()

    latest_val = safe_float(ratio_s.iloc[-1], 4)
    z_now = stats_all["zscore"] or 0.0

    if pct_all is not None and pct_all >= 85:
        regime = "历史高位极值"
        signal_tone = "high"
        advice = meta.get("high_meaning", "")
    elif pct_all is not None and pct_all >= 65:
        regime = "偏高区间"
        signal_tone = "warm"
        advice = meta.get("high_meaning", "")
    elif pct_all is not None and pct_all <= 15:
        regime = "历史低位极值"
        signal_tone = "low"
        advice = meta.get("low_meaning", "")
    elif pct_all is not None and pct_all <= 35:
        regime = "偏低区间"
        signal_tone = "cool"
        advice = meta.get("low_meaning", "")
    else:
        regime = "历史中性区"
        signal_tone = "neutral"
        advice = "当前比值处于历史中枢附近，双方风格相对均衡，可结合短期动量与宏观斜率跟踪拐点。"

    return {
        "id": meta["id"],
        "name": meta["name"],
        "en_name": meta["en_name"],
        "market": meta["market"],
        "group": meta["group"],
        "num_label": meta["num_label"],
        "den_label": meta["den_label"],
        "encyclopedia_id": meta["encyclopedia_id"],
        "latest_date": str(merged["date"].iloc[-1]),
        "start_date": str(merged["date"].iloc[0]),
        "sample_days": int(len(merged)),
        "latest": latest_val,
        "chg_5d": pct_return(ratio_s, 5),
        "chg_20d": pct_return(ratio_s, 20),
        "chg_60d": pct_return(ratio_s, 60),
        "chg_250d": pct_return(ratio_s, 250),
        "percentile_all": pct_all,
        "percentile_3y": pct_3y,
        "percentile_1y": pct_1y,
        "zscore": safe_float(z_now, 2),
        "mean": stats_all["mean"],
        "std": stats_all["std"],
        "plus_1s": safe_float(mean_all + std_all, 4),
        "minus_1s": safe_float(mean_all - std_all, 4),
        "plus_2s": safe_float(mean_all + 2 * std_all, 4),
        "minus_2s": safe_float(mean_all - 2 * std_all, 4),
        "min": stats_all["min"],
        "max": stats_all["max"],
        "regime": regime,
        "signal_tone": signal_tone,
        "interpretation": advice,
        "high_meaning": meta.get("high_meaning", ""),
        "low_meaning": meta.get("low_meaning", ""),
        "series": downsample_series(merged["date"].tolist(), merged["ratio"].tolist(), max_points=650),
        "ma60_series": downsample_series(merged["date"].tolist(), merged["ma60"].tolist(), max_points=650),
        "zscore_series": downsample_series(merged["date"].tolist(), merged["zscore"].tolist(), max_points=650),
    }


def compute_factor_row(
    factor_df: pd.DataFrame,
    bench_df: pd.DataFrame,
    meta: Dict[str, Any],
    market: str,
) -> Optional[Dict[str, Any]]:
    """Compute factor return, excess return vs benchmark, volatility, Sharpe, drawdown, and relative strength curve."""
    if factor_df is None or factor_df.empty or bench_df is None or bench_df.empty:
        return None
    f = factor_df[["date", "close"]].dropna().drop_duplicates("date").rename(columns={"close": "f"})
    b = bench_df[["date", "close"]].dropna().drop_duplicates("date").rename(columns={"close": "b"})
    m = pd.merge(f, b, on="date", how="inner").sort_values("date").reset_index(drop=True)
    if len(m) < 30:
        return None

    fs = pd.to_numeric(m["f"], errors="coerce")
    bs = pd.to_numeric(m["b"], errors="coerce")
    rel = (fs / bs)
    # Rebase relative strength to 100 at 1 year ago (or start)
    base_idx = max(0, len(rel) - 252)
    rel_1y = (rel / float(rel.iloc[base_idx])) * 100.0

    def excess(days: int) -> Optional[float]:
        rf = pct_return(fs, days)
        rb = pct_return(bs, days)
        if rf is None or rb is None:
            return None
        return round(rf - rb, 2)

    return {
        "key": meta["key"],
        "name": meta["name"],
        "factor": meta["factor"],
        "market": market,
        "encyclopedia_id": meta["encyclopedia_id"],
        "date": str(m["date"].iloc[-1]),
        "close": safe_float(fs.iloc[-1], 2),
        "ret_5d": pct_return(fs, 5),
        "ret_20d": pct_return(fs, 20),
        "ret_60d": pct_return(fs, 60),
        "ret_120d": pct_return(fs, 120),
        "ret_250d": pct_return(fs, 250),
        "excess_20d": excess(20),
        "excess_60d": excess(60),
        "excess_250d": excess(250),
        "ann_vol": compute_annual_vol(fs, 252),
        "sharpe_1y": compute_sharpe(fs, 252, rf_annual=0.02 if market == "A股" else 0.04),
        "max_dd_1y": compute_max_drawdown(fs, 252),
        "rel_pct_3y": percentile_rank(rel.tail(756)),
        "rel_curve_1y": downsample_series(m["date"].iloc[base_idx:].tolist(), rel_1y.iloc[base_idx:].tolist(), max_points=180),
    }


def synthesize_temperature(components: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Synthesize a transparent 0-100 market temperature from scored components.
    0 = extreme cold / undervalued / panic (historical opportunity zone)
    50 = neutral balanced
    100 = extreme hot / overvalued / euphoric (historical risk zone)
    """
    valid = [c for c in components if c.get("score") is not None and c.get("weight", 0) > 0]
    if not valid:
        return {
            "score": 50.0,
            "grade": "数据不足",
            "tone": "neutral",
            "summary": "暂缺足够实时分项数据",
            "components": components,
        }
    total_w = sum(c["weight"] for c in valid)
    weighted = sum(c["score"] * c["weight"] for c in valid) / total_w
    score = round(max(0.0, min(100.0, weighted)), 1)

    for c in components:
        c["norm_weight"] = round((c["weight"] / total_w) * 100.0, 1) if (c.get("score") is not None and total_w > 0) else 0.0

    if score <= 20:
        grade, tone = "极度冰点 · 左侧黄金坑", "cold"
        summary = "估值赔率与情绪均处于历史极端低位，长期胜率极高，适合分批左侧布局。"
    elif score <= 35:
        grade, tone = "偏冷低估 · 机会大于风险", "cool"
        summary = "整体温度偏低，具备良好安全边际，可维持较高权益配置或逢回调定投。"
    elif score <= 55:
        grade, tone = "温和中性 · 结构轮动为主", "neutral"
        summary = "大盘估值与情绪处于历史中枢附近，指数空间中性，更应关注风格比值与结构性主线。"
    elif score <= 72:
        grade, tone = "偏热活跃 · 顺势但控回撤", "warm"
        summary = "风险偏好与资金活跃度抬升，赚钱效应较好，但需警惕热门板块拥挤度与短期乖离。"
    elif score <= 85:
        grade, tone = "高热警戒 · 逐步兑现防御", "hot"
        summary = "估值与短线情绪逼近历史高位区，赔率下降，建议控制杠杆、分批落袋或切换防御风格。"
    else:
        grade, tone = "极度过热 · 泡沫高危区", "extreme"
        summary = "多重指标触发历史过热极值，情绪亢奋且估值高企，务必严守风控纪律。"

    return {
        "score": score,
        "grade": grade,
        "tone": tone,
        "summary": summary,
        "components": components,
    }
