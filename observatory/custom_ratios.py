"""On-demand Custom Ratio Synthesizer backed by locally cached CN/HK/US/Macro/Sector/Factor daily CSVs."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from observatory.config import (
    CN_INDICES,
    DATA_DIR,
    US_FACTOR_ETFS,
    US_INDICES,
    US_MACRO_ASSETS,
    US_SECTOR_ETFS,
)
from observatory.metrics_math import compute_ratio_series

CN_CACHE_DIR = DATA_DIR / "cache" / "cn"
YAHOO_CACHE_DIR = DATA_DIR / "cache" / "yahoo"


def _yahoo_cache_path(symbol: str, range_str: str = "5y") -> Path:
    safe = symbol.replace("^", "IDX_").replace("=", "_").replace("-", "_")
    return YAHOO_CACHE_DIR / f"{safe}_{range_str}.csv"


def _asset_catalog() -> Dict[str, Dict[str, Any]]:
    """Build deterministic mapping of `spec_id -> metadata & cache path` across all 55+ tracked assets."""
    catalog: Dict[str, Dict[str, Any]] = {}

    for key, cfg in CN_INDICES.items():
        mkt = "港股" if key.startswith("hk") else "A股"
        catalog[f"cn:{key}"] = {
            "id": f"cn:{key}",
            "name": cfg["name"],
            "market": mkt,
            "group": f"{mkt} · {cfg['group']}",
            "path": CN_CACHE_DIR / f"idx_{key}.csv",
            "alt_path": None,
        }

    for key, cfg in US_INDICES.items():
        catalog[f"us:{key}"] = {
            "id": f"us:{key}",
            "name": f"{cfg['name']} ({key})",
            "market": "美股",
            "group": f"美股 · {cfg['group']}",
            "path": _yahoo_cache_path(cfg["symbol"], "5y"),
            "alt_path": None,
        }

    for item in US_FACTOR_ETFS:
        spec = f"us:{item['key']}"
        if spec not in catalog:
            catalog[spec] = {
                "id": spec,
                "name": item["name"],
                "market": "美股",
                "group": "美股 · Smart Beta因子",
                "path": _yahoo_cache_path(item["symbol"], "5y"),
                "alt_path": None,
            }

    for sec in US_SECTOR_ETFS:
        sym = sec["symbol"]
        catalog[f"sector:{sym}"] = {
            "id": f"sector:{sym}",
            "name": f"美股{sec['name']}板块 ({sym})",
            "market": "美股",
            "group": "美股 · 11大GICS行业",
            "path": _yahoo_cache_path(sym, "2y"),
            "alt_path": _yahoo_cache_path(sym, "5y"),
        }

    for key, cfg in US_MACRO_ASSETS.items():
        catalog[f"macro:{key}"] = {
            "id": f"macro:{key}",
            "name": f"{cfg['name']} ({key})",
            "market": "全球",
            "group": f"宏观与商品 · {cfg['group']}",
            "path": _yahoo_cache_path(cfg["symbol"], "5y"),
            "alt_path": None,
        }

    return catalog


def list_available_assets() -> List[Dict[str, Any]]:
    """Return list of all currently cached assets ready for custom ratio synthesis."""
    catalog = _asset_catalog()
    out: List[Dict[str, Any]] = []
    for spec, info in catalog.items():
        p: Path = info["path"]
        alt: Optional[Path] = info["alt_path"]
        exists = p.exists() or (alt is not None and alt.exists())
        if exists:
            out.append({
                "id": spec,
                "name": info["name"],
                "market": info["market"],
                "group": info["group"],
            })
    return out


def _load_asset_df(spec: str) -> Tuple[Optional[pd.DataFrame], Optional[Dict[str, Any]]]:
    catalog = _asset_catalog()
    info = catalog.get(spec)
    if not info:
        return None, None
    path = info["path"] if info["path"].exists() else info.get("alt_path")
    if path is None or not path.exists():
        return None, info
    try:
        df = pd.read_csv(path)
        if df.empty or "date" not in df.columns or "close" not in df.columns:
            return None, info
        return df, info
    except Exception:
        return None, info


def build_custom_ratio(
    num_spec: str,
    den_spec: str,
    scale: float = 1.0,
) -> Optional[Dict[str, Any]]:
    """Compute a full ratio profile on demand for any two cached assets."""
    if not num_spec or not den_spec or num_spec == den_spec:
        return None
    num_df, num_info = _load_asset_df(num_spec)
    den_df, den_info = _load_asset_df(den_spec)
    if num_df is None or den_df is None or not num_info or not den_info:
        return None

    scale_val = float(scale) if (scale and scale > 0) else 1.0
    scale_suffix = f" × {scale_val:g}" if abs(scale_val - 1.0) > 1e-9 else ""
    markets = {num_info["market"], den_info["market"]}
    market = num_info["market"] if len(markets) == 1 else "全球"

    meta = {
        "id": f"custom__{num_spec.replace(':', '_')}__{den_spec.replace(':', '_')}",
        "name": f"{num_info['name']} / {den_info['name']}{scale_suffix}",
        "en_name": f"Custom Ratio: {num_spec} / {den_spec}",
        "market": market,
        "group": "自定义合成比值",
        "num_label": num_info["name"],
        "den_label": den_info["name"],
        "scale": scale_val,
        "high_meaning": f"分子【{num_info['name']}】相对分母【{den_info['name']}】处于历史强势极值区（警惕拥挤与均值回归）",
        "low_meaning": f"分子【{num_info['name']}】相对分母【{den_info['name']}】处于历史弱势洼地（关注左侧超跌修复与风格切换）",
        "encyclopedia_id": "ratio_div_star50",
    }
    res = compute_ratio_series(num_df, den_df, meta)
    if res:
        res["is_custom"] = True
        res["num_spec"] = num_spec
        res["den_spec"] = den_spec
        res["scale"] = scale_val
    return res
