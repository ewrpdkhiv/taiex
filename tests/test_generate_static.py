import pandas as pd
import pytest

from scripts import generate_static
from scripts.generate_static import _df_to_records, _fallback_days, _recovery_days


def _df(closes):
    return pd.DataFrame(
        {
            "Date": pd.date_range("2024-01-01", periods=len(closes), freq="D"),
            "Close": closes,
        }
    )


class TestDaysUntilCross:
    def test_recovery_counts_trading_days_until_back_above(self):
        full = _df([100, 90, 95, 99, 101])
        assert _recovery_days(full["Date"][1], 100.0, full) == 3

    def test_recovery_none_when_never_back(self):
        full = _df([100, 90, 95])
        assert _recovery_days(full["Date"][1], 100.0, full) is None

    def test_fallback_counts_trading_days_until_back_below(self):
        full = _df([100, 110, 105, 100, 120])
        assert _fallback_days(full["Date"][1], 100.0, full) == 2

    def test_fallback_none_when_never_back(self):
        full = _df([100, 110, 105, 101])
        assert _fallback_days(full["Date"][1], 100.0, full) is None


class TestDfToRecords:
    def _rows(self, full, idx):
        rows = full.iloc[[idx]].copy()
        rows["prev_close"] = full["Close"][idx - 1]
        rows["change_pct"] = (rows["Close"] / rows["prev_close"] - 1) * 100
        return rows

    def test_gain_kind_adds_fallback_days(self):
        full = _df([100, 110, 105, 100])
        rec = _df_to_records(self._rows(full, 1), full, "gain")[0]
        assert rec["fallback_days"] == 2
        assert rec["recovery_days"] is None

    def test_drop_kind_has_no_fallback_field(self):
        full = _df([100, 90, 100])
        rec = _df_to_records(self._rows(full, 1), full, "drop")[0]
        assert rec["recovery_days"] == 1
        assert "fallback_days" not in rec


class TestFetchRecentMonth:
    @pytest.fixture(autouse=True)
    def _no_wait(self, monkeypatch):
        monkeypatch.setattr(generate_static.time, "sleep", lambda s: None)
        generate_static._fetch_recent_month.cache_clear()
        yield
        generate_static._fetch_recent_month.cache_clear()

    def test_retries_then_raises(self, monkeypatch):
        calls = []

        def boom(year, month, strict):
            calls.append(strict)
            raise ConnectionError("down")

        monkeypatch.setattr(generate_static, "_fetch_twse_month", boom)
        with pytest.raises(ConnectionError):
            generate_static._fetch_recent_month(2000, 1)
        assert calls == [True, True, True]

    def test_empty_past_month_is_failure(self, monkeypatch):
        monkeypatch.setattr(generate_static, "_fetch_twse_month", lambda y, m, strict: pd.DataFrame())
        with pytest.raises(RuntimeError):
            generate_static._fetch_recent_month(2000, 1)
