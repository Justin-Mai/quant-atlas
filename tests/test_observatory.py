"""Automated integrity & quantitative math verification tests for Quant Atlas."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from observatory.config import CN_STYLE_FACTORS, LATEST_JSON, RATIO_DEFINITIONS, US_FACTOR_ETFS, WEB_DIR
from observatory.encyclopedia import ENCYCLOPEDIA, ENCYCLOPEDIA_BY_ID
from observatory.metrics_math import (
    compute_macd,
    compute_ratio_series,
    compute_rsi,
    compute_technical_profile,
    percentile_rank,
    synthesize_temperature,
    zscore_stats,
)


def test_encyclopedia_references() -> None:
    """Ensure every encyclopedia_id in config.py and web/index.html resolves cleanly."""
    assert len(ENCYCLOPEDIA) >= 35, f"Expected >=35 encyclopedia entries, got {len(ENCYCLOPEDIA)}"
    ids = [e["id"] for e in ENCYCLOPEDIA]
    assert len(ids) == len(set(ids)), "Duplicate encyclopedia IDs found!"

    for r in RATIO_DEFINITIONS:
        assert r["encyclopedia_id"] in ENCYCLOPEDIA_BY_ID, f"Missing ency id: {r['encyclopedia_id']}"
    for f in CN_STYLE_FACTORS + US_FACTOR_ETFS:
        assert f["encyclopedia_id"] in ENCYCLOPEDIA_BY_ID, f"Missing factor ency id: {f['encyclopedia_id']}"

    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    for match in re.findall(r'data-ency="([^"]+)"', html):
        assert match in ENCYCLOPEDIA_BY_ID, f"HTML data-ency '{match}' not in ENCYCLOPEDIA_BY_ID"

    js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    for match in re.findall(r'ency:\s*"([^"]+)"', js):
        assert match in ENCYCLOPEDIA_BY_ID, f"JS ency '{match}' not in ENCYCLOPEDIA_BY_ID"
    print(f"[PASS] Encyclopedia integrity: {len(ENCYCLOPEDIA)} entries, all config/HTML/JS links verified.")


def test_math_engine() -> None:
    """Verify percentile, Z-score, RSI, MACD, ratio stats, and temperature synthesis."""
    dates = pd.date_range("2024-01-01", periods=300, freq="B").strftime("%Y-%m-%d").tolist()
    rng = np.random.default_rng(42)
    s1 = pd.Series(100 * np.cumprod(1 + rng.normal(0.0005, 0.012, 300)))
    s2 = pd.Series(100 * np.cumprod(1 + rng.normal(0.0002, 0.010, 300)))

    df1 = pd.DataFrame({"date": dates, "close": s1, "high": s1 * 1.01, "low": s1 * 0.99, "volume": 1e6})
    df2 = pd.DataFrame({"date": dates, "close": s2, "high": s2 * 1.01, "low": s2 * 0.99, "volume": 1e6})

    p = percentile_rank(pd.Series([1, 2, 3, 4, 5]), 5)
    assert p == 100.0
    zs = zscore_stats(pd.Series([10, 10, 12, 14, 14]))
    assert zs["mean"] == 12.0 and zs["zscore"] > 0

    rsi = compute_rsi(s1, 14)
    assert (rsi >= 0).all() and (rsi <= 100).all()
    macd = compute_macd(s1)
    assert len(macd["dif"]) == 300

    prof = compute_technical_profile(df1, "TEST", "TestIdx", "A股", "宽基")
    assert 0 <= prof["tech_score"] <= 100
    assert prof["rsi14"] is not None

    ratio = compute_ratio_series(df1, df2, RATIO_DEFINITIONS[0])
    assert ratio is not None and ratio["sample_days"] == 300
    assert 0 <= ratio["percentile_all"] <= 100

    temp = synthesize_temperature([
        {"name": "A", "score": 20.0, "weight": 50},
        {"name": "B", "score": 80.0, "weight": 50},
    ])
    assert temp["score"] == 50.0
    print("[PASS] Quantitative math engine verified.")


def test_latest_snapshot() -> None:
    """Verify generated data/latest.json structure and real data completeness."""
    assert LATEST_JSON.exists(), "data/latest.json missing"
    data = json.loads(LATEST_JSON.read_text(encoding="utf-8"))
    assert data["temperatures"]["cn"]["score"] is not None
    assert data["temperatures"]["us"]["score"] is not None
    assert len(data["ratios"]) >= 10, f"Expected >=10 ratios, got {len(data['ratios'])}"
    ratio_ids = {r["id"] for r in data["ratios"]}
    assert "ratio_div_star50" in ratio_ids, "Missing 红利/科创50 ratio!"
    assert "ratio_div_chinext" in ratio_ids, "Missing 红利/创业板指 ratio!"
    assert "ratio_hs300_micro" in ratio_ids, "Missing 沪深300/微小盘 ratio!"
    assert len(data["factors"]["cn"]) >= 7
    assert len(data["factors"]["us"]) >= 5
    assert data["cn"]["valuation"].get("erp", {}).get("latest") is not None
    assert (
        data["cn"]["valuation"].get("buffett", {}).get("latest") is not None
        or data["cn"]["valuation"].get("all_a_pe", {}).get("latest") is not None
    )
    assert data["us"]["macro"].get("us_erp", {}).get("latest") is not None
    assert data["us"]["fear_greed"].get("score") is not None
    print(
        f"[PASS] Live snapshot verified: CN={data['temperatures']['cn']['score']}° "
        f"US={data['temperatures']['us']['score']}° ratios={len(data['ratios'])} "
        f"sources={data['meta']['ok_sources']}/{data['meta']['total_sources']}"
    )


if __name__ == "__main__":
    test_encyclopedia_references()
    test_math_engine()
    test_latest_snapshot()
    print("ALL TESTS PASSED!")
