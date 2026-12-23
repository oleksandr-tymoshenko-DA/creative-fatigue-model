# Creative Fatigue Model

A model that shows every week which ad creatives need replacing, and which performance drops come from the audience, the auction or tracking instead of the creative.

The methodology was developed for commercial advertising campaigns and is applied to them. Because of an NDA, this repository holds its public version: client data is replaced with simulated data, and the code and weights were prepared separately for this repository.

[![Creative Fatigue Monitor](docs/dashboard.png)](https://public.tableau.com/app/profile/oleksandr.tymoshenko2775/viz/CreativeFatigueMonitor/CreativeFatigueMonitor?:language=en-US)

**[Open the interactive dashboard on Tableau Public](https://public.tableau.com/app/profile/oleksandr.tymoshenko2775/viz/CreativeFatigueMonitor/CreativeFatigueMonitor?:language=en-US)**

**Stack:** SQL (DuckDB) · Python · Tableau

## The problem it solves

When a creative's results fall, the usual reaction is to replace it. But results also fall when the audience changes or the auction gets more expensive. Replacing the ad then costs money and fixes nothing. The model separates these causes and gives each creative a status that points to an action:

| Status | Action | Truly fatigued |
|---|---|---|
| Fatigued | replace the creative | 95% |
| Early warning | prepare a replacement | 67% |
| Watch | monitor | 19% |
| Ad group issue | check the audience and settings | 21% |
| Auction issue | check the bids | 7% |
| Stable / Improving | change nothing | 1% |

## Dashboard

Inside the company, the model's results are available in a corporate BI tool connected directly to the data source. Because of the NDA, this is a public version in Tableau Public: the analysis logic is the same, the data is simulated.

It answers four questions: what to replace first, how much budget goes to worn-out creatives, whether the creative is really to blame, and how long each format lasts.

## Validation

Thresholds were tuned on 3 datasets and accuracy was measured on 5 others: 18,346 creative-weeks, 34% of them truly fatigued. The data is simulated, so the true state of every creative is known.

| Method | Precision | Recall | F1 | False alarms: audience changed | False alarms: auction got dearer |
|---|---|---|---|---|---|
| **Model** | **0.88** | 0.91 | **0.895** | **33%** | 8% |
| CTR fell by 22% (best threshold) | 0.81 | 0.90 | 0.854 | 79% | 5% |
| CTR fell by 20% (common threshold) | 0.79 | 0.93 | 0.854 | 83% | 6% |

When the audience changes, the model is less than half as likely to recommend replacing a healthy creative.

## SQL model

| File | What it does |
|---|---|
| [`01_weekly.sql`](sql/01_weekly.sql) | rolls daily data up to weeks and drops the learning phase |
| [`02_metrics_long.sql`](sql/02_metrics_long.sql) | builds the metrics: numerator, denominator, direction |
| [`03_baseline.sql`](sql/03_baseline.sql) | sets the baseline of each creative |
| [`04_changes.sql`](sql/04_changes.sql) | measures change against the baseline, shrinks noise, filters out tracking breaks |
| [`05_scores.sql`](sql/05_scores.sql) | calculates the weighted fatigue score |
| [`06_status.sql`](sql/06_status.sql) | separates the creative from its ad group and the auction, assigns the status |
| [`07_dashboard.sql`](sql/07_dashboard.sql) | prepares the single table behind the dashboard |

Techniques used: window functions, CTEs, a median over neighbouring creatives, conditional aggregation.

## Key decisions

- **A creative is compared with itself**, with its first two full weeks after the learning phase. Comparing it with others would mix fatigue with differences in quality.
- **17 metrics instead of CTR alone.** Weights depend on the campaign goal, format and platform (118 combinations) and are derived from rules, so each one can be explained.
- **Log ratios instead of percentages.** Doubling and halving carry the same weight.
- **Shrinkage instead of a minimum event count.** A metric with few events has less influence but never drops out abruptly: `change × τ² / (τ² + SE²)`. Without it, F1 falls to 0.854.
- **Slope or step.** Fatigue builds up over weeks, while an audience change hits the whole ad group at once. The shared step is removed from the score. Without this, false alarms after an audience change rise from 33% to 81%.
- **Higher prices are not fatigue.** If only prices got worse and people respond as before, the cause is the auction. Without this check, false alarms in a dearer auction rise from 8% to 23%.
- **Frequency is not scored.** It explains fatigue but does not measure it.

## Limitations

- Thresholds need calibration before use on new data. The figures above describe simulated data.
- A new creative gets its first score after about 3–4 weeks, once its baseline is complete.
- The ad group correction does not work when a group has only one creative.

## Run it

```bash
pip install -r requirements.txt
python src/refresh.py     # data → SQL model → dashboard table
python src/evaluate.py    # accuracy check
pytest                    # tests
```

## Structure

`sql/` seven model steps · `src/` Python: simulator, weights, evaluation · `dashboard/` Tableau workbook and its table · `data/` weights and validation results · `tests/` logic tests
