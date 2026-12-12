"""Fixed ridge challenger on simulated fills only. No persisted predictor."""

from __future__ import annotations

import csv
import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from app.backtest.portfolio import PortfolioConstraints, normalized_symbol, simulate_portfolio
from app.core.types import TradeRecord

FEATURES = ("technical_score", "execution_score", "context_score", "pattern_score")
ALPHA = 100.0
MIN_TRAIN = 100
EMBARGO = timedelta(days=1)


def _features(records: list[TradeRecord]) -> np.ndarray:
    # Only decision-time scores, never fill costs, activation delays or outcomes.
    return np.array([[getattr(t, key) for key in FEATURES] for t in records], dtype=float)


def predict(training: list[TradeRecord], test: list[TradeRecord], start: datetime) -> list[float | None]:
    """Return estimated net R per test signal. Fit scaling on eligible rows only."""
    if any(t.entry_time < start for t in test):
        raise ValueError("test signal precedes fold")
    eligible = [t for t in training if t.exit_time < start - EMBARGO]
    if len(eligible) < MIN_TRAIN or not test:
        return [None] * len(test)
    x = _features(eligible)
    y = np.array([t.net_r for t in eligible])
    if not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError("non-finite training value")
    center, scale = x.mean(axis=0), x.std(axis=0)
    scale[scale < 1e-8] = 1
    z = (x - center) / scale
    weights = np.linalg.solve(z.T @ z + ALPHA * np.eye(len(FEATURES)), z.T @ (y - y.mean()))
    estimates = y.mean() + ((_features(test) - center) / scale) @ weights
    return [float(value) if np.isfinite(value) else None for value in estimates]


def write_comparison(samples: list[tuple[datetime, list[TradeRecord], list[TradeRecord]]],
                     constraints: PortfolioConstraints, output: Path) -> None:
    """First occurrence wins before filtering so rejected signals cannot re-enter."""
    seen = set()
    baseline, kept, rows = [], [], []
    for start, training, test in sorted(samples, key=lambda sample: sample[0]):
        estimates = predict(training, test, start)
        for trade, value in zip(test, estimates, strict=True):
            key = (trade.symbol, trade.entry_time)
            if key in seen:
                continue
            seen.add(key)
            baseline.append(trade)
            selected = value is not None and value > 0
            if selected:
                kept.append(trade)
            rows.append((start.isoformat(), trade.symbol, trade.entry_time.isoformat(),
                         value, selected, trade.net_r))
    output.mkdir(parents=True, exist_ok=True)
    with (output / "shadow_predictions.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["fold_start", "pair", "signal_time", "predicted_net_r", "selected", "net_r"])
        writer.writerows(rows)
    summary = {"research_only": True, "training_target": "simulated_net_r",
               "features": FEATURES, "alpha": ALPHA, "min_train": MIN_TRAIN,
               "embargo_hours": EMBARGO.total_seconds() / 3600, "folds": len(samples),
               "unscored": sum(row[3] is None for row in rows)}
    for name, trades in (("unfiltered", baseline), ("ridge", kept)):
        result = simulate_portfolio(trades, constraints)
        accepted = result.accepted_trades
        with (output / f"shadow_{name}_fills.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["pair", "signal_time", "exit_time", "net_r"])
            ordered = sorted(accepted, key=lambda t: (t.exit_time, normalized_symbol(t.symbol), t.entry_time))
            for trade in ordered:
                writer.writerow([trade.symbol, trade.entry_time.isoformat(), trade.exit_time.isoformat(), trade.net_r])
        summary[name] = {
            "candidates": len(trades), "accepted": len(accepted),
            "net_r": round(sum(t.net_r for t in accepted), 6),
            "mean_r": result.metrics.expectancy if accepted else None,
            "max_drawdown_r": result.metrics.max_drawdown_r if accepted else None,
        }
    (output / "shadow_comparison.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
