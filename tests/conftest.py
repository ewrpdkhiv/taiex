import pytest

import taiex_big_drops


@pytest.fixture(autouse=True)
def _no_twse_throttle(monkeypatch):
    monkeypatch.setattr(taiex_big_drops, "TWSE_REQUEST_INTERVAL", 0.0)
