"""Strict checks on raw bid/ask CSVs before any provider cleanup or backtest."""

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from app.core.types import TIMEFRAME_MINUTES, Timeframe
from app.data.validation import OHLCV_COLUMNS, DataValidationError

MIN_MONTH_RATIO = 0.90
MAX_GAP = pd.Timedelta(days=5)


def audit_file(path: Path, timeframe: Timeframe, start: str, end: str) -> dict:
    """Audit UTC calendar dates [start, end), without repairing or dropping rows."""
    def require(ok: bool, reason: str) -> None:
        if not ok:
            raise DataValidationError(f"{path.name}: {reason}")

    left, right = (pd.Timestamp(value, tz="UTC") for value in (start, end))
    require(left < right and left == left.normalize() and right == right.normalize(),
            "expected increasing UTC dates")
    require(path.is_file() and path.stat().st_size > 0, "missing or empty file")
    frame = pd.read_csv(path)
    require(isinstance(frame.index, pd.RangeIndex), "unexpected extra CSV fields")
    columns = [*OHLCV_COLUMNS, "spread"]
    require(list(frame) == ["timestamp", *columns], "unexpected bid/ask CSV header")
    require(len(frame) >= 220, f"only {len(frame)} bars")
    times = pd.to_datetime(frame.timestamp, format="%Y-%m-%dT%H:%M:%SZ", utc=True, errors="coerce")
    require(times.notna().all(), "invalid UTC timestamp")
    require(times.is_monotonic_increasing and times.is_unique, "timestamps must increase strictly")
    minutes = TIMEFRAME_MINUTES[timeframe]
    require(times.dt.floor(f"{minutes}min").equals(times), "off-grid timestamp")
    require(times.iloc[0] >= left and times.iloc[-1] < right, "bar outside requested interval")

    bars = frame[columns].apply(pd.to_numeric, errors="coerce")
    require(np.isfinite(bars.to_numpy()).all(), "missing or non-finite value")
    require(((bars.low > 0) & (bars.low <= bars.open) & (bars.low <= bars.close)
             & (bars.high >= bars.open) & (bars.high >= bars.close)).all(), "invalid OHLC")
    require((bars.volume >= 0).all(), "negative volume")
    require((bars.spread >= 0).all() and (bars.spread > 0).any(), "negative or all-zero spread")

    # A weekday baseline approximates FX sessions without penalizing every weekend.
    # Reindex from the requested period so wholly missing months cannot disappear.
    weekdays = pd.bdate_range(left, right, inclusive="left")
    expected = weekdays.strftime("%Y-%m").value_counts().sort_index() * (1440 // minutes)
    require(not expected.empty, "no weekdays in interval")
    actual = times.dt.tz_localize(None).dt.to_period("M").value_counts()
    actual.index = actual.index.astype(str)
    ratios = actual.reindex(expected.index, fill_value=0) / expected
    worst = ratios.idxmin()
    require(ratios.min() >= MIN_MONTH_RATIO,
            f"{worst}: {ratios.min():.2%} of weekday baseline, need {MIN_MONTH_RATIO:.0%}")
    gap = max(times.iloc[0] - left, times.diff().max(), right - times.iloc[-1])
    require(gap <= MAX_GAP, f"gap of {gap} exceeds {MAX_GAP}")
    return {
        "file": path.name, "rows": len(frame),
        "first_timestamp": frame.timestamp.iloc[0], "last_timestamp": frame.timestamp.iloc[-1],
        "worst_month": worst, "min_weekday_ratio": float(ratios.min()),
        "max_gap_minutes": int(gap.total_seconds() / 60),
        "zero_spread_rows": int((bars.spread == 0).sum()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data/real"))
    parser.add_argument("--code", required=True)
    parser.add_argument("--from-date", required=True)
    parser.add_argument("--to-date", required=True)
    args = parser.parse_args()
    for tf in (Timeframe.H1, Timeframe.M15, Timeframe.M5):
        path = args.root / f"{args.code}_{tf.value}.csv"
        print(json.dumps(audit_file(path, tf, args.from_date, args.to_date)))


if __name__ == "__main__":
    main()
