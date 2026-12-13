import pandas as pd
import pytest

import tw_official
from tw_official import EX_COLUMNS, _parse_ex_table, _parse_reduction_table, adjust_official, official_dca_history


def _raw(closes, refs=None, start="2024-01-01"):
    dates = pd.bdate_range(start, periods=len(closes))
    return pd.DataFrame({"Date": dates, "Close": closes, "Ref": refs or closes})


def _ev(rows):
    return pd.DataFrame(rows, columns=EX_COLUMNS)


def test_cash_dividend_keeps_close_and_records_dividend():
    raw = _raw([100.0, 98.0, 99.0])
    ev = _ev([[raw["Date"][1], "X", 100.0, 97.0, "息", 3.0]])
    out = adjust_official(raw, ev)
    assert out["Close"].tolist() == [100.0, 98.0, 99.0]
    assert out["Dividends"].tolist() == [0.0, 3.0, 0.0]


def test_stock_and_cash_dividend():
    # 前收 31.2、現金 1.2、配股 20‰ → 參考價 30/1.02；股數倍數 1.02
    raw = _raw([31.2, 29.5, 29.6])
    ev = _ev([[raw["Date"][1], "X", 31.2, 30 / 1.02, "權息", 1.2]])
    out = adjust_official(raw, ev)
    assert out["Close"].tolist() == pytest.approx([31.2 / 1.02, 29.5, 29.6])
    assert out["Dividends"].tolist() == pytest.approx([0.0, 1.2 / 1.02, 0.0])


def test_split_detected_from_reference_price_and_scales_earlier_dividend():
    raw = _raw([70.0, 71.0, 10.4, 10.5], refs=[70.0, 71.0, 71.0 / 7 + 0.0, 10.4])
    ev = _ev([[raw["Date"][1], "X", 72.0, 71.0, "息", 1.0]])
    out = adjust_official(raw, ev)
    assert out["Close"].tolist() == pytest.approx([10.0, 71.0 / 7, 10.4, 10.5])
    assert out["Dividends"].tolist() == pytest.approx([0.0, 1.0 / 7, 0.0, 0.0])


def test_parse_twse_and_tpex_ex_tables():
    twse = _parse_ex_table(
        ["資料日期", "股票代號", "股票名稱", "除權息前收盤價", "除權息參考價", "權值+息值", "權/息"],
        [["113年07月25日", "2884", "玉山金", "29.80", "28.03", "1.761697", "權息"],
         ["113年06月13日", "2330", "台積電", "909.00", "905.50", "3.499789", "息"]],
        cash_field="息值",
    )
    assert twse["Date"].tolist() == [pd.Timestamp("2024-07-25"), pd.Timestamp("2024-06-13")]
    assert pd.isna(twse["cash"][0]) and twse["cash"][1] == pytest.approx(3.499789)
    tpex = _parse_ex_table(
        ["除權息日期", "代號", "名稱", "除權息前收盤價", "除權息參考價", "權值", "息值", "權值+息值", "權/息",
         "漲停價", "跌停價", "開始交易基準價", "減除股利參考價", "現金股利"],
        [["113/07/25", "4743", "合一  ", "185.00", "176.20", "8.8", "0", "8.8", "除權", "", "", "", "", "0.00000000"]],
        cash_field="現金股利",
    )
    assert (tpex["code"][0], tpex["kind"][0], tpex["cash"][0]) == ("4743", "權", 0.0)


def test_yahoo_fills_before_official_start_and_latest_days(monkeypatch):
    raw = _raw([100.0, 101.0], start="2010-01-04")
    monkeypatch.setattr(tw_official, "load_twse_stock_history", lambda *a, **k: raw)
    monkeypatch.setattr(tw_official, "load_ex_rights", lambda market: _ev([]))
    yahoo = pd.DataFrame({
        "Date": pd.to_datetime(["2009-12-31", "2010-01-04", "2010-01-05", "2010-01-06"]),
        "Close": [45.0, 50.0, 50.5, 51.0],  # Yahoo 基準是官方的一半
        "Dividends": [0.5, 0.0, 0.0, 0.0],
    })
    out = official_dca_history("1234.TW", yahoo)
    assert out["Date"].dt.strftime("%m-%d").tolist() == ["12-31", "01-04", "01-05", "01-06"]
    assert out["Close"].tolist() == pytest.approx([90.0, 100.0, 101.0, 102.0])
    assert out["Dividends"].tolist() == pytest.approx([1.0, 0.0, 0.0, 0.0])


def test_missing_official_month_raises(monkeypatch):
    raw = pd.DataFrame({"Date": pd.to_datetime(["2010-01-04", "2010-03-01"]), "Close": [100.0, 101.0], "Ref": [100.0, 101.0]})
    monkeypatch.setattr(tw_official, "load_twse_stock_history", lambda *a, **k: raw)
    monkeypatch.setattr(tw_official, "load_ex_rights", lambda market: _ev([]))
    yahoo = pd.DataFrame({
        "Date": pd.to_datetime(["2010-01-04", "2010-02-01", "2010-03-01"]),
        "Close": [50.0, 50.2, 50.5],
        "Dividends": [0.0, 0.0, 0.0],
    })
    with pytest.raises(RuntimeError, match="2010-02"):
        official_dca_history("1234.TW", yahoo)


def test_capital_reduction_from_reduction_table():
    # 長榮 2022：減資 6 成退 6 元，停止前收 80.8、恢復參考價 187；恢復日收盤跌停 169
    raw = _raw([80.8, 169.0], refs=[80.8, 169.0])  # 日收盤的漲跌價差在恢復日給 0，看不出參考價
    ev = _parse_reduction_table([["111/09/19", "2603", "長榮", "80.80", "187.00"]]).assign(Date=raw["Date"][1])
    out = adjust_official(raw, ev)
    assert out["Close"].tolist() == pytest.approx([187.0, 169.0])
    assert out["Dividends"].tolist() == [0.0, 0.0]
    assert _parse_reduction_table([["1120213", "3085", "新零售", "11.00", "22.00"]])["Date"][0] == pd.Timestamp("2023-02-13")


def test_event_on_closed_day_moves_to_next_trading_day():
    raw = _raw([100.0, 98.0])  # 2024-01-01、01-02
    ev = _ev([[pd.Timestamp("2023-12-31"), "X", 100.0, 97.0, "息", 3.0]])
    assert adjust_official(raw, ev)["Dividends"].tolist() == [3.0, 0.0]
