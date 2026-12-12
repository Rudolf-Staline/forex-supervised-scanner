"""Availability-time tests for the Dukascopy research pipeline."""

import sys
from types import SimpleNamespace

import pandas as pd
import pytest

from app.backtest.engine import Backtester
from app.config.settings import load_settings
from app.core.types import Timeframe, TradingStyle
from app.data.providers import CsvHistoricalProvider
from scripts.fetch_real_data import fetch_dukascopy_bidask


def candles(index):
    return pd.DataFrame(dict(open=1.1, high=1.2, low=1.0, close=1.12,
                             volume=5, spread=0.0001), index=index)


def engine(tmp_path):
    settings = load_settings()
    return Backtester(settings, CsvHistoricalProvider(settings.provider, data_dir=str(tmp_path)))


@pytest.mark.parametrize("tf,minutes", [(Timeframe.H1, 60), (Timeframe.M15, 15), (Timeframe.M5, 5)])
def test_unclosed_bar_cannot_change_history(tmp_path, tf, minutes):
    opening = pd.Timestamp("2023-03-01 10:00", tz="UTC")
    period = pd.Timedelta(minutes=minutes)
    index = pd.date_range(end=opening, periods=300, freq=period)
    frame = candles(index)
    path = tmp_path / f"EURUSD_{tf.value}.csv"
    frame.to_csv(path, index_label="timestamp")
    tester = engine(tmp_path)
    cutoff = opening + period - pd.Timedelta(seconds=1)
    before = tester._fetch("EUR/USD", tf, index[0], cutoff)
    frame.loc[opening, ["high", "close"]] = [10.0, 9.0]
    frame.to_csv(path, index_label="timestamp")
    after = tester._fetch("EUR/USD", tf, index[0], cutoff)
    assert before.index[-1] == opening
    pd.testing.assert_frame_equal(before, after)
    closed = tester._fetch("EUR/USD", tf, index[0], opening + period)
    assert closed.index[-1] == opening + period
    assert closed.close.iloc[-1] == 9.0


def test_missing_csv_cannot_look_like_abstention(tmp_path):
    with pytest.raises(RuntimeError, match="USD/JPY"):
        engine(tmp_path).run(["USD/JPY"], TradingStyle.DAY_TRADING, "all",
                             pd.Timestamp("2020-01-01", tz="UTC"), pd.Timestamp("2020-03-01", tz="UTC"))


def test_fetch_excludes_end_even_when_client_includes_it(monkeypatch):
    index = pd.date_range("2020-02-01", periods=4, freq="h", tz="UTC")
    stub = SimpleNamespace(INTERVAL_HOUR_1=1, OFFER_SIDE_BID=0, OFFER_SIDE_ASK=1,
                           fetch=lambda *args: candles(index))
    monkeypatch.setitem(sys.modules, "dukascopy_python", stub)
    actual = fetch_dukascopy_bidask("EUR/USD", Timeframe.H1, index[1], index[-1])
    assert list(actual.index) == list(index[1:-1])
