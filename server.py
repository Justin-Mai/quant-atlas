"""FastAPI server for Quant Atlas Market Observatory web dashboard (v2.0)."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import socket
import threading
import time
import webbrowser
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import uvicorn
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from observatory.collectors.pipeline import run_pipeline
from observatory.config import HISTORY_DIR, LATEST_JSON, REPORTS_DIR, WEB_DIR
from observatory.custom_ratios import build_custom_ratio, list_available_assets
from observatory.encyclopedia import ENCYCLOPEDIA

app = FastAPI(title="Quant Atlas · 中美市场观察指标观测台", version="2.0.0")
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

_refresh_lock = threading.Lock()
_state_lock = threading.Lock()
_refresh_state: Dict[str, Any] = {
    "running": False,
    "stage": "idle",
    "progress": 0,
    "force": False,
    "started_at": None,
    "finished_at": None,
    "last_error": None,
    "duration_sec": None,
}

# Mtime-keyed in-memory cache for LATEST_JSON (avoids reparsing ~1.2MB JSON on every request)
_data_cache_lock = threading.Lock()
_data_cache: Dict[str, Any] = {"mtime_ns": 0, "raw_bytes": b"", "etag": "", "parsed": None}

# Pre-serialized encyclopedia payload
_ENCY_BYTES = json.dumps(
    {"count": len(ENCYCLOPEDIA), "items": ENCYCLOPEDIA},
    ensure_ascii=False,
    separators=(",", ":"),
).encode("utf-8")
_ENCY_ETAG = f'"{hashlib.md5(_ENCY_BYTES).hexdigest()}"'


def _get_state_snapshot() -> Dict[str, Any]:
    with _state_lock:
        return dict(_refresh_state)


def _update_state(**kwargs: Any) -> None:
    with _state_lock:
        _refresh_state.update(kwargs)


def _load_latest_cached() -> Tuple[bytes, str, Dict[str, Any]]:
    if not LATEST_JSON.exists():
        raise HTTPException(
            status_code=404,
            detail="尚未生成数据，请点击「刷新数据」或先运行 run_daily.py",
        )
    stat = LATEST_JSON.stat()
    with _data_cache_lock:
        if _data_cache["mtime_ns"] == stat.st_mtime_ns and _data_cache["raw_bytes"]:
            return _data_cache["raw_bytes"], _data_cache["etag"], _data_cache["parsed"]
        raw = LATEST_JSON.read_bytes()
        parsed = json.loads(raw.decode("utf-8"))
        etag = f'"{stat.st_mtime_ns:x}-{len(raw):x}"'
        _data_cache["mtime_ns"] = stat.st_mtime_ns
        _data_cache["raw_bytes"] = raw
        _data_cache["etag"] = etag
        _data_cache["parsed"] = parsed
        return raw, etag, parsed


def _background_refresh(force: bool) -> None:
    t0 = time.time()
    try:
        def on_progress(stage: str, pct: int) -> None:
            _update_state(stage=stage, progress=pct)

        run_pipeline(progress_cb=on_progress, force=force)
        _update_state(last_error=None, stage="completed", progress=100)
    except Exception as exc:
        _update_state(last_error=f"{type(exc).__name__}: {exc}", stage="error")
    finally:
        _update_state(
            running=False,
            finished_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            duration_sec=round(time.time() - t0, 1),
        )
        _refresh_lock.release()


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {
        "ok": True,
        "version": "2.0.0",
        "has_data": LATEST_JSON.exists(),
        "refresh": _get_state_snapshot(),
    }


@app.get("/api/data")
def get_latest_data(request: Request) -> Response:
    raw, etag, _ = _load_latest_cached()
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "no-cache"})
    return Response(
        content=raw,
        media_type="application/json; charset=utf-8",
        headers={"ETag": etag, "Cache-Control": "no-cache"},
    )


@app.get("/api/encyclopedia")
def get_encyclopedia(request: Request) -> Response:
    if request.headers.get("if-none-match") == _ENCY_ETAG:
        return Response(status_code=304, headers={"ETag": _ENCY_ETAG, "Cache-Control": "no-cache"})
    return Response(
        content=_ENCY_BYTES,
        media_type="application/json; charset=utf-8",
        headers={"ETag": _ENCY_ETAG, "Cache-Control": "no-cache"},
    )


@app.get("/api/assets")
def get_available_assets() -> JSONResponse:
    assets = list_available_assets()
    return JSONResponse(content={"count": len(assets), "assets": assets})


@app.get("/api/custom-ratio")
def get_custom_ratio(
    num: str = Query(..., description="分子资产ID，例如 cn:sh000922"),
    den: str = Query(..., description="分母资产ID，例如 cn:sh000688"),
    scale: float = Query(1.0, gt=0, le=1000000, description="比值缩放系数"),
) -> JSONResponse:
    if num == den:
        raise HTTPException(status_code=400, detail="分子与分母不能为同一资产")
    res = build_custom_ratio(num, den, scale=scale)
    if not res:
        raise HTTPException(
            status_code=404,
            detail="无法计算该比值：所选资产缺少重叠交易日或尚未缓存（请先刷新数据）",
        )
    return JSONResponse(content=res)


@app.get("/api/export/{dataset}.csv")
def export_csv(dataset: str) -> Response:
    """Export core tables as UTF-8 BOM CSV for direct Excel / quantitative spreadsheet analysis."""
    _, _, data = _load_latest_cached()
    date_tag = (data.get("meta") or {}).get("date") or datetime.now().strftime("%Y-%m-%d")

    buf = io.StringIO()
    writer = csv.writer(buf)

    if dataset == "ratios":
        writer.writerow(["市场", "分组", "比值名称", "最新值", "全样本分位(%)", "3年分位(%)", "Z-Score", "对数Z-Score", "5日(%)", "20日(%)", "60日(%)", "1年(%)", "区间状态", "数据日期"])
        for r in data.get("ratios", []):
            writer.writerow([
                r.get("market"), r.get("group"), r.get("name"), r.get("latest"),
                r.get("percentile_all"), r.get("percentile_3y"), r.get("zscore"), r.get("log_zscore"),
                r.get("chg_5d"), r.get("chg_20d"), r.get("chg_60d"), r.get("chg_250d"),
                r.get("regime"), r.get("latest_date"),
            ])
    elif dataset == "factors":
        writer.writerow(["市场", "风格/因子", "5日(%)", "20日(%)", "60日(%)", "1年收益(%)", "1年超额(%)", "年化波动(%)", "1年夏普", "索提诺", "卡玛", "信息比率", "最大回撤(%)"])
        rows = (data.get("factors") or {}).get("cn", []) + (data.get("factors") or {}).get("us", [])
        for f in rows:
            writer.writerow([
                f.get("market"), f.get("name"), f.get("ret_5d"), f.get("ret_20d"),
                f.get("ret_60d"), f.get("ret_250d"), f.get("excess_250d"), f.get("ann_vol"),
                f.get("sharpe_1y"), f.get("sortino_1y"), f.get("calmar_1y"), f.get("info_ratio_1y"),
                f.get("max_dd_1y"),
            ])
    elif dataset == "technicals":
        writer.writerow(["市场", "指数名称", "分类", "收盘", "日涨跌(%)", "20日(%)", "60日(%)", "RSI14", "MACD状态", "布林%B", "BIAS20(%)", "均线排列", "共振分", "信号", "日期"])
        rows = (data.get("cn") or {}).get("tech_profiles", []) + (data.get("us") or {}).get("tech_profiles", [])
        for t in rows:
            writer.writerow([
                t.get("market"), t.get("name"), t.get("group"), t.get("close"),
                t.get("chg_1d"), t.get("chg_20d"), t.get("chg_60d"), t.get("rsi14"),
                t.get("macd_state"), t.get("bb_pctb"), t.get("bias20"), t.get("ma_trend"),
                t.get("tech_score"), t.get("tech_signal"), t.get("date"),
            ])
    elif dataset == "valuation":
        writer.writerow(["指数名称", "PE(TTM)", "PE历史分位(%)", "PB", "PB历史分位(%)", "股息率(%)", "估值状态", "日期"])
        for row in ((data.get("cn") or {}).get("valuation") or {}).get("index_table", []):
            writer.writerow([
                row.get("name"), row.get("pe_ttm"), row.get("pe_pct"), row.get("pb"),
                row.get("pb_pct"), row.get("div_yield"), row.get("zone"), row.get("date"),
            ])
    elif dataset == "industries":
        writer.writerow(["行业名称", "涨跌幅(%)", "总成交额(亿)", "净流入(亿)", "上涨家数", "下跌家数", "上涨占比(%)", "领涨股", "领涨股涨幅(%)"])
        for ind in (data.get("cn") or {}).get("industries", []):
            writer.writerow([
                ind.get("name"), ind.get("pct"), ind.get("turnover_yi"), ind.get("net_inflow_yi"),
                ind.get("up"), ind.get("down"), ind.get("up_ratio"), ind.get("leader"), ind.get("leader_pct"),
            ])
    else:
        raise HTTPException(status_code=404, detail=f"不支持导出的数据集: {dataset}")

    csv_bytes = ("\ufeff" + buf.getvalue()).encode("utf-8")
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="quant_atlas_{dataset}_{date_tag}.csv"'},
    )


@app.get("/api/history")
def list_history() -> Dict[str, Any]:
    files = sorted(HISTORY_DIR.glob("*.json"), reverse=True)
    return {"dates": [f.stem for f in files]}


@app.get("/api/history/{date_str}")
def get_history_snapshot(date_str: str) -> Response:
    target = (HISTORY_DIR / f"{date_str}.json").resolve()
    if target.parent != HISTORY_DIR.resolve() or not target.exists():
        raise HTTPException(status_code=404, detail="未找到该日期的历史快照")
    return Response(content=target.read_bytes(), media_type="application/json; charset=utf-8")


@app.get("/api/reports")
def list_reports() -> Dict[str, Any]:
    files = sorted(REPORTS_DIR.glob("*.md"), reverse=True)
    return {"reports": [f.name for f in files]}


@app.get("/api/reports/{filename}")
def get_report(filename: str) -> PlainTextResponse:
    target = (REPORTS_DIR / filename).resolve()
    if target.parent != REPORTS_DIR.resolve() or not target.exists():
        raise HTTPException(status_code=404, detail="未找到该日报文件")
    return PlainTextResponse(target.read_text(encoding="utf-8"), media_type="text/markdown; charset=utf-8")


@app.post("/api/refresh")
def trigger_refresh(force: bool = Query(True, description="是否跳过本地TTL缓存强制拉取实时行情")) -> Dict[str, Any]:
    if not _refresh_lock.acquire(blocking=False):
        return {"started": False, "message": "数据刷新任务正在后台运行中", "state": _get_state_snapshot()}
    _update_state(
        running=True,
        stage="initializing",
        progress=5,
        force=force,
        started_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        last_error=None,
    )
    t = threading.Thread(target=_background_refresh, args=(force,), daemon=True)
    t.start()
    return {"started": True, "message": "已启动并发实时数据采集任务", "state": _get_state_snapshot()}


@app.get("/api/refresh/status")
def refresh_status() -> Dict[str, Any]:
    return _get_state_snapshot()


def _open_when_ready(host: str, port: int) -> None:
    url = f"http://{host}:{port}"
    for _ in range(40):
        try:
            with socket.create_connection((host, port), timeout=0.3):
                webbrowser.open(url)
                return
        except OSError:
            time.sleep(0.2)


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Start Quant Atlas Market Observatory Web Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8788)
    parser.add_argument("--open", action="store_true", help="服务就绪后自动在浏览器打开看板")
    args = parser.parse_args()
    print(f"\n  Quant Atlas v2.0 市场观测台已启动 -> http://{args.host}:{args.port}\n")
    if args.open:
        threading.Thread(target=_open_when_ready, args=(args.host, args.port), daemon=True).start()
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
