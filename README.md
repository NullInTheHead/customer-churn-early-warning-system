# Churn Watch

Which customers may go quiet in the next 30 days? This Django application turns historical browsing behavior into a ranked review queue. Open a visitor, inspect the eight inputs to the model, save a decision and export the filtered list.

[**Open Churn Watch**](https://churn-watch-niharika.onrender.com/) · [Run locally](#run-locally) · [Model evaluation](reports/README.md) · [Original analysis](docs/notebook.md) · [Portfolio](https://nullinthehead.github.io/DA-Portfolio/projects/churn/)

[![Retention checks](https://github.com/NullInTheHead/customer-churn-early-warning-system/actions/workflows/test.yml/badge.svg)](https://github.com/NullInTheHead/customer-churn-early-warning-system/actions/workflows/test.yml)

![The 240 synthetic visitors in a new workspace](docs/queue.png)

The free server may take a moment to start. Open the [review capacity comparison](https://churn-watch-niharika.onrender.com/method/#budget) to compare the three models on the same historical visitors at different review budgets.

## Try one review

1. Choose **Open high risk** and open a visitor. The review screen orders signals by their absolute contribution to the model’s log odds.
2. Select **Watch** and a reason, then save. The visitor leaves the open queue. Reopen the visitor to see the timestamped history.
3. Click **Watch** in Next actions. Export the filtered CSV. The server exports every matching row, including rows on other pages.

The guest demo scores **240 synthetic visitors** with a model trained on historical Retailrocket events. It sends no outreach and accepts no personal information. Each browser session has a separate review history. Demo decisions expire with the session or server restart. To retain decisions across restarts, use the private configuration below.

## What the model learned

The [forward test](reports/README.md) trained on 28,853 visitors and evaluated 6,942 different visitors at a later cutoff. A visitor was eligible based only on their preceding 60 days, with no future activity used as an input. The target is 30 days of inactivity. A customer can still come back later.

| Model | Test ROC AUC | Brier score |
|---|---:|---:|
| Recency only | 0.735 | 0.0759 |
| Logistic regression, used by the app | 0.775 | 0.0716 |
| Random forest | 0.780 | 0.0707 |

The forest had a small ranking advantage. A [paired bootstrap](reports/README.md#how-stable-is-the-advantage) gave a 95% interval of −0.0060 to +0.0156 for its ROC AUC advantage over logistic regression, so the ranking lead is uncertain. The logistic model makes it possible to trace each score to a short list of additive terms. A dependency-free [scorer](scoring/model.py) reads a JSON export and agreed with scikit-learn to within 1e-12 on all held-out rows. The application never loads a serialized Python object.

The [Colab study](notebook/churn_project_colab.ipynb) and [Tableau export](outputs/scored_users_tableau.csv) are preserved. The notebook counted activity across the entire timeline before selecting eligible visitors. Its 0.906 random forest ROC AUC uses a different sample and protocol. Use the forward study for the web application. Neither experiment establishes how much outreach would prevent churn.

## Run locally

Python 3.13 and a POSIX shell are sufficient. No accounts, training data or API keys are needed for the demo.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
scripts/serve-demo.sh
```

Open [localhost:8000](http://127.0.0.1:8000/). From another terminal run `python scripts/smoke.py http://127.0.0.1:8000`. A fresh demo creates a separate temporary SQLite database. It never loads the private database. For a local Windows demo, set `CHURN_DEMO=1`, then run the migrate, load_snapshot, collectstatic and runserver commands below.

### Private analyst mode

Stop the demo. Keep `CHURN_DEMO` unset. These commands create a local database and a password-protected analyst account.

```sh
python manage.py migrate
python manage.py load_snapshot --sample
python manage.py createsuperuser
python manage.py collectstatic --noinput
python manage.py runserver 127.0.0.1:8000
```

Different accounts see the same imported snapshot but have their own decisions. The form checks the previous revision on every write. If another tab already saved a newer decision, the stale form returns HTTP 409 and leaves the newer review intact. Reload the visitor to continue.

![Decision history and model terms](docs/review.png)

## Data and operations

- [Operator notes](docs/operations.md) cover the import contract, database lifecycle, private credentials, deployment, monitoring and limitations.
- [Training instructions](reports/README.md) reproduce the forward evaluation using the external raw events file.
- [App tests](cases/tests/test_workspace.py) cover session separation, sign-in, CSV integrity, filters, stale reviews, request forgery protection and validation.
- [Scoring tests](scoring/tests/) cover the time boundaries, cohort separation, the portable scorer and coefficient integrity.

```sh
python -m pip install -r requirements-ml.txt ruff==0.17.8
python -m pip check
ruff check .
ruff format --check .
python manage.py test cases
python -m unittest discover -s scoring/tests
python -m scripts.check_deploy
```


The optional [browser tests](scripts/browser.cjs) exercise the guest demo at eight screen widths, check selected WCAG A/AA rules, simulate two concurrent tabs and verify that separate browser sessions cannot read each other’s decisions. Run these from another terminal while the local sample server is running.

```sh
npm ci
npx playwright install chromium
npm test
```
