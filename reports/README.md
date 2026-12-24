# A later test window for the inactivity model

The original notebook is an exploratory study. It counts events across the complete timeline before selecting visitors and filtering unusually active accounts. A future event can therefore change who enters that experiment. Its later cohort shares the same label window as its training cohort. This directory reports a separate forward test.

## Reproduction

Run from the repository root with Python 3.13. Supply the Retailrocket [event log](https://www.kaggle.com/datasets/retailrocket/ecommerce-dataset) as an extracted CSV or a ZIP containing only that CSV. The raw log is external. Keep it out of Git.

```sh
python -m pip install -r requirements-ml.txt
python -m scoring.train data/events.csv.zip
python -m unittest discover -s scoring/tests
```

The command writes aggregate metrics and coefficients to `private/experiment/`. Compare them to [evaluation.json](evaluation.json) and [model.json](../scoring/model.json) before updating either file. Floating-point rounding may vary by machine. No raw features, visitor histories or fitted Python objects are needed by the server.

## Protocol

1. Drop exact duplicate events. Group epoch milliseconds into UTC days and omit the last potentially partial day. The original file yielded **2,755,641** distinct events.
2. Use only the 60 full days before each cutoff. Require at least five events and exclude visitors with more than 200 events on any observed day. These are fixed eligibility rules.
3. Count events, active days, cart additions, unique orders and events in the most recent seven days. Measure elapsed days since the last visit and order, plus the span between the first and last visits. Yesterday maps to zero. A missing order maps to 60. No ID enters the classifier.
4. Label a visitor inactive when they have zero events in the next 30 days. A return on day 31 does not change the label.
5. Bucket hashed visitor IDs into five groups. Four train at 20 July 2015 and the remaining group tests at 19 August 2015. Training labels finish before the test cutoff. Observation periods overlap in calendar time, but no visitor appears in both sets. Fit the scaler on training rows only.

| Cohort | Visitors | Inactive | Inactivity rate |
|---|---:|---:|---:|
| Training | 28,853 | 25,834 | 89.5% |
| Later test | 6,942 | 6,319 | 91.0% |

| Model | ROC AUC | Average precision | Brier score | Precision in highest-scored 694 |
|---|---:|---:|---:|---:|
| Recency only | 0.7352 | 0.9585 | 0.0759 | 97.84% |
| Logistic regression | 0.7749 | 0.9649 | 0.0716 | 97.26% |
| Random forest | 0.7797 | 0.9661 | 0.0707 | 98.13% |

The random forest ranked visitors best on this split. Logistic regression is the demonstration model because eight signed terms explain each score and require only arithmetic at runtime. Its ROC AUC exceeded the recency baseline, but its top-decile precision was slightly worse. For an outreach team with a 10% budget, this simpler baseline deserves a separate trial.

The high base rate makes high precision easy to achieve. The maximum score difference between the JSON scorer and scikit-learn was below 1e-12 across the test set. That verifies export fidelity only. The sample covers one historical period, the score bands are illustrative, and there is no randomized evidence of retention lift. The coefficients do not identify causes.

## Review capacity

The report also preserves aggregate counts at 1%, 5%, 10%, 20%, 50% and 100% of the later cohort. Select the highest-scored visitors, rounding the budget down, and retain the input visitor order for tied scores. For example, the logistic ranking at 10% identifies 675 of the 6,319 inactive visitors and includes 19 returners. Precision is 675/694 and recall is 675/6,319. This is a retrospective comparison, with no simulated marketing outcome.

## How stable is the advantage?

The [paired bootstrap](../scoring/uncertainty.py) resamples the 6,319 inactive visitors and the 623 returners separately with replacement, preserving both group sizes. Each of the 2,000 draws uses the same visitor indices for all three models. We subtract ROC AUC within each draw, then take the 2.5th and 97.5th percentiles of those differences. The seed is 42.

| Difference in test ROC AUC | Estimate | 95% paired interval |
|---|---:|---:|
| Logistic minus recency | +0.0397 | +0.0305 to +0.0499 |
| Forest minus recency | +0.0445 | +0.0294 to +0.0608 |
| Forest minus logistic | +0.0048 | −0.0060 to +0.0156 |

The forest has the highest observed ROC AUC. Its advantage over logistic regression is small enough that the interval includes zero. The comparison with recency is clearer, even though recency still wins over logistic regression at the 10% review budget.

These intervals measure sampling variation among the held-out visitors with fitted models fixed. They assume independent visitors within outcome groups. They exclude retraining variability, changes over time and effects of contacting a customer. Intervals are individual comparisons with no multiple-comparison adjustment.
