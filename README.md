# Quant Atlas · 大A + 美股全景指标与因子观测台

[![License: MIT](https://img.shields.io/badge/License-MIT-d8a956.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776ab.svg)](requirements.txt)
[![FastAPI](https://img.shields.io/badge/FastAPI-GZip%20%2B%20ETag-009688.svg)](server.py)
[![ECharts 5](https://img.shields.io/badge/Charts-ECharts%205%20(Local)-aa314d.svg)](web/app.js)

一套**本地私有、零鉴权、开箱即用**的中国大A + 美国股市全景观测系统，融合**中美周期共振诊断**、**长线估值择时**、**18 组网红跨资产/风格比值 + 任意全球资产自定义合成器**、**短线情绪与市场宽度**、**中美量化风格因子与 14×14 跨资产相关性矩阵**以及**62 条完整中文指标/因子百科全书**。

![Quant Atlas Dashboard Preview](docs/screenshots/dashboard-overview.png)

---

## 核心特性（v2.0）

1. **中美周期共振诊断 & 双市场透明温度计（0~100°）**
   - **中美周期共振诊断条**：自动计算中美温度差、中美股债性价比差及 60 日大A/美股领跑风格因子，给出宏观赔率与配置姿态研判。
   - **中国大A温度计**：透明拆解沪深300股债性价比(ERP)、巴菲特指标、全A破净率、20日新高/新低市场宽度、实时涨跌家数比、涨跌停与封板率 6 大维度。
   - **美国股市温度计**：透明拆解 CNN 恐慌与贪婪指数、CBOE VIX 历史分位、美股 11 大 GICS 板块 MA50 宽度、HYG/IEF 信用风险偏好、标普500 估值/ERP 5 大维度。
   - 点击任意分项即可直达对应指标百科详解，拒绝黑盒打分。
2. **长线估值与宏观择时**
   - **大A**：沪深300 ERP 双轴走势图、巴菲特指标（总市值/GDP）、全A破净率（PB<1）、全A 7年 PE-TTM 曲线、中国 M1-M2 剪刀差、中债 10Y 与中证红利股息率利差、**10 大主流指数 PE/PB 分位与全量官方股息率可排序矩阵表**（支持一键 CSV 导出）。
   - **美股与全球**：标普500 ERP、美债 10Y-2Y / 10Y-3M 倒挂利差、中美 10Y 国债利差、美元指数 DXY。
3. **网红比值与跨资产轮动实验室（18 组内置 + 63 资产自定义合成器）**
   - **A股**：`红利 / 科创50`、`红利 / 创业板指`、`红利低波 / 微小盘 (H30269/中证2000)`、`沪深300 / 中证2000`、`沪深300 / 中证1000`、`上证50 / 创业板指`
   - **美股**：`纳指100 / 罗素2000 (QQQ/IWM)`、`标普等权 / 市值加权 (RSP/SPY)`、`半导体 / 纳指 (SMH/QQQ)`、`成长 / 价值 (IWF/IWD)`、`高收益债 / 美债 (HYG/IEF)`
   - **全球**：`铜金比`、`金银比`、`油金比`、`美股 / A股 (SPY/ASHR)`、`恒生科技 / 纳指100`、`纳指100 / 黄金`、`沪深300 / 黄金`
   - **自定义比值合成器**：支持从本地 63 个已采集全球资产（A股宽基/风格、港股、美股ETF、11大GICS行业、美债、大宗商品、汇率、BTC）中**任意挑选分子/分母**实时合成比值并收藏到浏览器自选列表。
   - 支持 **原始比值 + MA60 + 均值±1σ/±2σ 通道**、**Z-Score / 对数 Z-Score**、**对数纵轴切换**、**6M/1Y/3Y/ALL 缩放**、**高清 PNG 导出**与 **CSV 导出**。
4. **短线情绪、市场宽度与杠杆风控**
   - **大A**：全市场实时涨跌家数、涨停/跌停/炸板与封板率、连板天梯与龙头股、20日/60日新高新低宽度与风格成交占比、官方实时**大盘成交拥挤度**、中证金融官方日频**融资余额与全市场平均维持担保比例**、同花顺 90 行业板块热力（支持实时搜索过滤、多维排序与 CSV 导出）。
   - **美股**：CNN 恐慌与贪婪指数及全部 **7 大官方情绪分项**、CBOE VIX & `VIX/VIX3M` 期限结构、CBOE SKEW 黑天鹅指数、美股 11 大 GICS 板块 MA20/MA50/MA200 宽度矩阵。
5. **量化多因子、14×14 跨资产相关性矩阵与技术共振**
   - **美股 Smart Beta（7 因子） & 大A风格（9 因子）**：近 1 年相对基准超额曲线、收益 vs 波动率象限散点图，以及包含 **夏普、索提诺（Sortino）、卡玛（Calmar）、信息比率（IR）、最大回撤** 的全量可排序绩效表。
   - **全球 14×14 跨资产相关性矩阵**：支持 `近60日` 与 `近250日` 切换，自动提炼最强共振资产对与最佳对冲资产对。
   - **技术共振扫描**：20 只中美港宽基指数的 RSI(14)、MACD 状态、布林 %B、BIAS20 乖离率、均线排列与 0~100 综合共振分（全列支持排序与 CSV 导出）。
6. **全局命令面板（`Ctrl+K` / `/`）、62 条中文百科与高性能架构**
   - 并发采集引擎（中美并行 + 限流线程池，热缓存全量更新仅 ~8 秒；`--force` 与前端刷新强制跳过 TTL 拉取最新行情）。
   - 原子化紧凑 JSON 快照 + FastAPI `GZip` 压缩与 `ETag 304` 内存缓存（传输体积由 3.3 MB 降至 ~337 KB）。
   - URL Hash 深度链接（如 `#ratios/ratio_div_chinext`）、历史快照回溯切换、明暗主题与红涨绿跌/绿涨红跌全图表联动、离线完整百科 `docs/INDICATORS_GUIDE.md` 与每日自动 Markdown 复盘简报。

---

## 快速开始（Windows）

### 方式一：双击一键启动（推荐）
- 双击 **`start_dashboard.bat`**：启动本地 Web 服务，待端口就绪后自动在浏览器打开 `http://127.0.0.1:8788`。
- 双击 **`run_daily_report.bat`**：命令行拉取最新全量数据并生成今日 Markdown 简报。

### 方式二：命令行运行
```powershell
# 1. 创建并激活虚拟环境（首次）
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt

# 2. 拉取全量数据并生成今日简报（加 --force 强制跳过本地 TTL 缓存）
.\.venv\Scripts\python run_daily.py
.\.venv\Scripts\python run_daily.py --force

# 3. 启动交互式网页看板（--open 就绪后自动打开浏览器）
.\.venv\Scripts\python server.py --host 127.0.0.1 --port 8788 --open

# 4. 运行自动化验证测试（百科引用、数学引擎、实盘新鲜度、自定义合成器、FastAPI/GZip/CSV）
.\.venv\Scripts\python tests\test_observatory.py
```

---

## 核心 API 端点

| 端点 | 说明 |
| :--- | :--- |
| `GET /api/data` | 最新全量观测快照（支持 `GZip` 与 `ETag` 304 协商缓存） |
| `GET /api/encyclopedia` | 62 条中文指标与量化因子百科库 |
| `GET /api/assets` | 全部本地已缓存的 60+ 全球资产目录 |
| `GET /api/custom-ratio?num=cn:sh000922&den=us:QQQ&scale=1` | 实时合成任意两项全球资产比值与统计通道 |
| `GET /api/export/{dataset}.csv` | 导出 UTF-8 BOM CSV（支持 `ratios` / `factors` / `technicals` / `valuation` / `industries`） |
| `GET /api/history` / `GET /api/history/{date}` | 历史每日 JSON 快照列表与回溯读取 |
| `GET /api/reports` / `GET /api/reports/{file}` | 每日自动 Markdown 复盘简报读取 |
| `POST /api/refresh?force=true` / `GET /api/refresh/status` | 触发并发实时数据刷新与进度轮询 |

---

## 目录结构

```text
market-observatory/
├── run_daily.py                  # CLI 每日数据统计与 Markdown 日报生成入口（支持 --force / --quiet）
├── server.py                     # FastAPI v2.0 后端服务（GZip/ETag + 自定义比值 + CSV导出 + 并发刷新）
├── start_dashboard.bat           # Windows 一键启动网页看板
├── run_daily_report.bat          # Windows 一键生成今日复盘简报
├── requirements.txt              # Python 依赖
├── docs/
│   └── INDICATORS_GUIDE.md       # 62 条完整中文指标与量化因子百科文档
├── observatory/
│   ├── config.py                 # 指数、ETF、18组比值、因子与相关性资产映射配置
│   ├── custom_ratios.py          # 60+ 全球资产任意比值即时合成引擎
│   ├── encyclopedia.py           # 结构化中文指标与量化因子百科库（62 条）
│   ├── metrics_math.py           # 分位数、Z-Score、Sortino/Calmar/IR、相关性矩阵、周期诊断与温度计引擎
│   ├── report_gen.py             # 每日 Markdown 报告与百科文档导出器
│   └── collectors/
│       ├── cn_market.py          # 并发大A采集（中证/国证/中证金融两融担保比/乐咕乐股/同花顺/腾讯）
│       ├── us_market.py          # 并发美股与全球采集（Yahoo Finance v8 + CNN Fear & Greed）
│       └── pipeline.py           # 中美并行调度流水线与原子化快照持久化
├── tests/
│   └── test_observatory.py       # 全套自动化验证（数学/百科/新鲜度/合成器/API/GZip/CSV）
├── web/
│   ├── index.html                # 单页观测台语义化页面（含全局命令面板与现代可排序表格）
│   ├── styles.css                # 双主题编辑风金融看板样式（含暗色滚动条与减弱动画适配）
│   ├── app.js                    # 懒加载 ECharts 引擎、比值合成器、相关性热力图与 Hash 路由
│   └── vendor/echarts.min.js     # 本地静态 ECharts 5（不依赖外网 CDN）
└── data/
    ├── latest.json               # 最新紧凑 JSON 快照
    ├── history/                  # 每日历史 JSON 归档
    └── reports/                  # 每日自动 Markdown 复盘报告
```

---

## 定时自动更新建议（Windows 任务计划程序）

可在 Windows **任务计划程序** 中创建每日定时任务（例如每个交易日 `15:20` 或次日 `08:30` 运行）：
- 程序：`<项目路径>\.venv\Scripts\python.exe`
- 参数：`run_daily.py --quiet --force`
- 起始于：`<项目路径>`

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源，欢迎提 Issue、PR 或扩展新的跨资产比值与量化因子。

*免责声明：本项目所有数据与统计指标均来自公开行情接口的机械化计算，仅供量化研究与市场观察参考，不构成任何投资建议。*
