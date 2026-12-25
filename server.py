"""FastAPI server for Quant Atlas Market Observatory web dashboard."""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from observatory.config import HISTORY_DIR, LATEST_JSON, REPORTS_DIR, WEB_DIR
from observatory.encyclopedia import ENCYCLOPEDIA
from observatory.collectors.pipeline import run_pipeline

app = FastAPI(title="Quant Atlas · 中美市场观察指标观测台", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

_refresh_lock = threading.Lock()
_refresh_state: Dict[str, Any] = {
    "running": False,
    "stage": "idle",
    "progress": 0,
    "started_at": None,
    "finished_at": None,
    "last_error": None,
    "duration_sec": None,
}


def _background_refresh() -> None:
    t0 = time.time()
    try:
        def on_progress(stage: str, pct: int) -> None:
            _refresh_state["stage"] = stage
            _refresh_state["progress"] = pct

        run_pipeline(progress_cb=on_progress)
        _refresh_state["last_error"] = None
        _refresh_state["stage"] = "completed"
        _refresh_state["progress"] = 100
    except Exception as exc:
        _refresh_state["last_error"] = f"{type(exc).__name__}: {exc}"
        _refresh_state["stage"] = "error"
    finally:
        _refresh_state["running"] = False
        _refresh_state["finished_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        _refresh_state["duration_sec"] = round(time.time() - t0, 1)
        _refresh_lock.release()


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {
        "ok": True,
        "has_data": LATEST_JSON.exists(),
        "refresh": _refresh_state,
    }


@app.get("/api/data")
def get_latest_data() -> JSONResponse:
    if not LATEST_JSON.exists():
        raise HTTPException(status_code=404, detail="尚未生成数据，请点击「刷新全部数据」或先运行 run_daily.py")
    data = json.loads(LATEST_JSON.read_text(encoding="utf-8"))
    return JSONResponse(content=data, headers={"Cache-Control": "no-store"})


@app.get("/api/encyclopedia")
def get_encyclopedia() -> JSONResponse:
    return JSONResponse(content={"count": len(ENCYCLOPEDIA), "items": ENCYCLOPEDIA}, headers={"Cache-Control": "no-store"})


@app.get("/api/history")
def list_history() -> Dict[str, Any]:
    files = sorted(HISTORY_DIR.glob("*.json"), reverse=True)
    return {"dates": [f.stem for f in files]}


@app.get("/api/history/{date_str}")
def get_history_snapshot(date_str: str) -> JSONResponse:
    target = (HISTORY_DIR / f"{date_str}.json").resolve()
    if target.parent != HISTORY_DIR.resolve() or not target.exists():
        raise HTTPException(status_code=404, detail="未找到该日期的历史快照")
    return JSONResponse(content=json.loads(target.read_text(encoding="utf-8")))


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
def trigger_refresh() -> Dict[str, Any]:
    if not _refresh_lock.acquire(blocking=False):
        return {"started": False, "message": "数据刷新任务正在后台运行中", "state": _refresh_state}
    _refresh_state["running"] = True
    _refresh_state["stage"] = "initializing"
    _refresh_state["progress"] = 5
    _refresh_state["started_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _refresh_state["last_error"] = None
    t = threading.Thread(target=_background_refresh, daemon=True)
    t.start()
    return {"started": True, "message": "已启动实时数据采集任务", "state": _refresh_state}


@app.get("/api/refresh/status")
def refresh_status() -> Dict[str, Any]:
    return _refresh_state


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Start Quant Atlas Market Observatory Web Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8788)
    args = parser.parse_args()
    print(f"\n  Quant Atlas 市场观测台已启动 -> http://{args.host}:{args.port}\n")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
