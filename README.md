# 胡诌复合选股

简体中文 | [English](README_EN.md)

> **⚠️ 免责声明（使用前务必阅读）**
>
> - 本项目**仅供个人学习、技术研究与娱乐演示**，**不构成任何投资建议、推荐、邀约或买卖依据**。
> - 程序输出的是**技术形态筛选结果**，不是买入或卖出信号。股市有风险，任何投资决策请自行独立判断，必要时咨询具备资质的专业人士。
> - 作者与贡献者**不保证数据的准确性、完整性、及时性或适用性**，对任何人因使用或无法使用本项目产生的任何直接或间接损失**不承担任何责任**。
> - 本项目使用的行情数据来自第三方服务，**数据版权归原提供方所有**。本项目不内置、不分发、不转售、不公开披露任何行情数据；使用者须自行遵守对应数据提供方的使用条款。
> - 请勿将本项目输出用于任何违法违规用途，亦请勿将缓存数据或结果文件对外分发。

一个在本机运行的 A 股形态筛选工具。它把 [EXPMA 回踩](../expma-pullback-screener) 和 [单阳不破](../single-yang-unbroken-screener) 放在同一次扫描里：股票列表和前复权日 K **只拉一次**，两套规则各自判定、各自出结果，**不合并成交集**。

可以用桌面快捷方式、本机网页或命令行启动。页面只监听 `127.0.0.1`，不部署到远端服务器。

## 一、策略思路

两套规则与原来的两个项目保持一致，入选条件没有改写。页面上能改的参数，默认值也与原项目相同。

### 1. 前置过滤（共用）

| 条件 | 默认值 | 说明 |
|------|--------|------|
| 板块 | 排除科创板、北交所 | 代码前缀过滤 |
| 风险股 | 排除 ST / *ST / 退市 | 按名称与数据源 ST 标记过滤 |
| 总市值 | < 300 亿元 | BaoStock / AKShare 在拉 K 线前执行 |
| 当前股价 | < 50 元 | 拉 K 线前执行 |

市值与股价可用页面上的「市值上限（亿）」「股价上限（元）」调整，或在命令行用 `--max-mktcap`（单位：万元）和 `--max-price`。网页备用源的市值字段单位不稳定，因此网页源只做板块、ST 和股价过滤。

### 2. EXPMA 回踩

寻找「带涨停的上涨之后正在回调，且回调期间收盘没有跌破对应均线」的个股。

1. 最近 150 个交易日里的最高价作为阶段高点。
2. 高点向前 60 日内的最低价作为起涨点，阶段涨幅默认 ≥ 20%。
3. 上涨段至少 1 次涨停（主板 9.8%，创业板 19.8%）。
4. 高点到最新交易日默认不超过 10 个交易日；11–12 日保留为「备选(回调超10日)」，超过 12 日排除。
5. 两组并列，满足任一组即入选：
   - **EMA2**：最新收盘在 EMA2 上方 0～+2%，且回调期间收盘不破 EMA2。
   - **EMA1**：最新收盘贴近 EMA1（约 0～+1%），且回调期间收盘不破 EMA1。
   - 同时满足记为 `EMA1+EMA2`。
6. EMA1 = 12 日，EMA2 = 50 日。综合评分默认 ≥ 60，低于门槛的结果不输出。

### 3. 单阳不破

寻找「放量长阳立桩 → 缩量横盘不破 → 放量过顶」的 N 字结构。默认同时输出两类，用「运行模式」区分：

- **过顶确认**：放量阳线收盘站上首阳高点和横盘箱体上沿，突破幅度 ≤ 5%，且突破发生在最近 1 个交易日内。
- **潜伏待突破**：仍在缩量横盘，尚未过首阳高点。

硬条件还包括：横盘期不越过首阳收盘价和最高价、最近 1 个交易日收盘站上 MA20、综合评分默认 ≥ 60。评分低于门槛的结果不输出。

## 二、数据源与合规说明

- **主数据源：BaoStock（证券宝）**。免费、免注册，走服务端协议，不受财经网站 WAF 风控影响。K 线为前复权日线。
- **备用数据源：AKShare**。BaoStock 不可用时切换。列表与市值来自东财快照，K 线为前复权日线。
- **网页备用源**：新浪 / 东财列表加东财 / 腾讯 K 线，只在前两个源都不可用时使用，容易被风控。
- **请求间隔**：每次真实请求前强制休息，默认 **0.3 秒**。可在页面或 `--interval` 里调大。不要设为 0。
- **更新节奏**：BaoStock 日线为 T+1，交易日约 17:30 后入库。盘中运行时，最新交易日通常是上一交易日。
- **缓存**：K 线在 `output/.cache/`。新鲜度按「缓存最后一根 K 线日期」对比最新交易日；同一交易日再次运行会跳过已新鲜的股票。这些缓存已被 `.gitignore` 排除。
- **数据合规**：行情数据归各提供方所有。本仓库不随代码分发任何行情数据。请勿转售、分发或公开缓存与结果文件。

## 三、安装

需要 Python 3.10 及以上（开发验证环境为 Python 3.13）。

Windows 下双击 `启动选股.bat` 会在项目目录创建 `.venv`，并安装下面的依赖。这个环境只留在本机，不会提交到仓库。

也可以手动准备：

```bash
git clone https://github.com/Larry-Lau-Official/huzhou-composite-stock-screener.git
cd huzhou-composite-stock-screener
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

macOS / Linux 把最后一行换成 `.venv/bin/python -m pip install -r requirements.txt`。

`requirements.txt` 声明 `baostock==0.9.4`、`openpyxl==3.1.5` 与 `akshare>=1.14.0`。pandas / numpy 由 pip 一并安装。只用 BaoStock 时也可以不装 AKShare，但那样就不能切换到 AKShare 源。页面默认使用 BaoStock。

## 四、使用

### 1. 快捷方式（推荐）

Windows 下双击下面任一入口：

- 桌面快捷方式 **胡诌复合选股**（若已创建）
- 仓库根目录的 `启动选股.bat`

脚本会先确认项目里的 `.venv` 已安装依赖，再启动本机页面并尝试打开浏览器。黑色命令行窗口要留着；关掉它，服务就停了。第一次双击如果要下载依赖，会多等几分钟。

### 2. 本机页面

在仓库根目录执行。请用项目虚拟环境里的解释器，不要用系统里另一个没装依赖的 Python：

```bash
.venv\Scripts\python app.py
```

浏览器打开 `http://127.0.0.1:8765/`。服务只绑定本机，同一台电脑上的浏览器可以访问，局域网其他设备不能访问。

```bash
.venv\Scripts\python app.py --port 8765     # 换端口；若 8765 被占用，会自动尝试后面的端口
.venv\Scripts\python app.py --no-browser    # 不自动打开浏览器
```

页面上的默认值与原技能一致：BaoStock、请求间隔 0.3 秒、全市场（N = 0）、市值 300 亿、股价 50 元；EXPMA 容差 2% / 1%、回调 10 日、阶段涨幅 20%、至少 1 次涨停；单阳不破为「过顶确认 + 潜伏」、首阳实体 5%、量比 1.5。两套策略的评分下限都是 60。两套结果左右分开显示。

首次全市场大约 20–40 分钟，视网络而定。同一交易日再次运行走缓存，通常只要几秒到几十秒。点「停止」会结束本轮扫描，已经写入缓存的 K 线会保留。

> **Excel / WPS 请下载 `.xlsx`**。代码列按文本保存，`002187` 这类前导 0 不会丢。用表格软件打开 CSV 后再保存，前导 0 可能被吃掉。

### 3. 命令行

不打开页面时，在仓库根目录执行。下面的 `python` 都换成 `.venv\Scripts\python`（macOS / Linux 为 `.venv/bin/python`）：

```bash
.venv\Scripts\python screen.py
```

一次取数，两套规则一起算。结果写到 `output/`：

- `expma_screen_<时间戳>.csv` / `.json` / `.xlsx`
- `single_yang_<时间戳>.csv` / `.json` / `.xlsx`
- `composite_<时间戳>.json`（两份结果放在同一个 JSON 里，仍然分属两个列表）

```bash
python screen.py --limit 100                 # 只扫前 100 只
python screen.py --offline                   # 只用本地缓存，不联网
python screen.py --no-cache                  # 忽略缓存并重拉
python screen.py --source akshare            # 改用 AKShare
python screen.py --source web                # 网页源，最后手段
python screen.py --interval 1                # 请求间隔改为 1 秒
python screen.py --no-yang                   # 只跑 EXPMA
python screen.py --no-expma                  # 只跑单阳不破
python screen.py --ema2-tol 0.025            # EMA2 正偏离上限放到 +2.5%
python screen.py --expma-min-rise 30         # EXPMA 阶段涨幅至少 30%
python screen.py --min-limit-ups 2           # 上涨段至少 2 次涨停
python screen.py --stage watch               # 单阳不破只看潜伏
python screen.py --stage confirm             # 单阳不破只看过顶确认
python screen.py --min-score 70              # EXPMA 与单阳评分下限改为 70
python screen.py --max-mktcap 2000000        # 市值上限改为 200 亿（单位：万元）
python screen.py --max-price 30              # 股价上限改为 30 元
python screen.py --help                      # 查看全部参数
```

### 4. 离线模式

页面勾选「只用本地缓存」，或命令行加 `--offline`。程序不发网络请求，只读 `output/.cache/` 里已经有的列表和 K 线。第一次使用前需要先联网跑过一轮。

## 五、结果字段

原始列名是中文。两套结果字段不同，请分开看。

EXPMA 主要列：代码、名称、最新价、总市值(亿)、状态、命中组、回踩偏离%、阶段涨幅%、涨停次数、回调交易日、评分。`命中` 是主要结果，`备选(回调超10日)` 是回调 11–12 日的边缘情况。

单阳不破主要列：代码、名称、最新价、状态、运行模式、形态分级、首阳日、横盘根数、横盘缩量比、突破幅度%、防守位(首阳低点)、评分。`过顶确认` 与 `潜伏待突破` 是两种运行模式，不是同一只股票的合并结论。

评分用于排序，也是两套策略的输出门槛，**不代表投资价值**。

## 六、目录结构

```text
.
├── README.md                # 本说明（简体中文）
├── README_EN.md             # 英文说明
├── LICENSE                  # MIT 许可与第三方声明
├── requirements.txt         # Python 依赖
├── 启动选股.bat             # Windows 双击启动
├── app.py                   # 本机页面入口
├── screen.py                # 命令行入口
├── strategies/
│   ├── expma.py             # EXPMA 回踩判定
│   └── single_yang.py       # 单阳不破判定
├── scripts/
│   ├── engine.py            # 一次取数、两套规则分别计算
│   ├── baostock_source.py   # BaoStock 数据源
│   ├── akshare_source.py    # AKShare 备用源
│   ├── web_source.py        # 网页备用源
│   ├── export_results.py    # CSV / JSON / XLSX
│   └── rate_limit.py        # 请求节流
├── web/                     # 本机页面
└── output/                  # 结果与缓存（缓存和结果文件不入库）
```

## 七、许可与再次声明

本项目代码采用 [MIT License](LICENSE)。判定逻辑来自本目录旁边的两个原项目，版权声明见 LICENSE。第三方依赖（BaoStock、AKShare、openpyxl、pandas、numpy 等）各有其自身许可，随 pip 安装。

> **最终提醒**：本项目是技术形态学习工具，不是投资顾问产品。任何依据其输出进行的交易行为，风险由使用者自行承担。请勿将行情缓存、结果文件或第三方数据对外分发、转售或泄露。

---

*最后重申：仅供娱乐与学习，不构成投资建议。*
