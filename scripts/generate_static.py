"""
產生靜態 JSON 資料檔，供 GitHub Pages 前端使用。
輸出位置：docs/data/
"""

import functools
import json
import sys
import time
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))

from dca import load_all_histories as dca_load_all_histories
from dca import run_all as dca_run_all
from dca import run_dip_buy_comparison as dca_run_dip_buy_comparison
from dca import run_yearly as dca_run_yearly
from price_cache import CACHE_DIR
from taiex_big_drops import (
    _fetch_twse_month,
    DRAGON_BOAT_DATES,
    EVENT_SHORT_NAMES,
    KNOWN_EVENTS,
    LUNAR_NEW_YEAR_DATES,
    MID_AUTUMN_DATES,
    analyze_bear_market_distance,
    analyze_post_vix_returns,
    analyze_vix_spikes,
    analyze_christmas_returns,
    analyze_year_end_returns,
    analyze_fed_returns,
    analyze_holiday_returns,
    analyze_ma_touch_returns,
    analyze_post_drop_returns,
    analyze_post_gain_returns,
    cached_month_fetch,
    calculate_daily_returns,
    find_bear_markets,
    find_longest_streaks,
    find_top_drops,
    index_same_level,
    load_leveraged_margin,
    index_monthly,
    leverage_yearly,
    margin_monthly,
    _fetch_ytd_history,
    load_year_volume,
    load_ytd_returns,
    nsf_episodes,
    find_top_foreign_net_buys,
    find_top_foreign_net_sells,
    find_top_gains,
    find_top_margin_changes,
    find_top_point_drops,
    find_top_point_gains,
    institutional_yearly_net,
    load_foreign_net,
    load_trust_net,
    load_latest_margin,
    load_margin_history,
    load_ohlc_from_yfinance,
    load_vix_from_yfinance,
    patch_missing_trading_days,
    rank_latest_day,
    rank_latest_foreign,
    rank_latest_margin,
    rank_year_volume,
)

# yfinance 匯入時會把自己的 DeprecationWarning 重新打開（蓋掉 -W ignore），
# 內容是它用了 pandas 即將移除的 inplace 參數，與結果無關；要放在上面的 import 之後才有效
warnings.filterwarnings("ignore", category=DeprecationWarning, module="^yfinance")

_TW = timezone(timedelta(hours=8))
OUT_DIR = Path(__file__).parent.parent / "docs" / "data"

_OHLC_DATE_EPOCH = "1990-01-01"
_CRASH_DATE = pd.Timestamp("2025-04-09")
_COVID_START = pd.Timestamp("2020-02-01")
# 網路泡沫：2000-03 起至 2002-10；金融海嘯：2007-10 高點起至 2009-03
_DOTCOM = (pd.Timestamp("2000-03-01"), pd.Timestamp("2002-10-31"))
_GFC = (pd.Timestamp("2007-10-01"), pd.Timestamp("2009-03-31"))


def _days_until_cross(
    event_date: pd.Timestamp, prev_close: float, full_df: pd.DataFrame, *, upward: bool,
) -> int | None:
    """event_date 之後第一個收盤「站回」（upward=True，>=）或「跌回」（upward=False，<=）
    prev_close 的交易日，回傳經過的交易日數；尚未發生則回傳 None。"""
    future = full_df[full_df["Date"] > event_date]
    crossed = future[future["Close"] >= prev_close] if upward else future[future["Close"] <= prev_close]
    if crossed.empty:
        return None
    cross_date = pd.Timestamp(crossed.iloc[0]["Date"])
    return int(((full_df["Date"] > event_date) & (full_df["Date"] <= cross_date)).sum())


def _recovery_days(drop_date: pd.Timestamp, prev_close: float, full_df: pd.DataFrame) -> int | None:
    return _days_until_cross(drop_date, prev_close, full_df, upward=True)


def _fallback_days(gain_date: pd.Timestamp, prev_close: float, full_df: pd.DataFrame) -> int | None:
    return _days_until_cross(gain_date, prev_close, full_df, upward=False)


def _df_to_records(
    df: pd.DataFrame, full_df: pd.DataFrame | None = None, kind: str = "drop",
) -> list[dict]:
    """kind="drop"：計算回升天數（recovery_days）；kind="gain"：計算回落天數（fallback_days）。"""
    records = []
    has_pt = "change_pt" in df.columns
    has_foreign = "foreign_net" in df.columns
    has_trust = "trust_net" in df.columns
    has_margin = "margin_change" in df.columns
    for rank, (_, row) in enumerate(df.iterrows(), start=1):
        date_str = pd.Timestamp(row["Date"]).strftime("%Y-%m-%d")
        recovery = None
        fallback = None
        if full_df is not None and kind == "drop":
            if row["Close"] >= row["prev_close"]:
                recovery = 0  # 當日收盤未低於前日收盤，無需回升
            else:
                recovery = _recovery_days(pd.Timestamp(row["Date"]), float(row["prev_close"]), full_df)
        elif full_df is not None and kind == "gain":
            if row["Close"] <= row["prev_close"]:
                fallback = 0  # 當日收盤未高於前日收盤，無所謂回落
            else:
                fallback = _fallback_days(pd.Timestamp(row["Date"]), float(row["prev_close"]), full_df)
        record = {
            "rank": rank,
            "date": date_str,
            "close": round(float(row["Close"]), 2),
            "prev_close": round(float(row["prev_close"]), 2),
            "change_pct": round(float(row["change_pct"]), 2),
            "change_pt": round(float(row["change_pt"]), 2) if has_pt else None,
            "event": KNOWN_EVENTS.get(date_str, ""),
            "recovery_days": recovery,
        }
        if kind == "gain":
            record["fallback_days"] = fallback
        if has_foreign:
            # 外資買賣超，單位：億元（負值為賣超）
            record["foreign_net"] = round(float(row["foreign_net"]) / 1e8, 2)
        if has_trust:
            # 投信買賣超，單位：億元（負值為賣超）
            record["trust_net"] = round(float(row["trust_net"]) / 1e8, 2)
        if has_margin:
            # 融資增減與餘額，單位：億元（負值為減少）
            record["margin_change"] = round(float(row["margin_change"]) / 1e8, 2)
            record["margin_balance"] = round(float(row["margin_balance"]) / 1e8, 2)
        records.append(record)
    return records


@functools.cache
def _fetch_recent_month(year: int, month: int) -> pd.DataFrame:
    """近期月份的嚴格查詢：失敗就拋例外，寧可保留舊 JSON 也不拿未經 TWSE 核對的 Yahoo 數值寫檔。

    同一次執行內共用結果，讓各 JSON 的大盤數值一致，也避免短時間重複查詢。
    """
    for _ in range(2):
        try:
            df = _fetch_twse_month(year, month, strict=True)
            break
        except Exception:  # noqa: BLE001 - 暫時性錯誤稍後重試
            time.sleep(5)
    else:
        df = _fetch_twse_month(year, month, strict=True)  # 第 3 次失敗就讓例外往外傳
    now = datetime.now(_TW)
    # 只有本月可能還沒有任何交易日；過去的月份查無資料一定是異常
    if df.empty and (year, month) != (now.year, now.month):
        raise RuntimeError(f"TWSE {year}-{month:02d} 查無資料")
    return df


def _patch_ohlc(df: pd.DataFrame) -> pd.DataFrame:
    """以 TWSE 官方值為準：1999 起補 yfinance 缺漏的交易日並覆蓋其數值；近期 45 天每次重查（yfinance 常晚一兩天才有最新收盤，最新一天還可能是盤中快照）。"""
    now = datetime.now(_TW)
    recent_start = (now - pd.Timedelta(days=45)).strftime("%Y-%m-01")
    # 1999 起的歷史月份以 TWSE 為準（月資料快取，不會再變動）；之前只有 Yahoo
    history = cached_month_fetch(CACHE_DIR / "index" / "TWSE_history.csv")
    hist_end = (pd.Timestamp(recent_start) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    df = patch_missing_trading_days(df, start="1999-01-01", end=hist_end, fetch_month=history, overwrite=True)
    return patch_missing_trading_days(
        df, start=recent_start, end=now.strftime("%Y-%m-%d"), overwrite=True, fetch_month=_fetch_recent_month,
    )


def generate_data() -> None:
    print("=== 產生漲跌排行資料 ===")
    df = load_ohlc_from_yfinance()
    df = _patch_ohlc(df)
    df = calculate_daily_returns(df)

    batches = [
        ("drops_20y",    find_top_drops(df,       top_n=10, years=20), "drop"),
        ("drops_10y",    find_top_drops(df,       top_n=10, years=10), "drop"),
        ("drops_5y",     find_top_drops(df,       top_n=10, years=5), "drop"),
        ("drops_all",    find_top_drops(df,       top_n=10), "drop"),
        ("gains_20y",    find_top_gains(df,       top_n=10, years=20), "gain"),
        ("gains_10y",    find_top_gains(df,       top_n=10, years=10), "gain"),
        ("gains_5y",     find_top_gains(df,       top_n=10, years=5), "gain"),
        ("gains_all",    find_top_gains(df,       top_n=10), "gain"),
        ("drops_pt_20y", find_top_point_drops(df, top_n=10, years=20), "drop"),
        ("drops_pt_10y", find_top_point_drops(df, top_n=10, years=10), "drop"),
        ("drops_pt_5y",  find_top_point_drops(df, top_n=10, years=5), "drop"),
        ("drops_pt_all", find_top_point_drops(df, top_n=10), "drop"),
        ("gains_pt_20y", find_top_point_gains(df, top_n=10, years=20), "gain"),
        ("gains_pt_10y", find_top_point_gains(df, top_n=10, years=10), "gain"),
        ("gains_pt_5y",  find_top_point_gains(df, top_n=10, years=5), "gain"),
        ("gains_pt_all", find_top_point_gains(df, top_n=10), "gain"),
    ]

    payload: dict = {"last_updated": datetime.now(_TW).strftime("%Y-%m-%d %H:%M:%S"), "error": None}
    for key, result_df, kind in batches:
        payload[key] = _df_to_records(result_df, df, kind)
    payload["today"] = rank_latest_day(df, periods={"all": None})
    payload["index_monthly"] = index_monthly(df)
    try:
        payload["year_volume"] = rank_year_volume(df, load_year_volume(pd.Timestamp(df["Date"].max()).year))
    except Exception as exc:  # noqa: BLE001 - 成交金額失敗不應拖垮整份 data.json
        print(f"⚠ 成交金額資料產生失敗：{exc}")
    try:
        foreign_df = load_foreign_net()
        for period, years in (("20y", 20), ("10y", 10), ("5y", 5), ("all", None)):
            payload[f"foreign_sells_{period}"] = _df_to_records(
                find_top_foreign_net_sells(df, foreign_df, top_n=10, years=years), df,
            )
            payload[f"foreign_buys_{period}"] = _df_to_records(
                find_top_foreign_net_buys(df, foreign_df, top_n=10, years=years), df, "gain",
            )
        payload["foreign_yearly"] = institutional_yearly_net(foreign_df)
        payload["today_foreign"] = rank_latest_foreign(df, foreign_df, periods={"all": None})
        payload["foreign_data_start"] = pd.Timestamp(foreign_df["Date"].min()).strftime("%Y-%m-%d")
    except Exception as exc:  # noqa: BLE001 - 外資資料失敗不應拖垮整份 data.json
        print(f"⚠ 外資買賣超資料產生失敗：{exc}")
    try:
        trust_df = load_trust_net()
        for period, years in (("20y", 20), ("10y", 10), ("5y", 5), ("all", None)):
            payload[f"trust_sells_{period}"] = _df_to_records(
                find_top_foreign_net_sells(df, trust_df, top_n=10, years=years, col="trust_net"), df,
            )
            payload[f"trust_buys_{period}"] = _df_to_records(
                find_top_foreign_net_buys(df, trust_df, top_n=10, years=years, col="trust_net"), df, "gain",
            )
        payload["trust_yearly"] = institutional_yearly_net(trust_df, "trust_net")
        payload["today_trust"] = rank_latest_foreign(df, trust_df, periods={"all": None}, col="trust_net")
        payload["trust_data_start"] = pd.Timestamp(trust_df["Date"].min()).strftime("%Y-%m-%d")
    except Exception as exc:  # noqa: BLE001 - 投信資料失敗不應拖垮整份 data.json
        print(f"⚠ 投信買賣超資料產生失敗：{exc}")
    margin_df = None
    try:
        margin_df = load_margin_history()
        for period, years in (("20y", 20), ("10y", 10), ("5y", 5), ("all", None)):
            payload[f"margin_increases_{period}"] = _df_to_records(
                find_top_margin_changes(df, margin_df, top_n=10, years=years, increase=True), df, "gain",
            )
            payload[f"margin_decreases_{period}"] = _df_to_records(
                find_top_margin_changes(df, margin_df, top_n=10, years=years, increase=False), df,
            )
        payload["margin_monthly"] = margin_monthly(df, margin_df)
        payload["margin_data_start"] = pd.Timestamp(margin_df["Date"].min()).strftime("%Y-%m-%d")
    except Exception as exc:  # noqa: BLE001 - 融資資料失敗不應拖垮整份 data.json
        print(f"⚠ 融資餘額資料產生失敗：{exc}")
    payload["today_margin"] = load_latest_margin(
        lambda: rank_latest_margin(df, margin_df) if margin_df is not None else None,
    )
    payload["nsf"] = nsf_episodes(df)
    etfs = {}
    for code in ("0050", "00631L"):
        try:
            etfs[code] = _fetch_ytd_history(f"{code}.TW")
        except Exception as exc:  # noqa: BLE001 - ETF 失敗只少一欄價格
            print(f"⚠ 同點位 {code} 價格失敗：{exc}")
    payload["same_level"] = index_same_level(df, etfs)
    if "00631L" in etfs:
        payload["leverage_yearly"] = leverage_yearly(df, etfs["00631L"])
    try:
        payload["leveraged_margin"] = load_leveraged_margin()
    except Exception as exc:  # noqa: BLE001 - 正2 融資失敗不應拖垮整份 data.json
        print(f"⚠ 正2 融資資料產生失敗：{exc}")
    payload["ytd"] = load_ytd_returns(df)
    try:
        vix = load_vix_from_yfinance()
        payload["post_vix30_stats"] = analyze_post_vix_returns(df, vix, 30.0)
        payload["post_vix40_stats"] = analyze_post_vix_returns(df, vix, 40.0)
    except Exception as exc:  # noqa: BLE001 - VIX 失敗不應拖垮整份 data.json
        print(f"⚠ VIX 後續報酬統計產生失敗：{exc}")
    payload["post_drop_stats"] = analyze_post_drop_returns(df)
    payload["post_gain_stats"] = analyze_post_gain_returns(df)
    payload["ma_touch_stats"] = {
        "ma20": analyze_ma_touch_returns(df, ma_window=20),
        "ma60": analyze_ma_touch_returns(df, ma_window=60),
        "ma120": analyze_ma_touch_returns(df, ma_window=120),
        "ma240": analyze_ma_touch_returns(df, ma_window=240),
        "ma1200": analyze_ma_touch_returns(df, ma_window=1200),
        "ma2400": analyze_ma_touch_returns(df, ma_window=2400),
    }
    payload["mid_autumn_stats"] = analyze_holiday_returns(df, MID_AUTUMN_DATES)
    payload["lunar_new_year_stats"] = analyze_holiday_returns(df, LUNAR_NEW_YEAR_DATES)
    payload["dragon_boat_stats"] = analyze_holiday_returns(df, DRAGON_BOAT_DATES)
    payload["fed_hike_stats"] = analyze_fed_returns(df, "hike")
    payload["fed_cut_stats"] = analyze_fed_returns(df, "cut")
    payload["christmas_stats"] = analyze_christmas_returns(df)
    payload["year_end_stats"] = analyze_year_end_returns(df)
    payload["streaks"] = find_longest_streaks(df)
    payload["data_start"] = pd.Timestamp(df["Date"].min()).strftime("%Y-%m-%d")

    out = OUT_DIR / "data.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    print(f"✅ 寫出 {out}")


def generate_dca() -> None:
    print("=== 產生 DCA 回測資料 ===")
    ticker_data = dca_load_all_histories()
    # 大盤基準改用與首頁相同、經 TWSE 修正的指數資料（指數沒有股息）
    index_df = _patch_ohlc(load_ohlc_from_yfinance()).dropna(subset=["Close"])
    ticker_data["^TWII"] = (index_df[["Date", "Close"]].assign(Dividends=0.0), ticker_data["^TWII"][1])
    # 各期間情境：主表（run_all）與大跌加碼比較（run_dip_buy_comparison）共用同一組參數
    scenarios: dict[str, dict] = {
        "10y": {"years": 10},
        "5y": {"years": 5},
        "crash_10y": {"years": 10, "force_end": _CRASH_DATE},
        "crash_5y": {"years": 5, "force_end": _CRASH_DATE},
        "covid": {"years": 10, "force_start": _COVID_START},
        # 今年 1 月起；年初不足 12 個交易日時 run_dca 會略過該標的（表格為空）
        "ytd": {"force_start": pd.Timestamp(datetime.now(_TW).year, 1, 1)},
        "dotcom": {"force_start": _DOTCOM[0], "force_end": _DOTCOM[1]},
        "gfc": {"force_start": _GFC[0], "force_end": _GFC[1]},
    }
    payload: dict[str, object] = {f"results_{k}": dca_run_all(ticker_data, monthly_amount=3_000, **kw) for k, kw in scenarios.items()}
    payload.update({
        "dip_compare": {
            k: dca_run_dip_buy_comparison(ticker_data, monthly_amount=3_000, **kw) for k, kw in scenarios.items()
        },
        "yearly": dca_run_yearly(ticker_data, monthly_amount=3_000, years=10),
        "last_updated": datetime.now(_TW).strftime("%Y-%m-%d %H:%M:%S"),
        "error": None,
    })
    out = OUT_DIR / "dca.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    print(f"✅ 寫出 {out}")


def generate_bear() -> None:
    print("=== 產生空頭市場 + OHLC 資料 ===")
    ohlc_df = load_ohlc_from_yfinance()
    ohlc_df = _patch_ohlc(ohlc_df)
    bears = find_bear_markets(ohlc_df[["Date", "Close"]].copy())
    distance_to_bear = analyze_bear_market_distance(ohlc_df[["Date", "Close"]].copy())

    clean = ohlc_df.dropna(subset=["Open", "High", "Low", "Close"])
    dates = clean["Date"].dt.strftime("%Y-%m-%d").tolist()
    vix_dict = load_vix_from_yfinance()

    now = datetime.now(_TW).strftime("%Y-%m-%d %H:%M:%S")

    (OUT_DIR / "bear.json").write_text(
        json.dumps({
            "bears": bears,
            "distance_to_bear": distance_to_bear,
            "vix_spikes": analyze_vix_spikes(clean[["Date", "Close"]], vix_dict),
            "vix_spikes_40": analyze_vix_spikes(clean[["Date", "Close"]], vix_dict, threshold=40.0),
            "last_updated": now,
            "error": None,
        }, ensure_ascii=False, separators=(",", ":"))
    )
    print(f"✅ 寫出 {OUT_DIR / 'bear.json'}")

    # 壓縮：日期存成相對 epoch 的整數天數偏移，OHLC 四值取整數，VIX 取 1 位小數，
    # 讓 ohlc.json（最大的靜態檔）大幅縮小；前端載入後再還原成 ISO 日期字串。
    epoch = pd.Timestamp(_OHLC_DATE_EPOCH)
    date_offsets = [(pd.Timestamp(d) - epoch).days for d in dates]

    (OUT_DIR / "ohlc.json").write_text(
        json.dumps({
            "date_epoch": _OHLC_DATE_EPOCH,
            "dates": date_offsets,
            "open":  clean["Open"].round().astype(int).tolist(),
            "high":  clean["High"].round().astype(int).tolist(),
            "low":   clean["Low"].round().astype(int).tolist(),
            "close": clean["Close"].round().astype(int).tolist(),
            "vix":   [
                round(v, 1) if (v := vix_dict.get(d)) is not None else None
                for d in dates
            ],
            "events": KNOWN_EVENTS,
            "event_short": EVENT_SHORT_NAMES,
            "last_updated": now,
            "error": None,
        }, ensure_ascii=False, separators=(",", ":"))
    )
    print(f"✅ 寫出 {OUT_DIR / 'ohlc.json'}")


if __name__ == "__main__":
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    errors = []
    total_start = time.perf_counter()
    for fn in (generate_data, generate_dca, generate_bear):
        fn_start = time.perf_counter()
        try:
            fn()
        except Exception as exc:
            print(f"❌ {fn.__name__} 失敗：{exc}")
            errors.append(exc)
        print(f"⏱  {fn.__name__} 耗時 {time.perf_counter() - fn_start:.1f} 秒")
    print(f"⏱  總耗時 {time.perf_counter() - total_start:.1f} 秒")
    if errors:
        sys.exit(1)
    print("=== 全部完成 ===")
