# Six-pair pilot on completed candles

The prudent selector abstained. The exploratory ridge filter retained only
15 of 392 simulated fills and lost more in total than the unfiltered portfolio.
This single fold does not establish the long-run value of either policy.

Dukascopy data covers 1 January through 6 March 2016 UTC. The first 45 days
were used for selection and fitting. The 21-day test began on 15 February.
All 18 files passed the raw checks (110,364 bars). The hourly exports were
sliced from the longer acquisition. File hashes are in [coverage.json](coverage.json).

| Policy | Candidates | Accepted | Net R | Mean R | Max drawdown R |
|---|---:|---:|---:|---:|---:|
| Unfiltered | 392 | 173 | −1.7052 | −0.0099 | 16.2008 |
| Ridge | 15 | 15 | −5.5304 | −0.3687 | 5.5304 |
| Conservative | 0 | 0 | 0 | undefined | 0 |

One R is the planned risk on one simulated trade. The best eligible
conservative objective was −0.1513 R at score 65 on 315 training fills.
The minimum for selection was zero. See [thresholds](threshold_selection.json)
and [predictions](shadow_predictions.csv). Ridge forecasts on the retained
trades were all below 0.03 R. No cutoff was retuned after testing.

Each portfolio allowed three concurrent positions, one per pair, two units of
absolute currency exposure and a 3 R daily loss lock. Net R and drawdowns were
independently recomputed from the [unfiltered](shadow_unfiltered_fills.csv)
and [ridge](shadow_ridge_fills.csv) exit ledgers, including initial equity.
The full run launched at commit 265e13a predates this drawdown correction.
Its net returns and predictions are unaffected. Treat its drawdowns as provisional.

## Reproduce from the scanner directory

Use a separate data directory or clean checkout to preserve existing CSVs.
Follow the [acquisition instructions](../real_validation_runbook.md) for all
six pairs with start 2016-01-01 and exclusive end 2016-03-07. Then run

```bash
python scripts/walk_forward_report.py --provider csv \
  --symbols EUR/USD GBP/USD USD/JPY USD/CHF AUD/USD USD/CAD \
  --style day_trading --setup all --from-date 2016-01-01 --to-date 2016-03-07 \
  --in-sample-days 45 --out-of-sample-days 21 --step-days 14 \
  --score-grid 0,50,55,60,65,70,75 --portfolio --shadow-filter --jobs 2 \
  --output-dir reports/closed-bars-pilot
```

The [comparison](shadow_comparison.json) uses simulated fills conditional on
the original signal stream. The CSVs contain bid OHLC and closing spread.
Intrabar ask prices are approximations. No live orders or model promotion.
