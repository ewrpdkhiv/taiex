from collections.abc import Sequence

import pandas as pd
import pytest

from taiex_big_drops import (
    EVENT_SHORT_NAMES,
    KNOWN_EVENTS,
    TRUST_INVESTOR_NAMES,
    _parse_finmind_institutional,
    _parse_finmind_margin,
    _calc_margin_maintenance,
    _parse_roc_or_ad_date,
    _parse_twse_month_payload,
    analyze_bear_market_distance,
    analyze_post_vix_returns,
    analyze_vix_spikes,
    analyze_christmas_returns,
    analyze_year_end_returns,
    load_year_volume,
    rank_year_volume,
    _parse_twse_volume_payload,
    analyze_fed_returns,
    analyze_holiday_returns,
    analyze_ma_touch_returns,
    analyze_post_drop_returns,
    analyze_post_gain_returns,
    calculate_daily_returns,
    find_bear_markets,
    find_longest_streaks,
    find_top_foreign_net_buys,
    find_top_foreign_net_sells,
    find_top_margin_changes,
    patch_missing_trading_days,
    cached_month_fetch,
    _fetch_twse_month,
    rank_latest_day,
    rank_latest_foreign,
    rank_latest_margin,
    institutional_yearly_net,
    load_latest_margin,
    load_margin_maintenance,
    load_margin_history,
    _fix_unadjusted_splits,
    _parse_twse_stock_payload,
    load_ytd_returns,
    index_monthly,
    leverage_yearly,
    margin_monthly,
    ytd_return,
)


# ── _parse_roc_or_ad_date ────────────────────────────────────────────────────


class TestParseRocOrAdDate:
    def test_roc_date(self):
        assert _parse_roc_or_ad_date("114/04/07") == pd.Timestamp("2025-04-07")

    def test_roc_date_single_digit(self):
        assert _parse_roc_or_ad_date("114/4/7") == pd.Timestamp("2025-04-07")

    def test_ad_date_with_slash(self):
        # 年份 >= 200 視為西元年，不加 1911
        assert _parse_roc_or_ad_date("2025/04/07") == pd.Timestamp("2025-04-07")

    def test_ad_date_with_dash(self):
        assert _parse_roc_or_ad_date("2025-04-07") == pd.Timestamp("2025-04-07")

    def test_invalid_string_returns_none(self):
        assert _parse_roc_or_ad_date("not-a-date") is None

    def test_invalid_month_returns_none(self):
        assert _parse_roc_or_ad_date("114/13/07") is None

    def test_non_numeric_slash_format_returns_none(self):
        assert _parse_roc_or_ad_date("abc/def/ghi") is None


# ── _parse_twse_month_payload ────────────────────────────────────────────


class TestParseTwseMonthPayload:
    def test_parses_real_api_shape(self):
        # 對應 TWSE MI_5MINS_HIST API 實際回傳格式（1999 年 2 月，含補行上班日
        # 星期六 88/02/20，這正是 yfinance 缺漏的那筆）
        payload = {
            "stat": "OK",
            "title": "88年02月 發行量加權股價指數歷史資料",
            "date": "19990201",
            "fields": ["日期", "開盤指數", "最高指數", "最低指數", "收盤指數"],
            "data": [
                [" 88/02/10", "5,669.23", "5,811.33", "5,669.23", "5,798.00"],
                [" 88/02/20", "6,040.57", "6,086.76", "5,977.01", "6,072.33"],
                [" 88/02/22", "6,216.01", "6,343.84", "6,168.94", "6,313.63"],
            ],
            "total": 3,
        }
        result = _parse_twse_month_payload(payload)

        assert list(result["Date"]) == [
            pd.Timestamp("1999-02-10"),
            pd.Timestamp("1999-02-20"),
            pd.Timestamp("1999-02-22"),
        ]
        row = result.iloc[1]
        assert row["Open"] == pytest.approx(6040.57)
        assert row["High"] == pytest.approx(6086.76)
        assert row["Low"] == pytest.approx(5977.01)
        assert row["Close"] == pytest.approx(6072.33)

    def test_non_ok_status_returns_empty(self):
        result = _parse_twse_month_payload({"stat": "查無資料", "data": []})
        assert result.empty
        assert list(result.columns) == ["Date", "Open", "High", "Low", "Close"]


# ── patch_missing_trading_days ────────────────────────────────────────────


class TestPatchMissingTradingDays:
    def test_inserts_dates_missing_from_source(self):
        # df 缺了 1999-02-20（補行上班日星期六），TWSE 官方資料裡有
        df = pd.DataFrame({
            "Date": [pd.Timestamp("1999-02-10"), pd.Timestamp("1999-02-22")],
            "Close": [5798.00, 6313.63],
        })

        def fake_fetch_month(year, month):
            if (year, month) != (1999, 2):
                return pd.DataFrame(columns=["Date", "Open", "High", "Low", "Close"])
            return pd.DataFrame([
                {"Date": pd.Timestamp("1999-02-10"), "Open": 5669.23, "High": 5811.33, "Low": 5669.23, "Close": 5798.00},
                {"Date": pd.Timestamp("1999-02-20"), "Open": 6040.57, "High": 6086.76, "Low": 5977.01, "Close": 6072.33},
                {"Date": pd.Timestamp("1999-02-22"), "Open": 6216.01, "High": 6343.84, "Low": 6168.94, "Close": 6313.63},
            ])

        result = patch_missing_trading_days(
            df,
            start="1999-01-01",
            end="1999-03-31",
            fetch_month=fake_fetch_month,
        )

        assert list(result["Date"]) == [
            pd.Timestamp("1999-02-10"),
            pd.Timestamp("1999-02-20"),
            pd.Timestamp("1999-02-22"),
        ]
        inserted = result[result["Date"] == pd.Timestamp("1999-02-20")].iloc[0]
        assert inserted["Close"] == pytest.approx(6072.33)

    def test_no_missing_dates_returns_original_df(self):
        df = pd.DataFrame({
            "Date": [pd.Timestamp("1999-02-10"), pd.Timestamp("1999-02-22")],
            "Close": [5798.00, 6313.63],
        })

        def fake_fetch_month(year, month):
            return pd.DataFrame([
                {"Date": pd.Timestamp("1999-02-10"), "Open": 0, "High": 0, "Low": 0, "Close": 5798.00},
                {"Date": pd.Timestamp("1999-02-22"), "Open": 0, "High": 0, "Low": 0, "Close": 6313.63},
            ])

        result = patch_missing_trading_days(
            df,
            start="1999-02-01",
            end="1999-02-28",
            fetch_month=fake_fetch_month,
        )

        assert result is df


# ── find_bear_markets ─────────────────────────────────────────────────────


def _make_df(closes: Sequence[float], lows: Sequence[float] | None = None) -> pd.DataFrame:
    dates = pd.date_range("2020-01-01", periods=len(closes), freq="D")
    return pd.DataFrame({"Date": dates, "Close": closes, "Low": lows or closes})


class TestFetchTwseMonthStrict:
    def test_network_error_raises_only_when_strict(self, monkeypatch):
        def boom(*args, **kwargs):
            raise ConnectionError("down")

        monkeypatch.setattr("requests.get", boom)
        assert _fetch_twse_month(2026, 1).empty
        with pytest.raises(ConnectionError):
            _fetch_twse_month(2026, 1, strict=True)

    def test_no_data_does_not_raise_when_strict(self, monkeypatch):
        class Resp:
            def raise_for_status(self):
                pass

            def json(self):
                return {"stat": "很抱歉，沒有符合條件的資料!"}

        monkeypatch.setattr("requests.get", lambda *a, **k: Resp())
        assert _fetch_twse_month(2026, 12, strict=True).empty


class TestCachedMonthFetch:
    def test_fetches_once_and_retries_failed_month(self, tmp_path):
        calls = []

        def fake(year, month):
            calls.append(month)
            if month == 2:  # 模擬查詢失敗
                return pd.DataFrame(columns=["Date", "Open", "High", "Low", "Close"])
            return pd.DataFrame([{"Date": pd.Timestamp(year, month, 5), "Open": 1.0, "High": 2.0, "Low": 0.5, "Close": 1.5}])

        path = tmp_path / "twse.csv"
        for _ in range(2):
            fetch = cached_month_fetch(path, fetch=fake)
            assert fetch(1999, 1)["Close"].tolist() == [1.5]
            assert fetch(1999, 2).empty

        assert calls == [1, 2, 2]


class TestFindBearMarkets:
    def test_no_bear_market_below_threshold(self):
        # 最大跌幅僅 10%，低於 20% 門檻
        df = _make_df([100, 105, 110, 99, 108])
        assert find_bear_markets(df, threshold=0.20) == []

    def test_single_bear_market_with_recovery(self):
        df = _make_df([100, 105, 110, 90, 95, 85, 111, 120])
        bears = find_bear_markets(df, threshold=0.20)

        assert len(bears) == 1
        bear = bears[0]
        assert bear["peak_date"] == "2020-01-03"
        assert bear["peak_value"] == 110
        assert bear["trough_date"] == "2020-01-06"
        assert bear["trough_value"] == 85
        assert bear["drop_pct"] == pytest.approx(-22.73, abs=0.01)
        assert bear["bear_days"] == 3
        assert bear["recovery_date"] == "2020-01-07"
        assert bear["recovery_days"] == 4

    def test_bear_market_without_recovery(self):
        # 資料結束前尚未回到高點，recovery 應為 None
        df = _make_df([100, 110, 80])
        bears = find_bear_markets(df, threshold=0.20)

        assert len(bears) == 1
        assert bears[0]["recovery_date"] is None
        assert bears[0]["recovery_days"] is None

    def test_two_consecutive_bear_markets(self):
        # 第一次空頭觸底恢復後，緊接著出現第二次空頭
        df = _make_df([100, 70, 100, 60, 100])
        bears = find_bear_markets(df, threshold=0.20)

        assert len(bears) == 2
        assert bears[0]["trough_value"] == 70
        assert bears[1]["trough_value"] == 60

    def test_uses_intraday_high_and_low(self):
        # 收盤最多只跌 ~18%（110→90），但盤中最高 120、最低 85 → 跌幅 29%
        df = pd.DataFrame({
            "Date": pd.date_range("2020-01-01", periods=5, freq="D"),
            "Close": [100, 110, 90, 95, 112],
            "High": [101, 120, 92, 96, 121],
            "Low": [99, 108, 85, 93, 110],
        })
        bears = find_bear_markets(df, threshold=0.20)

        assert len(bears) == 1
        bear = bears[0]
        assert bear["peak_date"] == "2020-01-02"
        assert bear["peak_value"] == 120
        assert bear["trough_date"] == "2020-01-03"
        assert bear["trough_value"] == 85
        assert bear["drop_pct"] == pytest.approx(-29.17, abs=0.01)
        # 收盤 112 未站回 120，但盤中最高 121 已觸及高點
        assert bear["recovery_date"] == "2020-01-05"

    def test_missing_high_low_falls_back_to_close(self):
        df = pd.DataFrame({
            "Date": pd.date_range("2020-01-01", periods=3, freq="D"),
            "Close": [100, 110, 80],
            "High": [100, float("nan"), 80],
            "Low": [100, 110, float("nan")],
        })
        bears = find_bear_markets(df, threshold=0.20)

        assert bears[0]["peak_value"] == 110
        assert bears[0]["trough_value"] == 80


# ── analyze_post_drop_returns ────────────────────────────────────────────


class TestAnalyzePostDropReturns:
    def _make_returns_df(self):
        # 索引 1（100→94，-6%）與索引 3（95→90，-5.26%）皆為 >=5% 大跌日
        closes = [100, 94, 95, 90, 92, 97, 99, 101, 103, 105]
        return calculate_daily_returns(_make_df(closes))

    def test_sample_size_counts_drop_days(self):
        df = self._make_returns_df()
        result = analyze_post_drop_returns(df, threshold=5.0, horizons=(2, 4))
        assert result["threshold"] == 5.0
        assert result["sample_size"] == 2

    def test_horizon_statistics(self):
        df = self._make_returns_df()
        result = analyze_post_drop_returns(df, threshold=5.0, horizons=(2, 4))
        by_days = {h["days"]: h for h in result["horizons"]}

        h2 = by_days[2]
        assert h2["sample_size"] == 2
        assert h2["avg_return_pct"] == pytest.approx(1.76, abs=0.01)
        assert h2["win_rate_pct"] == pytest.approx(50.0, abs=0.01)

        h4 = by_days[4]
        assert h4["sample_size"] == 2
        assert h4["avg_return_pct"] == pytest.approx(7.71, abs=0.01)
        assert h4["win_rate_pct"] == pytest.approx(100.0, abs=0.01)

    def test_horizon_includes_per_event_details(self):
        df = self._make_returns_df()
        result = analyze_post_drop_returns(df, threshold=5.0, horizons=(2,))
        events = result["horizons"][0]["events"]
        assert events == [
            {
                "date": "2020-01-02",
                "drop_pct": pytest.approx(-6.0, abs=0.01),
                "return_pct": pytest.approx(-4.26, abs=0.01),
            },
            {
                "date": "2020-01-04",
                "drop_pct": pytest.approx(-5.26, abs=0.01),
                "return_pct": pytest.approx(7.78, abs=0.01),
            },
        ]

    def test_horizon_beyond_available_data_has_zero_sample(self):
        df = self._make_returns_df()
        # 資料只有 10 筆，horizon=100 一定超出範圍
        result = analyze_post_drop_returns(df, threshold=5.0, horizons=(100,))
        assert result["horizons"][0] == {"days": 100, "sample_size": 0}

    def test_no_drops_above_threshold(self):
        df = calculate_daily_returns(_make_df([100, 101, 102, 103]))
        result = analyze_post_drop_returns(df, threshold=5.0, horizons=(1,))
        assert result["sample_size"] == 0
        assert result["horizons"][0] == {"days": 1, "sample_size": 0}


# ── analyze_post_gain_returns ────────────────────────────────────────────


class TestAnalyzePostGainReturns:
    def _make_returns_df(self):
        # 索引 1（100→106，+6%）與索引 3（100→105.26，+5.26%）皆為 >=5% 大漲日
        closes = [100, 106, 100, 105.26, 102, 97, 99, 101, 103, 105]
        return calculate_daily_returns(_make_df(closes))

    def test_sample_size_counts_gain_days(self):
        df = self._make_returns_df()
        result = analyze_post_gain_returns(df, threshold=5.0, horizons=(2, 4))
        assert result["threshold"] == 5.0
        assert result["sample_size"] == 2

    def test_horizon_includes_per_event_details(self):
        df = self._make_returns_df()
        result = analyze_post_gain_returns(df, threshold=5.0, horizons=(2,))
        events = result["horizons"][0]["events"]
        assert events == [
            {
                "date": "2020-01-02",
                "gain_pct": pytest.approx(6.0, abs=0.01),
                "return_pct": pytest.approx(-0.70, abs=0.01),
            },
            {
                "date": "2020-01-04",
                "gain_pct": pytest.approx(5.26, abs=0.01),
                "return_pct": pytest.approx(-7.85, abs=0.01),
            },
        ]

    def test_horizon_beyond_available_data_has_zero_sample(self):
        df = self._make_returns_df()
        # 資料只有 10 筆，horizon=100 一定超出範圍
        result = analyze_post_gain_returns(df, threshold=5.0, horizons=(100,))
        assert result["horizons"][0] == {"days": 100, "sample_size": 0}

    def test_no_gains_above_threshold(self):
        df = calculate_daily_returns(_make_df([100, 99, 98, 97]))
        result = analyze_post_gain_returns(df, threshold=5.0, horizons=(1,))
        assert result["sample_size"] == 0
        assert result["horizons"][0] == {"days": 1, "sample_size": 0}


# ── analyze_holiday_returns ─────────────────────────────────────────────


class TestAnalyzeHolidayReturns:
    def _make_df(self):
        # 2025 中秋為 10/6（週一），10/3（五）收盤後休市到 10/7（二）
        dates = pd.to_datetime([
            "2025-10-01", "2025-10-02", "2025-10-03",
            "2025-10-07", "2025-10-08", "2025-10-09",
        ])
        closes = [90, 95, 100, 102, 98, 110]
        return pd.DataFrame({"Date": dates, "Close": closes})

    def test_event_has_holiday_range_and_buy_sell_dates(self):
        result = analyze_holiday_returns(
            self._make_df(), ("2025-10-06",), horizons=(1,)
        )
        assert result["sample_size"] == 1
        assert result["horizons"][0]["events"] == [{
            "festival_date": "2025-10-06",
            "holiday_start": "2025-10-04",
            "holiday_end": "2025-10-06",
            "holiday_days": 3,
            "buy_date": "2025-10-03",
            "sell_date": "2025-10-07",
            "buy_close": 100.0,
            "sell_close": 102.0,
            "return_pct": pytest.approx(2.0, abs=0.01),
        }]

    def test_horizon_counts_from_first_day_after_holiday(self):
        result = analyze_holiday_returns(
            self._make_df(), ("2025-10-06",), horizons=(2, 3)
        )
        by_days = {h["days"]: h for h in result["horizons"]}
        assert by_days[2]["events"][0]["sell_date"] == "2025-10-08"
        assert by_days[2]["win_rate_pct"] == pytest.approx(0.0)
        assert by_days[3]["events"][0]["sell_date"] == "2025-10-09"
        assert by_days[3]["avg_return_pct"] == pytest.approx(10.0, abs=0.01)

    def test_horizon_beyond_available_data_has_zero_sample(self):
        result = analyze_holiday_returns(
            self._make_df(), ("2025-10-06",), horizons=(4,)
        )
        assert result["horizons"][0] == {"days": 4, "sample_size": 0}

    def test_lunar_new_year_uses_early_market_close(self):
        # 2024 過年：2/5（一）封關，初一 2/10，2/15（四）開紅盤
        df = pd.DataFrame({
            "Date": pd.to_datetime(["2024-02-02", "2024-02-05", "2024-02-15", "2024-02-16"]),
            "Close": [100, 100, 104, 106],
        })
        event = analyze_holiday_returns(df, ("2024-02-10",), horizons=(1,))["horizons"][0]["events"][0]
        assert event["buy_date"] == "2024-02-05"
        assert event["holiday_start"] == "2024-02-06"
        assert event["holiday_end"] == "2024-02-14"
        assert event["holiday_days"] == 9
        assert event["sell_date"] == "2024-02-15"
        assert event["return_pct"] == pytest.approx(4.0, abs=0.01)

    def test_skips_festival_outside_data_or_on_trading_day(self):
        result = analyze_holiday_returns(
            self._make_df(),
            # 2024 早於資料起點；10/2 在資料中有交易（非休市）
            ("2024-09-17", "2025-10-02"),
            horizons=(1,),
        )
        assert result["sample_size"] == 0
        assert result["horizons"][0] == {"days": 1, "sample_size": 0}


# ── analyze_ma_touch_returns ──────────────────────────────────────────────


class TestAnalyzeMaTouchReturns:
    def test_touch_event_and_returns(self):
        # MA3：索引 6 的異常高點推高均線，索引 7 收盤價回落至均線之下 → 觸及事件
        closes = [10, 10, 10, 10, 10, 10, 20, 10, 10, 10]
        df = _make_df(closes)
        result = analyze_ma_touch_returns(df, ma_window=3, horizons=(1, 2))

        assert result["ma_window"] == 3
        assert result["sample_size"] == 1

        by_days = {h["days"]: h for h in result["horizons"]}
        h1 = by_days[1]
        assert h1["sample_size"] == 1
        assert h1["events"] == [
            {
                "date": "2020-01-08",
                "touch_pct": pytest.approx(-25.0, abs=0.01),
                "return_pct": pytest.approx(0.0, abs=0.01),
            }
        ]

    def test_no_touch_when_always_above_ma(self):
        df = _make_df([100, 101, 102, 103, 104, 105])
        result = analyze_ma_touch_returns(df, ma_window=3, horizons=(1,))
        assert result["sample_size"] == 0
        assert result["horizons"][0] == {"days": 1, "sample_size": 0}

    def test_touch_detected_via_intraday_low_even_if_close_stays_above_ma(self):
        # 索引 6：收盤 12 仍高於 MA3(≈11.33)，但當天最低價 11 已跌破均線，
        # 前一天（索引 5）最低價 10.8 仍在均線之上 → 應算作一次跌破事件。
        closes = [10, 10, 10, 10, 10, 12, 12, 12, 10, 10]
        lows = [10, 10, 10, 10, 10, 10.8, 11, 10, 10, 10]
        df = _make_df(closes, lows)
        result = analyze_ma_touch_returns(df, ma_window=3, horizons=(1,))

        assert result["sample_size"] == 1
        h1 = result["horizons"][0]
        assert h1["events"] == [
            {
                "date": "2020-01-07",
                "touch_pct": pytest.approx(-2.94, abs=0.01),
                "return_pct": pytest.approx(0.0, abs=0.01),
            }
        ]


# ── analyze_bear_market_distance ──────────────────────────────────────────


class TestAnalyzeBearMarketDistance:
    def test_already_in_bear_market(self):
        df = _make_df([100, 120, 90])
        df["High"] = df["Close"]
        result = analyze_bear_market_distance(df, threshold=0.20)

        assert result["peak_value"] == 120
        assert result["current_close"] == 90
        assert result["current_drawdown_pct"] == pytest.approx(-25.0, abs=0.01)
        assert result["is_bear_market"] is True
        assert result["points_to_bear"] == 0
        assert result["pct_to_bear"] == 0

    def test_rebound_above_threshold_is_still_bear_market(self):
        df = _make_df([100, 120, 90, 85, 110])
        result = analyze_bear_market_distance(df, threshold=0.20)

        assert result["current_drawdown_pct"] == pytest.approx(-8.33, abs=0.01)
        assert result["is_bear_market"] is True
        assert result["bear_since"] == "2020-01-03"
        assert result["points_to_bear"] == 0
        assert result["pct_to_bear"] == 0

    def test_new_high_ends_bear_market(self):
        df = _make_df([100, 120, 90, 120])
        result = analyze_bear_market_distance(df, threshold=0.20)

        assert result["is_bear_market"] is False
        assert result["bear_since"] is None

    def test_not_yet_bear_market(self):
        df = _make_df([100, 120, 110])
        df["High"] = df["Close"]
        result = analyze_bear_market_distance(df, threshold=0.20)

        assert result["is_bear_market"] is False
        assert result["current_drawdown_pct"] == pytest.approx(-8.33, abs=0.01)
        assert result["bear_threshold_value"] == 96
        assert result["points_to_bear"] == pytest.approx(14.0, abs=0.01)
        assert result["pct_to_bear"] == pytest.approx(14 / 110 * 100, abs=0.01)

    def test_peak_uses_intraday_high(self):
        # 盤中最高價創新高但收盤沒有 → 歷史高點以盤中最高價為準，與 find_bear_markets 一致
        df = _make_df([100, 95, 90])
        df["High"] = [100, 130, 90]
        result = analyze_bear_market_distance(df, threshold=0.20)

        assert result["peak_value"] == 130
        assert result["peak_date"] == "2020-01-02"
        assert result["bear_threshold_value"] == pytest.approx(104.0)
        assert result["is_bear_market"] is True

    def test_current_uses_intraday_low(self):
        # 收盤 100 只拉回 16.7%，但當天盤中最低 95 已跌破門檻 96 → 算進入熊市
        df = _make_df([100, 120, 100], lows=[100, 120, 95])
        df["High"] = df["Close"]
        result = analyze_bear_market_distance(df, threshold=0.20)

        assert result["current_close"] == 100
        assert result["current_low"] == 95
        assert result["current_drawdown_pct"] == pytest.approx(-20.83, abs=0.01)
        assert result["is_bear_market"] is True
        assert result["points_to_bear"] == 0


# ── find_longest_streaks ──────────────────────────────────────────────────


class TestFindLongestStreaks:
    def test_mixed_streaks_ranked_by_days(self):
        closes = [100, 105, 110, 108, 104, 100, 102, 106, 111, 117, 116]
        df = calculate_daily_returns(_make_df(closes))
        result = find_longest_streaks(df, top_n=10)

        assert len(result["up"]) == 2
        assert len(result["down"]) == 2

        assert result["up"][0]["days"] == 4
        assert result["up"][0]["start_date"] == "2020-01-07"
        assert result["up"][0]["end_date"] == "2020-01-10"
        assert result["up"][0]["cumulative_pct"] == pytest.approx(17.0, abs=0.01)
        assert result["up"][1]["days"] == 2

        assert result["down"][0]["days"] == 3
        assert result["down"][0]["cumulative_pct"] == pytest.approx(-9.09, abs=0.01)
        assert result["down"][1]["days"] == 1

    def test_all_up_has_no_down_streaks(self):
        df = calculate_daily_returns(_make_df([100, 101, 102, 103, 104]))
        result = find_longest_streaks(df, top_n=10)
        assert len(result["up"]) == 1
        assert result["up"][0]["days"] == 4
        assert result["down"] == []

    def test_zero_change_breaks_streak(self):
        df = calculate_daily_returns(_make_df([100, 101, 101, 102]))
        result = find_longest_streaks(df, top_n=10)
        # 101→101 漲跌幅為 0，中斷連續，拆成兩段各 1 天的上漲
        assert len(result["up"]) == 2
        assert all(s["days"] == 1 for s in result["up"])
        assert result["down"] == []

    def test_top_n_limits_results(self):
        closes = [100, 90, 100, 90, 100, 90, 100, 90]
        df = calculate_daily_returns(_make_df(closes))
        result = find_longest_streaks(df, top_n=1)
        assert len(result["down"]) == 1
        assert len(result["up"]) == 1


# ── 外資買賣超 ────────────────────────────────────────────────────────────────


class TestParseFinmindInstitutional:
    def test_sums_foreign_investor_and_foreign_dealer(self):
        payload = {"status": 200, "data": [
            {"date": "2025-04-07", "name": "Foreign_Investor", "buy": 100.0, "sell": 400.0},
            {"date": "2025-04-07", "name": "Foreign_Dealer_Self", "buy": 10.0, "sell": 30.0},
            {"date": "2025-04-07", "name": "Investment_Trust", "buy": 999.0, "sell": 0.0},
            {"date": "2025-04-08", "name": "Foreign_Investor", "buy": 50.0, "sell": 20.0},
        ]}
        df = _parse_finmind_institutional(payload)
        assert df["Date"].tolist() == [pd.Timestamp("2025-04-07"), pd.Timestamp("2025-04-08")]
        assert df["foreign_net"].tolist() == [-320.0, 30.0]

    def test_empty_payload(self):
        df = _parse_finmind_institutional({"status": 200, "data": []})
        assert df.empty
        assert list(df.columns) == ["Date", "foreign_net"]


class TestFindTopForeignNetSells:
    def test_ranks_by_net_sell_and_keeps_price_columns(self):
        dates = pd.date_range("2025-01-01", periods=5, freq="D")
        df = calculate_daily_returns(pd.DataFrame({
            "Date": dates, "Close": [100.0, 98.0, 99.0, 95.0, 97.0],
        }))
        foreign = pd.DataFrame({
            "Date": dates, "foreign_net": [-999.0, -10.0, 5.0, -50.0, -30.0],
        })
        result = find_top_foreign_net_sells(df, foreign, top_n=2)
        # 首日沒有 change_pct 會被排除；買超日（正值）也不列入
        assert result["Date"].tolist() == [dates[3], dates[4]]
        assert result["foreign_net"].tolist() == [-50.0, -30.0]
        assert result["Close"].tolist() == [95.0, 97.0]


class TestFindTopForeignNetBuys:
    def test_ranks_by_net_buy_and_excludes_sells(self):
        dates = pd.date_range("2025-01-01", periods=5, freq="D")
        df = calculate_daily_returns(pd.DataFrame({
            "Date": dates, "Close": [100.0, 98.0, 99.0, 95.0, 97.0],
        }))
        foreign = pd.DataFrame({
            "Date": dates, "foreign_net": [999.0, 10.0, -5.0, 50.0, 30.0],
        })
        result = find_top_foreign_net_buys(df, foreign, top_n=2)
        # 首日沒有 change_pct 會被排除；賣超日（負值）也不列入
        assert result["Date"].tolist() == [dates[3], dates[4]]
        assert result["foreign_net"].tolist() == [50.0, 30.0]



class TestRankLatestDay:
    def _df(self, closes):
        dates = pd.date_range("2025-01-01", periods=len(closes), freq="D")
        return calculate_daily_returns(pd.DataFrame({"Date": dates, "Close": closes}))

    def test_drop_day_ranked_among_drops(self):
        # -10%（-10 點）、+10%、-5%（-4.95 點）、-8%（-7.52 點，最新）→ 跌幅、跌點都第 2
        df = self._df([100.0, 90.0, 99.0, 94.05, 86.526])
        r = rank_latest_day(df, periods={"all": None})
        assert r is not None
        assert r["direction"] == "drop"
        assert r["date"] == "2025-01-05"
        assert r["change_pct"] == -8.0
        assert r["ranks"]["all"] == {"pct": 2, "pt": 2, "total": 3}

    def test_gain_day_ranked_among_gains(self):
        df = self._df([100.0, 110.0, 99.0, 102.0])
        r = rank_latest_day(df, periods={"all": None})
        assert r is not None
        assert r["direction"] == "gain"
        assert r["ranks"]["all"] == {"pct": 2, "pt": 2, "total": 2}

    def test_flat_day_has_no_ranks(self):
        r = rank_latest_day(self._df([100.0, 90.0, 90.0]), periods={"all": None})
        assert r is not None
        assert r["direction"] == "flat"
        assert r["ranks"] == {}


class TestRankLatestForeign:
    def test_latest_sell_ranked_among_sells(self):
        dates = pd.date_range("2025-01-01", periods=5, freq="D")
        df = calculate_daily_returns(pd.DataFrame({
            "Date": dates, "Close": [100.0, 98.0, 99.0, 95.0, 97.0],
        }))
        foreign = pd.DataFrame({
            "Date": dates, "foreign_net": [-999e8, -10e8, 5e8, -50e8, -30e8],
        })
        r = rank_latest_foreign(df, foreign, periods={"all": None})
        # 首日無漲跌被排除（與排行表一致）→ 賣超日 -10、-50、-30，-30 排第 2
        assert r == {
            "date": "2025-01-05", "foreign_net": -30.0, "direction": "sell",
            "ranks": {"all": {"rank": 2, "total": 3}},
            "streak": 2,
            "streak_days": [
                {"date": "2025-01-04", "foreign_net": -50.0},
                {"date": "2025-01-05", "foreign_net": -30.0},
            ],
        }

    def test_latest_buy_uses_latest_foreign_date(self):
        dates = pd.date_range("2025-01-01", periods=4, freq="D")
        df = calculate_daily_returns(pd.DataFrame({
            "Date": dates, "Close": [100.0, 101.0, 102.0, 103.0],
        }))
        # 外資資料只到第 3 天（尚未公布最新一天）
        foreign = pd.DataFrame({"Date": dates[:3], "foreign_net": [1e8, 20e8, 30e8]})
        r = rank_latest_foreign(df, foreign, periods={"all": None})
        assert r is not None
        assert r["date"] == "2025-01-03"
        assert r["direction"] == "buy"
        assert r["ranks"]["all"] == {"rank": 1, "total": 2}
        assert r["streak"] == 2

    def test_streak_counts_back_until_direction_changes(self):
        dates = pd.date_range("2025-01-01", periods=6, freq="D")
        df = calculate_daily_returns(pd.DataFrame({
            "Date": dates, "Close": [100.0, 101.0, 102.0, 103.0, 104.0, 105.0],
        }))
        foreign = pd.DataFrame({
            "Date": dates, "foreign_net": [-1e8, -2e8, 3e8, -4e8, -5e8, -6e8],
        })
        r = rank_latest_foreign(df, foreign, periods={"all": None})
        assert r is not None
        assert r["direction"] == "sell"
        assert r["streak"] == 3
        assert [x["date"] for x in r["streak_days"]] == ["2025-01-04", "2025-01-05", "2025-01-06"]
        assert [x["foreign_net"] for x in r["streak_days"]] == [-4.0, -5.0, -6.0]

    def test_flat_has_zero_streak(self):
        dates = pd.date_range("2025-01-01", periods=3, freq="D")
        df = calculate_daily_returns(pd.DataFrame({"Date": dates, "Close": [100.0, 101.0, 102.0]}))
        foreign = pd.DataFrame({"Date": dates, "foreign_net": [1e8, 2e8, 0.0]})
        r = rank_latest_foreign(df, foreign, periods={"all": None})
        assert r is not None
        assert r["direction"] == "flat"
        assert r["streak"] == 0
        assert r["streak_days"] == []


class TestInstitutionalYearlyNet:
    def test_sums_by_year(self):
        foreign = pd.DataFrame({
            "Date": pd.to_datetime(["2024-12-30", "2025-01-03", "2025-01-06", "2025-02-03"]),
            "foreign_net": [10e8, -30e8, 0.0, 5e8],
        })
        assert institutional_yearly_net(foreign) == [
            {"year": 2024, "net": 10.0, "buy_days": 1, "sell_days": 0},
            {"year": 2025, "net": -25.0, "buy_days": 1, "sell_days": 1},
        ]

    def test_custom_column(self):
        trust = pd.DataFrame({"Date": pd.to_datetime(["2025-01-03"]), "trust_net": [-2e8]})
        assert institutional_yearly_net(trust, "trust_net") == [
            {"year": 2025, "net": -2.0, "buy_days": 0, "sell_days": 1},
        ]

    def test_empty(self):
        assert institutional_yearly_net(pd.DataFrame({"Date": [], "foreign_net": []})) == []


class TestParseFinmindTrust:
    def test_picks_only_investment_trust(self):
        payload = {"status": 200, "data": [
            {"date": "2025-04-07", "name": "Foreign_Investor", "buy": 999.0, "sell": 0.0},
            {"date": "2025-04-07", "name": "Investment_Trust", "buy": 100.0, "sell": 40.0},
        ]}
        df = _parse_finmind_institutional(payload, TRUST_INVESTOR_NAMES, "trust_net")
        assert df["trust_net"].tolist() == [60.0]


class TestEventShortNames:
    def test_every_event_has_short_name(self):
        assert set(EVENT_SHORT_NAMES) == set(KNOWN_EVENTS)

    def test_short_names_are_short(self):
        assert all(len(s) <= 10 for s in EVENT_SHORT_NAMES.values())


# ── 融資餘額／維持率 ──────────────────────────────────────────────────────────


class TestParseFinmindMargin:
    def test_keeps_margin_money_rows(self):
        payload = {"status": 200, "data": [
            {"date": "2025-04-08", "name": "MarginPurchaseMoney", "TodayBalance": 305.5e8, "YesBalance": 300e8},
            {"date": "2025-04-07", "name": "MarginPurchaseMoney", "TodayBalance": 300e8, "YesBalance": 320e8},
            {"date": "2025-04-08", "name": "MarginPurchase", "TodayBalance": 999, "YesBalance": 1},
        ]}
        df = _parse_finmind_margin(payload)
        assert df["Date"].dt.strftime("%Y-%m-%d").tolist() == ["2025-04-07", "2025-04-08"]
        assert df["margin_balance"].tolist() == [300e8, 305.5e8]
        assert df["margin_change"].tolist() == [-20e8, 5.5e8]

    def test_no_margin_money_rows(self):
        df = _parse_finmind_margin({"status": 200, "data": []})
        assert df.empty
        assert list(df.columns) == ["Date", "margin_balance", "margin_change"]


def _margin_history(changes_yi: list[float]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """指數 df（第一天無漲跌）與同日期的融資 df（margin_change 單位：元）。"""
    dates = pd.date_range("2025-01-01", periods=len(changes_yi), freq="D")
    df = calculate_daily_returns(_make_df([100 + i for i in range(len(changes_yi))]))
    df["Date"] = dates
    margin = pd.DataFrame({
        "Date": dates,
        "margin_balance": [3000e8 + i * 1e8 for i in range(len(changes_yi))],
        "margin_change": [c * 1e8 for c in changes_yi],
    })
    return df, margin


class TestFindTopMarginChanges:
    def test_increases_skip_first_day_without_index_change(self):
        df, margin = _margin_history([999, 10, -5, 50, 30])
        result = find_top_margin_changes(df, margin, top_n=2, increase=True)
        assert result["margin_change"].tolist() == [50e8, 30e8]

    def test_decreases(self):
        df, margin = _margin_history([-999, -10, 5, -50, -30])
        result = find_top_margin_changes(df, margin, top_n=2, increase=False)
        assert result["margin_change"].tolist() == [-50e8, -30e8]


class TestRankLatestMargin:
    def test_rank_among_same_direction(self):
        df, margin = _margin_history([0, -10, 5, -50, -30])
        r = rank_latest_margin(df, margin)
        assert r == {
            "date": "2025-01-05", "balance": 3004.0, "change": -30.0, "rank": 2, "total": 3,
            "same_level": {
                "count": 3,
                "today": {"date": "2025-01-05", "balance": 3004.0, "close": 104.0},
                "latest": {"date": "2025-01-04", "balance": 3003.0, "close": 103.0},
                "earliest": {"date": "2025-01-02", "balance": 3001.0, "close": 101.0},
            },
            "streak": 2,
            "streak_days": [
                {"date": "2025-01-04", "change": -50.0},
                {"date": "2025-01-05", "change": -30.0},
            ],
        }

    def test_flat_has_no_rank(self):
        df, margin = _margin_history([0, 5, 0])
        r = rank_latest_margin(df, margin)
        assert r is not None
        assert (r["rank"], r["total"]) == (None, None)


def _margin_payload(amount_k: str, lots: dict[str, str]) -> dict:
    return {"stat": "OK", "tables": [
        {"fields": ["項目", "買進", "賣出", "現金(券)償還", "前日餘額", "今日餘額"], "data": [
            ["融資(交易單位)", "1", "1", "1", "1", "1"],
            ["融資金額(仟元)", "0", "0", "0", "0", amount_k],
        ]},
        {"fields": ["代號", "名稱", "買進", "賣出", "現金償還", "前日餘額", "今日餘額",
                    "次一營業日限額", "買進", "賣出", "現券償還", "前日餘額", "今日餘額"],
         "data": [[code, "x", "0", "0", "0", "0", v, "0", "0", "0", "0", "0", "99,999"]
                  for code, v in lots.items()]},
    ]}


def _quotes_payload(closes: dict[str, str]) -> dict:
    return {"stat": "OK", "tables": [
        {"fields": ["證券代號", "證券名稱", "收盤價"], "data": [[c, "x", v] for c, v in closes.items()]},
    ]}


class TestCalcMarginMaintenance:
    def test_market_value_over_margin_amount(self):
        # 2,000 張 × 100 元 + 1,000 張 × 50 元 = 250,000 仟元；融資金額 150,000 仟元
        margin = _margin_payload("150,000", {"1111": "2,000", "2222": "1,000", "3333": "500"})
        quotes = _quotes_payload({"1111": "100.00", "2222": "50.00", "3333": "--"})
        assert _calc_margin_maintenance(margin, quotes) == 166.67

    def test_excludes_etf(self):
        # 非 ETF 市值 100,000 仟元；ETF 市值 50,000 仟元 → 估算 ETF 融資 30,000 仟元；
        # 融資金額 80,000 仟元扣掉後剩 50,000 → 200%
        margin = _margin_payload("80,000", {"1111": "1,000", "0050": "500"})
        quotes = _quotes_payload({"1111": "100.00", "0050": "100.00"})
        assert _calc_margin_maintenance(margin, quotes) == 200.0

    def test_missing_tables(self):
        assert _calc_margin_maintenance({"stat": "OK", "tables": []}, _quotes_payload({})) is None


class TestLoadMarginMaintenance:
    def test_skips_holidays_and_reports_change(self):
        ratios = {"20250408": "100.00", "20250407": "110.00"}  # 04-06 週日無資料

        def fetch(url, params):
            close = ratios.get(params["date"])
            if close is None:
                return {"stat": "很抱歉，沒有符合條件的資料!"}
            if "MI_MARGN" in url:
                return _margin_payload("1,000", {"1111": "15"})
            return _quotes_payload({"1111": close})

        result = load_margin_maintenance(fetch=fetch, today=pd.Timestamp("2025-04-08"), pause=0)
        assert result == {"date": "2025-04-08", "ratio": 150.0, "change": -15.0}

    def test_no_data(self):
        result = load_margin_maintenance(
            max_days=3, fetch=lambda url, params: {"stat": "no"}, today=pd.Timestamp("2025-04-08"), pause=0,
        )
        assert result is None


class TestLoadLatestMargin:
    def test_one_source_failing_keeps_the_other(self):
        def load_maintenance():
            raise RuntimeError("boom")
        result = load_latest_margin(lambda: {"change": 100.0}, load_maintenance=load_maintenance)
        assert result is not None
        assert result["margin"]["change"] == 100.0
        assert result["maintenance"] is None

    def test_both_failing_returns_none(self):
        def fail(*_):
            raise RuntimeError("boom")
        assert load_latest_margin(fail, load_maintenance=fail) is None


class TestNsfAndSameLevel:
    def test_same_level_and_nsf(self):
        from taiex_big_drops import _margin_streak, index_same_level, nsf_episodes

        df = pd.DataFrame({
            "Date": pd.to_datetime(["2000-03-15", "2000-03-16", "2000-03-20", "2000-03-21"]),
            "Close": [100.0, 90.0, 110.0, 109.8],
            "High": [105.0, 100.0, 112.0, 97.0],
            "Low": [95.0, 88.0, 90.0, 93.0],
        })
        r = index_same_level(df)
        assert r and r["latest"] and r["earliest"]
        assert r["latest"]["date"] == "2000-03-20" and r["latest"]["close"] == 110.0
        assert r["earliest"]["date"] == "2000-03-20" and r["count"] == 1
        e = nsf_episodes(df)[0]
        assert e["return_pct"] == -92.25 and e["entry_close"] == 90.0 and e["index_pct"] == 22.22

        ongoing = nsf_episodes(df)[-1]
        assert ongoing["exit"] is None and ongoing["return_pct"] is None and ongoing["exit_close"] is None

        rows = [{"date": f"d{i}", "MarginPurchaseTodayBalance": b, "MarginPurchaseYesterdayBalance": a}
                for i, (a, b) in enumerate([(5, 4), (4, 6), (6, 8)])]
        s = _margin_streak(rows)
        assert s and s["streak"] == 2


class TestAnalyzeVixSpikes:
    def test_drawdown_and_distance_to_trough(self):
        closes = [100, 90, 80, 60, 70, 100, 110]
        df = _make_df(closes)
        vix = {d.strftime("%Y-%m-%d"): v for d, v in zip(df["Date"], [15.0, 31.0, 35.0, 20.0, 15.0, 15.0, 15.0])}
        (r,) = analyze_vix_spikes(df, vix)
        assert r["date"] == "2020-01-02" and r["vix"] == 31
        assert r["drawdown_pct"] == pytest.approx(-10.0)
        assert r["trough_value"] == 60 and r["max_drawdown_pct"] == pytest.approx(-40.0)
        assert r["further_pct"] == pytest.approx(-33.33, abs=0.01)
        assert r["days_to_trough"] == 2 and r["ongoing"] is False

    def test_ongoing_when_not_recovered(self):
        df = _make_df([100, 90, 80])
        vix = {d.strftime("%Y-%m-%d"): 40.0 for d in df["Date"]}
        (r,) = analyze_vix_spikes(df, vix)
        assert r["ongoing"] is True


class TestLoadCachedFallback:
    def test_fetch_failure_uses_cache(self, tmp_path, monkeypatch):
        import price_cache
        monkeypatch.setattr(price_cache, "CACHE_DIR", tmp_path)
        cache = tmp_path / "institutional" / "margin.csv"
        cache.parent.mkdir(parents=True)
        cache.write_text("Date,margin_balance,margin_change\n2025-01-02,100.0,5.0\n")

        def boom(_start):
            raise RuntimeError("rate limited")

        df = load_margin_history("2025-01-01", fetch=boom)
        assert list(df["margin_balance"]) == [100.0]

    def test_fetch_failure_without_cache_raises(self, tmp_path, monkeypatch):
        import price_cache
        monkeypatch.setattr(price_cache, "CACHE_DIR", tmp_path)

        def boom(_start):
            raise RuntimeError("rate limited")

        with pytest.raises(RuntimeError):
            load_margin_history("2025-01-01", fetch=boom)


class TestYtd:
    def _df(self):
        return pd.DataFrame({
            "Date": pd.to_datetime(["2025-12-30", "2025-12-31", "2026-01-05", "2026-02-02"]),
            "Close": [90.0, 100.0, 105.0, 120.0],
        })

    def test_base_is_last_close_of_prior_year(self):
        r = ytd_return(self._df())
        assert r is not None
        assert r["base_date"] == "2025-12-31" and r["base_close"] == 100.0
        assert r["ytd_pct"] == pytest.approx(20.0) and r["date"] == "2026-02-02"

    def test_drawdown_from_peak(self):
        df = self._df()
        df.loc[len(df)] = [pd.Timestamp("2026-03-02"), 90.0]
        r = ytd_return(df)
        assert r is not None and r["peak_date"] == "2026-02-02"
        assert r["dd_pct"] == pytest.approx(-25.0)
        assert ytd_return(self._df())["dd_pct"] == 0  # type: ignore[index]

    def test_fix_unadjusted_split(self):
        df = pd.DataFrame({
            "Date": pd.to_datetime(["2025-05-29", "2025-05-30", "2025-06-02", "2025-06-03"]),
            "Close": [700.0, 721.0, 105.0, 110.0],  # 1 拆 7，分割前未還原
        })
        assert _fix_unadjusted_splits(df)["Close"].tolist() == pytest.approx([100.0, 103.0, 105.0, 110.0])

    def test_split_factor_uses_reference_price(self):
        # 00663L：6/3 收 170.15，停牌到 6/11 收 27.57（漲 3.27）→ 參考價 24.30，1 拆 7
        df = _parse_twse_stock_payload({"stat": "OK", "data": [
            ["114/06/03", "", "", "", "", "", "170.15", "+2.30", "", ""],
            ["114/06/04", "", "", "", "", "", "--", " 0.00", "", ""],
            ["114/06/11", "", "", "", "", "", "27.57", "+3.27", "", "**"],
            ["114/06/12", "", "", "", "", "", "27.00", "X-0.57", "", ""],
        ]})
        assert len(df) == 3
        out = _fix_unadjusted_splits(df)
        assert out["Close"].tolist() == pytest.approx([170.15 / 7, 27.57, 27.00])

    def test_twse_primary_yahoo_fills_latest(self, monkeypatch):
        import taiex_big_drops as t

        yahoo = pd.DataFrame({"Date": pd.to_datetime(["2026-12-10", "2026-12-11"]), "Close": [9.0, 9.9]})
        twse = pd.DataFrame({"Date": pd.to_datetime(["2026-12-10"]), "Close": [10.0], "Ref": [10.0]})
        monkeypatch.setattr(t, "_fetch_yahoo_close", lambda tk: yahoo)
        monkeypatch.setattr(t, "load_twse_stock_history", lambda code, start: twse)
        t._fetch_ytd_history.cache_clear()
        try:
            assert t._fetch_ytd_history("X.TW")["Close"].tolist() == [10.0, 9.9]
        finally:
            t._fetch_ytd_history.cache_clear()

    def test_none_without_prior_year(self):
        df = self._df()
        assert ytd_return(df[df["Date"].dt.year == 2026]) is None

    def test_failed_fetch_is_skipped(self):
        def fake(code):
            if code == "0050.TW":
                raise RuntimeError("boom")
            return self._df()

        rows = load_ytd_returns(self._df(), fetch=fake)
        codes = [r["code"] for r in rows]
        assert codes[0] == "^TWII" and "0050" not in codes and "00631L" in codes


class TestLeverageYearly:
    def _frames(self):
        dates = pd.to_datetime(["2024-12-30", "2024-12-31", "2025-01-02", "2025-01-03", "2025-12-31", "2026-01-02"])
        index = pd.DataFrame({"Date": dates, "Close": [100.0, 110.0, 121.0, 115.5, 132.0, 118.8]})
        etf = pd.DataFrame({"Date": dates, "Close": [10.0, 12.0, 14.4, 13.0, 18.0, 14.4]})
        return index, etf

    def test_base_is_last_close_of_prior_year(self):
        rows = leverage_yearly(*self._frames())
        assert [r["year"] for r in rows] == [2024, 2025, 2026]
        assert [r["partial"] for r in rows] == [True, False, False]
        assert rows[0]["index"] == [0.0, 10.0]
        assert rows[1]["dates"] == ["2024-12-31", "2025-01-02", "2025-01-03", "2025-12-31"]
        assert rows[1]["index"] == [0.0, 10.0, 5.0, 20.0]
        assert rows[1]["etf"] == [0.0, 20.0, 8.33, 50.0]
        assert rows[2]["index"][-1] == -10.0 and rows[2]["etf"][-1] == -20.0

    def test_only_common_dates_and_object_dtype(self):
        index, etf = self._frames()
        # 停牌日沒有 ETF 收盤；Yahoo 失敗時 Date 會是 object 型別
        etf = etf.drop(index=3).assign(Date=lambda x: x["Date"].astype(object))
        assert leverage_yearly(index, etf)[1]["dates"] == ["2024-12-31", "2025-01-02", "2025-12-31"]

    def test_empty_etf(self):
        index, _ = self._frames()
        assert leverage_yearly(index, pd.DataFrame(columns=["Date", "Close"])) == []


class TestMarginMonthly:
    def test_monthly_sum_balance_and_index(self):
        dates = pd.to_datetime(["2025-01-30", "2025-01-31", "2025-02-03", "2025-02-28", "2025-03-03"])
        df = pd.DataFrame({"Date": dates, "Close": [100.0, 110.0, 111.0, 99.0, 120.0]})
        margin = pd.DataFrame({
            "Date": dates[1:],  # 融資從 1/31 起才有
            "margin_balance": [1e8 * v for v in (50, 53, 47, 49)],
            "margin_change": [1e8 * v for v in (1, 3, -6, 2)],
        })
        rows = margin_monthly(df, margin)
        assert [r["month"] for r in rows] == ["2025-01", "2025-02", "2025-03"]
        assert rows[1] == {"month": "2025-02", "net": -3.0, "balance": 47.0, "up_days": 1,
                           "down_days": 1, "index_pct": -10.0}
        assert rows[0]["index_pct"] is None and rows[2]["index_pct"] == pytest.approx(21.21, abs=0.01)


class TestAnalyzePostVixReturns:
    def test_horizon_returns_from_first_cross_day(self):
        df = _make_df([100, 90, 80, 100, 120, 110, 110, 110])
        vals = [15.0, 31.0, 35.0, 20.0, 15.0, 15.0, 15.0, 15.0]
        vix = {d.strftime("%Y-%m-%d"): v for d, v in zip(df["Date"], vals)}
        r = analyze_post_vix_returns(df, vix, 30.0, horizons=(1, 3))
        assert r["sample_size"] == 1
        h1, h3 = r["horizons"]
        # 首次站上 30 是 2020-01-02；隔天收盤 80 進場
        assert h1["events"] == [{"date": "2020-01-02", "vix": 31.0, "return_pct": pytest.approx(25.0)}]
        assert h3["avg_return_pct"] == pytest.approx(37.5) and h3["win_rate_pct"] == 100.0

    def test_insufficient_sample(self):
        df = _make_df([100, 90])
        vix = {"2020-01-02": 50.0}
        r = analyze_post_vix_returns(df, vix, 40.0, horizons=(5,))
        assert r["horizons"] == [{"days": 5, "sample_size": 0}]


class TestSameLevelAllTimeHigh:
    def test_no_match_but_not_a_high(self):
        from taiex_big_drops import index_same_level

        # 100 → 200 → 150：150 從未收盤過，但前面有更高的 200，不是歷史新高
        df = pd.DataFrame({"Date": pd.to_datetime(["2020-01-01", "2020-01-02", "2020-01-03"]),
                           "Close": [100.0, 200.0, 150.0]})
        r = index_same_level(df)
        assert r and r["count"] == 0 and r["all_time_high"] is False

    def test_new_high(self):
        from taiex_big_drops import index_same_level

        df = pd.DataFrame({"Date": pd.to_datetime(["2020-01-01", "2020-01-02"]), "Close": [100.0, 120.0]})
        r = index_same_level(df)
        assert r and r["count"] == 0 and r["all_time_high"] is True

    def test_etf_close_on_matched_day(self):
        from taiex_big_drops import index_same_level

        df = pd.DataFrame({"Date": pd.to_datetime(["2020-01-01", "2020-01-02", "2020-01-03"]),
                           "Close": [100.0, 100.5, 100.0]})
        etf = pd.DataFrame({"Date": pd.to_datetime(["2020-01-02"]), "Close": [12.345]})
        r = index_same_level(df, {"0050": etf})
        assert r and r["latest"]["etfs"] == {"0050": 12.35}
        assert r["earliest"]["etfs"] == {"0050": None}
        assert r["etfs"] == {"0050": None}  # 最新一天查無 ETF 價格


def test_index_monthly():
    df = pd.DataFrame({
        "Date": pd.to_datetime(["2024-01-02", "2024-01-31", "2024-02-01", "2024-02-29"]),
        "Close": [100.0, 110.0, 105.0, 99.0],
    })
    assert index_monthly(df) == [
        {"month": "2024-01", "close": 110.0, "pct": None},
        {"month": "2024-02", "close": 99.0, "pct": -10.0},
    ]


def test_patch_overwrite_replaces_bad_close():
    df = pd.DataFrame({"Date": pd.to_datetime(["2026-11-24", "2026-11-25"]), "Close": [40122.35, 37008.11]})
    official = pd.DataFrame({"Date": pd.to_datetime(["2026-11-25"]), "Open": [1.0], "High": [1.0], "Low": [1.0], "Close": [38195.43]})
    out = patch_missing_trading_days(df, "2026-11-01", "2026-11-30", fetch_month=lambda y, m: official, overwrite=True)
    assert out["Close"].tolist() == [40122.35, 38195.43]


# ── analyze_fed_returns ─────────────────────────────────────────────────


class TestAnalyzeFedReturns:
    def _make_df(self):
        # 2020-03-15（週日）降息：買進日應取前一個交易日 3/13
        dates = pd.to_datetime(["2020-03-12", "2020-03-13", "2020-03-16", "2020-03-17"])
        return pd.DataFrame({"Date": dates, "Close": [100, 100, 90, 110]})

    def test_buy_on_last_trading_day_on_or_before_decision(self):
        result = analyze_fed_returns(
            self._make_df(), "cut", (("2020-03-15", -100),), horizons=(1, 2)
        )
        assert result["sample_size"] == 1
        h1, h2 = result["horizons"]
        assert h1["events"] == [{
            "date": "2020-03-15", "change_bp": -100,
            "buy_date": "2020-03-13", "return_pct": pytest.approx(-10.0),
        }]
        assert h2["events"][0]["return_pct"] == pytest.approx(10.0)

    def test_direction_filters_and_skips_before_data_start(self):
        changes = (("2019-01-01", 25), ("2020-03-15", -100))
        assert analyze_fed_returns(self._make_df(), "hike", changes, (1,))["sample_size"] == 0
        assert analyze_fed_returns(self._make_df(), "cut", changes, (1,))["sample_size"] == 1

    def test_horizon_beyond_data_has_no_sample(self):
        result = analyze_fed_returns(self._make_df(), "cut", (("2020-03-15", -100),), (5,))
        assert result["horizons"][0] == {"days": 5, "sample_size": 0}


# ── analyze_christmas_returns ───────────────────────────────────────────


class TestAnalyzeChristmasReturns:
    def _make_df(self):
        # 2021-12-25 是週六：買進日為 12/24（週五）；2022-12-25 是週日：買進日為 12/23
        dates = pd.to_datetime([
            "2021-12-23", "2021-12-24", "2021-12-27", "2021-12-28",
            "2022-12-23", "2022-12-26", "2022-12-27",
        ])
        return pd.DataFrame({"Date": dates, "Close": [90, 100, 110, 95, 200, 190, 220]})

    def test_buy_on_last_trading_day_before_christmas(self):
        result = analyze_christmas_returns(self._make_df(), horizons=(1, 2))
        assert result["sample_size"] == 2
        h1, h2 = result["horizons"]
        assert [e["date"] for e in h1["events"]] == ["2021-12-24", "2022-12-23"]
        assert h1["events"][0] == {
            "date": "2021-12-24", "sell_date": "2021-12-27",
            "buy_close": 100.0, "sell_close": 110.0, "return_pct": pytest.approx(10.0),
        }
        assert h1["events"][1]["return_pct"] == pytest.approx(-5.0)
        assert h2["events"][1]["return_pct"] == pytest.approx(10.0)
        assert h1["win_rate_pct"] == pytest.approx(50.0)

    def test_trading_on_christmas_day_is_sell_not_buy(self):
        # 12/25 有開盤時不會被當成買進日
        dates = pd.to_datetime(["2023-12-22", "2023-12-25", "2023-12-26"])
        df = pd.DataFrame({"Date": dates, "Close": [100, 105, 110]})
        ev = analyze_christmas_returns(df, horizons=(1,))["horizons"][0]["events"]
        assert ev == [{
            "date": "2023-12-22", "sell_date": "2023-12-25",
            "buy_close": 100.0, "sell_close": 105.0, "return_pct": pytest.approx(5.0),
        }]

    def test_horizon_beyond_data_and_missing_december(self):
        # 資料只有年初（沒有 12 月），以及聖誕前買進後還沒有賣出日
        dates = pd.to_datetime(["2024-01-02", "2024-12-24"])
        df = pd.DataFrame({"Date": dates, "Close": [100, 100]})
        result = analyze_christmas_returns(df, horizons=(1,))
        assert result["sample_size"] == 1
        assert result["horizons"][0] == {"days": 1, "sample_size": 0}

    def test_unconfirmed_buy_day_not_counted(self):
        # 資料只到 12/22（週二），12/24 還沒開盤，不能當成聖誕前最後一個交易日
        df = pd.DataFrame({"Date": pd.to_datetime(["2026-12-21", "2026-12-22"]), "Close": [100, 101]})
        assert analyze_christmas_returns(df)["sample_size"] == 0


class TestAnalyzeYearEndReturns:
    def test_buy_last_trading_day_sell_in_new_year(self):
        # 2022-12-31 是週六：買進日 12/30（週五），N=1 為 2023 年第一個交易日
        dates = pd.to_datetime(["2022-12-29", "2022-12-30", "2023-01-03", "2023-01-04", "2023-12-28"])
        df = pd.DataFrame({"Date": dates, "Close": [90, 100, 110, 95, 200]})
        result = analyze_year_end_returns(df, horizons=(1, 2, 20))
        # 2023-12-28 之後還有 12/29（平日），尚未確定是最後交易日
        assert result["sample_size"] == 1
        h1, h2, h20 = result["horizons"]
        assert h1["events"] == [{
            "date": "2022-12-30", "sell_date": "2023-01-03",
            "buy_close": 100.0, "sell_close": 110.0, "return_pct": pytest.approx(10.0),
        }]
        assert h2["avg_return_pct"] == pytest.approx(-5.0)
        assert h20 == {"days": 20, "sample_size": 0}

    def test_last_day_of_year_counted_before_new_year_data(self):
        df = pd.DataFrame({"Date": pd.to_datetime(["2026-12-30", "2026-12-31"]), "Close": [100, 101]})
        assert analyze_year_end_returns(df, horizons=(1,)) == {
            "sample_size": 1, "horizons": [{"days": 1, "sample_size": 0}],
        }


# ── 颱風停市日的假資料 ────────────────────────────────────────────────


def test_overwrite_drops_days_twse_was_closed():
    def fetch(_year, month):
        if month == 8:  # 查詢失敗的月份不刪
            return pd.DataFrame(columns=["Date", "Close"])
        return pd.DataFrame({"Date": pd.to_datetime(["2014-07-22", "2014-07-24"]), "Close": [100.0, 101.0]})

    df = pd.DataFrame({
        "Date": pd.to_datetime(["2014-07-22", "2014-07-23", "2014-07-24", "2014-07-25", "2014-08-01"]),
        "Close": [100.0, 100.0, 101.0, 102.0, 103.0],
    })
    out = patch_missing_trading_days(df, "2014-07-01", "2014-08-31", fetch_month=fetch, overwrite=True)
    # 07-25 在官方最新一天之後（可能只是還沒公布），保留
    assert out["Date"].dt.strftime("%m-%d").tolist() == ["07-22", "07-24", "07-25", "08-01"]


# ── 當年成交金額排名 ──────────────────────────────────────────────────


class TestYearVolume:
    def test_parse_payload(self):
        payload = {
            "stat": "OK",
            "fields": ["日期", "成交股數", "成交金額", "成交筆數", "發行量加權股價指數", "漲跌點數"],
            "data": [["113/01/02", "6,862,411,987", "321,143,431,211", "2,274,397", "17,853.76", "-77.05"]],
        }
        out = _parse_twse_volume_payload(payload)
        assert out.to_dict("records") == [{"Date": pd.Timestamp("2024-01-02"), "trade_value": 321143431211.0}]
        assert _parse_twse_volume_payload({"stat": "很抱歉，沒有符合條件的資料!"}).empty

    def test_rank_top_and_bottom(self):
        dates = pd.to_datetime(["2025-12-31", "2026-01-02", "2026-01-05", "2026-01-06"])
        df = pd.DataFrame({"Date": dates, "change_pct": [0.5, 1.0, -2.0, float("nan")]})
        vol = pd.DataFrame({"Date": dates, "trade_value": [9e11, 3e11, 5e11, 4e11]})
        r = rank_year_volume(df, vol, top_n=2)
        assert r is not None
        # 前一年的 9000 億不列入
        assert (r["date"], r["year"], r["value"], r["avg"], r["rank"], r["total"]) == (
            "2026-01-06", 2026, 4000.0, 4000.0, 2, 3)
        assert r["top"] == [
            {"rank": 1, "date": "2026-01-05", "value": 5000.0, "change_pct": -2.0},
            {"rank": 2, "date": "2026-01-06", "value": 4000.0, "change_pct": None},
        ]
        assert [x["date"] for x in r["bottom"]] == ["2026-01-02", "2026-01-06"]
        # 每日資料由舊到新，不含前一年
        assert [x["date"] for x in r["daily"]] == ["2026-01-02", "2026-01-05", "2026-01-06"]
        assert r["daily"][1] == {"date": "2026-01-05", "value": 5000.0, "change_pct": -2.0}
        assert rank_year_volume(df, vol.iloc[0:0].astype({"Date": "datetime64[ns]"})) is None

    def test_load_caches_past_months_only(self, tmp_path, monkeypatch):
        monkeypatch.setattr("price_cache.CACHE_DIR", tmp_path)
        calls = []

        def fetch(year, month):
            calls.append(month)
            return pd.DataFrame({"Date": [pd.Timestamp(year, month, 5)], "trade_value": [month * 1e11]})

        for _ in range(2):
            out = load_year_volume(2026, fetch=fetch, today=pd.Timestamp("2026-03-10"))
            assert out["trade_value"].tolist() == [1e11, 2e11, 3e11]
        assert calls == [1, 2, 3, 3]

    def test_missing_past_month_raises(self, tmp_path, monkeypatch):
        monkeypatch.setattr("price_cache.CACHE_DIR", tmp_path)
        empty = pd.DataFrame(columns=["Date", "trade_value"])
        with pytest.raises(RuntimeError):
            load_year_volume(2026, fetch=lambda _y, _m: empty, today=pd.Timestamp("2026-02-10"))
        # 本月還沒有交易日則允許
        assert load_year_volume(2026, fetch=lambda _y, _m: empty, today=pd.Timestamp("2026-01-01")).empty
