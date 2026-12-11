import pandas as pd
import pytest

from dca import _max_drawdown, _merge_extra_buys, _xirr, run_yearly, run_dca


# ── _xirr ─────────────────────────────────────────────────────────────────


class TestXirr:
    def test_too_few_cashflows_returns_none(self):
        assert _xirr([(pd.Timestamp("2020-01-01"), -1000.0)]) is None
        assert _xirr([]) is None

    def test_single_period_ten_percent_return(self):
        # -1000 流出，一年後回收 1100 → IRR = 10%
        cashflows = [
            (pd.Timestamp("2020-01-01"), -1000.0),
            (pd.Timestamp("2021-01-01"), 1100.0),
        ]
        result = _xirr(cashflows)
        assert result == pytest.approx(10.0, abs=0.2)

    def test_zero_return(self):
        # 流入等於流出，IRR 應接近 0%
        cashflows = [
            (pd.Timestamp("2020-01-01"), -1000.0),
            (pd.Timestamp("2021-01-01"), 1000.0),
        ]
        result = _xirr(cashflows)
        assert result == pytest.approx(0.0, abs=0.2)

    def test_negative_return(self):
        # 虧損：投入 1000，一年後只剩 800 → IRR 為負
        cashflows = [
            (pd.Timestamp("2020-01-01"), -1000.0),
            (pd.Timestamp("2021-01-01"), 800.0),
        ]
        result = _xirr(cashflows)
        assert result is not None
        assert result < 0

    def test_multiple_cashflows(self):
        # 分批投入後最終回收，IRR 應介於合理區間內（正報酬）
        cashflows = [
            (pd.Timestamp("2020-01-01"), -1000.0),
            (pd.Timestamp("2020-07-01"), -1000.0),
            (pd.Timestamp("2021-01-01"), 2500.0),
        ]
        result = _xirr(cashflows)
        assert result is not None
        assert result > 0


# ── _max_drawdown ─────────────────────────────────────────────────────────


class TestMaxDrawdown:
    def _series(self, values):
        return pd.Series(values, index=pd.date_range("2020-01-01", periods=len(values), freq="D"), dtype=float)

    def test_empty_returns_none(self):
        assert _max_drawdown(self._series([]), self._series([])) is None

    def test_known_drawdown_percentage(self):
        close = self._series([100, 120, 80, 90, 110])
        assert _max_drawdown(close, close * 0) == pytest.approx(-33.33, abs=0.01)

    def test_dividend_is_not_a_drawdown(self):
        close = self._series([100, 95, 95])
        divs = self._series([0, 5, 0])
        assert _max_drawdown(close, divs) == 0.0


# ── _merge_extra_buys ────────────────────────────────────────────────────


class TestMergeExtraBuys:
    def _trading_dates(self):
        # 2020-01-01 起連續 10 個日曆天（未特意排除假日，測試不依賴此假設）
        return pd.date_range("2020-01-01", periods=10, freq="D")

    def test_no_extra_buys_returns_original(self):
        dates = self._trading_dates()
        buy_events = {dates[0]: 1000.0}
        result = _merge_extra_buys(buy_events, None, dates)
        assert result == buy_events

    def test_extra_buy_on_new_date_is_added(self):
        dates = self._trading_dates()
        buy_events = {dates[0]: 1000.0}
        extra = {dates[3]: 2000.0}
        result = _merge_extra_buys(buy_events, extra, dates)
        assert result[dates[0]] == 1000.0
        assert dates[3] not in result  # 觸發日當天不買
        assert result[dates[4]] == 2000.0

    def test_extra_buy_colliding_with_existing_date_sums_amounts(self):
        dates = self._trading_dates()
        buy_events = {dates[2]: 1000.0}
        extra = {dates[1]: 2000.0}
        result = _merge_extra_buys(buy_events, extra, dates)
        assert result[dates[2]] == 3000.0

    def test_extra_buy_outside_range_is_ignored(self):
        dates = self._trading_dates()
        buy_events = {dates[0]: 1000.0}
        before_range = dates[0] - pd.Timedelta(days=5)
        after_range = dates[-1] + pd.Timedelta(days=5)
        extra = {before_range: 500.0, after_range: 500.0}
        result = _merge_extra_buys(buy_events, extra, dates)
        assert result == buy_events

    def test_original_buy_events_not_mutated(self):
        dates = self._trading_dates()
        buy_events = {dates[0]: 1000.0}
        _merge_extra_buys(buy_events, {dates[3]: 500.0}, dates)
        assert dates[4] not in buy_events


# ── run_yearly ───────────────────────────────────────────────────────────


class TestRunYearly:
    def _hist(self, start, end, price_fn):
        dates = pd.bdate_range(start, end)
        return pd.DataFrame({
            "Date": dates,
            "Close": [price_fn(d) for d in dates],
            "Dividends": 0.0,
        })

    def test_each_year_buys_twelve_times_and_flat_price_has_zero_irr(self):
        hist = self._hist("2020-01-01", "2023-06-30", lambda d: 100.0)
        out = run_yearly({"X": (hist, None)}, monthly_amount=1000, years=2,
                         today=pd.Timestamp("2023-06-30"))
        assert out["years"] == [2021, 2022, 2023]
        assert out["ytd_year"] == 2023
        by_year = out["results"][0]["by_year"]
        assert by_year["2021"]["months"] == 12
        assert by_year["2022"]["months"] == 12
        assert by_year["2023"]["months"] == 6  # YTD 只到 6 月
        assert by_year["2021"]["irr"] == pytest.approx(0.0, abs=0.01)

    def test_years_are_independent(self):
        # 2021 年價格上漲、2022 年價格下跌，各年 XIRR 應各自反映當年走勢
        def price(d):
            return 100.0 + d.day_of_year if d.year == 2021 else 400.0 - d.day_of_year
        hist = self._hist("2021-01-01", "2022-12-31", price)
        out = run_yearly({"X": (hist, None)}, monthly_amount=1000, years=1,
                         today=pd.Timestamp("2022-12-31"))
        by_year = out["results"][0]["by_year"]
        assert by_year["2021"]["irr"] > 0
        assert by_year["2022"]["irr"] < 0


@pytest.mark.parametrize(("ex_date", "expected_value"), [
    # 首次扣款日就是除息日：當天買的股數領不到股息
    ("2024-01-05", 12_000),
    # 除息日前已持有 10 股，每股配 10 元，次交易日再投入 100 元
    ("2024-01-08", 12_100),
])
def test_dividend_requires_shares_held_before_ex_date(ex_date, expected_value):
    dates = pd.bdate_range("2024-01-01", "2024-12-31")
    hist = pd.DataFrame({"Date": dates, "Close": 100.0, "Dividends": 0.0})
    hist.loc[hist["Date"] == pd.Timestamp(ex_date), "Dividends"] = 10.0
    r = run_dca("X", hist, None, monthly_amount=1000, force_start=dates[0], force_end=dates[-1])
    assert r is not None
    assert r["reinvest"]["market_value"] == expected_value


def test_leveraged_amount_is_divided():
    dates = pd.bdate_range("2024-01-01", "2024-12-31")
    hist = pd.DataFrame({"Date": dates, "Close": 100.0, "Dividends": 0.0})
    extra = {pd.Timestamp("2024-06-18"): 3000.0}
    for ticker, per_buy in [("0050.TW", 3000), ("SSO", 1500), ("TQQQ", 1000)]:
        r = run_dca(ticker, hist, None, monthly_amount=3000, force_start=dates[0],
                    force_end=dates[-1], extra_buys=extra)
        assert r is not None
        assert r["monthly_amount"] == per_buy
        assert r["invested"] == per_buy * 13


def test_load_ticker_history_keeps_cached_close_when_yahoo_returns_nan(tmp_path, monkeypatch):
    import dca
    import price_cache

    monkeypatch.setattr(price_cache, "CACHE_DIR", tmp_path)
    day = pd.Timestamp("2026-12-10")
    price_cache.write_cache(tmp_path / "dca" / "X.csv",
                            pd.DataFrame({"Date": [day], "Close": [91.1], "Dividends": [0.0]}))

    class FakeTicker:
        def __init__(self, _):
            pass

        def history(self, **_):
            return pd.DataFrame({"Close": [float("nan")], "Dividends": [0.0]}, index=[day])

    monkeypatch.setattr(dca.yf, "Ticker", FakeTicker)
    df, _ = dca._load_ticker_history("X")
    assert df["Close"].tolist() == [91.1]
