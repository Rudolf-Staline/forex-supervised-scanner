"""Raw CSV checks must run before any provider cleaning."""

import pandas as pd
import pytest

from app.core.types import Timeframe
from app.data.real_bar_audit import audit_file
from app.data.validation import DataValidationError


@pytest.fixture
def bars():
    times = pd.date_range("2023-12-01", "2024-03-01", freq="h", inclusive="left", tz="UTC")
    return pd.DataFrame(dict(timestamp=times[times.weekday < 5].strftime("%Y-%m-%dT%H:%M:%SZ"),
                             open=1.1, high=1.2, low=1.0, close=1.12, volume=2, spread=0.0001))


def audit(tmp_path, bars, start="2023-12-01", end="2024-03-01"):
    path = tmp_path / "EURUSD_H1.csv"
    bars.to_csv(path, index=False)
    return audit_file(path, Timeframe.H1, start, end)


def test_weekends_and_single_zero_spread_are_reported(tmp_path, bars):
    bars.loc[3, "spread"] = 0
    result = audit(tmp_path, bars)
    assert result["min_weekday_ratio"] == 1
    assert result["max_gap_minutes"] == 49 * 60
    assert result["zero_spread_rows"] == 1


@pytest.mark.parametrize("column,value,reason", [
    ("high", 1.11, "OHLC"), ("low", 1.11, "OHLC"), ("volume", -1, "volume"),
    ("spread", -0.1, "spread"), ("spread", None, "finite"), ("open", float("inf"), "finite"),
    ("timestamp", "2023-12-01T00:00:00Z", "increase"),
    ("timestamp", "2023-12-01T01:01:00Z", "off-grid"),
    ("timestamp", "invalid", "UTC"),
])
def test_corrupt_bar(tmp_path, bars, column, value, reason):
    bars.loc[1, column] = value
    with pytest.raises(DataValidationError, match=reason):
        audit(tmp_path, bars)


def test_missing_month_and_truncated_history(tmp_path, bars):
    with pytest.raises(DataValidationError, match="2024-01"):
        audit(tmp_path, bars[~bars.timestamp.str.startswith("2024-01")])
    with pytest.raises(DataValidationError, match="2016-01"):
        audit(tmp_path, bars, start="2016-01-01")
    with pytest.raises(DataValidationError, match="outside"):
        audit(tmp_path, bars, end="2024-02-29")


def test_gap_across_month_boundary(tmp_path, bars):
    # A partial Thursday through early Wednesday spans two months.
    times = pd.to_datetime(bars.timestamp, utc=True)
    missing = (times >= "2023-12-28 23:00") & (times < "2024-01-03 01:00")
    with pytest.raises(DataValidationError, match="gap"):
        audit(tmp_path, bars[~missing])


def test_no_measured_spread(tmp_path, bars):
    with pytest.raises(DataValidationError, match="all-zero"):
        audit(tmp_path, bars.assign(spread=0))
