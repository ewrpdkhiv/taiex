"""共用的本地價格資料快取：讀取、合併、寫回 CSV。

讓 taiex_big_drops.py / dca.py 在重複執行時只需增量抓取新資料，
歷史資料保留在 cache/ 底下並隨 repo 一併 commit。
"""

from pathlib import Path

import pandas as pd

CACHE_DIR = Path(__file__).parent / "cache"

# 每次增量抓取時，從「快取最後日期 - OVERLAP_DAYS」開始重抓，
# 覆蓋掉可能延遲定案的收盤資料（例如假日、交易所延後更新）。
OVERLAP_DAYS = 7


def _merge_frames(cached: pd.DataFrame | None, fresh: pd.DataFrame) -> pd.DataFrame:
    """依 Date 欄位合併，重疊日期以 fresh 為準，回傳依日期排序後的結果。"""
    if cached is None or cached.empty:
        combined = fresh
    elif fresh.empty:
        combined = cached
    else:
        combined = pd.concat([cached, fresh], ignore_index=True)
    return (
        combined
        .drop_duplicates(subset="Date", keep="last")
        .sort_values("Date")
        .reset_index(drop=True)
    )


def _price_basis_changed(cached: pd.DataFrame, fresh: pd.DataFrame, tolerance: float = 0.005) -> bool:
    """重疊日期的收盤價比值（中位數）偏離超過 tolerance，代表來源已回溯調整整段歷史（分割／配股）。

    取中位數是為了不讓單一天的盤中快照誤判。沒有重疊日期時回傳 False。
    """
    both = cached[["Date", "Close"]].merge(fresh[["Date", "Close"]], on="Date", suffixes=("_old", "_new"))
    deviation = (both["Close_old"] / both["Close_new"] - 1).abs().dropna()
    return bool(not deviation.empty and deviation.median() > tolerance)


def settled(df: pd.DataFrame, ticker: str, now: pd.Timestamp | None = None) -> pd.DataFrame:
    """丟掉收盤價為空的列，以及交易所當天還沒收盤的盤中列（Yahoo 會把即時價放在收盤價欄）。

    shortcut: 只用固定的定案時間（台股 14:00、美股 16:30），資料源延遲更久時需改為核對成交資料。
    """
    taiwan = ticker == "^TWII" or ticker.endswith((".TW", ".TWO"))
    tz, hour = ("Asia/Taipei", 14.0) if taiwan else ("America/New_York", 16.5)
    local = (pd.Timestamp.now(tz="UTC") if now is None else now).tz_convert(tz)
    last = local.normalize().tz_localize(None)
    if local.hour + local.minute / 60 < hour:
        last -= pd.Timedelta(days=1)
    return df[df["Close"].notna() & (df["Date"] <= last)].reset_index(drop=True)


def read_cache(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    df = pd.read_csv(path, parse_dates=["Date"])
    return df if not df.empty else None


def write_cache(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
