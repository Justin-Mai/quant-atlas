"""Markdown daily report generator & static Indicator Encyclopedia doc exporter."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from observatory.encyclopedia import ENCYCLOPEDIA


def _fmt(val: Any, suffix: str = "", digits: int = 2) -> str:
    if val is None:
        return "—"
    try:
        return f"{float(val):.{digits}f}{suffix}"
    except (TypeError, ValueError):
        return str(val)


def _fmt_pct_signed(val: Any) -> str:
    if val is None:
        return "—"
    try:
        f = float(val)
        return f"{f:+.2f}%"
    except (TypeError, ValueError):
        return str(val)


def generate_daily_markdown(payload: Dict[str, Any], out_path: Path) -> str:
    """Generate a rich daily Chinese Markdown market briefing from pipeline payload."""
    meta = payload.get("meta", {})
    temps = payload.get("temperatures", {})
    cn_t = temps.get("cn", {})
    us_t = temps.get("us", {})
    cn = payload.get("cn", {})
    us = payload.get("us", {})
    ratios: List[Dict[str, Any]] = payload.get("ratios", [])
    alerts: List[Dict[str, Any]] = payload.get("alerts", [])

    lines: List[str] = [
        f"# Quant Atlas · 大A + 美股全景指标每日观测报告 ({meta.get('date', '')})",
        "",
        f"> 生成时间：`{meta.get('generated_at', '')}` ｜ 成功数据源：`{meta.get('ok_sources', 0)}/{meta.get('total_sources', 0)}` ｜ 耗时：`{meta.get('duration_sec', '—')}s`",
        "",
        "## 一、双市场综合温度计与跨市场诊断",
        "",
        "| 市场 | 综合温度 (0~100°) | 状态评级 | 核心解读 |",
        "| :--- | :---: | :--- | :--- |",
        f"| **中国大A** | **{cn_t.get('score', '—')}°** | {cn_t.get('grade', '—')} | {cn_t.get('summary', '')} |",
        f"| **美国股市** | **{us_t.get('score', '—')}°** | {us_t.get('grade', '—')} | {us_t.get('summary', '')} |",
        "",
    ]
    regime = payload.get("regime") or {}
    if regime.get("headline"):
        lines.extend([
            f"- **中美共振结论**：**{regime['headline']}** — {regime.get('stance', '')}",
            "",
        ])

    if alerts:
        lines.extend([
            "## 二、今日极值与异动雷达",
            "",
            "| 市场 | 指标 / 比值 | 当前读数 | 历史位置 / 状态 | 观察含义 |",
            "| :--- | :--- | :---: | :---: | :--- |",
        ])
        for a in alerts[:12]:
            lines.append(
                f"| {a.get('market', '')} | **{a.get('name', '')}** | `{a.get('value_text', '')}` | {a.get('badge', '')} | {a.get('note', '')} |"
            )
        lines.append("")

    # Long-term Valuation & Macro
    cn_val = cn.get("valuation", {})
    us_mac = us.get("macro", {})
    lines.extend([
        "## 三、长线估值与宏观择时",
        "",
        "### 3.1 中国大A核心宏观/估值读数",
        "",
        "| 指标 | 最新值 | 历史分位 | 数据日期 |",
        "| :--- | :---: | :---: | :---: |",
    ])
    for key, label, suf in [
        ("erp", "沪深300 股债性价比 (ERP)", "%"),
        ("buffett", "A股巴菲特指标 (总市值/GDP)", "%"),
        ("below_net", "全A破净率 (PB<1)", "%"),
        ("congestion", "大盘拥挤度", "%"),
        ("cn10y", "中国10年期国债收益率", "%"),
        ("m1_m2", "中国 M1-M2 剪刀差", "%"),
    ]:
        obj = cn_val.get(key) or {}
        lines.append(
            f"| {label} | **{_fmt(obj.get('latest'), suf)}** | {_fmt(obj.get('percentile'), '%', 1)} | {obj.get('date', '—')} |"
        )
    lines.append("")

    # US Macro
    lines.extend([
        "### 3.2 美股与全球宏观读数",
        "",
        "| 指标 | 最新值 | 历史分位 / 变化 | 数据日期 |",
        "| :--- | :---: | :---: | :---: |",
    ])
    for key, label, suf in [
        ("us_erp", "标普500 股债性价比 (ERP估算)", "%"),
        ("us10y", "10年期美债收益率", "%"),
        ("spread_10y_3m", "美债 10Y - 3M 利差", "%"),
        ("cn_us_10y", "中美 10Y 国债利差", "%"),
        ("dxy", "美元指数 DXY", ""),
        ("vix", "CBOE VIX 恐慌指数", ""),
        ("vix_term", "VIX / VIX3M 期限结构", "x"),
        ("skew", "CBOE SKEW 黑天鹅指数", ""),
    ]:
        obj = us_mac.get(key) or {}
        pct_str = _fmt(obj.get("percentile"), "%", 1) if obj.get("percentile") is not None else _fmt_pct_signed(obj.get("chg_20d"))
        lines.append(
            f"| {label} | **{_fmt(obj.get('latest'), suf)}** | {pct_str} | {obj.get('date', '—')} |"
        )
    lines.append("")

    # Viral Ratios
    if ratios:
        lines.extend([
            "## 四、网红跨资产与风格比值（含红利/科创、大小盘、铜金比等）",
            "",
            "| 市场 | 比值指标 | 最新值 | 20日变化 | 60日变化 | 历史分位 | Z-Score | 当前区间 |",
            "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |",
        ])
        for r in ratios:
            lines.append(
                f"| {r['market']} | **{r['name']}** | `{_fmt(r['latest'], '', 4)}` | "
                f"{_fmt_pct_signed(r['chg_20d'])} | {_fmt_pct_signed(r['chg_60d'])} | "
                f"**{_fmt(r['percentile_all'], '%', 1)}** | {_fmt(r['zscore'], 'σ', 2)} | {r['regime']} |"
            )
        lines.append("")

    # Short-term Sentiment
    cn_sent = cn.get("sentiment", {})
    fg = us.get("fear_greed", {})
    mg = cn_val.get("margin") or {}
    lines.extend([
        "## 五、短线情绪与市场宽度",
        "",
        f"- **大A涨跌停情绪 ({cn_sent.get('date', '—')})**：涨停 `{cn_sent.get('zt_count', '—')}` 家 ｜ 跌停 `{cn_sent.get('dt_count', '—')}` 家 ｜ 炸板 `{cn_sent.get('zb_count', '—')}` 家 ｜ 封板率 `{_fmt(cn_sent.get('seal_rate'), '%', 1)}` ｜ 最高连板 `{cn_sent.get('max_lb', '—')}` 板",
        f"- **大A两融杠杆 ({mg.get('date', '—')})**：融资余额 `{_fmt(mg.get('latest'), ' 亿', 1)}`（5日 `{_fmt(mg.get('chg_5d_yi'), ' 亿', 1)}`）｜ 平均维持担保比例 `{_fmt(mg.get('collateral_ratio'), '%', 1)}`",
        f"- **大A市场宽度 ({(cn_val.get('high_low') or {}).get('date', '—')})**：创20日新高 `{(cn_val.get('high_low') or {}).get('high20', '—')}` 家 vs 新低 `{(cn_val.get('high_low') or {}).get('low20', '—')}` 家；创60日新高 `{(cn_val.get('high_low') or {}).get('high60', '—')}` 家 vs 新低 `{(cn_val.get('high_low') or {}).get('low60', '—')}` 家",
        f"- **CNN 美股恐慌与贪婪指数 ({fg.get('date', '—')})**：**{_fmt(fg.get('score'), '', 1)}** ({fg.get('rating_cn', fg.get('rating', '—'))}) ｜ 前日 `{_fmt(fg.get('previous_close'), '', 1)}` ｜ 1周前 `{_fmt(fg.get('previous_1_week'), '', 1)}` ｜ 1月前 `{_fmt(fg.get('previous_1_month'), '', 1)}`",
        "",
    ])

    # Quant Factors
    us_factors = payload.get("factors", {}).get("us", [])
    cn_factors = payload.get("factors", {}).get("cn", [])
    if cn_factors or us_factors:
        lines.extend([
            "## 六、量化风格因子多周期表现",
            "",
            "| 市场 | 风格/因子 | 20日收益 | 60日收益 | 1年收益 | 1年超额 | 夏普 | 索提诺 | 卡玛 | 最大回撤 |",
            "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
        ])
        for row in cn_factors + us_factors:
            lines.append(
                f"| {row['market']} | **{row['name']}** | {_fmt_pct_signed(row['ret_20d'])} | "
                f"{_fmt_pct_signed(row['ret_60d'])} | {_fmt_pct_signed(row['ret_250d'])} | "
                f"{_fmt_pct_signed(row['excess_250d'])} | {_fmt(row['sharpe_1y'])} | "
                f"{_fmt(row.get('sortino_1y'))} | {_fmt(row.get('calmar_1y'))} | {_fmt(row['max_dd_1y'], '%')} |"
            )
        lines.append("")

    lines.extend([
        "---",
        "*免责声明：本报告基于公开市场数据机械计算与统计，仅供研究参考，不构成任何投资建议。*",
    ])

    text = "\n".join(lines)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding="utf-8")
    return text


def export_encyclopedia_markdown(out_path: Path) -> str:
    """Export the full Indicator & Factor Encyclopedia to docs/INDICATORS_GUIDE.md."""
    lines = [
        "# Quant Atlas · 大A与美股观察指标及量化因子百科全书",
        "",
        f"> 共收录 **{len(ENCYCLOPEDIA)}** 个核心市场观察指标、网红跨资产比值、短线情绪宽度指标与经典量化因子。",
        "> 每个条目均包含：计算公式、底层逻辑、多空/极值参考阈值、常见陷阱与数据来源。",
        "",
    ]

    categories: List[str] = []
    for item in ENCYCLOPEDIA:
        c = str(item["category"])
        if c not in categories:
            categories.append(c)

    for idx, cat in enumerate(categories, 1):
        lines.append(f"## {idx}. {cat}")
        lines.append("")
        for item in [x for x in ENCYCLOPEDIA if x["category"] == cat]:
            sig = item.get("signals", {})
            lines.extend([
                f"### {item['name']}（`{item['market']}` · `{item['horizon']}`）",
                f"- **英文名**：{item['en_name']}",
                f"- **一句话精要**：{item['summary']}",
                f"- **计算公式**：`{item['formula']}`",
                f"- **底层逻辑**：{item['interpretation']}",
                f"- **偏多 / 机会信号**：{sig.get('bullish', '')}",
                f"- **中性区间**：{sig.get('neutral', '')}",
                f"- **偏空 / 风险预警**：{sig.get('bearish', '')}",
                f"- **常见陷阱与局限**：{item['pitfalls']}",
                f"- **数据源**：{item['data_source']}",
                "",
            ])

    text = "\n".join(lines)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding="utf-8")
    return text
