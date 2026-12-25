# Quant Atlas · 大A + 美股全景指标与因子观测台

一套**本地私有、零鉴权、开箱即用**的中国大A + 美国股市全景观测系统，融合**长线估值择时**、**网红跨资产/风格比值**（含红利/科创50、沪深300/微小盘、QQQ/IWM、RSP/SPY、铜金比、金银比等）、**短线情绪与市场宽度**、**中美量化风格因子追踪**以及**完整中文指标/因子百科全书**。

---

## 核心特性

1. **双市场透明温度计（0~100°）**
   - **中国大A温度计**：透明拆解沪深300股债性价比(ERP)、巴菲特指标、全A破净率、20日新高/新低市场宽度、实时涨跌家数比、涨跌停与封板率 6 大维度。
   - **美国股市温度计**：透明拆解 CNN 恐慌与贪婪指数、CBOE VIX 历史分位、美股 11 大 GICS 板块 MA50 宽度、HYG/IEF 信用风险偏好、标普500 估值/ERP 5 大维度。
   - 点击任意分项即可直达对应指标百科详解，拒绝黑盒打分。
2. **长线估值与宏观择时**
   - **大A**：沪深300 ERP 双轴走势图、巴菲特指标（总市值/GDP）、全A破净率（PB<1）、中国 M1-M2 剪刀差、中债 10Y 与中证红利股息率利差、主流宽基 PE/PB 分位矩阵。
   - **美股与全球**：标普500 ERP / Shiller CAPE、美债 10Y-2Y / 10Y-3M 倒挂利差、中美 10Y 国债利差、美元指数 DXY。
3. **网红比值与风格轮动实验室（14 组比值）**
   - **A股**：`红利 / 科创50`、`红利 / 创业板指`、`沪深300 / 中证2000(微小盘)`、`沪深300 / 中证1000`、`上证50 / 创业板指`
   - **美股**：`纳指100 / 罗素2000 (QQQ/IWM)`、`标普等权 / 市值加权 (RSP/SPY)`、`半导体 / 纳指 (SMH/QQQ)`、`成长 / 价值 (IWF/IWD)`、`高收益债 / 美债 (HYG/IEF)`
   - **全球**：`铜金比 (Copper/Gold)`、`金银比 (Gold/Silver)`、`油金比 (Oil/Gold)`、`美股 / A股强弱 (SPY/ASHR)`
   - 支持 **原始比值 + MA60 + 均值±1σ/±2σ 通道** 与 **Z-Score 标准化偏离度** 双视图切换、6M/1Y/3Y/ALL 缩放、全量比值分位排行。
4. **短线情绪、市场宽度与交易拥挤度**
   - **大A**：全市场实时涨跌家数、涨停/跌停/炸板与封板率、连板天梯与龙头股、20日/60日新高新低市场宽度、大盘拥挤度（前5%成交占比）、沪深两融余额、同花顺 90 行业涨跌/主力净流入/上涨占比热力矩阵。
   - **美股**：CNN 恐慌与贪婪指数及全部 **7 大官方情绪分项**、CBOE VIX & `VIX/VIX3M` 期限结构（倒挂预警）、CBOE SKEW 黑天鹅指数、美股 11 大 GICS 板块 MA20/MA50/MA200 宽度矩阵。
5. **量化多因子与技术面共振**
   - **美股 Smart Beta 因子**：动量(`MTUM`)、价值(`VLUE`)、质量(`QUAL`)、低波(`USMV`)、规模(`SIZE`)、成长(`IWF`)、红利(`SCHD`) 相对 `SPY` 的超额曲线、年化波动、夏普与最大回撤。
   - **A股风格因子**：中证红利、红利低波、上证50、沪深300、中证500、中证1000、国证2000微小盘、创业板指、科创50 相对中证全指的多周期表现与超额曲线。
   - **技术共振扫描**：RSI(14)、MACD 状态、布林 %B、BIAS20 乖离率、均线多空排列与 0~100 综合技术共振分。
6. **内置中文指标 & 量化因子百科 + 每日自动 Markdown 复盘简报**
   - 全站每个指标卡片与图表均配备 `ⓘ 指标详解` 弹窗，展示**计算公式、底层逻辑、偏多/中性/偏空阈值、常见陷阱与数据源**。
   - 离线完整百科文档见 `docs/INDICATORS_GUIDE.md`；每日运行自动归档 JSON 快照（`data/history/`）与 Markdown 简报（`data/reports/`）。

---

## 快速开始（Windows）

### 方式一：双击一键启动（推荐）
- 双击 **`start_dashboard.bat`**：自动启动本地 Web 服务并在浏览器打开 `http://127.0.0.1:8788`。
- 双击 **`run_daily_report.bat`**：命令行静默拉取最新全量数据并生成今日 Markdown 简报。

### 方式二：命令行运行
```powershell
# 1. 创建并激活虚拟环境（首次）
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt

# 2. 拉取全量数据并生成今日简报
.\.venv\Scripts\python run_daily.py

# 3. 启动交互式网页看板
.\.venv\Scripts\python server.py --host 127.0.0.1 --port 8788
```

浏览器访问：`http://127.0.0.1:8788`

> 看板右上角支持：**红涨绿跌 / 绿涨红跌切换**、**深空投研暗色 / 纸媒浅色主题切换**、**在线查看历史日报**、**一键后台刷新实时数据**。

---

## 目录结构

```text
market-observatory/
├── run_daily.py                  # CLI 每日数据统计与 Markdown 日报生成入口
├── server.py                     # FastAPI 后端服务（静态前端 + JSON API + 后台刷新）
├── start_dashboard.bat           # Windows 一键启动网页看板
├── run_daily_report.bat          # Windows 一键生成今日复盘简报
├── requirements.txt              # Python 依赖
├── docs/
│   └── INDICATORS_GUIDE.md       # 完整中文指标与量化因子百科文档
├── observatory/
│   ├── config.py                 # 指数、ETF、比值与因子映射配置
│   ├── encyclopedia.py           # 结构化中文指标与量化因子百科库
│   ├── metrics_math.py           # 分位数、Z-Score、技术指标、夏普/回撤与温度计引擎
│   ├── report_gen.py             # 每日 Markdown 报告与百科文档导出器
│   └── collectors/
│       ├── cn_market.py          # 大A数据源（腾讯直连 + AKShare 乐咕乐股/中证/同花顺/东财数据中心）
│       ├── us_market.py          # 美股与全球数据源（Yahoo Finance v8 + CNN Fear & Greed）
│       └── pipeline.py           # 主调度流水线与极值警报合成
├── web/
│   ├── index.html                # 单页观测台语义化页面
│   ├── styles.css                # 双主题编辑风金融看板样式
│   ├── app.js                    # ECharts 交互图表、比值实验室与百科检索逻辑
│   └── vendor/echarts.min.js     # 本地静态 ECharts 5（不依赖外网 CDN）
└── data/
    ├── latest.json               # 最新全量快照
    ├── history/                  # 每日历史 JSON 归档
    └── reports/                  # 每日自动 Markdown 复盘报告
```

---

## 定时自动更新建议（Windows 任务计划程序）

可在 Windows **任务计划程序** 中创建每日定时任务（例如每个交易日 `15:20` 或次日 `08:30` 运行）：
- 程序：`D:\WorkSpace\market-observatory\.venv\Scripts\python.exe`
- 参数：`run_daily.py --quiet`
- 起始于：`D:\WorkSpace\market-observatory`

---

*免责声明：本项目所有数据与统计指标均来自公开行情接口的机械化计算，仅供量化研究与市场观察参考，不构成任何投资建议。*
