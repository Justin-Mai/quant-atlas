"""CLI entry point: fetch all A-share + US indicators, ratios & factors, save JSON and daily Markdown report."""

from __future__ import annotations

import argparse
import sys

sys.stdout.reconfigure(encoding="utf-8")

from observatory.collectors.pipeline import run_pipeline


def main() -> None:
    parser = argparse.ArgumentParser(description="Quant Atlas · 每日大A+美股全景指标统计与复盘脚本")
    parser.add_argument("--quiet", action="store_true", help="减少控制台进度输出")
    parser.add_argument("--force", action="store_true", help="忽略本地缓存 TTL，强制拉取最新实时行情")
    args = parser.parse_args()

    def on_progress(stage: str, pct: int) -> None:
        if not args.quiet:
            print(f"  [{pct:>3}%] {stage}", flush=True)

    print("=" * 64)
    print("  Quant Atlas · 大A + 美股全景指标与因子观测台 (Daily Pipeline)")
    print("=" * 64)
    result = run_pipeline(progress_cb=on_progress, force=args.force)
    meta = result.get("meta", {})
    cn_t = result.get("temperatures", {}).get("cn", {})
    us_t = result.get("temperatures", {}).get("us", {})
    print("-" * 64)
    print(f"  更新时间 : {meta.get('generated_at')}")
    print(f"  大A温度计: {cn_t.get('score')}° ({cn_t.get('grade')})")
    print(f"  美股温度计: {us_t.get('score')}° ({us_t.get('grade')})")
    print(f"  核心比值 : {len(result.get('ratios', []))} 组")
    print(f"  成功指标 : {meta.get('ok_sources')}/{meta.get('total_sources')} 数据源")
    print(f"  数据快照 : {meta.get('latest_json')}")
    print(f"  每日简报 : {meta.get('report_path')}")
    print("=" * 64)


if __name__ == "__main__":
    main()
