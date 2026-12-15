# HuZhou Composite Screener (胡诌复合选股)

[简体中文](README.md) | English

> ## Disclaimer — read before use
>
> - This project is **for personal learning, technical research and entertainment only**. It is **not investment advice, a recommendation, a solicitation, or a basis for any buy/sell decision**.
> - The program outputs **technical pattern screening results**, not buy or sell signals. The stock market involves risk; make your own independent judgment and consult a qualified professional when needed.
> - The authors and contributors **do not warrant the accuracy, completeness, timeliness or suitability** of the data, and **assume no liability** for any direct or indirect loss arising from the use or inability to use this project.
> - Market data comes from third-party services and **the copyright belongs to the respective providers**. This project does not bundle, distribute, resell, or publicly disclose any market data. Users must comply with the terms of service of the relevant providers.
> - Do not use this project for any unlawful purpose. Do not redistribute, resell, leak or publicly disclose cached market data or result files.

A local A-share pattern screener. It runs the EXPMA pullback rules, the single-yang-unbroken rules, and the 520 moving-average rules in **one scan**: the stock list and forward-adjusted daily bars are fetched **once**, then each rule is applied on its own and writes its own result. The three result sets are **not merged**.

Start it from a desktop shortcut, a local web page, or the command line. The page listens only on `127.0.0.1`. It is not a remote server.

## 1. Strategy

The first two rule sets match the original projects. The 520 method is a third rule set added in this repository. All three share the pre-filters and the score floor.

### 1.1 Shared pre-filters

| Condition | Default | Description |
|-----------|---------|-------------|
| Market segment | Exclude STAR Market and Beijing Stock Exchange | Code-prefix filter |
| Risk stocks | Exclude ST / *ST / delisting | Name and data-source ST flags |
| Market cap | < CNY 30 billion (300 亿元) | Applied before the K-line fetch for BaoStock / AKShare |
| Latest price | < CNY 50 | Applied before the K-line fetch |

Change them on the page, or with `--max-mktcap` (unit: CNY 10,000 / `万元`) and `--max-price`. The web fallback's market-cap field does not use a stable unit, so that source filters only by board, ST status, and price. Note: `1 亿元 = CNY 100 million`, so `300 亿元 = CNY 30 billion`.

### 1.2 EXPMA pullback

Finds stocks that rallied with at least one limit-up and are pulling back without a close below the matched average.

1. The swing high is the highest high in the latest 150 trading days.
2. The run-up starts at the lowest low in the 60 sessions before that high. Default minimum gain is 20%.
3. The run-up must contain at least one limit-up (main board 9.8%, ChiNext 19.8%).
4. The pullback is at most 10 trading days by default. Days 11–12 stay as a watchlist row; longer pullbacks are dropped.
5. Two parallel groups; either one is enough:
   - **EMA2**: latest close is 0 to +2% above EMA2, and no close in the pullback is below that day's EMA2.
   - **EMA1**: latest close is about 0 to +1% from EMA1, and no close in the pullback is below that day's EMA1.
   - Both together are labelled `EMA1+EMA2`.
6. EMA1 is 12 days and EMA2 is 50 days. The composite score must be at least 50; rows below the floor are omitted.

### 1.3 Single yang unbroken

Finds an N-shaped continuation: a heavy bullish bar, then a contracted-volume pause that does not break that bar's low, then a volume-backed close through the prior high. The default stage `both` emits two modes, distinguished by `运行模式`:

- **Breakout confirmed** (`过顶确认`): a bullish close above both the spike high and the consolidation ceiling, breakout at most 5%, and the breakout is within the latest trading day (or the previous one).
- **Waiting** (`潜伏待突破`): still consolidating, and the latest close has not taken out the spike high.

Hard filters also require that the pause does not trade through the spike close or high, and that the latest close is above MA20. MA20 itself must match one of two shapes: a gentle rise (20-session gain from 0.5% to 6%, upward fit, correlation at least 0.5), or a flat line (20-session change within 1.5%, 5-session change within 0.5%, and amplitude within 2%). A 5-session gain of 3% or more, or a 20-session gain of 6% or more, is too steep and is removed. A 5-session drop of 0.5% or more, or a 20-session drop of 1.5% or more, is still falling and is removed. The composite score must be at least 50. Rows below the score floor are omitted.

### 1.4 520 method (5-day and 20-day averages)

Finds a stock after a decline led by a long bearish candle: several small candles at the low, with the 5-day average flattening and then turning up toward a 20-day average that is still flat or falling. The buy-point shape is the 5-day average about to cross above the 20-day average, not the cross itself. On the sketch, the lower line is MA5 and the upper line is MA20.

1. In the 20 sessions before the small candles, at least one bearish bar has a body of -3% or lower, and the close at the end of that window is at least 8% below the window's highest close.
2. The latest bars include at least three consecutive small candles: range at most 3%, and both the close-to-close change and the candle body at most 2% in absolute value.
3. The lows of those small candles do not break the lowest low from the bearish bar through the day before the small candles.
4. The average absolute daily change of MA5 over the last three sessions is at most 0.5%, and MA5 today is above yesterday, which is above the day before.
5. MA20's change over the last five sessions is at most 0.3%, so the line is still flat or falling.
6. On the session before the small candles, the MA5 gap to MA20 is at most 4%. The small candles have to form near the line. A name that is still 6–8 points away and then closes that gap during the small candles is removed.
7. On the latest bar, MA5 is still below MA20, and the gap `(MA20 - MA5) / MA20` is greater than 0 and at most 2%.
8. The latest close is not above MA20. A close above the line is removed. A close on the line or still below it stays.
9. A pass starts at 60 points. Extra points apply when the small candles are at most 0.8 times the prior 20-day average volume, the signal day is bullish, or the close is back above MA5. Rows scored under 50 are omitted.

## 2. Data source and compliance

- **Primary source: BaoStock (证券宝)**. Free, no registration, server protocol rather than a web scraper. K-lines are forward-adjusted daily bars.
- **Backup source: AKShare**. Use it when BaoStock is unavailable. The list and market cap come from an Eastmoney spot snapshot; K-lines are forward-adjusted daily bars.
- **Web fallback**: Sina/Eastmoney lists plus Eastmoney/Tencent K-lines. Use it only when both sources above fail. These endpoints rate-limit frequent requests.
- **Request spacing**: every real request waits at least **0.3 seconds**. Widen the gap on the page or with `--interval`. Do not set it to 0.
- **Update cadence**: BaoStock daily bars are T+1 and are usually stored after about 17:30 China time. A run during market hours normally sees the previous trading day as the latest bar.
- **Cache**: K-lines live in `output/.cache/`. A cache file is fresh when its last bar date matches the latest trading day. A second run on the same day skips fresh names. Cache files are excluded by `.gitignore`.
- **Data compliance**: market data belongs to its providers. This repository ships no market data. Do not resell, distribute, or publish caches or result files.

## 3. Installation

Python 3.10 or newer is required (development used Python 3.13).

On Windows, double-click `启动选股.bat`. It creates a `.venv` inside the project and installs the dependencies below. That environment stays on the machine and is not committed.

You can also prepare it yourself:

```bash
git clone https://github.com/Larry-Lau-Official/huzhou-composite-stock-screener.git
cd huzhou-composite-stock-screener
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

On macOS or Linux, use `.venv/bin/python -m pip install -r requirements.txt` for the last line.

`requirements.txt` pins `baostock==0.9.4` and `openpyxl==3.1.5`, and asks for `akshare>=1.14.0`. pandas and numpy are installed by pip. AKShare is optional if you stay on BaoStock, and required if you switch to that source. The page uses BaoStock by default.

## 4. Usage

### 4.1 Shortcut (recommended on Windows)

Double-click either of these:

- The desktop shortcut **胡诌复合选股**, if you created one
- `启动选股.bat` in the repository root

The script checks that the project `.venv` has the dependencies, then starts the local page and tries to open a browser. Leave the console window open. Closing it stops the server. The first double-click can take a few extra minutes while it downloads packages.

### 4.2 Local page

From the repository root, use the project virtual environment. Another Python on the machine may not have these packages installed:

```bash
.venv\Scripts\python app.py
```

The browser opens `http://127.0.0.1:8765/`. The server binds to loopback only. Other machines on the network cannot open it.

```bash
.venv\Scripts\python app.py --port 8765     # change the port; if 8765 is busy, the next free port is used
.venv\Scripts\python app.py --no-browser    # do not open a browser
```

Page defaults: BaoStock, 0.3s between requests, the full market (`N = 0`), market cap below CNY 30 billion, price below CNY 50; EXPMA tolerances 2% / 1%, pullback of 10 days, run-up of 20%, at least one limit-up; single-yang stage “confirm + watch”, spike body 5%, volume ratio 1.5; 520 gap cap 2%, pre-small-bar gap cap 4%, bearish body -3%, decline 8%, small-bar range 3%, small-bar change 2%. The score floor sits in the market-data section, applies to all three strategies, and defaults to 50. The three result tables are separate.

The first full-market scan takes about **20–40 minutes**, depending on the network. A later run on the same trading day uses the cache and usually finishes in seconds. **Stop** ends the current scan and keeps K-lines already written to the cache.

> **Excel / WPS users should download the `.xlsx`.** Its code column is text, so a leading zero in `002187` stays. Opening a CSV in a spreadsheet and saving it can strip that zero.

### 4.3 Command line

To run without the page, replace `python` below with `.venv\Scripts\python` on Windows, or `.venv/bin/python` on macOS and Linux:

```bash
.venv\Scripts\python screen.py
```

One fetch, three rules. Files are written under `output/`:

- `expma_screen_<timestamp>.csv` / `.json` / `.xlsx`
- `single_yang_<timestamp>.csv` / `.json` / `.xlsx`
- `ma520_<timestamp>.csv` / `.json` / `.xlsx`
- `composite_<timestamp>.json` (three lists in one file; they stay separate lists)

```bash
python screen.py --limit 100                 # scan only the first 100 names
python screen.py --offline                   # local cache only, no network
python screen.py --no-cache                  # ignore cache and refetch
python screen.py --source akshare            # use AKShare
python screen.py --source web                # web fallback, last resort
python screen.py --interval 1                # wait 1 second between requests
python screen.py --no-yang                   # skip single-yang
python screen.py --no-expma                  # skip EXPMA
python screen.py --no-ma520                  # skip the 520 method
python screen.py --ema2-tol 0.025            # EMA2 positive-deviation cap to +2.5%
python screen.py --expma-min-rise 30         # EXPMA run-up of at least 30%
python screen.py --min-limit-ups 2           # at least two limit-ups in the run-up
python screen.py --stage watch               # single-yang waiting names only
python screen.py --stage confirm             # single-yang confirmed breakouts only
python screen.py --min-score 70              # score floor 70 for all three strategies
python screen.py --gap-max 1.5               # 520 gap cap 1.5%
python screen.py --max-mktcap 2000000        # market-cap ceiling CNY 20 billion (unit: CNY 10,000)
python screen.py --max-price 30              # price ceiling CNY 30
python screen.py --help                      # list every option
```

### 4.4 Offline mode

Check **local cache only** on the page, or pass `--offline`. No network requests are made. The program reads the list and K-lines already stored in `output/.cache/`. Run online once before the first offline session.

## 5. Output fields

Column names in the files are Chinese. The three strategies do not share a schema.

EXPMA columns you will see first: 代码 (code), 名称 (name), 最新价 (last price), 总市值(亿) (market cap, CNY 100 million), 状态 (status), 命中组 (matched group), 回踩偏离% (touch deviation), 阶段涨幅% (run-up gain), 涨停次数 (limit-up count), 回调交易日 (pullback days), 评分 (score). `命中` is a hit. `备选(回调超10日)` is the 11–12 day watchlist.

Single-yang columns you will see first: 代码, 名称, 最新价, 状态, 运行模式 (run mode), 形态分级 (grade), MA20形态 (MA20 shape: gentle rise or flat), MA20_5日斜率% (5-session MA20 change), MA20_20日涨幅% (20-session MA20 change), 首阳日 (spike date), 横盘根数 (pause length), 横盘缩量比 (volume contraction), 突破幅度% (breakout size), 防守位(首阳低点) (spike-low defense), 评分. `过顶确认` and `潜伏待突破` are two modes, not a combined verdict on one stock.

520 columns you will see first: 代码, 名称, 最新价, 状态, 小K根数 (small-bar count), 偏离% (latest gap, MA5 still below MA20), 小K前偏离% (gap on the day before the small candles), MA5, MA20, 下跌幅度% (decline), 大阴日 (bearish-bar date), 评分.

Scores order the rows and are the output floor for all three strategies. **They are not a measure of investment value.**

## 6. Project structure

```text
.
├── README.md                # Chinese documentation
├── README_EN.md             # English documentation
├── LICENSE                  # MIT license and third-party notice
├── requirements.txt         # Python dependencies
├── 启动选股.bat             # Windows double-click launcher
├── app.py                   # Local page entry point
├── screen.py                # Command-line entry point
├── strategies/
│   ├── expma.py             # EXPMA pullback rules
│   ├── single_yang.py       # Single-yang rules
│   └── ma520.py             # 520 moving-average rules
├── scripts/
│   ├── engine.py            # One fetch, three independent passes
│   ├── baostock_source.py   # BaoStock source
│   ├── akshare_source.py    # AKShare backup source
│   ├── web_source.py        # Web fallback
│   ├── export_results.py    # CSV / JSON / XLSX
│   └── rate_limit.py        # Request throttle
├── web/                     # Local page
└── output/                  # Results and cache (not committed)
```

## 7. License and final notice

The project code is released under the [MIT License](LICENSE). The pattern logic comes from the two sibling projects; see LICENSE for those copyright lines. Third-party packages (BaoStock, AKShare, openpyxl, pandas, numpy, and others) keep their own licenses and are installed with pip.

> **Final reminder**: this project is a technical-pattern learning tool, not an investment advisory product. Any trading based on its output is entirely at the user's own risk. Do not distribute, resell, or leak market-data caches, result files, or third-party data.

---

*Once more: for learning and entertainment only. Not investment advice.*
