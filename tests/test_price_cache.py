import pandas as pd

from price_cache import _merge_frames, _price_basis_changed


class TestPriceBasisChanged:
    def _frame(self, closes):
        return pd.DataFrame({"Date": pd.bdate_range("2024-01-01", periods=len(closes)), "Close": closes})

    def test_split_is_detected(self):
        assert _price_basis_changed(self._frame([300.0, 303.0, 306.0]), self._frame([100.0, 101.0, 102.0]))

    def test_stock_dividend_is_detected(self):
        assert _price_basis_changed(self._frame([106.0, 106.0, 106.0]), self._frame([100.0, 100.0, 100.0]))

    def test_single_intraday_snapshot_is_ignored(self):
        assert not _price_basis_changed(self._frame([100.0, 101.0, 99.0]), self._frame([100.0, 101.0, 102.0]))

    def test_no_overlap(self):
        fresh = pd.DataFrame({"Date": [pd.Timestamp("2025-01-01")], "Close": [1.0]})
        assert not _price_basis_changed(self._frame([100.0]), fresh)


class TestMergeFrames:
    def test_empty_cache_returns_fresh(self):
        fresh = pd.DataFrame({"Date": [pd.Timestamp("2024-01-02")], "Close": [100.0]})
        result = _merge_frames(None, fresh)
        pd.testing.assert_frame_equal(result, fresh)

    def test_no_overlap_appends_and_sorts(self):
        cached = pd.DataFrame({
            "Date": [pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-02")],
            "Close": [100.0, 101.0],
        })
        fresh = pd.DataFrame({"Date": [pd.Timestamp("2024-01-03")], "Close": [102.0]})
        result = _merge_frames(cached, fresh)
        assert list(result["Date"]) == [
            pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03"),
        ]
        assert list(result["Close"]) == [100.0, 101.0, 102.0]

    def test_overlapping_dates_fresh_wins(self):
        cached = pd.DataFrame({
            "Date": [pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-02")],
            "Close": [100.0, 999.0],
        })
        fresh = pd.DataFrame({
            "Date": [pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03")],
            "Close": [101.0, 102.0],
        })
        result = _merge_frames(cached, fresh)
        assert list(result["Date"]) == [
            pd.Timestamp("2024-01-01"), pd.Timestamp("2024-01-02"), pd.Timestamp("2024-01-03"),
        ]
        assert list(result["Close"]) == [100.0, 101.0, 102.0]

    def test_empty_fresh_returns_cached(self):
        cached = pd.DataFrame({"Date": [pd.Timestamp("2024-01-01")], "Close": [100.0]})
        fresh = pd.DataFrame(columns=["Date", "Close"])
        result = _merge_frames(cached, fresh)
        pd.testing.assert_frame_equal(result, cached)


def test_settled_drops_intraday_and_empty_rows():
    from price_cache import settled

    df = pd.DataFrame({"Date": pd.to_datetime(["2026-12-09", "2026-12-10", "2026-12-11"]),
                       "Close": [1.0, float("nan"), 3.0]})
    at = lambda s: pd.Timestamp(s, tz="Asia/Taipei")  # noqa: E731
    days = lambda t, now: settled(df, t, at(now))["Date"].dt.day.tolist()  # noqa: E731
    assert days("2330.TW", "2026-12-11 09:34") == [9]
    assert days("^TWII", "2026-12-11 14:00") == [9, 11]
    # 台灣 12-11 白天，美東仍是 12-10 晚上：12-11 還不存在
    assert days("SPY", "2026-12-11 14:00") == [9]
