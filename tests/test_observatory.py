"""Automated integrity, quantitative math, freshness, custom-ratio & FastAPI API tests for Quant Atlas v2.0."""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from observatory.config import CN_STYLE_FACTORS, LATEST_JSON, RATIO_DEFINITIONS, US_FACTOR_ETFS, WEB_DIR
from observatory.custom_ratios import build_custom_ratio, list_available_assets
from observatory.encyclopedia import ENCYCLOPEDIA, ENCYCLOPEDIA_BY_ID
from observatory.metrics_math import (
    compute_calmar,
    compute_correlation_matrix,
    compute_factor_row,
    compute_information_ratio,
    compute_macd,
    compute_ratio_series,
    compute_regime_diagnosis,
    compute_rsi,
    compute_sortino,
    compute_technical_profile,
    percentile_rank,
    synthesize_temperature,
    zscore_stats,
)


def test_encyclopedia_references() -> None:
    """Ensure every encyclopedia_id in config.py, web/index.html, and web/app.js resolves cleanly."""
    assert len(ENCYCLOPEDIA) >= 60, f"Expected >=60 encyclopedia entries, got {len(ENCYCLOPEDIA)}"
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
    """Verify percentiles, Z-score, RSI, MACD, Sortino, Calmar, IR, correlation matrix, and regime engine."""
    dates = pd.date_range("2024-01-01", periods=300, freq="B").strftime("%Y-%m-%d").tolist()
    rng = np.random.default_rng(42)
    s1 = pd.Series(100 * np.cumprod(1 + rng.normal(0.0007, 0.012, 300)))
    s2 = pd.Series(100 * np.cumprod(1 + rng.normal(0.0002, 0.010, 300)))
    s3 = pd.Series(100 * np.cumprod(1 - 0.5 * s1.pct_change().fillna(0) + rng.normal(0, 0.006, 300)))

    df1 = pd.DataFrame({"date": dates, "close": s1, "high": s1 * 1.01, "low": s1 * 0.99, "volume": 1e6})
    df2 = pd.DataFrame({"date": dates, "close": s2, "high": s2 * 1.01, "low": s2 * 0.99, "volume": 1e6})
    df3 = pd.DataFrame({"date": dates, "close": s3, "high": s3 * 1.01, "low": s3 * 0.99, "volume": 1e6})

    assert percentile_rank(pd.Series([1, 2, 3, 4, 5]), 5) == 100.0
    zs = zscore_stats(pd.Series([10, 10, 12, 14, 14]))
    assert zs["mean"] == 12.0 and zs["zscore"] > 0

    rsi = compute_rsi(s1, 14)
    assert (rsi >= 0).all() and (rsi <= 100).all()
    macd = compute_macd(s1)
    assert len(macd["dif"]) == 300

    assert compute_sortino(s1, 252) is not None
    assert compute_calmar(s1, 252) is not None
    assert compute_information_ratio(s1, s2, 252) is not None

    prof = compute_technical_profile(df1, "TEST", "TestIdx", "A股", "宽基")
    assert 0 <= prof["tech_score"] <= 100 and prof["rsi14"] is not None

    ratio = compute_ratio_series(df1, df2, RATIO_DEFINITIONS[0])
    assert ratio is not None and ratio["sample_days"] == 300
    assert ratio["log_zscore"] is not None and ratio["ma60"] is not None

    frow = compute_factor_row(df1, df2, CN_STYLE_FACTORS[0], "A股")
    assert frow is not None and frow["sortino_1y"] is not None and frow["calmar_1y"] is not None

    corr = compute_correlation_matrix([
        {"key": "A", "label": "AssetA", "market": "A股", "df": df1},
        {"key": "B", "label": "AssetB", "market": "美股", "df": df2},
        {"key": "C", "label": "AssetC", "market": "全球", "df": df3},
    ], lookback=60)
    assert len(corr["labels"]) == 3
    assert corr["matrix"][0][0] == 1.0
    assert corr["matrix"][0][2] < 0, "Expected negative correlation between A and inverse-correlated C"

    temp = synthesize_temperature([
        {"name": "A", "score": 20.0, "weight": 50},
        {"name": "B", "score": 80.0, "weight": 50},
    ])
    assert temp["score"] == 50.0

    reg = compute_regime_diagnosis({"score": 30.0}, {"score": 75.0}, {}, {}, [ratio], [frow], [frow])
    assert reg["temp_gap_us_minus_cn"] == 45.0 and len(reg["pillars"]) == 4
    print("[PASS] Quantitative math engine (Sortino/Calmar/IR/Correlation/Regime) verified.")


def test_latest_snapshot() -> None:
    """Verify generated data/latest.json structure, compactness, freshness, and v2.0 metrics."""
    assert LATEST_JSON.exists(), "data/latest.json missing"
    raw = LATEST_JSON.read_text(encoding="utf-8")
    assert len(raw) < 1_800_000, f"Expected compact JSON <1.8MB, got {len(raw)} bytes"
    data = json.loads(raw)

    assert data["temperatures"]["cn"]["score"] is not None
    assert data["temperatures"]["us"]["score"] is not None
    assert data.get("regime", {}).get("headline"), "Missing cross-market regime diagnosis"

    ratios = data["ratios"]
    assert len(ratios) >= 18, f"Expected >=18 ratios, got {len(ratios)}"
    ratio_ids = {r["id"] for r in ratios}
    for req_id in [
        "ratio_div_star50",
        "ratio_div_chinext",
        "ratio_divlow_micro",
        "ratio_hs300_micro",
        "ratio_hstech_ndx",
        "ratio_ndx_gold",
        "ratio_hs300_gold",
    ]:
        assert req_id in ratio_ids, f"Missing required ratio: {req_id}"

    # Verify correlations 60D & 250D
    corrs = data.get("correlations") or {}
    assert len(corrs.get("d60", {}).get("labels", [])) >= 12
    assert len(corrs.get("d250", {}).get("labels", [])) >= 12

    # Verify freshness of fixed margin & congestion feeds + 10/10 dividend yields
    cn_val = data["cn"]["valuation"]
    margin = cn_val.get("margin") or {}
    assert margin.get("latest") is not None
    assert margin.get("collateral_ratio") is not None, "Expected CSFC margin collateral_ratio!"
    m_age = (datetime.now() - datetime.strptime(margin["date"][:10], "%Y-%m-%d")).days
    assert m_age <= 20, f"Margin data stale ({margin['date']}, age={m_age}d)"

    cong = cn_val.get("congestion") or {}
    assert cong.get("latest") is not None
    c_age = (datetime.now() - datetime.strptime(cong["date"][:10], "%Y-%m-%d")).days
    assert c_age <= 20, f"Congestion data stale ({cong['date']}, age={c_age}d)"

    idx_tbl = cn_val.get("index_table") or []
    assert len(idx_tbl) >= 10
    div_ok = sum(1 for r in idx_tbl if r.get("div_yield") is not None)
    assert div_ok >= 10, f"Expected 10/10 dividend yields in valuation table, got {div_ok}"

    # Verify Sortino & Calmar on factors
    assert len(data["factors"]["cn"]) >= 7
    assert len(data["factors"]["us"]) >= 5
    assert data["factors"]["cn"][0].get("sortino_1y") is not None
    assert data["factors"]["us"][0].get("calmar_1y") is not None

    print(
        f"[PASS] Live snapshot v2 verified: size={len(raw)/1024:.0f}KB "
        f"CN={data['temperatures']['cn']['score']}° US={data['temperatures']['us']['score']}° "
        f"ratios={len(ratios)} corr={len(corrs['d60']['labels'])}x{len(corrs['d60']['labels'])} "
        f"margin_coll={margin['collateral_ratio']}% sources={data['meta']['ok_sources']}/{data['meta']['total_sources']}"
    )


def _asgi_get(app, path: str, headers: dict | None = None):
    """Zero-dependency ASGI GET helper that runs the full FastAPI + GZipMiddleware stack."""
    import asyncio
    import gzip

    raw_path, _, query = path.partition("?")
    hdrs = [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in (headers or {}).items()]
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": raw_path,
        "raw_path": raw_path.encode("utf-8"),
        "query_string": query.encode("utf-8"),
        "headers": hdrs,
        "client": ("127.0.0.1", 12345),
        "server": ("127.0.0.1", 8788),
    }

    async def _run():
        status = 500
        resp_headers: dict[str, str] = {}
        chunks: list[bytes] = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(msg):
            nonlocal status
            if msg["type"] == "http.response.start":
                status = msg["status"]
                for k, v in msg.get("headers", []):
                    resp_headers[k.decode("latin-1").lower()] = v.decode("latin-1")
            elif msg["type"] == "http.response.body":
                chunks.append(msg.get("body", b""))

        await app(scope, receive, send)
        raw_body = b"".join(chunks)
        body = gzip.decompress(raw_body) if resp_headers.get("content-encoding") == "gzip" else raw_body
        return status, resp_headers, raw_body, body

    return asyncio.run(_run())


def test_custom_ratios_and_api() -> None:
    """Verify Custom Ratio Synthesizer and FastAPI HTTP endpoints (GZip, ETag 304, CSV export)."""
    assets = list_available_assets()
    assert len(assets) >= 40, f"Expected >=40 cached assets for synthesizer, got {len(assets)}"
    custom = build_custom_ratio("cn:sh000922", "us:SPX", scale=1.0)
    assert custom is not None and custom["is_custom"] and custom["sample_days"] >= 100

    import server

    st, _, _, body = _asgi_get(server.app, "/api/health")
    assert st == 200 and json.loads(body)["ok"] is True

    st, hdrs, raw_body, body = _asgi_get(server.app, "/api/data", {"Accept-Encoding": "gzip"})
    assert st == 200
    assert hdrs.get("content-encoding") == "gzip", "Expected GZip compression on /api/data"
    data_gzip_len, data_plain_len = len(raw_body), len(body)
    assert data_gzip_len < data_plain_len * 0.35, f"Expected >65% gzip compression, got {data_gzip_len}/{data_plain_len}"
    etag = hdrs.get("etag")
    assert etag, "Expected ETag header on /api/data"

    st304, _, _, _ = _asgi_get(server.app, "/api/data", {"If-None-Match": etag})
    assert st304 == 304, f"Expected 304 Not Modified, got {st304}"

    st, _, _, body = _asgi_get(server.app, "/api/assets")
    assert st == 200 and json.loads(body)["count"] >= 40

    st, _, _, body = _asgi_get(server.app, "/api/custom-ratio?num=cn:sh000922&den=cn:sz399006&scale=1")
    assert st == 200
    cj = json.loads(body)
    assert cj["latest"] > 0 and cj["percentile_all"] is not None

    st_bad, _, _, _ = _asgi_get(server.app, "/api/custom-ratio?num=cn:sh000922&den=cn:sh000922")
    assert st_bad == 400

    for ds in ["ratios", "factors", "technicals", "valuation", "industries"]:
        st, _, _, body = _asgi_get(server.app, f"/api/export/{ds}.csv")
        assert st == 200, f"CSV export failed for {ds}"
        assert body.startswith(b"\xef\xbb\xbf"), f"Missing UTF-8 BOM on {ds}.csv"
        assert len(body.decode("utf-8-sig").splitlines()) >= 10, f"Too few CSV rows for {ds}"

    print(
        f"[PASS] FastAPI v2 API & Custom Synthesizer verified "
        f"({len(assets)} assets, GZip {data_gzip_len/1024:.0f}KB/{data_plain_len/1024:.0f}KB, ETag 304, 5 CSV exports)."
    )


if __name__ == "__main__":
    ci_mode = "--ci" in sys.argv
    test_encyclopedia_references()
    test_math_engine()
    if ci_mode:
        import server
        st, _, _, body = _asgi_get(server.app, "/api/health")
        assert st == 200 and json.loads(body)["ok"] is True
        st, _, _, body = _asgi_get(server.app, "/api/encyclopedia")
        assert st == 200 and json.loads(body)["count"] >= 60
        print("[PASS] CI offline server & encyclopedia endpoints verified.")
    else:
        test_latest_snapshot()
        test_custom_ratios_and_api()
    print("ALL V2 TESTS PASSED!")
