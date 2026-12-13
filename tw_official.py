"""DCA 台股標的的官方價格：證交所（上市 .TW）／櫃買中心（上櫃 .TWO）為主，Yahoo 為輔。

輸出與 Yahoo 給 DCA 的格式相同：Date、Close（已還原分割與配股，以現在的股數為基準）、
Dividends（每股現金股利，同樣換算成現在的股數）。

- 日收盤：證交所 STOCK_DAY／櫃買 tradingStock，2010 起（證交所個股資料最早只到 2010-01-04）
- 除權息：證交所 TWT49U／櫃買 exDailyQ（前收盤、參考價、現金股利）；證交所「權息」只給合計值，
  現金部分另查 TWT49UDetail
- 分割：日收盤的參考價（收盤 − 漲跌價差）跌破前收一半（除權息日的漲跌價差是 X0.00，看不出參考價，
  所以除權息一律以除權息表為準）
- 2010 以前沿用 Yahoo，在接縫處依比例對齊；官方尚未公布的最新幾天也用 Yahoo 補
"""

import functools
import re

import pandas as pd

from taiex_big_drops import (
    _fetch_twse_stock_month,
    _parse_roc_or_ad_date,
    _parse_twse_stock_payload,
    _twse_get,
    load_twse_stock_history,
)

OFFICIAL_START = pd.Timestamp("2010-01-01")
TWSE_EX_URL = "https://www.twse.com.tw/rwd/zh/exRight/TWT49U"
TWSE_EX_DETAIL_URL = "https://www.twse.com.tw/rwd/zh/exRight/TWT49UDetail"
TPEX_DAY_URL = "https://www.tpex.org.tw/www/zh-tw/afterTrading/tradingStock"
TPEX_EX_URL = "https://www.tpex.org.tw/www/zh-tw/bulletin/exDailyQ"
TWSE_REDUCTION_URL = "https://www.twse.com.tw/rwd/zh/reducation/TWTAUU"
TPEX_REDUCTION_URL = "https://www.tpex.org.tw/www/zh-tw/bulletin/revivt"
EX_COLUMNS = ["Date", "code", "prev", "ref", "kind", "cash"]


def _ex_date(s: str) -> pd.Timestamp | None:
    """'113年01月17日'、'113/01/17' 或 '1130117' → Timestamp。"""
    s = s.strip()
    if s.isdigit() and len(s) == 7:
        s = f"{s[:3]}/{s[3:5]}/{s[5:]}"
    return _parse_roc_or_ad_date(s.replace("年", "/").replace("月", "/").replace("日", "").strip())


def _num(s) -> float:
    return float(str(s).replace(",", "").strip())


def _parse_ex_table(fields: list[str], rows: list[list], cash_field: str | None) -> pd.DataFrame:
    """除權息表 → EX_COLUMNS。cash：除息為息值、除權為 0、權息看 cash_field（沒有時為 NaN，待查明細）。"""
    idx = {f.strip(): i for i, f in enumerate(fields)}
    out = []
    for r in rows:
        date = _ex_date(str(r[0]))
        try:
            prev, ref = _num(r[idx["除權息前收盤價"]]), _num(r[idx["除權息參考價"]])
            total = _num(r[idx["權值+息值"]])
        except (KeyError, ValueError):
            continue
        kind = str(r[idx["權/息"]]).strip().replace("除", "")  # 櫃買寫「除權」「除息」「除權息」
        if cash_field is not None and cash_field in idx:
            cash = _num(r[idx[cash_field]])
        elif kind == "息":
            cash = total
        elif kind == "權":
            cash = 0.0
        else:
            cash = float("nan")
        if date is not None:
            out.append({"Date": date, "code": str(r[1]).strip(), "prev": prev, "ref": ref, "kind": kind, "cash": cash})
    return pd.DataFrame(out, columns=EX_COLUMNS)


def _fetch_ex_year(market: str, year: int) -> pd.DataFrame:
    if market == "TW":
        p = _twse_get(TWSE_EX_URL, {"response": "json", "startDate": f"{year}0101", "endDate": f"{year}1231"})
        if p.get("stat") != "OK":
            return pd.DataFrame(columns=EX_COLUMNS)
        return _parse_ex_table(p.get("fields") or [], p.get("data") or [], cash_field="息值")
    p = _twse_get(TPEX_EX_URL, {"response": "json", "startDate": f"{year}/01/01", "endDate": f"{year}/12/31"})
    t = (p.get("tables") or [{}])[0]
    return _parse_ex_table(t.get("fields") or [], t.get("data") or [], cash_field="現金股利")


def _parse_reduction_table(rows: list[list]) -> pd.DataFrame:
    """減資恢復買賣表（證交所、櫃買欄位順序相同：日期、代號、名稱、停止前收盤、恢復參考價…）→ EX_COLUMNS。

    kind＝「減資」、cash＝0：股數倍數 g＝前收 ÷ 參考價，退還的股款視同按參考價再投入。
    """
    out = []
    for r in rows:
        date = _ex_date(str(r[0]))
        try:
            prev, ref = _num(r[3]), _num(r[4])
        except ValueError:
            continue
        if date is not None and ref > 0:
            out.append({"Date": date, "code": str(r[1]).strip(), "prev": prev, "ref": ref, "kind": "減資", "cash": 0.0})
    return pd.DataFrame(out, columns=EX_COLUMNS)


def _fetch_reduction_year(market: str, year: int) -> pd.DataFrame:
    # shortcut: 證交所減資表只能查 2011 起，2010 的減資不處理
    if market == "TW":
        if year < 2011:
            return pd.DataFrame(columns=EX_COLUMNS)
        p = _twse_get(TWSE_REDUCTION_URL, {"response": "json", "startDate": f"{year}0101", "endDate": f"{year}1231"})
        return _parse_reduction_table(p.get("data") or [] if p.get("stat") == "OK" else [])
    p = _twse_get(TPEX_REDUCTION_URL, {"response": "json", "startDate": f"{year}/01/01", "endDate": f"{year}/12/31"})
    return _parse_reduction_table((p.get("tables") or [{}])[0].get("data") or [])


@functools.cache
def load_ex_rights(market: str, start_year: int = OFFICIAL_START.year) -> pd.DataFrame:
    """全市場除權息與減資事件。"""
    return pd.concat(
        [_load_yearly(market, "_ex_rights.csv", _fetch_ex_year, start_year),
         _load_yearly(market, "_reductions.csv", _fetch_reduction_year, start_year)],
        ignore_index=True,
    )


def _load_yearly(market: str, name: str, fetch, start_year: int) -> pd.DataFrame:
    """逐年查全市場事件表；過去年度快取於 cache/<twse|tpex>_stock/<name>，今年每次重查。"""
    from price_cache import CACHE_DIR, read_cache, write_cache  # pylint: disable=import-outside-toplevel

    path = CACHE_DIR / ("twse_stock" if market == "TW" else "tpex_stock") / name
    cached = read_cache(path)
    this_year = pd.Timestamp.now().year
    frames = []
    for year in range(start_year, this_year + 1):
        hit = cached[cached["Date"].dt.year == year] if cached is not None else None
        if year < this_year and hit is not None and not hit.empty:
            frames.append(hit)
            continue
        fresh = pd.DataFrame(columns=EX_COLUMNS)
        for attempt in range(3):
            try:
                fresh = fetch(market, year)
                break
            except Exception as e:  # noqa: BLE001 - 重試後仍失敗就拋出：少了事件會漏股息，呼叫端改用 Yahoo
                print(f"⚠ {market} {year} {name} 查詢失敗（第 {attempt + 1} 次）：{e}")
                if attempt == 2:
                    raise
        if year < this_year and not fresh.empty:
            cached = pd.concat([cached, fresh], ignore_index=True) if cached is not None else fresh
            write_cache(path, cached.sort_values(["Date", "code"]))
        frames.append(fresh)
    frames = [f for f in frames if not f.empty]
    if not frames:
        return pd.DataFrame(columns=EX_COLUMNS)
    return pd.concat(frames, ignore_index=True).assign(code=lambda x: x["code"].astype(str))


def _twse_detail_cash(code: str, date: pd.Timestamp) -> float | None:
    """證交所權息明細的每股現金股利（快取於 cache/twse_stock/_ex_cash.csv）。"""
    from price_cache import CACHE_DIR, read_cache, write_cache  # pylint: disable=import-outside-toplevel

    path = CACHE_DIR / "twse_stock" / "_ex_cash.csv"
    cached = read_cache(path)
    if cached is not None:
        hit = cached[(cached["code"].astype(str) == code) & (cached["Date"] == date)]
        if not hit.empty:
            return float(hit["cash"].iloc[0])
    try:
        p = _twse_get(TWSE_EX_DETAIL_URL, {"STK_NO": code, "T1": date.strftime("%Y%m%d"), "response": "json"})
        m = re.match(r"\s*([\d.]+)", str(p["data"][0][2]))
        cash = float(m.group(1)) if m else 0.0
    except Exception as e:  # noqa: BLE001
        print(f"⚠ {code} {date.date()} 權息明細查詢失敗：{e}")
        return None
    row = pd.DataFrame([{"Date": date, "code": code, "cash": cash}])
    write_cache(path, pd.concat([cached, row], ignore_index=True) if cached is not None else row)
    return cash


def _fetch_tpex_stock_month(code: str, year: int, month: int) -> pd.DataFrame:
    """櫃買中心個股單月日收盤（欄位順序與證交所 STOCK_DAY 相同）；失敗回傳空表。"""
    try:
        p = _twse_get(TPEX_DAY_URL, {"code": code, "date": f"{year}/{month:02d}/01", "response": "json"})
        rows = (p.get("tables") or [{}])[0].get("data") or []
        return _parse_twse_stock_payload({"stat": "OK", "data": rows})
    except Exception as e:  # noqa: BLE001
        print(f"⚠ TPEx {code} {year}-{month:02d} 查詢失敗：{e}")
        return pd.DataFrame(columns=["Date", "Close", "Ref"])


def adjust_official(raw: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """原始日收盤 + 除權息事件 → Date、Close（還原到現在股數）、Dividends（每股現金，現在股數）。

    每個事件的股數倍數 g＝(前收 − 現金股利) ÷ 參考價（純除息為 1）；除權息表日期遇停市（颱風）順延到下個交易日。
    減資（kind＝減資、cash＝0）的 g＝前收 ÷ 參考價。非事件日參考價跌破前收一半視為分割（g＝前收 ÷ 參考價取整數）。
    日收盤的漲跌價差在減資恢復日不可靠（長榮 2022 給 0），所以減資只看減資表、不從日收盤推。
    """
    d = raw.sort_values("Date").reset_index(drop=True)
    dates = d["Date"]
    close = d["Close"].astype(float)
    g: dict[int, float] = {}
    cash: dict[int, float] = {}
    for _, e in events.iterrows():
        i = int(dates.searchsorted(e["Date"]))
        if i >= len(d):
            continue
        f = 1.0 if e["kind"] == "息" else (e["prev"] - e["cash"]) / e["ref"]
        g[i] = f if abs(f - 1) > 0.002 else 1.0  # 參考價取到升降單位，純除息會有些微誤差
        cash[i] = float(e["cash"])
    prev = close.shift(1)
    ref = d["Ref"].astype(float) if "Ref" in d.columns else close
    for i in d.index[(ref / prev) < 0.5]:
        g.setdefault(int(i), float(round(prev.iloc[i] / ref.iloc[i])))

    after = pd.Series(1.0, index=d.index)  # 該日之後（不含當日）所有事件的倍數乘積
    for i, f in g.items():
        after[d.index < i] *= f
    divs = pd.Series(0.0, index=d.index)
    for i, c in cash.items():
        if c > 0:
            divs[i] += c / (g[i] * after[i])
    return pd.DataFrame({"Date": dates, "Close": close / after, "Dividends": divs})


def official_dca_history(ticker: str, yahoo: pd.DataFrame) -> pd.DataFrame:
    """DCA 用的台股歷史（Date、Close、Dividends）：官方資料為主，Yahoo 補 2010 以前與最新幾天。"""
    code, market = ticker.split(".")
    yahoo = yahoo.sort_values("Date").reset_index(drop=True)
    start = max(OFFICIAL_START, pd.Timestamp(yahoo["Date"].min())) if not yahoo.empty else OFFICIAL_START
    if market == "TW":
        raw = load_twse_stock_history(code, start, fetch=_fetch_twse_stock_month)
    else:
        raw = load_twse_stock_history(code, start, fetch=_fetch_tpex_stock_month, subdir="tpex_stock")
    if raw.empty:
        print(f"⚠ {ticker} 官方日收盤無資料，改用 Yahoo")
        return yahoo
    raw = raw.drop_duplicates("Date").sort_values("Date")
    # 查詢失敗的月份不會寫入快取，會在中間留下缺口：Yahoo 有交易、官方整月沒資料就放棄官方資料
    inside = yahoo[(yahoo["Date"] >= raw["Date"].min()) & (yahoo["Date"] <= raw["Date"].max())]
    gaps = set(inside["Date"].dt.to_period("M")) - set(raw["Date"].dt.to_period("M"))
    if gaps:
        raise RuntimeError(f"{ticker} 官方日收盤缺月份 {sorted(map(str, gaps))}")
    ex = load_ex_rights(market)
    ev = ex[(ex["code"] == code) & (ex["Date"] >= raw["Date"].min())].copy()
    for i in ev.index[ev["cash"].isna()]:
        c = _twse_detail_cash(code, ev.at[i, "Date"])
        ev.at[i, "cash"] = c if c is not None else ev.at[i, "prev"] - ev.at[i, "ref"]  # 查不到明細就當全是現金
    out = adjust_official(raw, ev)

    def scaled(part: pd.DataFrame, day: pd.Timestamp) -> pd.DataFrame:
        """把 Yahoo 片段換算成官方基準：以 day 當天兩邊收盤的比例縮放（day 不在兩邊時不縮放）。"""
        o = out.loc[out["Date"] == day, "Close"]
        y = yahoo.loc[yahoo["Date"] == day, "Close"]
        k = float(o.iloc[0]) / float(y.iloc[0]) if len(o) and len(y) else 1.0
        return part.assign(Close=part["Close"] * k, Dividends=part["Dividends"] * k)[["Date", "Close", "Dividends"]]

    first, last = out["Date"].iloc[0], out["Date"].iloc[-1]
    before = scaled(yahoo[yahoo["Date"] < first], first)
    newer = scaled(yahoo[yahoo["Date"] > last], last)
    return pd.concat([before, out, newer], ignore_index=True)
