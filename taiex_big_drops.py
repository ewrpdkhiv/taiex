"""
台股加權指數 (TAIEX) 單日跌幅 >= 5% 篩選工具
===============================================
支援兩種資料來源：
  1. yfinance（自動下載，需能連線 Yahoo Finance）
  2. CSV 手動匯入（從證交所下載後指定路徑）

用法：
  # 方法一：yfinance 自動下載
  python taiex_big_drops.py

  # 方法二：指定 CSV 檔案
  python taiex_big_drops.py --csv your_taiex_data.csv

  # 調整跌幅門檻（預設 5%）
  python taiex_big_drops.py --threshold 6

CSV 格式（從台灣證交所下載）：
  https://www.twse.com.tw/zh/indices/taiex/mi-5min-hist.html
  欄位：日期, 開盤指數, 最高指數, 最低指數, 收盤指數
"""

import argparse
import functools
import sys
import time

import numpy as np
import pandas as pd

# ── 常數 ──────────────────────────────────────────────────────────────────────

DEFAULT_THRESHOLD = 5.0
TAIEX_TICKER = "^TWII"
START_DATE = "1990-01-01"
TWSE_INDEX_HIST_URL = "https://www.twse.com.tw/indicesReport/MI_5MINS_HIST"
TWSE_STOCK_DAY_URL = "https://www.twse.com.tw/exchangeReport/STOCK_DAY"
# 證交所查詢太密會被暫時封鎖 IP（約每 5 秒 3 次），連續查詢至少間隔這麼久
TWSE_REQUEST_INTERVAL = 2.0
FINMIND_API_URL = "https://api.finmindtrade.com/api/v4/data"
TWSE_MARGIN_URL = "https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN"
TWSE_VOLUME_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/FMTQIK"
TWSE_DAILY_QUOTES_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"
FOREIGN_START_DATE = "2004-04-07"
ETF_CODE_PREFIX = "00"  # 上市 ETF／ETN 代號皆以 00 開頭
ETF_MARGIN_LOAN_RATIO = 0.6  # 估算 ETF 融資金額 = 市值 × 融資成數上限 6 成
MARGIN_START_DATE = "2001-01-01"
FOREIGN_INVESTOR_NAMES = ("Foreign_Investor", "Foreign_Dealer_Self")
TRUST_INVESTOR_NAMES = ("Investment_Trust",)

# 已知重大事件標籤（跌幅與漲幅共用）
KNOWN_EVENTS: dict[str, str] = {
    # ── 跌幅事件 ──
    "2026-10-15": "美國 CPI 高於預期、費半重挫，外資單日賣超 3,025 億創紀錄，股匯雙殺",
    "2026-10-13": "中東局勢升溫、油價重回 100 美元，外資賣超 1,653 億",
    "2026-07-29": "長鑫掛牌衝擊記憶體股，費半重挫、韓股熔斷",
    "2026-07-28": "中國半導體利空衝擊晶片股，亞股去槓桿殺盤",
    "2026-07-17": "台積電法說後外資提款，費半重挫、中東局勢惡化（史上最大跌點）",
    "2026-06-26": "蘋果漲價、AI 估值疑慮拖累科技股，外資賣超 1,431 億",
    "2026-06-24": "費半前夜重挫 7.8%，外資單日賣超 1,774 億",
    "2026-06-08": "費城半導體崩跌 10%，博通財報展望未上修引發科技股拋售潮",
    "2026-06-04": "中東局勢升溫，台積電股東會後高檔獲利了結",
    "2026-03-09": "中東戰火擴大、油價飆漲，外資單日賣超逾 1,200 億",
    "2026-03-04": "美以聯手攻擊伊朗，中東戰火升溫引發全球避險賣壓",
    "2026-03-03": "美伊戰火延燒，外資賣超 947 億",
    "2025-11-21": "輝達財報利多不續、降息時點不明，外資單日賣超逾 900 億",
    "2025-04-09": "對等關稅正式生效",
    "2025-04-07": "川普對等關稅（史上最大跌幅）",
    "2025-03-31": "川普「解放日」關稅前夕恐慌賣壓",
    "2025-02-03": "春節後開紅盤補跌（DeepSeek 衝擊、川普對中加墨加徵關稅）",
    "2024-09-04": "美股半導體暴跌引發台股科技股賣壓",
    "2024-08-05": "日本升息引發全球套利平倉",
    "2024-08-02": "日圓套利平倉恐慌擴散（日銀升息後）",
    "2022-10-11": "美國祭出晶片出口管制新規，國慶連假後補跌",
    "2021-05-12": "本土疫情爆發、通膨疑慮升溫，台股連日重挫",
    "2020-03-19": "COVID-19 疫情恐慌",
    "2020-03-12": "COVID-19 疫情恐慌（WHO 宣布全球大流行）",
    "2020-01-30": "春節後開紅盤，COVID-19 疫情初期擴散恐慌",
    "2018-10-11": "美債殖利率飆升、美中貿易戰擔憂引發全球股災",
    "2018-02-06": "美股崩跌（道瓊單日重挫 1,175 點，波動率商品爆倉）",
    "2011-08-08": "美國主權信評遭 S&P 調降至 AA+",
    "2011-08-05": "歐債危機、美國經濟衰退疑慮引發美股重挫",
    "2008-11-06": "金融海嘯持續蔓延",
    "2008-10-08": "金融海嘯持續蔓延",
    "2008-10-06": "金融海嘯（雷曼兄弟破產後）",
    "2008-01-22": "美國經濟衰退疑慮引發全球股災",
    "2004-03-22": "319 槍擊案、總統大選爭議後首個交易日",
    "2001-09-13": "911 恐怖攻擊後全球股災",
    "2000-11-20": "科技泡沫崩潰後期",
    "2000-10-19": "科技泡沫崩潰持續",
    "2000-10-02": "科技泡沫崩潰持續",
    "2000-03-13": "科技泡沫崩潰",
    "1999-07-16": "李登輝「兩國論」引發台海危機",
    "1997-10-20": "亞洲金融風暴高峰",
    "1990-08-23": "台灣泡沫崩潰 + 波灣戰爭",
    # ── 漲幅事件 ──
    "2026-07-31": "微軟財報激勵費半大漲逾 8%、韓國政府救市，台積電漲停（史上最大漲點）",
    "2026-09-18": "富時指數調整、美國升息利空出盡，外資買超 870 億",
    "2026-08-05": "美伊談判露曙光、油價回落、美股創高，外資買超 903 億",
    "2026-07-21": "跌深反彈，台積電、聯發科等電子權值股領軍",
    "2026-06-22": "美伊展開和談、費半創新高，台積電創新天價",
    "2026-05-29": "MSCI 季度調整尾盤爆量，台積電創新高",
    "2026-05-25": "美伊停火協議接近完成、黃仁勳來台，外資回補",
    "2026-05-21": "輝達財報優於預期，外資回補 603 億",
    "2026-05-06": "美股科技股走強，台股連 3 天創高，外資買超 751 億",
    "2026-05-04": "美股創新高帶動，台積電大漲，台股首度站上 4 萬點",
    "2026-04-24": "台積電大漲逾 5% 創新天價，法人回補",
    "2026-04-08": "美伊同意停火兩週，油價跌破 100 美元，外資買超逾 1,100 億",
    "2026-04-01": "美伊衝突出現緩和訊號，川普表態願結束軍事行動",
    "2026-03-11": "川普暗示對伊朗戰事將結束，油價回落，外資回補",
    "2026-02-24": "AI/CPO 題材發威，外資買超 627 億，台積電創新高",
    "2025-04-23": "川普稱無意撤換鮑爾、對中關稅可望大降",
    "2025-04-10": "川普宣布對等關稅暫緩 90 天",
    "2024-08-07": "全球股災後跌深反彈",
    "2024-01-19": "台積電法說釋出正面展望、ADR 大漲近 10%，外資狂買台積電",
    "2023-01-30": "春節後開紅盤，外資大舉回補",
    "2021-05-18": "外資回補、融資大減，美國疫苗可望來台",
    "2020-03-24": "聯準會宣布無限量 QE",
    "2020-03-20": "國安基金宣布進場護盤，疫情恐慌後反彈",
    "2009-05-04": "陸資來台投資台股開放首日",
    "2009-04-30": "中國移動宣布入股遠傳，陸資來台題材引爆漲勢",
    "2008-10-30": "聯準會宣布降息救市",
    "2008-10-14": "G7 宣布協調救市行動",
    "2008-09-19": "美政府宣布 TARP 不良資產救助計畫",
    "2008-09-08": "美政府接管房利美、房地美",
    "2007-08-20": "聯準會意外調降重貼現率，次貸恐慌緩解",
    "2005-12-28": "飛利浦盤後大宗出售台積電持股（扣除後外資僅買超約 50 億）",
    "2001-12-06": "911 後景氣回穩，外資回補",
    "2000-10-20": "科技泡沫後技術性反彈",
    "1999-02-22": "亞洲金融風暴後強勁反彈",
    "1999-02-08": "亞洲金融風暴後急速反彈",
    "1997-10-21": "亞洲金融風暴後短期反彈",
}

# K 線圖上橫排顯示用的短名稱（4～8 字），完整說明見 KNOWN_EVENTS；兩者的鍵必須一致
EVENT_SHORT_NAMES: dict[str, str] = {
    # ── 跌幅事件 ──
    "2026-10-15": "CPI 超預期",
    "2026-10-13": "油價破百",
    "2026-07-29": "長鑫掛牌",
    "2026-07-28": "陸晶片利空",
    "2026-07-17": "台積法說殺盤",
    "2026-06-26": "蘋果漲價",
    "2026-06-24": "費半重挫",
    "2026-06-08": "博通財報",
    "2026-06-04": "股東會後回檔",
    "2026-03-09": "中東戰火擴大",
    "2026-03-04": "美以攻伊朗",
    "2026-03-03": "美伊戰火",
    "2025-11-21": "輝達利多不續",
    "2025-04-09": "對等關稅生效",
    "2025-04-07": "對等關稅",
    "2025-03-31": "解放日前夕",
    "2025-02-03": "DeepSeek",
    "2024-09-04": "半導體暴跌",
    "2024-08-05": "日圓套利平倉",
    "2024-08-02": "日銀升息",
    "2022-10-11": "晶片管制",
    "2021-05-12": "本土疫情",
    "2020-03-19": "疫情恐慌",
    "2020-03-12": "WHO 大流行",
    "2020-01-30": "疫情爆發",
    "2018-10-11": "貿易戰股災",
    "2018-02-06": "波動率爆倉",
    "2011-08-08": "美債降評",
    "2011-08-05": "歐債危機",
    "2008-11-06": "金融海嘯",
    "2008-10-08": "金融海嘯",
    "2008-10-06": "雷曼後股災",
    "2008-01-22": "全球股災",
    "2004-03-22": "319 槍擊案",
    "2001-09-13": "911 恐攻",
    "2000-11-20": "科技泡沫",
    "2000-10-19": "科技泡沫",
    "2000-10-02": "科技泡沫",
    "2000-03-13": "科技泡沫",
    "1999-07-16": "兩國論",
    "1997-10-20": "亞洲金融風暴",
    "1990-08-23": "波灣戰爭",
    # ── 漲幅事件 ──
    "2026-07-31": "史上最大漲點",
    "2026-09-18": "富時指數調整",
    "2026-08-05": "美伊談判曙光",
    "2026-07-21": "跌深反彈",
    "2026-06-22": "美伊和談",
    "2026-05-29": "MSCI 調整",
    "2026-05-25": "停火在望",
    "2026-05-21": "輝達財報",
    "2026-05-06": "美科技股走強",
    "2026-05-04": "站上 4 萬",
    "2026-04-24": "台積新天價",
    "2026-04-08": "美伊停火",
    "2026-04-01": "美伊緩和",
    "2026-03-11": "戰事將結束",
    "2026-02-24": "AI／CPO",
    "2025-04-23": "關稅可望降",
    "2025-04-10": "關稅暫緩",
    "2024-08-07": "股災反彈",
    "2024-01-19": "台積電法說",
    "2023-01-30": "春節開紅盤",
    "2021-05-18": "疫苗來台",
    "2020-03-24": "無限 QE",
    "2020-03-20": "國安基金",
    "2009-05-04": "陸資來台",
    "2009-04-30": "中移入股遠傳",
    "2008-10-30": "Fed 降息",
    "2008-10-14": "G7 救市",
    "2008-09-19": "TARP",
    "2008-09-08": "接管二房",
    "2007-08-20": "Fed 降重貼現率",
    "2005-12-28": "飛利浦賣台積電",
    "2001-12-06": "外資回補",
    "2000-10-20": "技術反彈",
    "1999-02-22": "強勁反彈",
    "1999-02-08": "急速反彈",
    "1997-10-21": "短期反彈",
}


# ── 資料讀取 ──────────────────────────────────────────────────────────────────


def _cached_yf_download(cache_path, ticker: str, start: str, cols: list[str]) -> pd.DataFrame:
    """從快取讀取 + 增量抓取 yfinance 資料，回傳合併後、依 start 篩選的 DataFrame。"""
    import yfinance as yf  # pylint: disable=import-outside-toplevel
    from price_cache import OVERLAP_DAYS, _merge_frames, read_cache, settled, write_cache

    cached = read_cache(cache_path)
    if cached is not None:
        cached = settled(cached, ticker)
    start_ts = pd.Timestamp(start)
    if cached is None or cached.empty or start_ts < cached["Date"].min():
        fetch_start = start
    else:
        fetch_start = max(
            start_ts, cached["Date"].max() - pd.Timedelta(days=OVERLAP_DAYS)
        ).strftime("%Y-%m-%d")

    raw = yf.download(ticker, start=fetch_start, progress=False, auto_adjust=True)
    if raw is None:
        raise RuntimeError(f"yfinance 下載 {ticker} 沒有回傳資料")
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)
    available_cols = [c for c in cols if c in raw.columns]
    fresh = raw[available_cols].copy()
    fresh.index.name = "Date"
    fresh = fresh.reset_index()
    fresh["Date"] = pd.to_datetime(fresh["Date"])
    fresh = settled(fresh, ticker)

    combined = _merge_frames(cached, fresh)
    write_cache(cache_path, combined)
    return combined[combined["Date"] >= start_ts].reset_index(drop=True)


def load_ohlc_from_yfinance(start: str = START_DATE) -> pd.DataFrame:
    """從快取 + yfinance 增量抓取 TAIEX OHLC 資料（Date, Open, High, Low, Close）。"""
    try:
        import yfinance as yf  # noqa: F401  pylint: disable=import-outside-toplevel,unused-import
    except ImportError as exc:
        raise ImportError("請先安裝 yfinance：pip install yfinance") from exc

    from price_cache import CACHE_DIR

    df = _cached_yf_download(
        CACHE_DIR / "index" / "TWII.csv", TAIEX_TICKER, start,
        ["Open", "High", "Low", "Close"],
    )
    if df.empty:
        raise RuntimeError("OHLC 資料下載失敗")
    return df


def load_from_yfinance(start: str = START_DATE) -> pd.DataFrame:
    """取得台股加權指數歷史資料（Date, Close），底層與 load_ohlc_from_yfinance 共用快取。

    Raises:
        ImportError: yfinance 未安裝。
        RuntimeError: 下載失敗或資料為空。
    """
    df = load_ohlc_from_yfinance(start)[["Date", "Close"]]
    if df.empty:
        raise RuntimeError("下載失敗或資料為空。請確認網路連線，或改用 --csv 模式。")
    return df


def _load_close_from_yfinance(cache_name: str, ticker: str, label: str, start: str) -> dict[str, float]:
    """取得 ticker 收盤價（快取 cache/<cache_name>.csv + 增量抓取），回傳 {date_str: close}。失敗回傳空 dict。"""
    try:
        from price_cache import CACHE_DIR

        df = _cached_yf_download(CACHE_DIR / f"{cache_name}.csv", ticker, start, ["Close"])
        result: dict[str, float] = {}
        for _, row in df.iterrows():
            try:
                result[pd.Timestamp(row["Date"]).strftime("%Y-%m-%d")] = round(float(row["Close"]), 3)
            except (KeyError, ValueError, TypeError):
                pass
        return result
    except Exception as e:
        print(f"⚠ {label} 下載失敗：{e}")
        return {}


def load_vix_from_yfinance(start: str = START_DATE) -> dict[str, float]:
    """取得 VIX 收盤價，回傳 {date_str: vix_close}。失敗回傳空 dict。"""
    return _load_close_from_yfinance("index/VIX", "^VIX", "VIX", start)


def _parse_twse_month_payload(payload: dict) -> pd.DataFrame:
    """解析 TWSE「發行量加權股價指數歷史資料」API 回傳的單月 JSON。

    Args:
        payload: TWSE API（MI_5MINS_HIST）回傳的 JSON（已解析成 dict）。

    Returns:
        含 Date、Open、High、Low、Close 欄位的 DataFrame；查無資料回傳空表。
    """
    columns = ["Date", "Open", "High", "Low", "Close"]
    if payload.get("stat") != "OK" or not payload.get("data"):
        return pd.DataFrame(columns=columns)

    rows = []
    for date_str, open_str, high_str, low_str, close_str, *_ in payload["data"]:
        date = _parse_roc_or_ad_date(date_str.strip())
        if date is None:
            continue
        try:
            o, h, l, c = (
                float(v.replace(",", ""))
                for v in (open_str, high_str, low_str, close_str)
            )
        except ValueError:
            continue
        rows.append({"Date": date, "Open": o, "High": h, "Low": l, "Close": c})

    return pd.DataFrame(rows, columns=columns)


_last_twse_request = 0.0


def _twse_get(url: str, params: dict) -> dict:
    """查詢證交所 API（間隔至少 TWSE_REQUEST_INTERVAL 秒），回傳 JSON。"""
    import requests  # pylint: disable=import-outside-toplevel

    global _last_twse_request  # pylint: disable=global-statement
    wait = _last_twse_request + TWSE_REQUEST_INTERVAL - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    try:
        resp = requests.get(url, params=params, timeout=15)
        resp.raise_for_status()
        return resp.json()
    finally:
        _last_twse_request = time.monotonic()


def _fetch_twse_month(year: int, month: int, strict: bool = False) -> pd.DataFrame:
    """向 TWSE 官方 API 查詢指定年月的加權股價指數日 OHLC 資料。

    網路或格式錯誤時回傳空表、不拋出例外，讓呼叫端可以逐月容錯地補資料；
    strict=True 時改為拋出例外。「查無資料」（例如月初尚未有交易日）兩種模式都回傳空表。
    """
    date_str = f"{year:04d}{month:02d}01"
    try:
        return _parse_twse_month_payload(_twse_get(TWSE_INDEX_HIST_URL, {"response": "json", "date": date_str}))
    except Exception as e:  # noqa: BLE001 - 任何查詢失敗都應該容錯繼續
        if strict:
            raise
        print(f"⚠ TWSE {year}-{month:02d} 資料查詢失敗：{e}")
        return pd.DataFrame(columns=["Date", "Open", "High", "Low", "Close"])


def cached_month_fetch(path, fetch=_fetch_twse_month):
    """包裝單月查詢：快取有該月就直接用，沒有才查詢；只適用不會再變動的歷史月份。

    查詢失敗（回傳空表）的月份不寫入快取，下次執行會再查。
    """
    from price_cache import _merge_frames, read_cache, write_cache  # pylint: disable=import-outside-toplevel

    def wrapped(year: int, month: int) -> pd.DataFrame:
        cached = read_cache(path)
        if cached is not None:
            hit = cached[(cached["Date"].dt.year == year) & (cached["Date"].dt.month == month)]
            if not hit.empty:
                return hit
        fresh = fetch(year, month)
        if not fresh.empty:
            write_cache(path, _merge_frames(cached, fresh.assign(Date=pd.to_datetime(fresh["Date"]))))
        return fresh

    return wrapped


def patch_missing_trading_days(
    df: pd.DataFrame,
    start: str = "1999-01-01",
    end: str = "2000-12-31",
    fetch_month=_fetch_twse_month,
    overwrite: bool = False,
) -> pd.DataFrame:
    """用 TWSE 官方歷史資料，補齊 yfinance 缺漏的交易日。

    yfinance 的 ^TWII 歷史資料在 1999～2000 年左右，會漏掉部分「補行上班日」
    星期六的交易資料（例如 1999-02-20）。這會讓橫跨缺漏日的漲跌幅被誤算成
    單一交易日的跳空，實際上中間還有一個官方確實有開盤的交易日。這個函式
    逐月向 TWSE 官方 API 查詢指定期間資料，把 df 裡沒有的交易日補進去。

    Args:
        df: 含 Date（可選 Open/High/Low/Close）欄位的 DataFrame。
        start, end: 只在這個日期範圍內查詢 TWSE，避免對整段歷史做不必要的
            網路請求（此問題目前已知只發生在 2001 年以前）。
        fetch_month: 查詢單月資料的函式，預設為 _fetch_twse_month；測試時
            可替換成假資料來源，避免真的發網路請求。
        overwrite: True 時，df 已有的交易日也以 TWSE 官方數值覆蓋（Yahoo 的最新一天
            常是盤中快照、成交量 0，收盤價與官方不符），並刪掉官方沒有、收盤又與前一天
            完全相同的日子（Yahoo 在 2001-09-18、2014-07-23、2016-07-08 颱風停市日複製前一天的行情）；
            查詢失敗的月份，以及官方最新一天之後尚未公布的日子不刪。

    Returns:
        補上缺漏交易日後、依日期排序的新 DataFrame。
    """
    existing_dates = set(pd.to_datetime(df["Date"]).dt.strftime("%Y-%m-%d"))
    months = pd.period_range(start=start, end=end, freq="M")

    missing_rows = []
    official: dict[str, pd.Series] = {}
    for period in months:
        month_df = fetch_month(period.year, period.month)
        if month_df.empty:
            continue
        for _, row in month_df.iterrows():
            date_str = row["Date"].strftime("%Y-%m-%d")
            official[date_str] = row
            if date_str not in existing_dates:
                missing_rows.append(row)
                existing_dates.add(date_str)

    if overwrite and official:
        changed = []
        df = df.copy()
        copied = df["Close"].diff() == 0  # 覆蓋前先比：Yahoo 原始收盤與前一天完全相同
        dstr = pd.to_datetime(df["Date"]).dt.strftime("%Y-%m-%d")
        for i, d in zip(df.index, dstr):
            row = official.get(d)
            if row is None:
                continue
            for col in ("Open", "High", "Low", "Close"):
                if col in df.columns and col in row.index and pd.notna(row[col]):
                    if col == "Close" and abs(df.at[i, col] - row[col]) > 0.005:
                        changed.append(f"{d} {df.at[i, col]:.2f} → {row[col]:.2f}")
                    df.at[i, col] = row[col]
        for line in changed[-3:]:
            print(f"🩹 收盤以 TWSE 為準：{line}")
        if len(changed) > 3:
            print(f"🩹 另有 {len(changed) - 3} 天收盤以 TWSE 修正")
        fetched_months = {d[:7] for d in official}
        last_official = max(official)
        phantom = copied & dstr.str[:7].isin(fetched_months) & ~dstr.isin(set(official)) & (dstr < last_official)
        if phantom.any():
            print(f"🩹 刪除證交所未開盤的日子：{'、'.join(dstr[phantom])}")
            df = df[~phantom].reset_index(drop=True)

    if not missing_rows:
        return df

    print(f"🩹 從 TWSE 補齊 {len(missing_rows)} 個 yfinance 缺漏的交易日")
    patched = pd.concat([df, pd.DataFrame(missing_rows)], ignore_index=True)
    return patched.sort_values("Date").reset_index(drop=True)


def _parse_twse_volume_payload(payload: dict) -> pd.DataFrame:
    """解析證交所 FMTQIK（單月每日市場成交資訊），回傳 Date、trade_value（成交金額，元）。"""
    columns = ["Date", "trade_value"]
    if payload.get("stat") != "OK" or not payload.get("data"):
        return pd.DataFrame(columns=columns)
    fields = payload["fields"]
    date_i, value_i = fields.index("日期"), fields.index("成交金額")
    return pd.DataFrame(
        [
            {"Date": _parse_roc_or_ad_date(row[date_i]), "trade_value": float(row[value_i].replace(",", ""))}
            for row in payload["data"]
        ],
        columns=columns,
    )


def _fetch_twse_volume_month(year: int, month: int) -> pd.DataFrame:
    """查詢單月每日成交金額；重試 3 次仍失敗就拋例外（少一個月，全年排名就是錯的）。"""
    params = {"response": "json", "date": f"{year:04d}{month:02d}01"}
    for _ in range(2):
        try:
            return _parse_twse_volume_payload(_twse_get(TWSE_VOLUME_URL, params))
        except Exception:  # noqa: BLE001 - 暫時性錯誤稍後重試
            time.sleep(5)
    return _parse_twse_volume_payload(_twse_get(TWSE_VOLUME_URL, params))


def load_year_volume(
    year: int, fetch=_fetch_twse_volume_month, today: pd.Timestamp | None = None,
) -> pd.DataFrame:
    """上市市場 year 年每日成交金額（Date, trade_value，單位：元）。

    過去月份快取在 cache/index/TWSE_volume.csv，本月每次重查。本月可能還沒有交易日，
    過去的月份查無資料則拋例外。
    """
    from price_cache import CACHE_DIR  # pylint: disable=import-outside-toplevel

    now = today or pd.Timestamp.now(tz="Asia/Taipei")
    past = cached_month_fetch(CACHE_DIR / "index" / "TWSE_volume.csv", fetch=fetch)
    frames = []
    for month in range(1, (now.month if year == now.year else 12) + 1):
        is_current = (year, month) == (now.year, now.month)
        frame = (fetch if is_current else past)(year, month)
        if not frame.empty:
            frames.append(frame)
        elif not is_current:
            raise RuntimeError(f"TWSE {year}-{month:02d} 成交金額查無資料")
    if not frames:
        return pd.DataFrame(columns=["Date", "trade_value"])
    return pd.concat(frames, ignore_index=True).assign(Date=lambda x: pd.to_datetime(x["Date"]))


def rank_year_volume(df: pd.DataFrame, volume_df: pd.DataFrame, top_n: int = 10) -> dict | None:
    """最新交易日的成交金額在當年的名次（由大到小），以及當年成交金額最大／最小的 top_n 天。

    Args:
        df: 含 Date、change_pct 欄位的指數 DataFrame（附上當天漲跌幅）。
        volume_df: load_year_volume() 的結果。

    Returns:
        {"date", "year", "value", "avg", "rank", "total", "top": [...], "bottom": [...], "daily": [...]}；
        value／avg（當年日均）單位億元，top／bottom 每筆為 {"rank", "date", "value", "change_pct"}；
        daily 為當年每個交易日（日期由舊到新），欄位相同但沒有 rank。
        沒有資料回傳 None。
    """
    d = volume_df.merge(df[["Date", "change_pct"]], on="Date", how="inner").sort_values("Date")
    if d.empty:
        return None
    latest = d.iloc[-1]
    year = pd.Timestamp(latest["Date"]).year
    d = d[d["Date"].dt.year == year]

    def records(rows: pd.DataFrame) -> list[dict]:
        return [
            {
                "rank": i,
                "date": date,
                "value": round(float(value) / 1e8, 2),
                "change_pct": None if pd.isna(pct) else round(float(pct), 2),
            }
            for i, (date, value, pct) in enumerate(
                zip(rows["Date"].dt.strftime("%Y-%m-%d"), rows["trade_value"], rows["change_pct"]), start=1,
            )
        ]

    value = float(latest["trade_value"])
    return {
        "date": pd.Timestamp(latest["Date"]).strftime("%Y-%m-%d"),
        "year": year,
        "value": round(value / 1e8, 2),
        "avg": round(float(d["trade_value"].mean()) / 1e8, 2),
        "rank": _rank_of(d["trade_value"], value, smaller_first=False),
        "total": len(d),
        "top": records(d.nlargest(top_n, "trade_value")),
        "bottom": records(d.nsmallest(top_n, "trade_value")),
        "daily": [{k: v for k, v in r.items() if k != "rank"} for r in records(d)],
    }


def _parse_finmind_institutional(
    payload: dict, names: tuple[str, ...] = FOREIGN_INVESTOR_NAMES, col: str = "foreign_net",
) -> pd.DataFrame:
    """解析 FinMind「TaiwanStockTotalInstitutionalInvestors」回傳的 JSON。

    外資買賣超 = 外資及陸資（Foreign_Investor）+ 外資自營商（Foreign_Dealer_Self，
    2018 年起才拆出）的買進金額 - 賣出金額，單位為新台幣元；
    投信買賣超（names=TRUST_INVESTOR_NAMES、col="trust_net"）同理。

    Returns:
        含 Date、col 欄位的 DataFrame；查無資料回傳空表。
    """
    columns = ["Date", col]
    rows = [r for r in payload.get("data") or [] if r.get("name") in names]
    if not rows:
        return pd.DataFrame(columns=columns)
    raw = pd.DataFrame(rows)
    raw[col] = raw["buy"].astype(float) - raw["sell"].astype(float)
    raw["Date"] = pd.to_datetime(raw["date"])
    daily = raw.groupby("Date")[col].sum().reset_index()
    return daily.sort_values("Date").reset_index(drop=True)[columns]


def _fetch_finmind(dataset: str, start: str) -> dict:
    """向 FinMind 查詢 dataset 自 start 起的資料，回傳原始 JSON payload。"""
    import requests  # pylint: disable=import-outside-toplevel

    resp = requests.get(
        FINMIND_API_URL,
        params={"dataset": dataset, "start_date": start},
        timeout=60,
    )
    resp.raise_for_status()
    payload = resp.json()
    if payload.get("status") != 200:
        raise RuntimeError(f"FinMind 回傳錯誤：{payload.get('msg')}")
    return payload


def _fetch_finmind_institutional(start: str) -> pd.DataFrame:
    """向 FinMind 查詢 start 起的全市場三大法人買賣金額，回傳外資每日買賣超。"""
    return _parse_finmind_institutional(_fetch_finmind("TaiwanStockTotalInstitutionalInvestors", start))


def _fetch_finmind_trust(start: str) -> pd.DataFrame:
    """向 FinMind 查詢 start 起的全市場三大法人買賣金額，回傳投信每日買賣超。"""
    return _parse_finmind_institutional(
        _fetch_finmind("TaiwanStockTotalInstitutionalInvestors", start),
        TRUST_INVESTOR_NAMES, "trust_net",
    )


def _load_cached_incremental(cache_path, start: str, fetch, label: str) -> pd.DataFrame:
    """從快取 + fetch(start) 增量抓取依 Date 排序的資料，寫回快取後回傳 start 起的部分。"""
    from price_cache import OVERLAP_DAYS, _merge_frames, read_cache, write_cache

    cached = read_cache(cache_path)
    start_ts = pd.Timestamp(start)
    if cached is None or start_ts < cached["Date"].min():
        fetch_start = start
    else:
        fetch_start = max(
            start_ts, cached["Date"].max() - pd.Timedelta(days=OVERLAP_DAYS)
        ).strftime("%Y-%m-%d")

    try:
        fresh = fetch(fetch_start)
    except Exception as exc:  # noqa: BLE001 - FinMind 暫時失敗（限流、連線）時退回舊快取，卡片不消失
        if cached is None:
            raise
        print(f"⚠ {label}抓取失敗，改用快取（最新 {cached['Date'].max():%Y-%m-%d}）：{exc}")
        fresh = pd.DataFrame(columns=cached.columns)
    combined = _merge_frames(cached, fresh)
    if combined.empty:
        raise RuntimeError(f"{label}資料下載失敗")
    write_cache(cache_path, combined)
    return combined[combined["Date"] >= start_ts].reset_index(drop=True)


def load_foreign_net(start: str = FOREIGN_START_DATE, fetch=_fetch_finmind_institutional) -> pd.DataFrame:
    """從快取 + FinMind 增量抓取外資每日買賣超（Date, foreign_net，單位：元）。

    Args:
        start: 起始日期；證交所三大法人統計自 2004-04-07 起才有資料。
        fetch: 抓取函式（接受起始日期字串），測試時可替換成假資料來源。
    """
    from price_cache import CACHE_DIR

    return _load_cached_incremental(CACHE_DIR / "institutional" / "foreign_net.csv", start, fetch, "外資買賣超")


def load_trust_net(start: str = FOREIGN_START_DATE, fetch=_fetch_finmind_trust) -> pd.DataFrame:
    """從快取 + FinMind 增量抓取投信每日買賣超（Date, trust_net，單位：元），參數同 load_foreign_net。"""
    from price_cache import CACHE_DIR

    return _load_cached_incremental(CACHE_DIR / "institutional" / "trust_net.csv", start, fetch, "投信買賣超")


def find_top_foreign_net_sells(
    df: pd.DataFrame,
    foreign_df: pd.DataFrame,
    top_n: int = 10,
    years: int | None = None,
    col: str = "foreign_net",
) -> pd.DataFrame:
    """找出外資單日賣超金額前 N 名的交易日，並附上當日指數漲跌。

    Args:
        df: 含 Date、Close、prev_close、change_pct、change_pt 欄位的 DataFrame。
        foreign_df: 含 Date、foreign_net 欄位的外資買賣超 DataFrame。
        top_n: 取前幾名，預設 10。
        years: 限制近幾年，None 表示全時段。
        col: 買賣超欄位名稱，投信資料傳 "trust_net"。

    Returns:
        依賣超金額由大到小排序的交易日（col 為負值）。
    """
    d = df.dropna(subset=["change_pct"]).merge(foreign_df, on="Date", how="inner")
    d = d[d[col] < 0]
    if years is not None:
        cutoff = pd.Timestamp.now() - pd.DateOffset(years=years)
        d = d[pd.to_datetime(d["Date"]) >= cutoff]
    return d.nsmallest(top_n, col)


def find_top_foreign_net_buys(
    df: pd.DataFrame,
    foreign_df: pd.DataFrame,
    top_n: int = 10,
    years: int | None = None,
    col: str = "foreign_net",
) -> pd.DataFrame:
    """找出外資單日買超金額前 N 名的交易日，並附上當日指數漲跌（參數同 find_top_foreign_net_sells）。

    Returns:
        依買超金額由大到小排序的交易日（col 為正值）。
    """
    d = df.dropna(subset=["change_pct"]).merge(foreign_df, on="Date", how="inner")
    d = d[d[col] > 0]
    if years is not None:
        cutoff = pd.Timestamp.now() - pd.DateOffset(years=years)
        d = d[pd.to_datetime(d["Date"]) >= cutoff]
    return d.nlargest(top_n, col)


RANK_PERIODS: dict[str, int | None] = {"20y": 20, "10y": 10, "5y": 5, "all": None}


def _within_years(d: pd.DataFrame, years: int | None) -> pd.DataFrame:
    if years is None:
        return d
    cutoff = pd.Timestamp.now() - pd.DateOffset(years=years)
    return d[pd.to_datetime(d["Date"]) >= cutoff]


def _rank_of(values: pd.Series, value: float, *, smaller_first: bool) -> int:
    """value 在 values 中的名次（1 起算；同值並列取較前名次）。"""
    return int((values < value).sum() if smaller_first else (values > value).sum()) + 1


def rank_latest_day(
    df: pd.DataFrame, periods: dict[str, int | None] = RANK_PERIODS,
) -> dict | None:
    """最新交易日的漲跌在各期間的排名。

    下跌日排在「跌幅／跌點」排行、上漲日排在「漲幅／漲點」排行，
    total 為該期間同方向（下跌或上漲）的交易日數；平盤日 ranks 為空。
    """
    d = df.dropna(subset=["change_pct"])
    if d.empty:
        return None
    latest = d.iloc[-1]
    pct = float(latest["change_pct"])
    pt = float(latest["change_pt"])
    direction = "drop" if pct < 0 else "gain" if pct > 0 else "flat"
    ranks = {}
    if direction != "flat":
        is_drop = direction == "drop"
        for period, years in periods.items():
            w = _within_years(d, years)
            same = w[w["change_pct"] < 0] if is_drop else w[w["change_pct"] > 0]
            ranks[period] = {
                "pct": _rank_of(w["change_pct"], pct, smaller_first=is_drop),
                "pt": _rank_of(w["change_pt"], pt, smaller_first=is_drop),
                "total": len(same),
            }
    # 連續同方向天數與累計點數／幅度（含最新一天；平盤為 0）
    streak = 0
    streak_pt = streak_pct = 0.0
    streak_days: list[dict] = []
    if direction != "flat":
        vals = d["change_pct"].to_numpy()
        for v in reversed(vals):
            if v == 0 or (v < 0) != (pct < 0):
                break
            streak += 1
        first = d.iloc[len(d) - streak]
        streak_pt = float(latest["Close"]) - float(first["prev_close"])
        streak_pct = (float(latest["Close"]) / float(first["prev_close"]) - 1) * 100
        tail = d.iloc[len(d) - streak:]
        streak_days = [
            {"date": dt, "change_pt": round(float(a), 2), "change_pct": round(float(b), 2)}
            for dt, a, b in zip(
                tail["Date"].dt.strftime("%Y-%m-%d"), tail["change_pt"].to_numpy(), tail["change_pct"].to_numpy(),
            )
        ]
    # 目前相對歷史最高收盤的回檔（drawdown）
    closes = df.dropna(subset=["Close"])
    peak_row = closes.iloc[int(closes["Close"].to_numpy().argmax())]
    peak = float(peak_row["Close"])
    close = float(latest["Close"])
    return {
        "date": pd.Timestamp(latest["Date"]).strftime("%Y-%m-%d"),
        "close": round(close, 2),
        "change_pct": round(pct, 2),
        "change_pt": round(pt, 2),
        "direction": direction,
        "ranks": ranks,
        "streak": streak,
        "streak_pt": round(streak_pt, 2),
        "streak_pct": round(streak_pct, 2),
        "streak_days": streak_days,
        "drawdown": {
            "peak_date": pd.Timestamp(peak_row["Date"]).strftime("%Y-%m-%d"),
            "peak_close": round(peak, 2),
            "pct": round((close / peak - 1) * 100, 2),
            "pt": round(close - peak, 2),
        },
    }


def rank_latest_foreign(
    df: pd.DataFrame, foreign_df: pd.DataFrame, periods: dict[str, int | None] = RANK_PERIODS,
    col: str = "foreign_net",
) -> dict | None:
    """最新一筆外資買賣超在各期間賣超（或買超）排行中的名次。

    與 find_top_foreign_net_sells/buys 用同一份資料範圍（需有指數漲跌的交易日），
    名次可直接對照排行表；col（投信傳 "trust_net"）單位：億元（負值為賣超）。
    streak 為截至最新一天連續同方向（賣超或買超）的交易日數，含最新一天；平盤為 0；
    streak_days 為這幾天的日期與金額（億元），依日期由舊到新。
    """
    d = df.dropna(subset=["change_pct"]).merge(foreign_df, on="Date", how="inner")
    if d.empty:
        return None
    latest = d.iloc[-1]
    net = float(latest[col])
    direction = "sell" if net < 0 else "buy" if net > 0 else "flat"
    ranks = {}
    is_sell = direction == "sell"
    if direction != "flat":
        for period, years in periods.items():
            w = _within_years(d, years)
            same = w[w[col] < 0] if is_sell else w[w[col] > 0]
            ranks[period] = {
                "rank": _rank_of(same[col], net, smaller_first=is_sell),
                "total": len(same),
            }
    streak = 0
    if direction != "flat":
        for v in reversed(d[col].to_numpy()):
            if (v < 0) != is_sell or v == 0:
                break
            streak += 1
    tail = d.iloc[len(d) - streak:] if streak else d.iloc[0:0]
    streak_days = [
        {"date": date, col: round(float(v) / 1e8, 2)}
        for date, v in zip(tail["Date"].dt.strftime("%Y-%m-%d"), tail[col].to_numpy())
    ]
    return {
        "date": pd.Timestamp(latest["Date"]).strftime("%Y-%m-%d"),
        col: round(net / 1e8, 2),
        "direction": direction,
        "ranks": ranks,
        "streak": streak,
        "streak_days": streak_days,
    }


def institutional_yearly_net(inst_df: pd.DataFrame, col: str = "foreign_net") -> list[dict]:
    """法人（外資或投信，col="trust_net"）每年買賣超合計（依年份由舊到新，最後一年為今年至今）。

    net 單位：億元（負值為賣超）；buy_days／sell_days 為當年買超／賣超的交易日數。
    """
    d = inst_df.dropna(subset=[col])
    if d.empty:
        return []
    year = pd.to_datetime(d["Date"]).dt.year
    g = d.groupby(year)[col]
    out = pd.DataFrame({
        "net": g.sum(),
        "buy_days": g.apply(lambda s: int((s > 0).sum())),
        "sell_days": g.apply(lambda s: int((s < 0).sum())),
    })
    return [
        {
            "year": int(str(y)),
            "net": round(float(r.net) / 1e8, 2),
            "buy_days": int(r.buy_days),
            "sell_days": int(r.sell_days),
        }
        for y, r in out.iterrows()
    ]


def _parse_finmind_margin(payload: dict) -> pd.DataFrame:
    """解析 FinMind「TaiwanStockTotalMarginPurchaseShortSale」，取全市場每日融資金額。

    只看 name == "MarginPurchaseMoney"（融資金額，單位：元）；
    margin_change 為今日餘額 - 前日餘額（正值為增加）。

    Returns:
        含 Date、margin_balance、margin_change 欄位（單位：元）的 DataFrame；查無資料回傳空表。
    """
    columns = ["Date", "margin_balance", "margin_change"]
    rows = [r for r in payload.get("data") or [] if r.get("name") == "MarginPurchaseMoney"]
    if not rows:
        return pd.DataFrame(columns=columns)
    raw = pd.DataFrame(rows)
    raw["Date"] = pd.to_datetime(raw["date"])
    raw["margin_balance"] = raw["TodayBalance"].astype(float)
    raw["margin_change"] = raw["margin_balance"] - raw["YesBalance"].astype(float)
    return raw.drop_duplicates("Date", keep="last").sort_values("Date").reset_index(drop=True)[columns]


def _fetch_finmind_margin(start: str) -> pd.DataFrame:
    return _parse_finmind_margin(_fetch_finmind("TaiwanStockTotalMarginPurchaseShortSale", start))


def load_margin_history(start: str = MARGIN_START_DATE, fetch=_fetch_finmind_margin) -> pd.DataFrame:
    """從快取 + FinMind 增量抓取全市場每日融資餘額與增減（Date, margin_balance, margin_change，單位：元）。

    fetch: 抓取函式（接受起始日期字串），測試時可替換成假資料來源。
    """
    from price_cache import CACHE_DIR

    return _load_cached_incremental(CACHE_DIR / "institutional" / "margin.csv", start, fetch, "融資餘額")


def find_top_margin_changes(
    df: pd.DataFrame,
    margin_df: pd.DataFrame,
    top_n: int = 10,
    years: int | None = None,
    *,
    increase: bool,
) -> pd.DataFrame:
    """找出融資單日增加（increase=True）或減少金額前 N 名的交易日，並附上當日指數漲跌。

    Args:
        df: 含 Date、Close、prev_close、change_pct、change_pt 欄位的 DataFrame。
        margin_df: 含 Date、margin_balance、margin_change 欄位的融資 DataFrame。
        years: 限制近幾年，None 表示全時段。
    """
    d = df.dropna(subset=["change_pct"]).merge(margin_df, on="Date", how="inner")
    d = _within_years(d, years)
    if increase:
        return d[d["margin_change"] > 0].nlargest(top_n, "margin_change")
    return d[d["margin_change"] < 0].nsmallest(top_n, "margin_change")


def rank_latest_margin(df: pd.DataFrame, margin_df: pd.DataFrame) -> dict | None:
    """最新一天的融資餘額增減，及其在全時融資增加（或減少）排行中的名次。

    與 find_top_margin_changes 用同一份資料範圍（需有指數漲跌的交易日），名次可直接對照排行表；
    balance／change 單位：億元。持平時 rank／total 為 None。
    streak 為截至最新一天連續同方向（增加或減少）的交易日數，含最新一天；持平為 0；
    streak_days 為這幾天的日期與增減金額（億元），依日期由舊到新。
    """
    d = df.dropna(subset=["change_pct"]).merge(margin_df, on="Date", how="inner")
    if d.empty:
        return None
    latest = d.iloc[-1]
    change = float(latest["margin_change"])
    rank = total = None
    if change != 0:
        is_drop = change < 0
        same = d[d["margin_change"] < 0] if is_drop else d[d["margin_change"] > 0]
        rank = _rank_of(same["margin_change"], change, smaller_first=is_drop)
        total = len(same)
    streak = 0
    if change != 0:
        for v in reversed(d["margin_change"].to_numpy()):
            if v == 0 or (v < 0) != (change < 0):
                break
            streak += 1
    tail = d.iloc[len(d) - streak:] if streak else d.iloc[0:0]
    streak_days = [
        {"date": date, "change": round(float(v) / 1e8, 2)}
        for date, v in zip(tail["Date"].dt.strftime("%Y-%m-%d"), tail["margin_change"].to_numpy())
    ]
    # 融資餘額在歷史上 ±1% 內的最近／最早一天（不含最新一天）
    bal = float(latest["margin_balance"])
    prior = d.iloc[:-1]
    hit = prior[(prior["margin_balance"] / bal - 1).abs() <= 0.01] if bal else prior.iloc[0:0]
    fmt = lambda r: {  # noqa: E731
        "date": pd.Timestamp(r["Date"]).strftime("%Y-%m-%d"),
        "balance": round(float(r["margin_balance"]) / 1e8, 2),
        "close": round(float(r["Close"]), 2),
    }
    return {
        "date": pd.Timestamp(latest["Date"]).strftime("%Y-%m-%d"),
        "same_level": {
            "count": len(hit),
            "today": fmt(latest),
            "latest": fmt(hit.iloc[-1]) if len(hit) else None,
            "earliest": fmt(hit.iloc[0]) if len(hit) else None,
        },
        "balance": round(float(latest["margin_balance"]) / 1e8, 2),
        "change": round(change / 1e8, 2),
        "rank": rank,
        "total": total,
        "streak": streak,
        "streak_days": streak_days,
    }


def margin_monthly(df: pd.DataFrame, margin_df: pd.DataFrame) -> list[dict]:
    """融資每月彙總（由舊到新，最後一個月為本月至今）。

    net：當月融資餘額增減合計、balance：月底餘額（皆億元）；up_days／down_days 為
    餘額增加／減少的交易日數；index_pct 為加權指數當月漲跌%（月底收盤相對上月底收盤，
    無上月資料為 None）。
    """
    m = margin_df.dropna(subset=["margin_change"]).copy()
    if m.empty:
        return []
    m["ym"] = pd.to_datetime(m["Date"]).dt.to_period("M")
    g = m.groupby("ym")
    out = pd.DataFrame({
        "net": g["margin_change"].sum(),
        "balance": g["margin_balance"].last(),
        "up_days": g["margin_change"].apply(lambda s: int((s > 0).sum())),
        "down_days": g["margin_change"].apply(lambda s: int((s < 0).sum())),
    })
    c = df.dropna(subset=["Close"]).copy()
    c["ym"] = pd.to_datetime(c["Date"]).dt.to_period("M")
    month_close = c.groupby("ym")["Close"].last()
    idx_pct = (month_close.pct_change() * 100).reindex(out.index).tolist()
    return [
        {
            "month": str(ym),
            "net": round(float(r.net) / 1e8, 2),
            "balance": round(float(r.balance) / 1e8, 2),
            "up_days": int(r.up_days),
            "down_days": int(r.down_days),
            "index_pct": None if pd.isna(pct) else round(float(pct), 2),
        }
        for (ym, r), pct in zip(out.iterrows(), idx_pct)
    ]


def index_monthly(df: pd.DataFrame) -> list[dict]:
    """加權指數每月漲跌（由舊到新，最後一個月為本月至今）。

    close 為月底（或最新）收盤；pct 為相對上月底收盤的漲跌%，第一個月無上月資料為 None。
    """
    c = df.dropna(subset=["Close"]).copy()
    c["ym"] = pd.to_datetime(c["Date"]).dt.to_period("M")
    close = c.groupby("ym")["Close"].last()
    pct = close.pct_change() * 100
    return [
        {
            "month": str(ym),
            "close": round(float(v), 2),
            "pct": None if pd.isna(p) else round(float(p), 2),
        }
        for (ym, v), p in zip(close.items(), pct.tolist())
    ]


# 國安基金歷次護盤（來源：TVBS 整理自財政部公告；金額、損益單位億元）
# 2008 進場日各媒體有 9/18、9/19 兩說，採 9/18；第 9 次出場取護盤結束日（全數出清為 2026-05-06）
NSF_EPISODES: list[dict] = [
    {"entry": "2000-03-16", "exit": "2000-03-20", "amount": 542.0, "profit": -500.0},
    {"entry": "2000-10-03", "exit": "2000-11-15", "amount": 1227.0, "profit": 226.0},
    {"entry": "2004-05-20", "exit": "2004-06-01", "amount": 16.0, "profit": 35.0},
    {"entry": "2008-09-18", "exit": "2008-12-17", "amount": 600.0, "profit": 319.0},
    {"entry": "2011-12-21", "exit": "2012-04-20", "amount": 424.0, "profit": 37.0},
    {"entry": "2015-08-25", "exit": "2016-04-12", "amount": 196.58, "profit": 12.0},
    {"entry": "2020-03-20", "exit": "2020-10-12", "amount": 7.57, "profit": 2.58},
    {"entry": "2022-07-13", "exit": "2023-04-13", "amount": 545.08, "profit": 83.0},
    {"entry": "2025-04-09", "exit": "2026-01-12", "amount": 122.5, "profit": 99.32},
    # 第 10 次：2026-11-06 決議，11-09 起執行；退場後補上 exit／amount／profit
    {"entry": "2026-11-09", "exit": None, "amount": None, "profit": None},
]


def nsf_episodes(df: pd.DataFrame) -> list[dict]:
    """國安基金歷次進出場，附報酬率（損益 ÷ 動用金額）與進出場日加權指數收盤、期間指數漲跌%。

    尚未退場的那次 exit／amount／profit／return_pct／exit_close 為 None，index_pct 算到最新收盤。
    """
    d = df.dropna(subset=["Close"]).sort_values("Date")

    def close_on(day: str) -> float | None:
        prior = d[d["Date"] <= pd.Timestamp(day)]
        return float(prior.iloc[-1]["Close"]) if not prior.empty else None

    out = []
    for i, e in enumerate(NSF_EPISODES, start=1):
        c0 = close_on(e["entry"])
        c1 = close_on(e["exit"]) if e["exit"] else None
        end = c1 if e["exit"] else (float(d.iloc[-1]["Close"]) if c0 else None)
        out.append({
            "no": i, **e,
            "return_pct": round(e["profit"] / e["amount"] * 100, 2) if e["amount"] else None,
            "entry_close": c0, "exit_close": c1,
            "index_pct": round((end / c0 - 1) * 100, 2) if c0 and end else None,
        })
    return out


SAME_LEVEL_TOLERANCE = 0.01  # 收盤相差 ±1% 以內算同一點位


def index_same_level(df: pd.DataFrame, etfs: dict[str, pd.DataFrame] | None = None) -> dict | None:
    """最新收盤點位，在歷史上「收盤在 ±1% 以內」的最近一天與最早一天（不含最新一天），附當天收盤。

    etfs（代號 → 含 Date、Close 的 DataFrame，這裡傳 00631L、0050）：最新一天與 latest/earliest 另附
    etfs = {代號: 當天收盤}（查無該日為 None）。
    count 為符合的歷史交易日數；從未出現過時 latest/earliest 為 None；all_time_high 表示最新收盤是否為歷史新高
    （count 為 0 不代表新高：指數也可能跳空越過這個點位）。
    """
    d = df.dropna(subset=["Close"])
    if d.empty:
        return None
    last = d.iloc[-1]
    close = float(last["Close"])
    hit = d.iloc[:-1]
    hit = hit[(hit["Close"] / close - 1).abs() <= SAME_LEVEL_TOLERANCE]
    closes_by_code = {
        code: {pd.Timestamp(t).strftime("%Y-%m-%d"): round(float(c), 2)
               for t, c in zip(e["Date"], e["Close"]) if pd.notna(c)}
        for code, e in (etfs or {}).items()
    }

    def etf_on(day: str) -> dict:
        return {code: closes.get(day) for code, closes in closes_by_code.items()}

    def fmt(r) -> dict:
        day = pd.Timestamp(r["Date"]).strftime("%Y-%m-%d")
        return {"date": day, "close": round(float(r["Close"]), 2), "etfs": etf_on(day)}

    return {
        "date": pd.Timestamp(last["Date"]).strftime("%Y-%m-%d"),
        "close": round(close, 2),
        "etfs": etf_on(pd.Timestamp(last["Date"]).strftime("%Y-%m-%d")),
        "count": len(hit),
        "all_time_high": bool(close >= float(d.iloc[:-1]["Close"].max())) if len(d) > 1 else True,
        "latest": fmt(hit.iloc[-1]) if len(hit) else None,
        "earliest": fmt(hit.iloc[0]) if len(hit) else None,
    }


LEVERAGED_2X_ETFS: dict[str, str] = {
    "00631L": "元大台灣50正2",
    "00663L": "國泰臺灣加權正2",
    "00675L": "富邦臺灣加權正2",
    "00685L": "群益臺灣加權正2",
}


def _margin_streak(rows: list[dict]) -> dict | None:
    """FinMind 個股融資資料（依日期排序）→ 最新融資餘額（張）、增減、連續增加／減少天數與逐日明細。"""
    if not rows:
        return None
    changes = [(r["date"], int(r["MarginPurchaseTodayBalance"]) - int(r["MarginPurchaseYesterdayBalance"]))
               for r in rows]
    last = changes[-1][1]
    streak = 0
    if last:
        for _, c in reversed(changes):
            if c == 0 or (c < 0) != (last < 0):
                break
            streak += 1
    return {
        "date": rows[-1]["date"],
        "balance": int(rows[-1]["MarginPurchaseTodayBalance"]),
        "change": last,
        "streak": streak,
        "streak_days": [{"date": d, "change": c} for d, c in changes[len(changes) - streak:]] if streak else [],
    }


def load_leveraged_margin(days: int = 120) -> list[dict]:
    """四檔正 2 ETF 的融資餘額（張）與連續增減，不快取；單檔失敗略過。"""
    import requests  # pylint: disable=import-outside-toplevel
    import yfinance as yf  # pylint: disable=import-outside-toplevel

    start = (pd.Timestamp.now() - pd.Timedelta(days=days)).strftime("%Y-%m-%d")
    out = []
    for code, name in LEVERAGED_2X_ETFS.items():
        try:
            resp = requests.get(FINMIND_API_URL, timeout=60, params={
                "dataset": "TaiwanStockMarginPurchaseShortSale", "data_id": code, "start_date": start})
            resp.raise_for_status()
            info = _margin_streak(sorted(resp.json().get("data") or [], key=lambda r: r["date"]))
        except Exception as exc:  # noqa: BLE001 - 單檔失敗不影響其他檔
            print(f"⚠ {code} 融資資料失敗：{exc}")
            continue
        if info:
            out.append({"code": code, "name": name, **info})
    return out


def _twse_num(value) -> float | None:
    """TWSE 數字字串（含千分位逗號，無資料為 "--" 或空字串）轉 float。"""
    try:
        return float(str(value).replace(",", "").strip())
    except ValueError:
        return None


def _find_twse_table(payload: dict, *fields: str) -> dict | None:
    """在 TWSE rwd API 的 tables 中找出欄位名稱包含所有 fields 的第一張表。"""
    for table in payload.get("tables") or []:
        names = [f.strip() for f in table.get("fields") or []]
        if all(f in names for f in fields):
            return {"fields": names, "data": table.get("data") or []}
    return None


def _calc_margin_maintenance(margin_payload: dict, quotes_payload: dict) -> float | None:
    """以 TWSE 當日資料估算上市大盤融資維持率（%）。

    維持率 = Σ(各股融資今日餘額〔張〕× 1000 × 收盤價) ÷ 融資金額今日餘額〔仟元 × 1000〕。
    扣除 ETF（代號 00 開頭）：分子不計 ETF 融資市值；TWSE 只公布全市場融資金額，
    ETF 部分的融資金額以其市值 × ETF_MARGIN_LOAN_RATIO 估算後自分母扣除。
    當日無收盤價（未成交）的個股略過；資料不齊回傳 None。
    """
    summary = _find_twse_table(margin_payload, "項目", "今日餘額")
    per_stock = _find_twse_table(margin_payload, "代號", "今日餘額")
    quotes = _find_twse_table(quotes_payload, "證券代號", "收盤價")
    if not (summary and per_stock and quotes):
        return None

    bal_col = summary["fields"].index("今日餘額")
    amount = next(
        (_twse_num(r[bal_col]) for r in summary["data"] if str(r[0]).startswith("融資金額")),
        None,
    )
    if not amount:
        return None

    code_col, close_col = quotes["fields"].index("證券代號"), quotes["fields"].index("收盤價")
    prices = {str(r[code_col]).strip(): _twse_num(r[close_col]) for r in quotes["data"]}

    # 彙總表有融資、融券兩組「今日餘額」，第一個是融資
    lots_col = per_stock["fields"].index("今日餘額")
    value = etf_value = 0.0
    for r in per_stock["data"]:
        code = str(r[0]).strip()
        lots, price = _twse_num(r[lots_col]), prices.get(code)
        if lots and price:
            if code.startswith(ETF_CODE_PREFIX):
                etf_value += lots * price
            else:
                value += lots * price
    amount -= etf_value * ETF_MARGIN_LOAN_RATIO
    return round(value / amount * 100, 2) if value and amount > 0 else None


def _fetch_twse_json(url: str, params: dict) -> dict:
    import requests  # pylint: disable=import-outside-toplevel

    resp = requests.get(url, params={**params, "response": "json"}, timeout=30)
    resp.raise_for_status()
    return resp.json()


def load_margin_maintenance(
    max_days: int = 14, fetch=_fetch_twse_json, today: pd.Timestamp | None = None, pause: float = 1.5,
) -> dict | None:
    """從 TWSE 往回找最近兩個交易日，計算最新的大盤融資維持率與前一交易日的差。

    fetch: 接受 (url, params) 回傳 payload 的函式，測試時可替換成假資料來源。
    pause: 每次查詢間隔秒數（TWSE 有頻率限制）。
    """
    day = (today or pd.Timestamp.now(tz="Asia/Taipei")).normalize()
    found: list[tuple[str, float]] = []
    for _ in range(max_days):
        date_str = day.strftime("%Y%m%d")
        margin = fetch(TWSE_MARGIN_URL, {"date": date_str, "selectType": "ALL"})
        if margin.get("stat") == "OK":
            time.sleep(pause)
            quotes = fetch(TWSE_DAILY_QUOTES_URL, {"date": date_str, "type": "ALLBUT0999"})
            ratio = _calc_margin_maintenance(margin, quotes)
            if ratio is not None:
                found.append((day.strftime("%Y-%m-%d"), ratio))
                if len(found) == 2:
                    break
        time.sleep(pause)
        day -= pd.Timedelta(days=1)
    if not found:
        return None
    date, ratio = found[0]
    change = round(ratio - found[1][1], 2) if len(found) > 1 else None
    return {"date": date, "ratio": ratio, "change": change}


def load_latest_margin(load_margin, load_maintenance=load_margin_maintenance) -> dict | None:
    """最新一天的全市場融資餘額增減（FinMind）與上市大盤融資維持率（TWSE 自行計算），首頁摘要卡用。

    兩份資料各自抓，其中一份失敗另一份仍會輸出（失敗的欄位為 None）；都失敗則回傳 None。
    load_margin: 回傳融資增減 dict（rank_latest_margin 的結果）的函式；
    load_maintenance: 回傳維持率 dict 的函式。測試時皆可替換成假資料來源。
    """
    result: dict = {"margin": None, "maintenance": None}
    for key, load in (("margin", load_margin), ("maintenance", load_maintenance)):
        try:
            result[key] = load()
        except Exception as exc:  # noqa: BLE001 - 單一資料源失敗不影響另一個
            print(f"⚠ 融資{'維持率' if key == 'maintenance' else '餘額'}下載失敗：{exc}")
    return result if any(result.values()) else None


def load_from_csv(path: str) -> pd.DataFrame:
    """從 CSV 檔案讀取台股加權指數歷史資料。

    支援兩種格式：
      - 台灣證交所格式：日期欄位為民國年（如 114/04/07）
      - 標準格式：Date, Close（西元年）

    Args:
        path: CSV 檔案路徑。

    Returns:
        包含 Date、Close 欄位的 DataFrame。

    Raises:
        FileNotFoundError: 檔案不存在。
        ValueError: 無法解析欄位。
    """
    print(f"📂 讀取 CSV 檔案：{path}")
    raw = pd.read_csv(path, encoding="utf-8-sig")
    print(f"   原始欄位：{list(raw.columns)}")

    # 嘗試判斷欄位名稱（兼容證交所格式與一般格式）
    col_map = _detect_columns(raw)
    df = raw[[col_map["date"], col_map["close"]]].copy()
    df.columns = ["Date", "Close"]

    # 處理民國年（如 114/04/07 → 2025-04-07）
    df["Date"] = df["Date"].astype(str).apply(_parse_roc_or_ad_date)
    df = df.dropna(subset=["Date"])

    # 清理 Close（去除千分位逗號）
    df["Close"] = (
        df["Close"].astype(str).str.replace(",", "", regex=False).astype(float)
    )

    df = df.sort_values("Date").reset_index(drop=True)
    print(f"✅ 讀取完成，共 {len(df):,} 筆交易日資料")
    return df


def _detect_columns(df: pd.DataFrame) -> dict[str, str]:
    """自動偵測日期與收盤價欄位名稱。

    Args:
        df: 原始 DataFrame。

    Returns:
        含 date、close 鍵的欄位名稱對照字典。

    Raises:
        ValueError: 無法找到所需欄位。
    """
    columns_lower = {col.lower().strip(): col for col in df.columns}

    date_candidates = ["日期", "date", "年月日"]
    close_candidates = ["收盤指數", "close", "收盤", "closing index", "指數"]

    date_col = next(
        (columns_lower[k] for k in date_candidates if k in columns_lower), None
    )
    close_col = next(
        (columns_lower[k] for k in close_candidates if k in columns_lower), None
    )

    if not date_col:
        raise ValueError(
            f"找不到日期欄位，現有欄位：{list(df.columns)}\n"
            "請確認欄位名稱含有「日期」或「Date」。"
        )
    if not close_col:
        raise ValueError(
            f"找不到收盤指數欄位，現有欄位：{list(df.columns)}\n"
            "請確認欄位名稱含有「收盤指數」或「Close」。"
        )

    return {"date": date_col, "close": close_col}


def _parse_roc_or_ad_date(date_str: str) -> pd.Timestamp | None:
    """解析民國年或西元年日期字串。

    Args:
        date_str: 日期字串，如 "114/04/07" 或 "2025-04-07"。

    Returns:
        pd.Timestamp 或 None（解析失敗時）。
    """
    date_str = date_str.strip()

    # 民國年格式：114/04/07 或 114/4/7
    if "/" in date_str:
        parts = date_str.split("/")
        if len(parts) == 3:
            try:
                year = int(parts[0])
                # 民國年轉西元（民國 < 200 時視為民國年）
                if year < 200:
                    year += 1911
                return pd.Timestamp(f"{year}-{int(parts[1]):02d}-{int(parts[2]):02d}")
            except ValueError:
                return None

    # 嘗試標準 pandas 解析
    try:
        return pd.Timestamp(date_str)
    except (ValueError, TypeError):
        return None


# ── 分析核心 ──────────────────────────────────────────────────────────────────


def calculate_daily_returns(df: pd.DataFrame) -> pd.DataFrame:
    """計算每日漲跌幅。

    Args:
        df: 含 Date、Close 欄位的 DataFrame。

    Returns:
        新增 prev_close、change_pct 欄位的 DataFrame。
    """
    df = df.sort_values("Date").copy()
    df["prev_close"] = df["Close"].shift(1)
    df["change_pct"] = (df["Close"] - df["prev_close"]) / df["prev_close"] * 100
    df["change_pt"] = df["Close"] - df["prev_close"]
    return df


def find_big_drops(
    df: pd.DataFrame,
    threshold: float = DEFAULT_THRESHOLD,
) -> pd.DataFrame:
    """篩選單日跌幅超過門檻的交易日。

    Args:
        df: 含 change_pct 欄位的 DataFrame。
        threshold: 跌幅門檻（正數，如 5 代表 >= 5%）。

    Returns:
        符合條件的交易日 DataFrame，依跌幅由大到小排序。
    """
    drops = df[df["change_pct"] <= -threshold].copy()
    drops = drops.sort_values("change_pct")  # 最慘在前
    return drops


def find_top_drops(
    df: pd.DataFrame,
    top_n: int = 10,
    years: int | None = None,
) -> pd.DataFrame:
    """找出前 N 大單日跌幅的交易日。

    Args:
        df: 含 change_pct 欄位的 DataFrame。
        top_n: 取前幾名，預設 10。
        years: 限制近幾年，None 表示全時段。

    Returns:
        前 N 大跌幅交易日，依跌幅由大到小排序。
    """
    d = df.dropna(subset=["change_pct"]).copy()
    if years is not None:
        cutoff = pd.Timestamp.now() - pd.DateOffset(years=years)
        d = d[pd.to_datetime(d["Date"]) >= cutoff]
    return d.nsmallest(top_n, "change_pct")


def find_top_gains(
    df: pd.DataFrame,
    top_n: int = 10,
    years: int | None = None,
) -> pd.DataFrame:
    """找出前 N 大單日漲幅的交易日。

    Args:
        df: 含 change_pct 欄位的 DataFrame。
        top_n: 取前幾名，預設 10。
        years: 限制近幾年，None 表示全時段。

    Returns:
        前 N 大漲幅交易日，依漲幅由大到小排序。
    """
    d = df.dropna(subset=["change_pct"]).copy()
    if years is not None:
        cutoff = pd.Timestamp.now() - pd.DateOffset(years=years)
        d = d[pd.to_datetime(d["Date"]) >= cutoff]
    return d.nlargest(top_n, "change_pct")


def find_top_point_drops(
    df: pd.DataFrame,
    top_n: int = 10,
    years: int | None = None,
) -> pd.DataFrame:
    """找出前 N 大單日跌點的交易日。"""
    d = df.dropna(subset=["change_pt"]).copy()
    if years is not None:
        cutoff = pd.Timestamp.now() - pd.DateOffset(years=years)
        d = d[pd.to_datetime(d["Date"]) >= cutoff]
    return d.nsmallest(top_n, "change_pt")


def find_top_point_gains(
    df: pd.DataFrame,
    top_n: int = 10,
    years: int | None = None,
) -> pd.DataFrame:
    """找出前 N 大單日漲點的交易日。"""
    d = df.dropna(subset=["change_pt"]).copy()
    if years is not None:
        cutoff = pd.Timestamp.now() - pd.DateOffset(years=years)
        d = d[pd.to_datetime(d["Date"]) >= cutoff]
    return d.nlargest(top_n, "change_pt")


# ── 輸出報表 ──────────────────────────────────────────────────────────────────


def format_report(drops: pd.DataFrame, threshold: float) -> str:
    """產生純文字報表。

    Args:
        drops: 篩選後的跌幅 DataFrame。
        threshold: 使用的門檻值。

    Returns:
        格式化後的報表字串。
    """
    lines = [
        "=" * 65,
        f"  台股加權指數 單日跌幅 ≥ {threshold:.1f}% 的交易日",
        f"  共 {len(drops)} 筆",
        "=" * 65,
        f"{'#':<4} {'日期':<12} {'收盤指數':>10} {'前日收盤':>10} {'跌幅':>8}  事件",
        "-" * 65,
    ]

    for rank, (_, row) in enumerate(drops.iterrows(), start=1):
        date_str = pd.Timestamp(row["Date"]).strftime("%Y-%m-%d")
        event = KNOWN_EVENTS.get(date_str, "")
        lines.append(
            f"{rank:<4} {date_str:<12} "
            f"{row['Close']:>10,.2f} "
            f"{row['prev_close']:>10,.2f} "
            f"{row['change_pct']:>7.2f}%  {event}"
        )

    lines += [
        "-" * 65,
        "",
        "依年份統計：",
    ]

    drops_copy = drops.copy()
    drops_copy["Year"] = pd.to_datetime(drops_copy["Date"]).dt.year
    yearly = drops_copy.groupby("Year").size().sort_index()
    for year, count in yearly.items():
        lines.append(f"  {year}：{count} 次")

    lines.append("=" * 65)
    return "\n".join(lines)


def save_csv(drops: pd.DataFrame, output_path: str) -> None:
    """將結果存成 CSV。

    Args:
        drops: 篩選後的 DataFrame。
        output_path: 輸出路徑。
    """
    out = drops[["Date", "Close", "prev_close", "change_pct"]].copy()
    out.columns = ["日期", "收盤指數", "前日收盤", "跌幅(%)"]
    out["日期"] = pd.to_datetime(out["日期"]).dt.strftime("%Y-%m-%d")
    out["跌幅(%)"] = out["跌幅(%)"].round(2)
    out.to_csv(output_path, index=False, encoding="utf-8-sig")
    print(f"💾 結果已存至：{output_path}")


# ── 空頭市場偵測 ──────────────────────────────────────────────────────────────

# 主要空頭事件（鍵為高點的 YYYY-MM）
BEAR_MARKET_EVENTS: dict[str, str] = {
    "1990-02": "台灣股市泡沫崩潰（高點 12,682 點）",
    "1994-01": "升息週期引發修正",
    "1997-08": "亞洲金融風暴",
    "1999-07": "李登輝「兩國論」引發台海緊張",
    "2000-02": "科技泡沫崩潰（dot-com bubble）",
    "2002-04": "全球科技股二次探底、美國企業會計醜聞",
    "2003-01": "美伊戰爭前夕、SARS 疫情",
    "2004-03": "319 槍擊案選舉爭議、中國宏觀調控",
    "2007-10": "全球金融海嘯（雷曼兄弟破產）",
    "2010-12": "歐洲主權債務危機",
    "2011-01": "歐洲主權債務危機",
    "2011-02": "歐洲主權債務危機、美國信評遭調降",
    "2015-04": "中國股市崩盤，全球景氣疑慮",
    "2015-05": "中國股市崩盤，全球景氣疑慮",
    "2018-01": "美中貿易戰升溫",
    "2018-09": "美中貿易戰持續升溫",
    "2020-01": "COVID-19 疫情全球蔓延",
    "2022-01": "聯準會升息縮表打通膨",
    "2024-07": "日圓套利平倉＋川普對等關稅衝擊",
    "2025-01": "川普對等關稅衝擊",
    "2025-02": "川普對等關稅衝擊",
}


def find_bear_markets(df: pd.DataFrame, threshold: float = 0.20) -> list[dict]:
    """找出所有高點到低點跌幅 >= threshold 的空頭市場。

    預設以收盤價認定（網站只傳 Date、Close）；df 若含 High／Low 欄位則改以盤中
    高低價認定：高點取當日最高價、低點取當日最低價，回本以最高價重新觸及高點為準。

    演算法：
      1. 從 search_from 掃描，更新高點直到出現 >= threshold 跌幅 → 確認空頭
      2. 繼續掃描找低點（直到恢復至高點水準或資料結束）
      3. 下一輪從低點之後繼續（確保中間的次級空頭也被捕捉）

    Returns:
        每個空頭的 dict：peak_date, peak_value, trough_date, trough_value,
        drop_pct, bear_days（空頭期間：高點→低點日曆天數）, recovery_date,
        recovery_days（回本天數：高點→重新站回高點的日曆天數）, event
    """
    close = df["Close"].reset_index(drop=True).astype(float)
    high = (
        df["High"].reset_index(drop=True).astype(float).fillna(close)
        if "High" in df else close
    )
    low = (
        df["Low"].reset_index(drop=True).astype(float).fillna(close)
        if "Low" in df else close
    )
    dates = pd.to_datetime(df["Date"]).reset_index(drop=True)
    n = len(close)
    bears: list[dict] = []
    search_from = 0

    while search_from < n - 1:
        peak_i = search_from
        peak_p = float(high[search_from])
        found_bear = False

        for j in range(search_from + 1, n):
            # 先以「之前的高點」檢查當日最低價，再用當日最高價更新高點
            if (float(low[j]) - peak_p) / peak_p <= -threshold:
                found_bear = True
                break
            if float(high[j]) > peak_p:
                peak_i = j
                peak_p = float(high[j])

        if not found_bear:
            break

        # 找低點：從高點往後掃，直到回到高點水準或資料結束
        trough_i = peak_i
        trough_p = peak_p
        recovery_i: int | None = None

        for k in range(peak_i + 1, n):
            if float(low[k]) < trough_p:
                trough_p = float(low[k])
                trough_i = k
            if float(high[k]) >= peak_p:
                recovery_i = k
                break

        drop_pct = (trough_p - peak_p) / peak_p * 100
        peak_date = dates[peak_i]
        trough_date = dates[trough_i]
        ym = peak_date.strftime("%Y-%m")

        bears.append(
            {
                "peak_date": peak_date.strftime("%Y-%m-%d"),
                "peak_value": round(peak_p, 2),
                "trough_date": trough_date.strftime("%Y-%m-%d"),
                "trough_value": round(trough_p, 2),
                "drop_pct": round(drop_pct, 2),
                "bear_days": int((trough_date - peak_date).days),
                "recovery_date": (
                    dates[recovery_i].strftime("%Y-%m-%d")
                    if recovery_i is not None
                    else None
                ),
                "recovery_days": (
                    int((dates[recovery_i] - peak_date).days)
                    if recovery_i is not None
                    else None
                ),
                "event": BEAR_MARKET_EVENTS.get(ym, ""),
            }
        )

        # 從低點之後繼續，確保中間的次級空頭也被捕捉
        search_from = trough_i + 1

    return bears


# ── 連續漲跌天數 ──────────────────────────────────────────────────────────────


def find_longest_streaks(df: pd.DataFrame, top_n: int = 10) -> dict[str, list[dict]]:
    """找出連續上漲／連續下跌天數最長的區間。

    連續的定義：change_pct 同號（正為上漲、負為下跌，0 視為中斷）。

    Args:
        df: 含 Date、Close、prev_close、change_pct 欄位的 DataFrame（需先呼叫
            calculate_daily_returns）。
        top_n: 各方向取前幾名。

    Returns:
        {"up": [...], "down": [...]}，每筆包含 start_date、end_date、days、
        cumulative_pct（區間累積漲跌幅%）。依天數由多到少排序，同天數時
        依累積漲跌幅排序（up 取最大漲幅在前，down 取最大跌幅在前）。
    """
    d = df.dropna(subset=["change_pct"]).reset_index(drop=True)
    n = len(d)
    changes = d["change_pct"].to_numpy(dtype=float)
    closes = d["Close"].to_numpy(dtype=float)
    prev_closes = d["prev_close"].to_numpy(dtype=float)
    dates = d["Date"].dt.strftime("%Y-%m-%d").tolist()

    streaks: list[dict] = []
    i = 0
    while i < n:
        change = float(changes[i])
        sign = 1 if change > 0 else (-1 if change < 0 else 0)
        if sign == 0:
            i += 1
            continue

        j = i
        while j + 1 < n:
            next_change = float(changes[j + 1])
            next_sign = 1 if next_change > 0 else (-1 if next_change < 0 else 0)
            if next_sign != sign:
                break
            j += 1

        start_close = float(prev_closes[i])
        end_close = float(closes[j])
        streaks.append({
            "direction": "up" if sign > 0 else "down",
            "start_date": dates[i],
            "end_date": dates[j],
            "days": j - i + 1,
            "cumulative_pct": round((end_close - start_close) / start_close * 100, 2),
        })
        i = j + 1

    up = sorted(
        (s for s in streaks if s["direction"] == "up"),
        key=lambda s: (-s["days"], -s["cumulative_pct"]),
    )[:top_n]
    down = sorted(
        (s for s in streaks if s["direction"] == "down"),
        key=lambda s: (-s["days"], s["cumulative_pct"]),
    )[:top_n]
    return {"up": up, "down": down}


# ── 大跌後報酬統計 ────────────────────────────────────────────────────────────


def analyze_post_drop_returns(
    df: pd.DataFrame,
    threshold: float = DEFAULT_THRESHOLD,
    horizons: tuple[int, ...] = (1, 5, 20, 60, 240),
) -> dict:
    """統計單日跌幅 >= threshold 之後 N 個交易日的報酬與勝率。

    以大跌當日收盤價為基準（模擬「當天收盤價接刀」），計算之後第 N 個
    交易日收盤價的報酬率；用於回答「大跌後該不該進場」。

    Args:
        df: 含 Date、Close、change_pct 欄位的 DataFrame（需先呼叫
            calculate_daily_returns）。
        threshold: 跌幅門檻（正數，如 5 代表 >= 5%）。
        horizons: 要統計的交易日數列表。

    Returns:
        {"threshold": float, "sample_size": int, "horizons": [
            {"days": int, "avg_return_pct": float, "median_return_pct": float,
             "win_rate_pct": float, "sample_size": int,
             "events": [{"date": str, "drop_pct": float, "return_pct": float}, ...]}
            | {"days": int, "sample_size": 0}
            ...
        ]}
    """
    d = df.dropna(subset=["change_pct"]).reset_index(drop=True)
    closes = d["Close"].to_numpy()
    dates = d["Date"].to_numpy()
    change_pcts = d["change_pct"].to_numpy()
    n = len(d)
    drop_indices = d.index[d["change_pct"] <= -threshold].tolist()

    horizon_stats = []
    for h in horizons:
        events = [
            {
                "date": pd.Timestamp(dates[i]).strftime("%Y-%m-%d"),
                "drop_pct": round(float(change_pcts[i]), 2),
                "return_pct": round(float((closes[i + h] - closes[i]) / closes[i] * 100), 2),
            }
            for i in drop_indices
            if i + h < n
        ]
        if events:
            s = pd.Series([e["return_pct"] for e in events])
            horizon_stats.append({
                "days": h,
                "avg_return_pct": round(float(s.mean()), 2),
                "median_return_pct": round(float(s.median()), 2),
                "win_rate_pct": round(float((s > 0).mean() * 100), 2),
                "sample_size": len(events),
                "events": events,
            })
        else:
            horizon_stats.append({"days": h, "sample_size": 0})

    return {
        "threshold": threshold,
        "sample_size": len(drop_indices),
        "horizons": horizon_stats,
    }


# ── 大漲後報酬統計 ────────────────────────────────────────────────────────────


def analyze_post_gain_returns(
    df: pd.DataFrame,
    threshold: float = DEFAULT_THRESHOLD,
    horizons: tuple[int, ...] = (1, 5, 20, 60, 240),
) -> dict:
    """統計單日漲幅 >= threshold 之後 N 個交易日的報酬與勝率。

    以大漲當日收盤價為基準，計算之後第 N 個交易日收盤價的報酬率；
    用於回答「大漲後追高該不該進場」。

    Args:
        df: 含 Date、Close、change_pct 欄位的 DataFrame（需先呼叫
            calculate_daily_returns）。
        threshold: 漲幅門檻（正數，如 5 代表 >= 5%）。
        horizons: 要統計的交易日數列表。

    Returns:
        {"threshold": float, "sample_size": int, "horizons": [
            {"days": int, "avg_return_pct": float, "median_return_pct": float,
             "win_rate_pct": float, "sample_size": int,
             "events": [{"date": str, "gain_pct": float, "return_pct": float}, ...]}
            | {"days": int, "sample_size": 0}
            ...
        ]}
    """
    d = df.dropna(subset=["change_pct"]).reset_index(drop=True)
    closes = d["Close"].to_numpy()
    dates = d["Date"].to_numpy()
    change_pcts = d["change_pct"].to_numpy()
    n = len(d)
    gain_indices = d.index[d["change_pct"] >= threshold].tolist()

    horizon_stats = []
    for h in horizons:
        events = [
            {
                "date": pd.Timestamp(dates[i]).strftime("%Y-%m-%d"),
                "gain_pct": round(float(change_pcts[i]), 2),
                "return_pct": round(float((closes[i + h] - closes[i]) / closes[i] * 100), 2),
            }
            for i in gain_indices
            if i + h < n
        ]
        if events:
            s = pd.Series([e["return_pct"] for e in events])
            horizon_stats.append({
                "days": h,
                "avg_return_pct": round(float(s.mean()), 2),
                "median_return_pct": round(float(s.median()), 2),
                "win_rate_pct": round(float((s > 0).mean() * 100), 2),
                "sample_size": len(events),
                "events": events,
            })
        else:
            horizon_stats.append({"days": h, "sample_size": 0})

    return {
        "threshold": threshold,
        "sample_size": len(gain_indices),
        "horizons": horizon_stats,
    }


# ── 跌破均線後報酬統計 ────────────────────────────────────────────────────────


def analyze_ma_touch_returns(
    df: pd.DataFrame,
    ma_window: int,
    horizons: tuple[int, ...] = (1, 5, 20, 60, 240),
) -> dict:
    """統計價格由上向下首次跌破 N 日均線之後 M 個交易日的報酬與勝率。

    「跌破」以當天最低價（盤中）判定：只要當天最低價跌破均線就算跌破，
    不論當天收盤是否還在均線之上。只在轉折當天算一次事件：前一天最低價
    高於均線、當天最低價小於等於均線；同一段下跌若連續多天最低價都在
    均線之下，只計入起跌的那天。

    Args:
        df: 含 Date、Close、Low 欄位的 DataFrame。
        ma_window: 均線天數（如 120 代表 120 日均線）。
        horizons: 要統計的交易日數列表。

    Returns:
        {"ma_window": int, "sample_size": int, "horizons": [
            {"days": int, "avg_return_pct": float, "median_return_pct": float,
             "win_rate_pct": float, "sample_size": int,
             "events": [{"date": str, "touch_pct": float, "return_pct": float}, ...]}
            | {"days": int, "sample_size": 0}
            ...
        ]}
    """
    d = df.sort_values("Date").reset_index(drop=True)
    closes = d["Close"].to_numpy()
    lows = d["Low"].to_numpy()
    dates = d["Date"].to_numpy()
    ma = d["Close"].rolling(ma_window).mean().to_numpy()
    n = len(d)

    touch_indices = [
        i
        for i in range(1, n)
        if not pd.isna(ma[i])
        and not pd.isna(ma[i - 1])
        and lows[i - 1] > ma[i - 1]
        and lows[i] <= ma[i]
    ]

    horizon_stats = []
    for h in horizons:
        events = [
            {
                "date": pd.Timestamp(dates[i]).strftime("%Y-%m-%d"),
                "touch_pct": round(float((lows[i] - ma[i]) / ma[i] * 100), 2),
                "return_pct": round(float((closes[i + h] - closes[i]) / closes[i] * 100), 2),
            }
            for i in touch_indices
            if i + h < n
        ]
        if events:
            s = pd.Series([e["return_pct"] for e in events])
            horizon_stats.append({
                "days": h,
                "avg_return_pct": round(float(s.mean()), 2),
                "median_return_pct": round(float(s.median()), 2),
                "win_rate_pct": round(float((s > 0).mean() * 100), 2),
                "sample_size": len(events),
                "events": events,
            })
        else:
            horizon_stats.append({"days": h, "sample_size": 0})

    return {
        "ma_window": ma_window,
        "sample_size": len(touch_indices),
        "horizons": horizon_stats,
    }


# ── 節日連假前買進後報酬統計（中秋、農曆新年、端午） ──────────────────────────

# 中秋節（農曆八月十五）、農曆新年（正月初一）與端午節（五月初五）的國曆日期，
# 以 lunardate 套件換算後寫死，避免為此新增依賴
MID_AUTUMN_DATES: tuple[str, ...] = (
    "1990-10-03", "1991-09-22", "1992-09-11", "1993-09-30", "1994-09-20",
    "1995-09-09", "1996-09-27", "1997-09-16", "1998-10-05", "1999-09-24",
    "2000-09-12", "2001-10-01", "2002-09-21", "2003-09-11", "2004-09-28",
    "2005-09-18", "2006-10-06", "2007-09-25", "2008-09-14", "2009-10-03",
    "2010-09-22", "2011-09-12", "2012-09-30", "2013-09-19", "2014-09-08",
    "2015-09-27", "2016-09-15", "2017-10-04", "2018-09-24", "2019-09-13",
    "2020-10-01", "2021-09-21", "2022-09-10", "2023-09-29", "2024-09-17",
    "2025-10-06", "2026-09-25", "2027-09-15", "2028-10-03", "2029-09-22",
    "2030-09-12", "2031-10-01", "2032-09-19", "2033-09-08", "2034-09-27",
    "2035-09-16",
)

LUNAR_NEW_YEAR_DATES: tuple[str, ...] = (
    "1990-01-27", "1991-02-15", "1992-02-04", "1993-01-23", "1994-02-10",
    "1995-01-31", "1996-02-19", "1997-02-07", "1998-01-28", "1999-02-16",
    "2000-02-05", "2001-01-24", "2002-02-12", "2003-02-01", "2004-01-22",
    "2005-02-09", "2006-01-29", "2007-02-18", "2008-02-07", "2009-01-26",
    "2010-02-14", "2011-02-03", "2012-01-23", "2013-02-10", "2014-01-31",
    "2015-02-19", "2016-02-08", "2017-01-28", "2018-02-16", "2019-02-05",
    "2020-01-25", "2021-02-12", "2022-02-01", "2023-01-22", "2024-02-10",
    "2025-01-29", "2026-02-17", "2027-02-06", "2028-01-26", "2029-02-13",
    "2030-02-03", "2031-01-23", "2032-02-11", "2033-01-31", "2034-02-19",
    "2035-02-08",
)


DRAGON_BOAT_DATES: tuple[str, ...] = (
    "1990-05-28", "1991-06-16", "1992-06-05", "1993-06-24", "1994-06-13",
    "1995-06-02", "1996-06-20", "1997-06-09", "1998-05-30", "1999-06-18",
    "2000-06-06", "2001-06-25", "2002-06-15", "2003-06-04", "2004-06-22",
    "2005-06-11", "2006-05-31", "2007-06-19", "2008-06-08", "2009-05-28",
    "2010-06-16", "2011-06-06", "2012-06-23", "2013-06-12", "2014-06-02",
    "2015-06-20", "2016-06-09", "2017-05-30", "2018-06-18", "2019-06-07",
    "2020-06-25", "2021-06-14", "2022-06-03", "2023-06-22", "2024-06-10",
    "2025-05-31", "2026-06-19", "2027-06-09", "2028-05-28", "2029-06-16",
    "2030-06-05", "2031-06-24", "2032-06-12", "2033-06-01", "2034-06-20",
    "2035-06-10",
)

def analyze_holiday_returns(
    df: pd.DataFrame,
    festival_dates: tuple[str, ...],
    horizons: tuple[int, ...] = (1, 5, 20, 60, 240),
) -> dict:
    """統計「節日連假前最後一個交易日收盤買進、連假後第 N 個交易日收盤賣出」的報酬與勝率。

    連假範圍直接由交易資料推得：買進日 = 節日之前最後一個交易日（過年即封關日），
    連假結束後第 1 個交易日 = 節日之後第一個交易日（過年即開紅盤日），兩者之間
    沒有交易的日子即為連假（自動涵蓋週末、補假與過年提前封關）。賣出日為連假
    結束後第 N 個交易日（N=1 即連假後第一天）。若節日當天在資料中有交易紀錄
    （非休市），或資料未涵蓋該年節日前後，則略過該年。

    Args:
        df: 含 Date、Close 欄位的 DataFrame。
        festival_dates: 節日國曆日期（YYYY-MM-DD），如 MID_AUTUMN_DATES、
            LUNAR_NEW_YEAR_DATES、DRAGON_BOAT_DATES。
        horizons: 連假結束後第幾個交易日賣出。

    Returns:
        {"sample_size": int, "horizons": [
            {"days": int, "avg_return_pct": float, "median_return_pct": float,
             "win_rate_pct": float, "sample_size": int,
             "events": [{"festival_date": str, "holiday_start": str,
                         "holiday_end": str, "holiday_days": int,
                         "buy_date": str, "sell_date": str,
                         "buy_close": float, "sell_close": float,
                         "return_pct": float}, ...]}
            | {"days": int, "sample_size": 0}
            ...
        ]}
    """
    d = df.dropna(subset=["Close"]).sort_values("Date").reset_index(drop=True)
    dates = pd.to_datetime(d["Date"])
    closes = d["Close"].to_numpy()
    n = len(d)

    # 每年節日：(節日, 買進索引, 連假後第一個交易日索引)
    holidays: list[tuple[pd.Timestamp, int, int]] = []
    for s in festival_dates:
        festival = pd.Timestamp(s)
        if (dates == festival).any():
            continue
        before = dates.index[dates < festival]
        after = dates.index[dates > festival]
        if before.empty or after.empty:
            continue
        holidays.append((festival, int(before[-1]), int(after[0])))

    horizon_stats = []
    for h in horizons:
        events = []
        for festival, buy_i, resume_i in holidays:
            sell_i = resume_i + h - 1
            if sell_i >= n:
                continue
            holiday_start = dates[buy_i] + pd.Timedelta(days=1)
            holiday_end = dates[resume_i] - pd.Timedelta(days=1)
            events.append({
                "festival_date": festival.strftime("%Y-%m-%d"),
                "holiday_start": holiday_start.strftime("%Y-%m-%d"),
                "holiday_end": holiday_end.strftime("%Y-%m-%d"),
                "holiday_days": int((holiday_end - holiday_start).days) + 1,
                "buy_date": dates[buy_i].strftime("%Y-%m-%d"),
                "sell_date": dates[sell_i].strftime("%Y-%m-%d"),
                "buy_close": round(float(closes[buy_i]), 2),
                "sell_close": round(float(closes[sell_i]), 2),
                "return_pct": round(float((closes[sell_i] - closes[buy_i]) / closes[buy_i] * 100), 2),
            })
        if events:
            s = pd.Series([e["return_pct"] for e in events])
            horizon_stats.append({
                "days": h,
                "avg_return_pct": round(float(s.mean()), 2),
                "median_return_pct": round(float(s.median()), 2),
                "win_rate_pct": round(float((s > 0).mean() * 100), 2),
                "sample_size": len(events),
                "events": events,
            })
        else:
            horizon_stats.append({"days": h, "sample_size": 0})

    return {
        "sample_size": len(holidays),
        "horizons": horizon_stats,
    }


# ── Fed 升息／降息前買進 ──────────────────────────────────────────────────────

# FOMC 調整聯邦基金利率目標的決議日（美東日期，含臨時會議）與幅度（bp，升息為正、降息為負）。
# 手動維護：新增決議時加在最後；資料自 1998 年起（台股資料最早 1997-07）。
# 已用 FRED（DFEDTAR／DFEDTARU／DFEDTARL）逐筆核對至 2026-12-05（2026-12-09 依 Fed 聲明）：2008-12 起 FRED 為生效日（決議日隔天）。
# 2008-12-16 降至 0～0.25%（從 1%），-75 為區間上限的變動。
FED_RATE_CHANGES: tuple[tuple[str, int], ...] = (
    ("1998-09-29", -25), ("1998-10-15", -25), ("1998-11-17", -25),
    ("1999-06-30", 25), ("1999-08-24", 25), ("1999-11-16", 25),
    ("2000-02-02", 25), ("2000-03-21", 25), ("2000-05-16", 50),
    ("2001-01-03", -50), ("2001-01-31", -50), ("2001-03-20", -50), ("2001-04-18", -50),
    ("2001-05-15", -50), ("2001-06-27", -25), ("2001-08-21", -25), ("2001-09-17", -50),
    ("2001-10-02", -50), ("2001-11-06", -50), ("2001-12-11", -25),
    ("2002-11-06", -50), ("2003-06-25", -25),
    ("2004-06-30", 25), ("2004-08-10", 25), ("2004-09-21", 25), ("2004-11-10", 25),
    ("2004-12-14", 25),
    ("2005-02-02", 25), ("2005-03-22", 25), ("2005-05-03", 25), ("2005-06-30", 25),
    ("2005-08-09", 25), ("2005-09-20", 25), ("2005-11-01", 25), ("2005-12-13", 25),
    ("2006-01-31", 25), ("2006-03-28", 25), ("2006-05-10", 25), ("2006-06-29", 25),
    ("2007-09-18", -50), ("2007-10-31", -25), ("2007-12-11", -25),
    ("2008-01-22", -75), ("2008-01-30", -50), ("2008-03-18", -75), ("2008-04-30", -25),
    ("2008-10-08", -50), ("2008-10-29", -50), ("2008-12-16", -75),
    ("2015-12-16", 25), ("2016-12-14", 25),
    ("2017-03-15", 25), ("2017-06-14", 25), ("2017-12-13", 25),
    ("2018-03-21", 25), ("2018-06-13", 25), ("2018-09-26", 25), ("2018-12-19", 25),
    ("2019-07-31", -25), ("2019-09-18", -25), ("2019-10-30", -25),
    ("2020-03-03", -50), ("2020-03-15", -100),
    ("2022-03-16", 25), ("2022-05-04", 50), ("2022-06-15", 75), ("2022-07-27", 75),
    ("2022-09-21", 75), ("2022-11-02", 75), ("2022-12-14", 50),
    ("2023-02-01", 25), ("2023-03-22", 25), ("2023-05-03", 25), ("2023-07-26", 25),
    ("2024-09-18", -50), ("2024-11-07", -25), ("2024-12-18", -25),
    ("2025-09-17", -25), ("2025-10-29", -25), ("2025-12-10", -25),
    ("2026-09-16", 25), ("2026-12-09", 25),
)


def analyze_fed_returns(
    df: pd.DataFrame,
    direction: str,
    changes: tuple[tuple[str, int], ...] = FED_RATE_CHANGES,
    horizons: tuple[int, ...] = (1, 5, 20, 60, 240),
) -> dict:
    """統計 Fed 升息／降息「決議日前買進」之後第 N 個交易日的報酬與勝率。

    買進日 = 決議日（美東日期）當天或之前最後一個台股交易日的收盤。美東公布決議
    時台股早已收盤（週日或台股休市的決議日則取前一個交易日），所以這是真正的
    「公布前買進」；賣出日為買進日後第 N 個交易日收盤。

    Args:
        df: 含 Date、Close 欄位的 DataFrame。
        direction: "hike"（升息）或 "cut"（降息）。
        changes: (決議日, 調整幅度 bp) 列表，升息為正、降息為負。
        horizons: 買進後第幾個交易日賣出。

    Returns:
        {"sample_size": int, "horizons": [
            {"days": int, "avg_return_pct": float, "median_return_pct": float,
             "win_rate_pct": float, "sample_size": int,
             "events": [{"date": str, "change_bp": int, "buy_date": str,
                         "return_pct": float}, ...]}
            | {"days": int, "sample_size": 0}
        ]}
    """
    if direction not in ("hike", "cut"):
        raise ValueError(f"direction 須為 'hike' 或 'cut'：{direction!r}")
    d = df.dropna(subset=["Close"]).sort_values("Date").reset_index(drop=True)
    dates = pd.to_datetime(d["Date"])
    closes = d["Close"].to_numpy()
    n = len(d)

    picked: list[tuple[str, int, int]] = []  # (決議日, bp, 買進索引)
    for s, bp in changes:
        if (bp > 0) != (direction == "hike"):
            continue
        before = dates.index[dates <= pd.Timestamp(s)]
        if before.empty:  # 資料起點之前的決議
            continue
        picked.append((s, bp, int(before[-1])))

    horizon_stats = []
    for h in horizons:
        events = [
            {
                "date": s,
                "change_bp": bp,
                "buy_date": dates[buy_i].strftime("%Y-%m-%d"),
                "return_pct": round(float((closes[buy_i + h] - closes[buy_i]) / closes[buy_i] * 100), 2),
            }
            for s, bp, buy_i in picked
            if buy_i + h < n
        ]
        if events:
            s_ret = pd.Series([e["return_pct"] for e in events])
            horizon_stats.append({
                "days": h,
                "avg_return_pct": round(float(s_ret.mean()), 2),
                "median_return_pct": round(float(s_ret.median()), 2),
                "win_rate_pct": round(float((s_ret > 0).mean() * 100), 2),
                "sample_size": len(events),
                "events": events,
            })
        else:
            horizon_stats.append({"days": h, "sample_size": 0})

    return {"sample_size": len(picked), "horizons": horizon_stats}


# ── 聖誕節前／跨年前買進 ──────────────────────────────────────────────────────


def _analyze_before_date_returns(
    df: pd.DataFrame, month: int, day: int, horizons: tuple[int, ...],
) -> dict:
    """統計「每年 month/day 前一個交易日（不含當天）收盤買進、之後第 N 個交易日收盤賣出」的報酬與勝率。

    買進日與 month/day 之間還有平日、且資料還沒走到 month/day 時，無法確定它就是
    最後一個交易日，先不列入；賣出日尚未到來時，該年不列入該 N 的樣本。

    Returns:
        {"sample_size": int, "horizons": [
            {"days": int, "avg_return_pct": float, "median_return_pct": float,
             "win_rate_pct": float, "sample_size": int,
             "events": [{"date": str（買進日）, "sell_date": str,
                         "buy_close": float, "sell_close": float,
                         "return_pct": float}, ...]}
            | {"days": int, "sample_size": 0}
        ]}
    """
    d = df.dropna(subset=["Close"]).sort_values("Date").reset_index(drop=True)
    dates = pd.to_datetime(d["Date"])
    closes = d["Close"].to_numpy()
    n = len(d)
    if n == 0:
        return {"sample_size": 0, "horizons": [{"days": h, "sample_size": 0} for h in horizons]}

    buys: list[int] = []
    # +1：1/1 的買進日落在前一年，最後一年的資料要對到隔年的 1/1
    for year in range(dates.iloc[0].year, dates.iloc[-1].year + 2):
        target = pd.Timestamp(year=year, month=month, day=day)
        before = dates.index[dates < target]
        # 相差超過 7 天：資料起點太晚，或還沒走到該年的 month/day
        if before.empty or (target - dates[int(before[-1])]).days > 7:
            continue
        i = int(before[-1])
        if i == n - 1 and dates[i] + pd.offsets.BDay(1) < target:
            continue
        buys.append(i)

    horizon_stats = []
    for h in horizons:
        events = [
            {
                "date": dates[i].strftime("%Y-%m-%d"),
                "sell_date": dates[i + h].strftime("%Y-%m-%d"),
                "buy_close": round(float(closes[i]), 2),
                "sell_close": round(float(closes[i + h]), 2),
                "return_pct": round(float((closes[i + h] - closes[i]) / closes[i] * 100), 2),
            }
            for i in buys
            if i + h < n
        ]
        if events:
            s_ret = pd.Series([e["return_pct"] for e in events])
            horizon_stats.append({
                "days": h,
                "avg_return_pct": round(float(s_ret.mean()), 2),
                "median_return_pct": round(float(s_ret.median()), 2),
                "win_rate_pct": round(float((s_ret > 0).mean() * 100), 2),
                "sample_size": len(events),
                "events": events,
            })
        else:
            horizon_stats.append({"days": h, "sample_size": 0})

    return {"sample_size": len(buys), "horizons": horizon_stats}


def analyze_christmas_returns(
    df: pd.DataFrame,
    horizons: tuple[int, ...] = (1, 5, 20, 60, 240),
) -> dict:
    """聖誕節（12/25）前一個交易日收盤買進，回傳格式見 _analyze_before_date_returns()。

    12/25 在 2001～2024 年台股照常開盤、2025 年起為國定假日休市；不論有沒有開盤，
    買進日都不含 12/25 當天，N=1 即 12/25 當天或之後第一個交易日。
    """
    return _analyze_before_date_returns(df, 12, 25, horizons)


def analyze_year_end_returns(
    df: pd.DataFrame,
    horizons: tuple[int, ...] = (1, 5, 20, 60, 240),
) -> dict:
    """跨年（元旦）前最後一個交易日收盤買進，回傳格式見 _analyze_before_date_returns()。

    N=1 即新年第一個交易日。
    """
    return _analyze_before_date_returns(df, 1, 1, horizons)


# ── 距離熊市 ──────────────────────────────────────────────────────────────────


def analyze_bear_market_distance(df: pd.DataFrame, threshold: float = 0.20) -> dict:
    """計算最新價格距離「自歷史高點下跌 threshold」熊市門檻還差多少點與百分比。

    預設以收盤價認定（網站只傳 Date、Close）：以最新收盤為基準，高點取至今的歷史
    最高收盤（含當天），門檻價 = 高點 * (1 - threshold)。df 若含 High／Low 欄位，
    則與 find_bear_markets() 一樣改以盤中最高／最低價認定。只要高點之後曾跌到
    門檻，在站回高點（出現新的歷史高點）之前都算熊市，即使目前已反彈回門檻之上；
    此時 points_to_bear／pct_to_bear 為 0，bear_since 為首次跌到門檻的日期。

    Args:
        df: 含 Date、Close（可選 High、Low）欄位的 DataFrame。
        threshold: 熊市跌幅門檻（正數，如 0.20 代表自高點下跌 20%）。

    Returns:
        {"as_of_date": str, "current_close": float, "current_low": float,
         "peak_date": str, "peak_value": float, "current_drawdown_pct": float,
         "bear_threshold_pct": float, "bear_threshold_value": float,
         "points_to_bear": float, "pct_to_bear": float, "is_bear_market": bool,
         "bear_since": str | None}
    """
    d = df.sort_values("Date").reset_index(drop=True)
    close = d["Close"].astype(float)
    high = d["High"].astype(float).fillna(close) if "High" in d else close
    low = d["Low"].astype(float).fillna(close) if "Low" in d else close

    latest_date = pd.Timestamp(d["Date"].iloc[-1])
    latest_close = float(close.iloc[-1])
    latest_low = float(low.iloc[-1])

    peak_value = float(high.max())
    peak_idx = int(high[high == peak_value].index[-1])
    peak_date = pd.Timestamp(d["Date"].iloc[peak_idx])

    threshold_value = peak_value * (1 - threshold)
    current_drawdown_pct = (latest_low - peak_value) / peak_value * 100
    # peak 是最後一次出現的歷史高點，所以之後的資料必然還沒站回去
    after_peak = low.iloc[peak_idx + 1:]
    breaches = after_peak[(after_peak - peak_value) / peak_value <= -threshold]
    is_bear_market = not breaches.empty
    bear_since = pd.Timestamp(d["Date"].iloc[breaches.index[0]]).strftime("%Y-%m-%d") if is_bear_market else None

    points_to_bear = 0.0 if is_bear_market else max(0.0, latest_low - threshold_value)
    pct_to_bear = points_to_bear / latest_low * 100

    return {
        "as_of_date": latest_date.strftime("%Y-%m-%d"),
        "current_close": round(latest_close, 2),
        "current_low": round(latest_low, 2),
        "peak_date": peak_date.strftime("%Y-%m-%d"),
        "peak_value": round(peak_value, 2),
        "current_drawdown_pct": round(current_drawdown_pct, 2),
        "bear_threshold_pct": round(-threshold * 100, 2),
        "bear_threshold_value": round(threshold_value, 2),
        "points_to_bear": round(points_to_bear, 2),
        "pct_to_bear": round(pct_to_bear, 2),
        "is_bear_market": is_bear_market,
        "bear_since": bear_since,
    }


def _vix_episode_starts(dates: pd.DatetimeIndex, vix: dict[str, float], threshold: float,
                        gap_days: int) -> list[int]:
    """VIX 收盤首次站上 threshold 的交易日索引（相隔 gap_days 日曆天以上才算新一波）。"""
    vix_s = pd.Series(vix)
    vix_s.index = pd.DatetimeIndex(vix_s.index)
    v = vix_s.reindex(dates)
    starts: list[int] = []
    last_hi: pd.Timestamp | None = None
    for i in range(len(dates)):
        x = v.iloc[i]
        if pd.isna(x) or x <= threshold:
            continue
        t = dates[i]
        if last_hi is None or (t - last_hi).days > gap_days:
            starts.append(i)
        last_hi = t
    return starts


def analyze_vix_spikes(df: pd.DataFrame, vix: dict[str, float], threshold: float = 30.0,
                       gap_days: int = 30) -> list[dict]:
    """VIX 收盤首次站上 threshold 的每一波（隔 gap_days 日曆天以上才算新一波）。

    以該日收盤計：drawdown ＝ 距此前歷史最高收盤的跌幅；其後最大回撤 ＝ 之後到
    「收盤重新站回該高點」前的最低收盤（尚未回高則到資料結尾）距該高點的跌幅；
    further_pct ＝ 自該日收盤到最低收盤還要再跌多少 %；days_to_trough 為日曆天。
    ongoing 表示尚未站回高點（最大回撤還可能擴大）。
    """
    d = df.dropna(subset=["Close"]).sort_values("Date").reset_index(drop=True)
    close = d["Close"].to_numpy(dtype=float)
    dates = pd.DatetimeIndex(d["Date"])
    vix_at = pd.Series(vix, dtype=float)
    vix_at.index = pd.DatetimeIndex(vix_at.index)
    v = vix_at.reindex(dates)
    peak = pd.Series(close).cummax().to_numpy()
    out: list[dict] = []
    for i in _vix_episode_starts(dates, vix, threshold, gap_days):
        x = v.iloc[i]
        t = dates[i]
        pk = peak[i]
        later = close[i + 1:]
        rec = int(next((j for j, c in enumerate(later) if c >= pk), len(later)))
        seg = close[i:i + 1 + rec]
        k = i + int(seg.argmin())
        out.append({
            "date": t.strftime("%Y-%m-%d"),
            "vix": round(float(x), 1),
            "close": round(float(close[i]), 2),
            "peak_date": dates[int(np.flatnonzero(close[:i + 1] == pk)[-1])].strftime("%Y-%m-%d"),
            "peak_value": round(float(pk), 2),
            "drawdown_pct": round((close[i] / pk - 1) * 100, 2),
            "trough_date": dates[k].strftime("%Y-%m-%d"),
            "trough_value": round(float(close[k]), 2),
            "max_drawdown_pct": round((close[k] / pk - 1) * 100, 2),
            "further_pct": round((close[k] / close[i] - 1) * 100, 2),
            "days_to_trough": (dates[k] - t).days,
            "ongoing": i + 1 + rec >= len(d),
        })
    return out


def analyze_post_vix_returns(
    df: pd.DataFrame,
    vix: dict[str, float],
    threshold: float = 30.0,
    horizons: tuple[int, ...] = (1, 5, 20, 60, 240),
    gap_days: int = 30,
) -> dict:
    """統計 VIX 收盤首次站上 threshold 之後 N 個交易日的加權指數報酬與勝率。

    VIX 是美股時段，收盤值出現在台股收盤之後，所以以「下一個台股交易日」收盤進場；
    回傳格式同 analyze_post_drop_returns，events 為 {date, vix, return_pct}（date 為 VIX 站上門檻日）。
    """
    d = df.dropna(subset=["Close"]).sort_values("Date").reset_index(drop=True)
    closes = d["Close"].to_numpy(dtype=float)
    dates = pd.DatetimeIndex(d["Date"])
    vix_s = pd.Series(vix, dtype=float)
    vix_s.index = pd.DatetimeIndex(vix_s.index)
    starts = _vix_episode_starts(dates, vix, threshold, gap_days)
    n = len(d)
    horizon_stats = []
    for h in horizons:
        events = [
            {
                "date": dates[i].strftime("%Y-%m-%d"),
                "vix": round(float(vix_s.loc[dates[i]]), 1),
                "return_pct": round(float((closes[i + 1 + h] - closes[i + 1]) / closes[i + 1] * 100), 2),
            }
            for i in starts
            if i + 1 + h < n
        ]
        if events:
            s = pd.Series([e["return_pct"] for e in events])
            horizon_stats.append({
                "days": h,
                "avg_return_pct": round(float(s.mean()), 2),
                "median_return_pct": round(float(s.median()), 2),
                "win_rate_pct": round(float((s > 0).mean() * 100), 2),
                "sample_size": len(events),
                "events": events,
            })
        else:
            horizon_stats.append({"days": h, "sample_size": 0})
    return {"threshold": threshold, "sample_size": len(starts), "horizons": horizon_stats}


# 首頁「今年以來」卡片：0050 與四檔正 2（加權指數用已載入的 df）
YTD_ETFS: dict[str, str] = {
    "0050.TW": "元大台灣50",
    "00631L.TW": "元大台灣50正2",
    "00663L.TW": "國泰臺灣加權正2",
    "00675L.TW": "富邦臺灣加權正2",
    "00685L.TW": "群益臺灣加權正2",
}


def ytd_return(df: pd.DataFrame) -> dict | None:
    """最新收盤相對「去年最後一個交易日收盤」的今年以來漲跌幅（價格報酬，不含股息）。

    今年尚無資料，或沒有去年資料（新上市）時回傳 None。
    """
    d = df.dropna(subset=["Close"]).sort_values("Date")
    if d.empty:
        return None
    last = d.iloc[-1]
    prior = d[d["Date"].dt.year < pd.Timestamp(last["Date"]).year]
    if prior.empty:
        return None
    base = prior.iloc[-1]
    peak = d.iloc[int(d["Close"].to_numpy().argmax())]
    return {
        "date": pd.Timestamp(last["Date"]).strftime("%Y-%m-%d"),
        "close": round(float(last["Close"]), 2),
        "base_date": pd.Timestamp(base["Date"]).strftime("%Y-%m-%d"),
        "base_close": round(float(base["Close"]), 2),
        "ytd_pct": round((float(last["Close"]) / float(base["Close"]) - 1) * 100, 2),
        # 相對 df 內最高收盤的回撤（df 需含完整歷史才是「歷史高點」）
        "peak_date": pd.Timestamp(peak["Date"]).strftime("%Y-%m-%d"),
        "dd_pct": round((float(last["Close"]) / float(peak["Close"]) - 1) * 100, 2),
    }


def _fix_unadjusted_splits(df: pd.DataFrame) -> pd.DataFrame:
    """把未還原的分割補回來：台股單日漲跌上限 10%，跌超過一半必是分割，依比例調整之前的收盤。

    有 Ref 欄（證交所「收盤 − 漲跌價差」＝當日參考價）時用參考價算比例：分割前後常停牌數天，
    恢復交易當天的收盤已含停牌期間的行情，只看收盤比會算錯倍數。
    shortcut: 只處理分割（不處理反分割／合併），日後遇到再補。
    """
    d = df.sort_values("Date").reset_index(drop=True)
    close = d["Close"].astype(float)
    ref = d["Ref"].astype(float).fillna(close) if "Ref" in d.columns else close
    prev = close.shift(1)
    for i in d.index[ref / prev < 0.5]:
        factor = round(float(prev.iloc[i]) / float(ref.iloc[i]))
        close.iloc[:i] = close.iloc[:i] / factor
    return d.assign(Close=close)[["Date", "Close"]]


def _parse_twse_stock_payload(payload: dict) -> pd.DataFrame:
    """解析證交所 STOCK_DAY（個股單月日成交）JSON，回傳 Date、Close、Ref（參考價＝收盤 − 漲跌價差）。"""
    columns = ["Date", "Close", "Ref"]
    if payload.get("stat") != "OK" or not payload.get("data"):
        return pd.DataFrame(columns=columns)
    rows = []
    for row in payload["data"]:
        date = _parse_roc_or_ad_date(row[0])
        try:
            close = float(row[6].replace(",", ""))
        except ValueError:  # 停牌日收盤為 "--"
            continue
        try:
            ref = close - float(row[7].replace(",", "").lstrip("X"))  # 除權息日漲跌價差前綴 X
        except ValueError:
            ref = None
        if date is not None:
            rows.append({"Date": date, "Close": close, "Ref": ref})
    return pd.DataFrame(rows, columns=columns)


def _fetch_twse_stock_month(code: str, year: int, month: int) -> pd.DataFrame:
    """查詢證交所個股單月日收盤；失敗回傳空表（呼叫端下次再查）。"""
    try:
        return _parse_twse_stock_payload(_twse_get(
            TWSE_STOCK_DAY_URL, {"response": "json", "date": f"{year:04d}{month:02d}01", "stockNo": code},
        ))
    except Exception as e:  # noqa: BLE001 - 單月失敗不中斷
        print(f"⚠ TWSE {code} {year}-{month:02d} 查詢失敗：{e}")
        return pd.DataFrame(columns=["Date", "Close", "Ref"])


def load_twse_stock_history(
    code: str, start: pd.Timestamp, fetch=_fetch_twse_stock_month, subdir: str = "twse_stock",
) -> pd.DataFrame:
    """證交所（或傳入櫃買的 fetch）個股自 start 起的原始日收盤（未還原分割、股息）。

    過去月份快取在 cache/<subdir>/<code>.csv（不會再變動），本月每次重查。
    """
    from price_cache import CACHE_DIR  # pylint: disable=import-outside-toplevel

    past = cached_month_fetch(CACHE_DIR / subdir / f"{code}.csv", fetch=lambda y, m: fetch(code, y, m))
    now = pd.Timestamp.now()
    frames = [
        (fetch(code, p.year, p.month) if (p.year, p.month) == (now.year, now.month) else past(p.year, p.month))
        for p in pd.period_range(start=start, end=now, freq="M")
    ]
    frames = [f for f in frames if not f.empty]
    if not frames:
        return pd.DataFrame(columns=["Date", "Close", "Ref"])
    return pd.concat(frames, ignore_index=True).assign(Date=lambda x: pd.to_datetime(x["Date"]))


def _fetch_yahoo_close(ticker: str) -> pd.DataFrame:
    """yfinance 抓全部歷史收盤（auto_adjust=False：已調整分割、未調整股息）。"""
    import yfinance as yf  # pylint: disable=import-outside-toplevel

    hist = yf.Ticker(ticker).history(period="max", auto_adjust=False)
    if hist.empty:
        return pd.DataFrame(columns=["Date", "Close"])
    if isinstance(hist.index, pd.DatetimeIndex) and hist.index.tz is not None:
        hist.index = hist.index.tz_localize(None)
    out = hist[["Close"]].copy()
    out.index.name = "Date"
    from price_cache import settled  # pylint: disable=import-outside-toplevel

    return _fix_unadjusted_splits(settled(out.reset_index(), ticker))


@functools.cache
def _fetch_ytd_history(ticker: str) -> pd.DataFrame:
    """台股 ETF 全部歷史收盤（價格報酬，已還原分割、未還原股息）：證交所為主，Yahoo 為輔。

    Yahoo 提供上市日（決定從哪個月開始查證交所）與證交所尚未公布的最新幾天；
    證交所查不到任何資料時整段改用 Yahoo。
    """
    try:
        yahoo = _fetch_yahoo_close(ticker)
    except Exception as e:  # noqa: BLE001 - Yahoo 只是輔助
        print(f"⚠ {ticker} Yahoo 資料失敗：{e}")
        yahoo = pd.DataFrame(columns=["Date", "Close"])
    start = pd.Timestamp(yahoo["Date"].min()) if not yahoo.empty else pd.Timestamp("2003-06-01")
    twse = load_twse_stock_history(ticker.split(".")[0], start)
    if twse.empty:
        print(f"⚠ {ticker} 證交所無資料，改用 Yahoo")
        return yahoo
    out = _fix_unadjusted_splits(twse)
    newer = yahoo[yahoo["Date"] > out["Date"].max()]
    return pd.concat([out, newer[["Date", "Close"]]], ignore_index=True)


def load_ytd_returns(index_df: pd.DataFrame, fetch=_fetch_ytd_history) -> list[dict]:
    """加權指數＋YTD_ETFS 的今年以來漲跌幅；單檔失敗略過。"""
    out = []
    items = [("^TWII", "加權指數", index_df)]
    for code, name in YTD_ETFS.items():
        try:
            items.append((code, name, fetch(code)))
        except Exception as exc:  # noqa: BLE001 - 單檔失敗不影響其他檔
            print(f"⚠ {code} YTD 資料失敗：{exc}")
    for code, name, df in items:
        r = ytd_return(df)
        if r:
            out.append({"code": code.split(".")[0], "name": name, **r})
    return out


def leverage_yearly(index_df: pd.DataFrame, etf_df: pd.DataFrame) -> list[dict]:
    """逐年比較加權指數與槓桿 ETF：每個交易日收盤相對基準日的累積漲跌幅（%，價格報酬）。

    基準日為前一年最後一個交易日（與 ytd_return() 一致），序列第一筆就是基準日（0%）。
    ETF 上市那年沒有前一年收盤，改以上市後第一筆為基準，partial 為 True。
    只取兩者都有收盤的日期。預期報酬（指數 × 倍數）由前端計算。
    """
    # Yahoo 失敗時 _fetch_ytd_history() 併入空表，Date 會變成 object，先統一型別才能 merge
    index_part, etf_part = (
        x[["Date", "Close"]].dropna().assign(Date=lambda t: pd.to_datetime(t["Date"]))
        for x in (index_df, etf_df)
    )
    d = (
        index_part.merge(etf_part, on="Date", suffixes=("_index", "_etf"))
        .sort_values("Date").reset_index(drop=True)
    )
    out = []
    for year, idx in d.groupby(d["Date"].dt.year).groups.items():
        first = int(idx[0])
        partial = first == 0
        rows = d.iloc[first if partial else first - 1:int(idx[-1]) + 1]
        if len(rows) < 2:
            continue
        pct = {
            k: ((rows[f"Close_{k}"] / float(rows[f"Close_{k}"].iloc[0]) - 1) * 100).round(2).tolist()
            for k in ("index", "etf")
        }
        out.append({
            "year": int(str(year)),
            "partial": partial,
            "dates": rows["Date"].dt.strftime("%Y-%m-%d").tolist(),
            **pct,
        })
    return out


# ── CLI 入口 ──────────────────────────────────────────────────────────────────


def parse_args() -> argparse.Namespace:
    """解析命令列參數。

    Returns:
        解析後的 Namespace 物件。
    """
    parser = argparse.ArgumentParser(
        description="篩選台股加權指數單日跌幅 >= N% 的交易日",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--csv",
        metavar="PATH",
        help="CSV 檔案路徑（不指定則自動用 yfinance 下載）",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=DEFAULT_THRESHOLD,
        metavar="N",
        help=f"跌幅門檻（%%），預設 {DEFAULT_THRESHOLD}",
    )
    parser.add_argument(
        "--output",
        metavar="PATH",
        default="taiex_drops_result.csv",
        help="結果輸出 CSV 路徑，預設 taiex_drops_result.csv",
    )
    parser.add_argument(
        "--start",
        default=START_DATE,
        metavar="YYYY-MM-DD",
        help=f"起始日期（yfinance 模式），預設 {START_DATE}",
    )
    return parser.parse_args()


def main() -> None:
    """程式主流程。"""
    args = parse_args()

    # 1. 載入資料
    if args.csv:
        df = load_from_csv(args.csv)
    else:
        try:
            df = load_from_yfinance(start=args.start)
        except (ImportError, RuntimeError) as exc:
            print(f"❌ {exc}", file=sys.stderr)
            print(
                "\n💡 提示：請從證交所下載 CSV 後改用：\n"
                "   python taiex_big_drops.py --csv <你的檔案>.csv",
                file=sys.stderr,
            )
            sys.exit(1)

    # 2. 計算漲跌幅
    df = calculate_daily_returns(df)

    # 3. 篩選大跌日
    drops = find_big_drops(df, threshold=args.threshold)

    if drops.empty:
        print(f"ℹ️  資料期間內沒有單日跌幅 ≥ {args.threshold}% 的交易日。")
        return

    # 4. 輸出報表
    print()
    print(format_report(drops, threshold=args.threshold))

    # 5. 存 CSV
    save_csv(drops, args.output)


if __name__ == "__main__":
    main()
