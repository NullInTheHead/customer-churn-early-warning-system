# Original Colab experiment

Which visitors are likely to go quiet for the next 30 days? The [notebook](../notebook/churn_project_colab.ipynb) turns Retailrocket shopping events into visitor histories, compares three classifiers and exports a risk ranking for analysis in Tableau.

[**Inspect the scored visitors**](../outputs/scored_users_tableau.csv) · [Portfolio case study](https://nullinthehead.github.io/DA-Portfolio/projects/churn/)

## How the evaluation works

1. Clean the event stream, check activity patterns and reserve the final 30 days for labelling. A visitor is labelled inactive when no event appears in that window.
2. Build features from earlier events, including recency, purchase history, shopping funnel ratios and the length of inactive streaks.
3. Split visitors by the date of their first observed event. The earlier cohort has 15,409 visitors. The later test cohort has 3,853.
4. Compare model rankings on the later cohort. Export scores and risk tiers for the full eligible population.

| Model | Recorded test ROC AUC |
|---|---:|
| Logistic regression | 0.6991 |
| Random forest | **0.9056** |
| XGBoost | 0.9003 |

The random forest also recorded 0.9509 average precision. These figures come from the saved notebook run. The 19,262-row CSV includes training visitors, so using it as an independent test set would overstate the evidence.

## Explore the export

The CSV has one row per visitor, with a score, risk rank, tier, behavioural features and the observed 30-day label. There are **11,109 high**, **4,057 medium** and **4,096 low** tier rows. A useful first view compares recency and purchase counts within each tier.

## Reproduce the notebook

The raw Retailrocket data is separate. Put its `events.csv` file at `data/events.csv` relative to the notebook kernel’s working directory. The expected columns include `timestamp`, `visitorid`, `event`, `itemid` and `transactionid`.

Use a Python notebook environment with pandas, NumPy, SciPy, scikit-learn, XGBoost, joblib, Matplotlib, seaborn and a Parquet engine such as PyArrow. Run the analysis cells in order. The final Google Drive copy is optional and specific to Colab. Use a working copy if you want to preserve the supplied export.

## Limits

An inactive visitor could return on day 31. The label measures a fixed period of silence. The study did not measure retention lift, the cost of intervention or the calibration of individual scores on a future cohort.
