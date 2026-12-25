"""Central configuration for Market Observatory data sources, indices, ratios, and factors."""

from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
HISTORY_DIR = DATA_DIR / "history"
REPORTS_DIR = DATA_DIR / "reports"
WEB_DIR = ROOT_DIR / "web"
LATEST_JSON = DATA_DIR / "latest.json"

for _d in (DATA_DIR, HISTORY_DIR, REPORTS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# A-Share indices & style benchmarks (Eastmoney secid format: market.code)
# market: 1 = SH, 0 = SZ/BJ, 2 = CSI (93xxxx), 100/124 = HK/Global
# ---------------------------------------------------------------------------
CN_INDICES = {
    "sh000001": {"name": "上证指数", "csindex": "000001", "sina_code": "sh000001", "tx_code": "sh000001", "role": "broad", "group": "宽基"},
    "sz399001": {"name": "深证成指", "cni": "399001", "sina_code": "sz399001", "tx_code": "sz399001", "role": "broad", "group": "宽基"},
    "sh000300": {"name": "沪深300", "csindex": "000300", "sina_code": "sh000300", "tx_code": "sh000300", "role": "large", "group": "大盘蓝筹"},
    "sh000016": {"name": "上证50", "csindex": "000016", "sina_code": "sh000016", "tx_code": "sh000016", "role": "mega", "group": "超大盘价值"},
    "sh000905": {"name": "中证500", "csindex": "000905", "sina_code": "sh000905", "tx_code": "sh000905", "role": "mid", "group": "中盘"},
    "sh000852": {"name": "中证1000", "csindex": "000852", "sina_code": "sh000852", "tx_code": "sh000852", "role": "small", "group": "小盘"},
    "csi932000": {"name": "中证2000 (微小盘)", "csindex": "932000", "sina_code": None, "tx_code": "sh563300", "role": "micro", "group": "微小盘"},
    "sz399303": {"name": "国证2000", "cni": "399303", "sina_code": "sz399303", "tx_code": "sz399303", "role": "micro_cni", "group": "中小微盘"},
    "sz399006": {"name": "创业板指", "cni": "399006", "sina_code": "sz399006", "tx_code": "sz399006", "role": "growth", "group": "成长"},
    "sh000688": {"name": "科创50", "csindex": "000688", "sina_code": "sh000688", "tx_code": "sh000688", "role": "star", "group": "硬科技/科创"},
    "sh000922": {"name": "中证红利", "csindex": "000922", "sina_code": None, "tx_code": "sh000922", "role": "dividend", "group": "高股息红利"},
    "csiH30269": {"name": "红利低波", "csindex": "H30269", "sina_code": None, "tx_code": "sh512890", "role": "div_lowvol", "group": "红利低波"},
    "sh000985": {"name": "中证全指", "csindex": "000985", "sina_code": "sh000985", "tx_code": "sh000985", "role": "all_a", "group": "全市场"},
    "hkHSI": {"name": "恒生指数", "yahoo": "^HSI", "tx_code": "hkHSI", "role": "hk_broad", "group": "港股"},
    "hkHSTECH": {"name": "恒生科技", "yahoo": "3033.HK", "tx_code": "hkHSTECH", "role": "hk_tech", "group": "港股科技"},
}

# A-Share style factor benchmarks (relative to CSI All-Share sh000985)
CN_STYLE_FACTORS = [
    {"key": "sh000922", "name": "高股息红利 (中证红利)", "factor": "Dividend", "encyclopedia_id": "factor_dividend"},
    {"key": "csiH30269", "name": "红利低波 (H30269)", "factor": "LowVol+Div", "encyclopedia_id": "factor_lowvol"},
    {"key": "sh000016", "name": "超大盘价值 (上证50)", "factor": "Large Value", "encyclopedia_id": "factor_value"},
    {"key": "sh000300", "name": "大盘核心 (沪深300)", "factor": "Large Core", "encyclopedia_id": "cn_index_valuation"},
    {"key": "sh000905", "name": "中盘均衡 (中证500)", "factor": "Mid Cap", "encyclopedia_id": "factor_size"},
    {"key": "sh000852", "name": "小盘成长 (中证1000)", "factor": "Small Cap", "encyclopedia_id": "factor_size"},
    {"key": "csi932000", "name": "微小盘 (中证2000)", "factor": "Micro Cap", "encyclopedia_id": "ratio_hs300_micro"},
    {"key": "sz399006", "name": "创业板成长 (创业板指)", "factor": "Growth", "encyclopedia_id": "factor_growth"},
    {"key": "sh000688", "name": "硬科技科创 (科创50)", "factor": "Hard Tech", "encyclopedia_id": "ratio_div_star50"},
]

# ---------------------------------------------------------------------------
# US & Global symbols (Yahoo Finance)
# ---------------------------------------------------------------------------
US_INDICES = {
    "SPX": {"symbol": "^GSPC", "name": "标普500", "group": "美股宽基"},
    "NDX": {"symbol": "^NDX", "name": "纳斯达克100", "group": "科技龙头"},
    "DJI": {"symbol": "^DJI", "name": "道琼斯工业", "group": "蓝筹"},
    "RUT": {"symbol": "^RUT", "name": "罗素2000", "group": "美国小盘"},
    "SPY": {"symbol": "SPY", "name": "标普500 ETF (市值加权)", "group": "核心ETF"},
    "RSP": {"symbol": "RSP", "name": "标普500 等权ETF", "group": "市场宽度代理"},
    "QQQ": {"symbol": "QQQ", "name": "纳指100 ETF", "group": "科技ETF"},
    "IWM": {"symbol": "IWM", "name": "罗素2000 ETF", "group": "小盘ETF"},
    "SMH": {"symbol": "SMH", "name": "半导体 ETF", "group": "半导体周期"},
    "IWF": {"symbol": "IWF", "name": "罗素1000 成长ETF", "group": "成长风格"},
    "IWD": {"symbol": "IWD", "name": "罗素1000 价值ETF", "group": "价值风格"},
    "SCHD": {"symbol": "SCHD", "name": "美股红利 ETF", "group": "美股红利"},
    "ASHR": {"symbol": "ASHR", "name": "沪深300 美股ETF", "group": "海外A股映射"},
    "KWEB": {"symbol": "KWEB", "name": "中概互联 ETF", "group": "中概"},
}

US_MACRO_ASSETS = {
    "VIX": {"symbol": "^VIX", "name": "CBOE VIX 恐慌指数", "group": "波动率"},
    "VIX3M": {"symbol": "^VIX3M", "name": "CBOE 3个月波动率", "group": "波动率期限"},
    "SKEW": {"symbol": "^SKEW", "name": "CBOE SKEW 黑天鹅指数", "group": "尾部风险"},
    "US10Y": {"symbol": "^TNX", "name": "10年期美债收益率 (%)", "group": "利率"},
    "US5Y": {"symbol": "^FVX", "name": "5年期美债收益率 (%)", "group": "利率"},
    "US3M": {"symbol": "^IRX", "name": "3个月美债收益率 (%)", "group": "短端利率"},
    "US30Y": {"symbol": "^TYX", "name": "30年期美债收益率 (%)", "group": "超长端利率"},
    "HYG": {"symbol": "HYG", "name": "高收益垃圾债 ETF", "group": "信用风险"},
    "LQD": {"symbol": "LQD", "name": "投资级企业债 ETF", "group": "信用债"},
    "IEF": {"symbol": "IEF", "name": "7-10年美债 ETF", "group": "国债"},
    "TLT": {"symbol": "TLT", "name": "20+年长债 ETF", "group": "长债避险"},
    "GOLD": {"symbol": "GC=F", "name": "COMEX 黄金", "group": "贵金属"},
    "SILVER": {"symbol": "SI=F", "name": "COMEX 白银", "group": "贵金属/工业"},
    "COPPER": {"symbol": "HG=F", "name": "COMEX 铜", "group": "工业金属"},
    "OIL": {"symbol": "CL=F", "name": "WTI 原油", "group": "能源"},
    "DXY": {"symbol": "DX-Y.NYB", "name": "美元指数 DXY", "group": "汇率"},
    "USDCNY": {"symbol": "CNY=X", "name": "美元/人民币", "group": "汇率"},
    "BTC": {"symbol": "BTC-USD", "name": "比特币 BTC", "group": "全球风险偏好"},
}

# US Smart Beta Factor ETFs (benchmarked vs SPY)
US_FACTOR_ETFS = [
    {"key": "MTUM", "symbol": "MTUM", "name": "动量因子 (MTUM)", "factor": "Momentum", "encyclopedia_id": "factor_momentum"},
    {"key": "VLUE", "symbol": "VLUE", "name": "价值因子 (VLUE)", "factor": "Value", "encyclopedia_id": "factor_value"},
    {"key": "QUAL", "symbol": "QUAL", "name": "质量因子 (QUAL)", "factor": "Quality", "encyclopedia_id": "factor_quality"},
    {"key": "USMV", "symbol": "USMV", "name": "低波因子 (USMV)", "factor": "Low Volatility", "encyclopedia_id": "factor_lowvol"},
    {"key": "SIZE", "symbol": "SIZE", "name": "规模因子 (SIZE)", "factor": "Size", "encyclopedia_id": "factor_size"},
    {"key": "IWF", "symbol": "IWF", "name": "成长因子 (IWF)", "factor": "Growth", "encyclopedia_id": "factor_growth"},
    {"key": "SCHD", "symbol": "SCHD", "name": "红利因子 (SCHD)", "factor": "Dividend", "encyclopedia_id": "factor_dividend"},
]

# US 11 GICS Sector ETFs for sector breadth & momentum rotation matrix
US_SECTOR_ETFS = [
    {"symbol": "XLK", "name": "信息技术", "en": "Technology"},
    {"symbol": "XLF", "name": "金融", "en": "Financials"},
    {"symbol": "XLV", "name": "医疗健康", "en": "Health Care"},
    {"symbol": "XLY", "name": "可选消费", "en": "Consumer Disc."},
    {"symbol": "XLP", "name": "必需消费", "en": "Consumer Staples"},
    {"symbol": "XLE", "name": "能源", "en": "Energy"},
    {"symbol": "XLI", "name": "工业", "en": "Industrials"},
    {"symbol": "XLB", "name": "原材料", "en": "Materials"},
    {"symbol": "XLU", "name": "公用事业", "en": "Utilities"},
    {"symbol": "XLRE", "name": "房地产", "en": "Real Estate"},
    {"symbol": "XLC", "name": "通信服务", "en": "Comm. Services"},
]

# Viral & Classic Cross-Asset / Style Ratios
RATIO_DEFINITIONS = [
    {
        "id": "ratio_div_star50",
        "name": "红利 / 科创50 比值",
        "en_name": "CSI Dividend / STAR 50",
        "market": "A股",
        "group": "A股杠铃风格",
        "num_source": "cn", "num_key": "sh000922", "num_label": "中证红利",
        "den_source": "cn", "den_key": "sh000688", "den_label": "科创50",
        "high_meaning": "红利防御极度占优，科创成长偏冷（关注高低切向科创）",
        "low_meaning": "科创成长极度强势，红利防御受冷落（关注回归高股息）",
        "encyclopedia_id": "ratio_div_star50",
    },
    {
        "id": "ratio_div_chinext",
        "name": "红利 / 创业板指 比值",
        "en_name": "CSI Dividend / ChiNext Index",
        "market": "A股",
        "group": "A股杠铃风格",
        "num_source": "cn", "num_key": "sh000922", "num_label": "中证红利",
        "den_source": "cn", "den_key": "sz399006", "den_label": "创业板指",
        "high_meaning": "高股息红利防御极度占优，创业板成长深度超跌（关注成长赛道估值修复与高低切）",
        "low_meaning": "创业板景气成长极度强势，红利股息资产遇冷（关注高股息防御回补）",
        "encyclopedia_id": "ratio_div_chinext",
    },
    {
        "id": "ratio_hs300_micro",
        "name": "沪深300 / 微小盘 (中证2000) 比值",
        "en_name": "CSI 300 / CSI 2000 (Micro-Cap)",
        "market": "A股",
        "group": "A股大小盘风格",
        "num_source": "cn", "num_key": "sh000300", "num_label": "沪深300",
        "den_source": "cn", "den_key": "csi932000", "den_label": "中证2000 (微小盘)",
        "fallback_den_key": "sz399303",
        "high_meaning": "大盘蓝筹强势、微小盘失血（机构主导）",
        "low_meaning": "微小盘与题材极度活跃（游资/量化小盘占优，警惕流动性踩踏）",
        "encyclopedia_id": "ratio_hs300_micro",
    },
    {
        "id": "ratio_hs300_csi1000",
        "name": "沪深300 / 中证1000 (大小盘比值)",
        "en_name": "CSI 300 / CSI 1000",
        "market": "A股",
        "group": "A股大小盘风格",
        "num_source": "cn", "num_key": "sh000300", "num_label": "沪深300",
        "den_source": "cn", "den_key": "sh000852", "den_label": "中证1000",
        "high_meaning": "大盘价值占优，小盘相对低估",
        "low_meaning": "小盘成长占优，大盘权重滞涨",
        "encyclopedia_id": "ratio_size_cn",
    },
    {
        "id": "ratio_sse50_chinext",
        "name": "上证50 / 创业板指 (蓝筹成长比)",
        "en_name": "SSE 50 / ChiNext",
        "market": "A股",
        "group": "A股价值成长",
        "num_source": "cn", "num_key": "sh000016", "num_label": "上证50",
        "den_source": "cn", "den_key": "sz399006", "den_label": "创业板指",
        "high_meaning": "传统权重蓝筹强势，成长赛道承压",
        "low_meaning": "创业板高景气成长强势，权重蓝筹跑输",
        "encyclopedia_id": "ratio_value_growth_cn",
    },
    {
        "id": "ratio_qqq_iwm",
        "name": "纳指100 / 罗素2000 (QQQ / IWM)",
        "en_name": "Nasdaq 100 / Russell 2000",
        "market": "美股",
        "group": "美股风格轮动",
        "num_source": "us", "num_key": "QQQ", "num_label": "纳指100 (QQQ)",
        "den_source": "us", "den_key": "IWM", "den_label": "罗素2000 (IWM)",
        "high_meaning": "科技巨头极度抱团，美国本土小盘股承压",
        "low_meaning": "小盘股补涨、资金从科技巨头向实体周期扩散",
        "encyclopedia_id": "ratio_qqq_iwm",
    },
    {
        "id": "ratio_rsp_spy",
        "name": "标普等权 / 市值加权 (RSP / SPY)",
        "en_name": "S&P 500 Equal-Weight / Cap-Weight",
        "market": "美股",
        "group": "美股市场宽度",
        "num_source": "us", "num_key": "RSP", "num_label": "等权标普 (RSP)",
        "den_source": "us", "den_key": "SPY", "den_label": "市值加权标普 (SPY)",
        "high_meaning": "市场宽度健康，多数成分股普遍走强",
        "low_meaning": "头部科技权重高度集中（市场宽度收窄，警惕抱团瓦解）",
        "encyclopedia_id": "ratio_rsp_spy",
    },
    {
        "id": "ratio_smh_qqq",
        "name": "半导体 / 纳指100 (SMH / QQQ)",
        "en_name": "Semiconductors / Nasdaq 100",
        "market": "美股",
        "group": "AI与硬科技周期",
        "num_source": "us", "num_key": "SMH", "num_label": "半导体 (SMH)",
        "den_source": "us", "den_key": "QQQ", "den_label": "纳指100 (QQQ)",
        "high_meaning": "半导体与算力周期强势领跑科技板块",
        "low_meaning": "半导体周期回落，硬件端跑输软件与综合科技",
        "encyclopedia_id": "ratio_smh_qqq",
    },
    {
        "id": "ratio_iwf_iwd",
        "name": "美股成长 / 价值 (IWF / IWD)",
        "en_name": "Russell 1000 Growth / Value",
        "market": "美股",
        "group": "美股风格轮动",
        "num_source": "us", "num_key": "IWF", "num_label": "罗素成长 (IWF)",
        "den_source": "us", "den_key": "IWD", "den_label": "罗素价值 (IWD)",
        "high_meaning": "成长风格极度强势（低利率或强科技周期）",
        "low_meaning": "价值风格回归（高通胀/利率上行或防御切换）",
        "encyclopedia_id": "ratio_iwf_iwd",
    },
    {
        "id": "ratio_hyg_ief",
        "name": "高收益债 / 美债 (HYG / IEF 信用风向)",
        "en_name": "High Yield Credit / US Treasury",
        "market": "美股",
        "group": "美股信用与流动性",
        "num_source": "us", "num_key": "HYG", "num_label": "高收益垃圾债 (HYG)",
        "den_source": "us", "den_key": "IEF", "den_label": "7-10年美债 (IEF)",
        "high_meaning": "信用利差收窄、企业融资顺畅、风险偏好强劲",
        "low_meaning": "信用利差走阔、违约担忧升温（股市领先风险警报）",
        "encyclopedia_id": "us_credit_spread",
    },
    {
        "id": "ratio_copper_gold",
        "name": "铜金比 (Copper / Gold × 1000)",
        "en_name": "Copper / Gold Ratio",
        "market": "全球",
        "group": "宏观景气晴雨表",
        "num_source": "macro", "num_key": "COPPER", "num_label": "COMEX 铜",
        "den_source": "macro", "den_key": "GOLD", "den_label": "COMEX 黄金",
        "scale": 1000.0,
        "high_meaning": "全球制造业扩张与通胀预期升温，风险偏好强",
        "low_meaning": "避险主导或经济放缓担忧升温（滞胀/衰退预警）",
        "encyclopedia_id": "ratio_copper_gold",
    },
    {
        "id": "ratio_gold_silver",
        "name": "金银比 (Gold / Silver)",
        "en_name": "Gold / Silver Ratio",
        "market": "全球",
        "group": "避险与投机情绪",
        "num_source": "macro", "num_key": "GOLD", "num_label": "COMEX 黄金",
        "den_source": "macro", "den_key": "SILVER", "den_label": "COMEX 白银",
        "high_meaning": "金强银弱，往往对应避险情绪偏重或工业需求疲软（白银相对便宜）",
        "low_meaning": "银强金弱，反映经济活力改善或贵金属投机情绪高涨",
        "encyclopedia_id": "ratio_gold_silver",
    },
    {
        "id": "ratio_oil_gold",
        "name": "油金比 (WTI Crude / Gold × 100)",
        "en_name": "Oil / Gold Ratio",
        "market": "全球",
        "group": "通胀与周期",
        "num_source": "macro", "num_key": "OIL", "num_label": "WTI 原油",
        "den_source": "macro", "den_key": "GOLD", "den_label": "COMEX 黄金",
        "scale": 100.0,
        "high_meaning": "能源与实体需求强劲，或供给冲击推升通胀",
        "low_meaning": "油价相对黄金极低，常出现在全球需求疲弱或黄金货币溢价大涨期",
        "encyclopedia_id": "ratio_oil_gold",
    },
    {
        "id": "ratio_spy_csi300",
        "name": "美股 / A股 相对强弱 (SPY / ASHR)",
        "en_name": "US S&P 500 vs China CSI 300 (USD)",
        "market": "全球",
        "group": "中美资产轮动",
        "num_source": "us", "num_key": "SPY", "num_label": "标普500 (SPY)",
        "den_source": "us", "den_key": "ASHR", "den_label": "沪深300 ETF (ASHR)",
        "high_meaning": "美元口径下美股持续大幅跑赢 A 股，关注均值回归与外资再平衡",
        "low_meaning": "A 股相对美股走强，全球资金向新兴市场/中国资产回流",
        "encyclopedia_id": "ratio_us_cn",
    },
]
