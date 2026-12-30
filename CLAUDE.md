# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 專案概述

台股加權指數（TAIEX）分析工具，部署為 **GitHub Pages 靜態網站**，資料由 GitHub Actions 每日自動更新。提供：

- 單日大跌／大漲日篩選（按跌幅% 與跌點排名）
- 空頭市場偵測（peak-to-trough ≥ 20%）
- 定期定額（DCA）回測模擬（含 XIRR、最大回撤、Calmar ratio）

## 環境與套件管理

使用 `uv` 管理依賴（Python ≥ 3.12，核心僅需 `pandas` + `yfinance`；`dev` 群組另含 `pytest`、`pyright`、`pandas-stubs`）。

前端為 TypeScript + Vite，用 `npm` 管理（Node 22；`echarts`、`html2canvas` 從 npm 安裝）。

```bash
uv sync                          # 安裝 Python 依賴
npm install                      # 安裝前端依賴
uv run python taiex_big_drops.py # CLI 模式
```

### 測試

```bash
uv run pytest                                          # 跑全部測試
uv run pytest tests/test_dca.py                        # 只跑單一檔案
uv run pytest tests/test_dca.py::TestXirr::test_zero_return  # 跑單一測試
uv run pyright                                         # 型別檢查（需維持 0 錯誤）
```

`.github/workflows/check.yml` 在 push／PR 時跑 `pyright` + `pytest` 與前端 `npm run build`（含 `tsc`），與資料更新的 workflow 分開，失敗不會擋住每日資料更新。

測試只涵蓋不需要網路的純函式（`taiex_big_drops.py` 的日期解析／空頭偵測／統計函式、`dca.py` 的 `_xirr`／`_max_drawdown`／`_merge_extra_buys`，以及用合成價格測的 `run_yearly`）；`run_dca()`／`run_all()` 等會呼叫 yfinance 的函式沒有測試覆蓋。

## 本機開發

```bash
# 1. 產生靜態資料 JSON（連線 Yahoo Finance、FinMind、證交所；有快取時約 1 分鐘，首次較久）
uv run python scripts/generate_static.py

# 2. 啟動 Vite dev server（存檔自動重新整理；docs/data/ 直接由 dev server 提供）
npm run dev

# 型別檢查／正式建置（輸出到 dist/，會一併複製 docs/data/）
npm run typecheck
npm run build && npm run preview
```

### CLI 工具

```bash
# 從 Yahoo Finance 下載，預設門檻 5%
uv run python taiex_big_drops.py

# 指定 CSV 來源（支援台灣證交所民國年格式）
uv run python taiex_big_drops.py --csv data.csv --threshold 6 --start 2010-01-01
```

## 程式架構

### 靜態資料產生：[scripts/generate_static.py](scripts/generate_static.py)

唯一的「後端」入口，輸出四個 JSON 至 `docs/data/`：

| 輸出檔案    | 內容                                                                                                                                                                                                                         |
| ----------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `data.json` | 16 組排行（跌幅%、漲幅%、跌點、漲點 × 5y/10y/20y/all），各取前 10 名，跌幅類附 `recovery_days`（回升天數）、漲幅類附 `fallback_days`（回落天數：之後第一次收盤跌回大漲前收盤所需交易日數）；另含 `post_drop_stats`／`post_gain_stats`（單日大跌／大漲 ≥5% 後 1/5/20/60/240 交易日的平均報酬、中位數、勝率）與 `streaks`（連續上漲／下跌天數排行 top 10）；`fed_hike_stats`／`fed_cut_stats`（`analyze_fed_returns()`：Fed 升息／降息決議日〔`FED_RATE_CHANGES` 手動維護，附 bp〕當天或之前最後一個台股交易日收盤買進，之後 1/5/20/60/240 交易日的報酬統計）；`christmas_stats`（`analyze_christmas_returns()`：每年 12/25 前一個交易日〔不含當天；2025 年起 12/25 為國定假日休市〕收盤買進，之後 1/5/20/60/240 交易日的報酬統計）；`year_end_stats`（`analyze_year_end_returns()`：每年元旦前最後一個交易日收盤買進，格式同上，兩者共用 `_analyze_before_date_returns()`）；`year_volume`（`rank_year_volume()`：最新交易日上市成交金額〔億元〕在當年的名次、當年日均，當年量最大／最小各 10 天，與當年每日金額 `daily`〔「今年成交量」分頁的長條圖＋日均線〕；證交所 `FMTQIK`，過去月份快取於 `cache/index/TWSE_volume.csv`，任一月份失敗就不輸出；首頁摘要卡只顯示當日名次，最大／最小 10 天在「量最大／最小」分頁）；`foreign_sells_{5y,10y,20y,all}` / `foreign_buys_{5y,10y,20y,all}` 為外資單日賣超／買超金額前 10 名（買超附 `fallback_days`）（FinMind 資料，快取於 `cache/institutional/foreign_net.csv`，`foreign_net` 單位億元）；`foreign_yearly`（`institutional_yearly_net()`：外資每年買賣超合計 `net` 與買超／賣超天數，首頁「外資年度」分頁的長條圖＋年度表）；`trust_sells_*` / `trust_buys_*` / `trust_yearly` / `today_trust` / `trust_data_start` 為投信對應資料（`load_trust_net()`，快取於 `cache/institutional/trust_net.csv`，欄位 `trust_net`，與外資共用 `find_top_foreign_net_*`／`rank_latest_foreign` 的 `col` 參數），首頁有投信賣超／買超／年度分頁與摘要卡；`today`（`rank_latest_day()`：最新交易日漲跌幅／漲跌點在全時同方向的名次）與 `today_foreign`（`rank_latest_foreign()`：最新外資買賣超金額在全時賣超／買超排行的名次，另含 `streak` 連續買超／賣超天數與 `streak_days` 這幾天的日期／金額，首頁點天數可展開明細），顯示於首頁頂端摘要卡（`generate_static.py` 只傳 `periods={"all": None}`）；`margin_increases_{5y,10y,20y,all}` / `margin_decreases_{5y,10y,20y,all}` 為融資單日增加／減少金額前 10 名（附 `margin_change`、`margin_balance`〔億元〕；FinMind 資料，快取於 `cache/institutional/margin.csv`，`load_margin_history()`）；`today_margin`（`load_latest_margin()`：融資餘額與當日增減〔億元〕及其在全時同方向排行的名次 `rank`／`total`〔`rank_latest_margin()`〕來自 FinMind；上市大盤融資維持率〔%〕由 `load_margin_maintenance()` 用 TWSE `MI_MARGN` 各股融資餘額 × `MI_INDEX` 收盤價 ÷ 融資金額自行估算且扣除 ETF〔代號 00 開頭；ETF 融資金額以市值 × 0.6 估算，故與玩股網「扣除 ETF」數值有落差〕〔FinMind 維持率資料集需付費〕；維持率不快取，兩份資料各自失敗為 `null`），融資增減與維持率分別顯示於摘要卡第三、四張 ；`leverage_yearly`（`leverage_yearly()`：加權指數與 00631L 逐年的每日累積漲跌幅〔%〕，基準日為前一年最後交易日〔序列第一筆，0%〕，上市那年 `partial`；預期值＝指數 × 2 由前端計算，首頁「正2年度」分頁的年度長條圖＋單年每日走勢＋年度表）；`nsf`（`nsf_episodes()`：國安基金歷次進出場，`NSF_EPISODES` 手動維護，附報酬率與期間大盤漲跌）、`same_level`（`index_same_level()`：最新收盤點位在歷史上收盤在 ±1% 內的最近／最早日期（附當天收盤與 0050、00631L 收盤 `etfs`，最新一天也有〔分割還原價〕））、`leveraged_margin`（`load_leveraged_margin()`：4 檔正 2 ETF 融資餘額〔張〕與連續增減，FinMind 個股資料不快取）；`nsf` 顯示於首頁「國安基金」分頁，其餘兩者為首頁摘要卡 |
| `dca.json`  | 8 個情境：`results_10y`、`results_5y`、`results_crash_10y`（截至 2025-04-09）、`results_crash_5y`、`results_covid`（自 2020-02-01）、`results_ytd`（今年 1 月起）、`results_dotcom`（2000-03～2002-10）、`results_gfc`（2007-10～2009-03）；另含 `dip_compare`（依同樣 8 個情境為鍵，固定扣款 vs 大跌 ≥5% 加碼 2 倍的績效比較，隨前端期間按鈕切換）；`yearly`（`run_yearly()`：近 10 個完整年度 + 今年 YTD，每年 1 月起獨立扣款 12 次、以年底收盤算 XIRR）                   |
| `bear.json` | 空頭週期列表                                                                                                                                                                                                                 |
| `ohlc.json` | OHLC + VIX 時序資料（K 線圖用）；另含 `events`（= `KNOWN_EVENTS`，完整說明，顯示於 tooltip）與 `event_short`（= `EVENT_SHORT_NAMES`，K 線事件帶上的短名稱；新增事件時兩個 dict 都要加，測試會檢查鍵一致）                                                                                                                                     |

每個函式（`generate_data` / `generate_dca` / `generate_bear`）獨立執行，其中一個失敗不影響其他；最終 `sys.exit(1)` 讓 GitHub Actions 能偵測到錯誤。

近期區間的 TWSE 查詢是嚴格模式（`_fetch_recent_month()`：失敗重試 3 次後拋例外，過去月份查無資料也算失敗，本月查無資料則允許）：失敗時三個函式都不覆寫舊 JSON。`generate_dca` 的 `^TWII` 基準與大跌加碼觸發日使用同一份經 TWSE 修正的指數資料（取代 `cache/dca/^TWII.csv` 的內容）。

### 核心分析函式庫：[taiex_big_drops.py](taiex_big_drops.py)

所有分析邏輯的單一來源，`generate_static.py` 與 CLI 共用。

資料流：

1. `load_from_yfinance()` 或 `load_from_csv()` → DataFrame（含 `Date`、`Close`）
2. `calculate_daily_returns()` → 新增 `change_pct`、`change_pt` 欄位
3. `find_top_drops/gains()` / `find_top_point_drops/gains()` → 篩選極端交易日
4. `find_bear_markets()` → 掃描 peak-to-trough ≥ 20% 的空頭週期

另有 `load_ohlc_from_yfinance()`、`load_vix_from_yfinance()` 供 K 線圖用。

### DCA 模組：[dca.py](dca.py)

`run_all(monthly_amount, years, force_start, force_end)` 對 `TICKERS`（33 檔標的）逐一呼叫 `run_dca()`。`generate_static.py` 固定使用 `monthly_amount=3_000`；槓桿 ETF 依 `LEVERAGE` 除以倍數（2 倍 1,500、3 倍 1,000），大跌加碼金額同樣依倍數縮小。

`run_dip_buy_comparison()` 比較「固定扣款」與「大跌加碼」兩種策略：先用 `taiex_big_drops.find_big_drops()` 抓出台股加權指數單日跌幅 ≥ 門檻（預設 5%）的日期，於下一個交易日額外加碼 (倍數 -1) 倍的月扣款金額（預設 2 倍），再對每檔標的各跑一次 `run_dca()`（`extra_buys` 參數）與基準情境比較。加碼買點的合併邏輯抽成 `_merge_extra_buys()` 純函式，便於測試。

每個標的附有 `TICKER_TAGS`（`tw/us`、`etf/stock`、`leveraged` 等），前端用於篩選。

關鍵演算法：

- **XIRR**（`_xirr()`）：Newton-Raphson + Bisection 雙重求解，cashflow 流出為負值
- **最大回撤**（`_max_drawdown()`）：持有期間含息單位淨值的回撤（不受新投入資金稀釋，固定扣款與大跌加碼因此相同，加碼比較表不列回撤）
- **股息再投入**：除息日次交易日以當日收盤價買入小數股；`run_dca()` 使用 `auto_adjust=False` 以取得未調整的原始股息資料（`stock.dividends`）

### 前端頁面：[docs/](docs/)

三個 HTML 頁面（Vite multi-page，root 為 `docs/`），建置後為純靜態檔，無任何後端依賴；各頁程式在 `docs/src/<頁名>.ts`：

| 頁面         | 資料來源                            | 主要功能              |
| ------------ | ----------------------------------- | --------------------- |
| `index.html` | `data/data.json`                    | 漲跌排行表 + K 線圖   |
| `dca.html`   | `data/dca.json`                     | DCA 回測比較表        |
| `bear.html`  | `data/bear.json` + `data/ohlc.json` | 空頭市場列表 + K 線圖 |

K 線圖使用 ECharts 6，PNG 匯出使用 html2canvas（`docs/src/export.ts` 的 `exportPng()`，卡片內的 ECharts 圖會先轉成圖片再截；「點…可…」這類操作提示要加 `no-export` class，輸出時才會隱藏）；兩者從 npm 安裝、由 Vite 打包（非 CDN）。

`docs/src/` 共用模組：`types.ts`（`docs/data/*.json` 的型別，Python 端改了輸出欄位要同步修改）、`dom.ts`（`byId()`／`query()`，找不到元素直接丟錯）、`ohlc.ts`（`loadOhlc()`）、`kline-events.ts`、`theme.ts`。`tsconfig.json` 開 `strict`；HTML 字串裡的 `onclick="fn()"` 需要全域函式，各頁結尾以 `Object.assign(window, {...})` 掛上。

三頁共用 `docs/theme.css`（色彩 token、導覽列、卡片、表格等共用元件，淺色／深色兩套）與 `docs/src/theme.ts`（主題切換、存 localStorage；`chartTheme()` 從 CSS 變數讀出 ECharts 配色，切換主題時發出 `themechange` 事件讓圖表重繪）。首次繪製前套用主題由各頁 `<head>` 的一小段 inline script 負責（module script 是延遲執行的，放在 `theme.ts` 會閃一下）。新增顏色請加在 `theme.css` 的變數，不要在頁面或圖表 option 裡寫死；顏色只用 hex／rgba（html2canvas 不支援 `color-mix()`／`oklch()`）。

### 自動更新：[.github/workflows/update-data.yml](.github/workflows/update-data.yml)

排程改由**本機**負責（GitHub cron 不穩）：[scripts/local_update.sh](scripts/local_update.sh) 在獨立的 clone（`~/.local/share/taiex-publish`，首次執行自動建立）裡執行 `generate_static.py`、commit 並 push 到 `main`，push 觸發此 workflow 建置並部署。因此**程式改動要 push 到 `main` 才會影響每日資料**，開發目錄也要 `git pull` 才看得到新資料。`docs/data/` 每輪都 commit，`cache/` 一天只在 22 點那輪 commit（或設 `TAIEX_COMMIT_CACHE=1`），其餘時間改動留在該 clone 的工作目錄給下一輪用（pull 前自行 stash，放回時衝突就改用遠端版本），最後跑 `git gc --auto`。部分資料產生失敗時仍推送成功的部分，並跳桌面通知；紀錄在 `~/.local/state/taiex-update.log`。本機 crontab（台灣時間，週一至週五 06:00～22:00 每小時整點，每天 17 次；六日與夜間不更新）：

```cron
0 6-22 * * 1-5 /home/cjkc/下載/0整理/project_ai/taiex/scripts/local_update.sh >> /tmp/taiex-update.log 2>&1
```

workflow 觸發條件：push 到 `main` 與手動 `workflow_dispatch`。workflow **不產生資料**，只做 `npm run build`（含 `tsc` 型別檢查）並用 `actions/deploy-pages` 部署 `dist/`（GitHub Pages 的 Source 須設為「GitHub Actions」；部署失敗會等 30 秒自動重試一次），部署的是 repo 裡現有的資料。任何步驟失敗時，最後的 `Notify on failure` 步驟會自動建立（或在既有開放中的）GitHub Issue 留言通知，避免失敗被靜靜忽略。

## 關鍵實作細節

- **盤中價不入快取**：`price_cache.settled()` 丟掉空值與尚未收盤的當日列（台股 14:00、美股 16:30 後才算定案）；新增 Yahoo 資料來源要套用
- **民國年解析**：CSV 日期年份 < 200 時自動加 1911（`_parse_roc_or_ad_date()`）
- **資料來源以證交所為主、Yahoo 為輔**：加權指數 1999 起每月以 TWSE（`MI_5MINS_HIST`）補缺漏交易日並覆蓋 Yahoo 數值、刪掉證交所未開盤的日子（Yahoo 在部分颱風停市日會複製前一天行情）（`_patch_ohlc()`），1999 前只有 Yahoo；歷史月份由 `cached_month_fetch()` 快取於 `cache/index/TWSE_history.csv`（查詢失敗的月份不寫入，該月暫用 Yahoo、下次再查；要重抓就刪掉檔案），近 45 天每次重新查詢。所有證交所查詢經 `_twse_get()` 限速（`TWSE_REQUEST_INTERVAL` 2 秒，查太密會被封 IP），首次無快取時要跑數十分鐘。「🩹 補齊」訊息每次仍會出現，因為合併是在記憶體中進行
- **YTD／同點位 ETF 價格**：`_fetch_ytd_history()` 以證交所個股日收盤（`STOCK_DAY`，`load_twse_stock_history()`，過去月份快取於 `cache/twse_stock/<代號>.csv`）為主，Yahoo 只提供上市日與證交所尚未公布的最新幾天；分割由 `_fix_unadjusted_splits()` 自行還原（參考價＝收盤 − 漲跌價差，跌破前收一半視為分割；Yahoo 的 00663L 分割日期標錯過）。價格報酬，不還原股息
- **DCA 台股標的**：`dca._load_ticker_history()` 照舊維護 Yahoo 快取，最後對 `.TW`／`.TWO` 改用 [tw_official.py](tw_official.py) 的 `official_dca_history()`：證交所 `STOCK_DAY`／櫃買 `tradingStock` 日收盤（2010 起，過去月份快取於 `cache/twse_stock/`、`cache/tpex_stock/`）＋除權息表（證交所 `TWT49U`、櫃買 `exDailyQ`，過去年度快取於各目錄的 `_ex_rights.csv`；證交所「權息」只給合計，現金部分查 `TWT49UDetail`，快取於 `_ex_cash.csv`），由 `adjust_official()` 還原配股／分割並換算每股現金股利。除息日 `STOCK_DAY` 的漲跌價差是 `X0.00`，看不出參考價，所以除權息只看除權息表，日收盤的參考價只用來抓分割。2010 以前（證交所個股資料最早 2010-01-04）與官方尚未公布的最新幾天用 Yahoo，在接縫處依收盤比例對齊。減資查證交所 `TWTAUU`／櫃買 `revivt` 減資恢復買賣表（2011 起，快取於各目錄的 `_reductions.csv`），股數倍數＝停止前收盤 ÷ 恢復參考價（退還股款視同再投入；日收盤在恢復日的漲跌價差不可靠，不能自己推）。除權息日遇颱風停市順延到下個交易日。除權息／減資表查詢失敗（重試 3 次）或官方日收盤中間缺整月時，該標的整段改用 Yahoo。Yahoo 的 0050 在 2014 年前沒有還原分割（價格是實際的 4 倍），改用官方資料後修正
- **DCA 股價快取的分割偵測**：Yahoo 遇到分割／配股會回溯調整整段歷史。增量更新時若重疊日期收盤價比值的中位數偏離超過 0.5%（`_price_basis_changed()`），`_load_ticker_history()` 會改抓全部歷史覆寫快取；重抓失敗或不完整時沿用舊快取。已經混到兩種基準的快取偵測不到，要刪掉檔案重抓
- **KNOWN_EVENTS**：`dict[str, str]` 儲存歷史重大事件說明（鍵為 `YYYY-MM-DD`），`generate_static.py` 的 `_df_to_records()` 自動標注
- **10 年線**：＝2400 日均線，由前端 `movingAverage()`（`docs/src/ohlc.ts`）用 `ohlc.json` 的日收盤計算，JSON 不另存；用於 `bear.html` 的「距離熊市」卡片、長期月 K 圖、空頭列表（低點當天的值）與點開的日 K 圖。資料自 1997-07 起，2007 年前無值
- **K 線事件帶**：`docs/src/kline-events.ts`（兩頁共用）的 `addEventBand()` 在 K 線區與 VIX 區之間加一條事件帶（會改寫 option 的 grid 版面），短名稱色塊最多 3 排，依「點開的那天 > 當日漲跌幅」排位，放不下的只畫小圓點；K 線區只留淡虛線對位；縮放／拖動時由 `layoutEventLabels()` 重新排版
- **空頭演算法**：從 `search_from` 向前滾動高點，跌幅 ≥ threshold 確認空頭後找低點與恢復日；每輪從低點之後繼續以捕捉次級空頭
- **VIX 對齊**：K 線日期與 VIX 交易日不一定相同，以 `None` 填充（ECharts `connectNulls: false` 顯示斷點）
- **ohlc.json 壓縮格式**：為靜態資料檔中最大者，`dates` 存成相對 `date_epoch`（`1990-01-01`）的整數天數偏移，OHLC 四值取整數、VIX 取 1 位小數，較未壓縮格式縮小約 4 成；前端 `loadOhlc()`（`docs/src/ohlc.ts`）載入後以 `offsetsToISODates()` 還原成 `YYYY-MM-DD` 字串再使用
