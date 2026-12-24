"""Reproduce the forward experiment from a local Retailrocket events.csv or ZIP."""

import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .capacity import capacity_table
from .model import FEATURES, LOOKBACK, MAX_DAILY, MIN_EVENTS, WINDOW, Model
from .uncertainty import paired_intervals

ROOT = Path(__file__).resolve().parents[1]
DAY = 86_400_000
SEED = 42


def read_events(path):
    cols = ["timestamp", "visitorid", "event", "itemid", "transactionid"]
    data = pd.read_csv(path, usecols=cols, dtype={"event": "category"})
    if data.empty or data[cols[:-1]].isna().any().any():
        raise ValueError("An event is missing its time, visitor, type or item")
    if not data.event.isin(["view", "addtocart", "transaction"]).all():
        raise ValueError("Unknown event type")
    if not all(
        pd.api.types.is_integer_dtype(data[c]) for c in ["timestamp", "visitorid", "itemid"]
    ):
        raise ValueError("Expected integer millisecond timestamps and IDs")
    if data.timestamp.min() < 10**12 or data.timestamp.max() >= 10**13:
        raise ValueError("Expected epoch milliseconds")
    if data.loc[data.event == "transaction", "transactionid"].isna().any():
        raise ValueError("Missing transaction ID")
    log = data.drop_duplicates().copy()
    log["day"] = log.timestamp // DAY
    return log


def snapshot(log, cutoff):
    """Observe [cutoff - 60d, cutoff), then label [cutoff, cutoff + 30d)."""
    visits = log.loc[(log.day >= cutoff - LOOKBACK) & (log.day < cutoff)]
    totals = visits.groupby("visitorid").size()
    visits = visits.loc[visits.visitorid.isin(totals[totals >= MIN_EVENTS].index)]
    peak = visits.groupby(["visitorid", "day"]).size().groupby(level=0).max()
    visits = visits.loc[visits.visitorid.isin(peak[peak <= MAX_DAILY].index)]
    grouped = visits.groupby("visitorid")
    days = grouped.day.agg(["min", "max", "nunique", "size"])
    orders = visits[visits.event == "transaction"].groupby("visitorid")
    result = pd.DataFrame(index=days.index)
    result["days_since_visit"] = cutoff - 1 - days["max"]
    result["events"] = days["size"]
    result["active_days"] = days["nunique"]
    result["recent_events"] = visits[visits.day >= cutoff - 7].groupby("visitorid").size()
    result["cart_adds"] = visits[visits.event == "addtocart"].groupby("visitorid").size()
    result["orders"] = orders.transactionid.nunique()
    result["days_since_order"] = (cutoff - 1 - orders.day.max()).reindex(
        days.index, fill_value=LOOKBACK
    )
    result["span_days"] = days["max"] - days["min"]
    result = result.fillna(0).astype("int64")
    future = log.loc[(log.day >= cutoff) & (log.day < cutoff + WINDOW), "visitorid"]
    result["inactive"] = (~result.index.isin(future)).astype("int8")
    return result


def split(log):
    # The final UTC day may be partial. Reserve complete UTC days only.
    end = int(log.day.max())
    first = end - 2 * WINDOW
    if first - LOOKBACK <= log.day.min():
        raise ValueError("Need 120 complete days and a boundary day on each side")
    training = snapshot(log, first)
    future = snapshot(log, first + WINDOW)
    # Fixed buckets by visitor, assigned independently of features and labels.
    train = training[pd.util.hash_pandas_object(training.index) % 5 != 0]
    test = future[pd.util.hash_pandas_object(future.index) % 5 == 0]
    if len(train.index.intersection(test.index)):
        raise ValueError("Visitor overlap")
    if any(frame.inactive.nunique() < 2 for frame in (train, test)):
        raise ValueError("Each cohort must have both outcomes")
    return train, test, first


def evaluate(labels, scores):
    size = max(1, len(scores) // 10)
    top = np.argsort(-scores, kind="stable")[:size]
    return {
        "roc_auc": float(roc_auc_score(labels, scores)),
        "average_precision": float(average_precision_score(labels, scores)),
        "brier_score": float(brier_score_loss(labels, scores)),
        "top_decile_size": size,
        "precision_at_top_decile": float(labels[top].mean()),
    }


def to_model(estimator, version):
    scaler, fitted = estimator.steps[0][1], estimator.steps[1][1]
    terms = {
        key: {"mean": float(mean), "scale": float(scale), "weight": float(weight)}
        for key, mean, scale, weight in zip(
            FEATURES, scaler.mean_, scaler.scale_, fitted.coef_[0], strict=True
        )
    }
    return Model(version, float(fitted.intercept_[0]), terms)


def run(path, out):
    log = read_events(path)
    train, test, cutoff = split(log)
    x, y = train[list(FEATURES)], train.inactive.to_numpy()
    heldout, labels = test[list(FEATURES)], test.inactive.to_numpy()
    logistic = make_pipeline(
        StandardScaler(), LogisticRegression(max_iter=1000, random_state=SEED)
    )
    forest = RandomForestClassifier(
        n_estimators=120, min_samples_leaf=12, random_state=SEED, n_jobs=1
    )
    baselines = {
        "recency_only": make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)),
        "logistic": logistic,
        "random_forest": forest,
    }
    metrics = {}
    capacity = {}
    predictions = {}
    for name, model in baselines.items():
        cols = ["days_since_visit"] if name == "recency_only" else list(FEATURES)
        model.fit(x[cols], y)
        pred = model.predict_proba(heldout[cols])[:, 1]
        predictions[name] = pred
        metrics[name] = evaluate(labels, pred)
        capacity[name] = capacity_table(labels, pred)
    model = to_model(logistic, "retailrocket-logistic-v1")
    served = np.array([model.predict(row).score for row in heldout.to_dict("records")])
    max_error = float(np.max(np.abs(served - logistic.predict_proba(heldout)[:, 1])))
    if max_error > 1e-12:
        raise ValueError("Portable scores disagree with sklearn")

    def describe(frame, boundary):
        return {
            "cutoff_utc": str(pd.to_datetime(boundary, unit="D").date()),
            "visitors": len(frame),
            "inactive": int(frame.inactive.sum()),
        }

    export = json.dumps(asdict(model), indent=2, allow_nan=False) + "\n"
    result = {
        "model": model.version,
        "model_sha256": hashlib.sha256(export.encode()).hexdigest(),
        "deduplicated_events": len(log),
        "train": describe(train, cutoff),
        "test": describe(test, cutoff + WINDOW),
        "max_serving_error": max_error,
        "metrics": metrics,
        "capacity": capacity,
        "bootstrap": paired_intervals(labels, predictions, seed=SEED),
    }
    out.mkdir(parents=True, exist_ok=True)
    (out / "model.json").write_text(export)
    (out / "evaluation.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(json.dumps(result, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("events", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / "private" / "experiment")
    args = parser.parse_args()
    run(args.events, args.out)


if __name__ == "__main__":
    main()
