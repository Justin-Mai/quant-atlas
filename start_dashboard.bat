@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo   Quant Atlas · 大A + 美股全景指标与因子观测台
echo ============================================================
if not exist ".venv\Scripts\python.exe" (
    echo [错误] 未找到虚拟环境 .venv，请先运行:
    echo   python -m venv .venv ^&^& .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)
if not exist "data\latest.json" (
    echo [首次启动] 正在拉取最新大A与美股实时数据...
    ".venv\Scripts\python.exe" run_daily.py
)
echo [启动服务] 打开 http://127.0.0.1:8788 ...
start "" http://127.0.0.1:8788
".venv\Scripts\python.exe" server.py --host 127.0.0.1 --port 8788
pause
