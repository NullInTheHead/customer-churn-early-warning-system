from unittest import TestCase

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from scoring.model import FEATURES
from scoring.train import evaluate, snapshot, split, to_model


def make_log(rows):
    return pd.DataFrame(rows, columns=["visitorid", "day", "event", "transactionid"])


class WindowTests(TestCase):
    def test_boundaries_and_unique_purchase_count(self):
        rows = [(1, d, "view", None) for d in [9, 10, 18, 60, 63, 69, 100]]
        rows += [(1, 65, "transaction", 17)] * 2
        row = snapshot(make_log(rows), 70).loc[1]
        self.assertEqual(row["events"], 7)
        self.assertEqual(row.orders, 1)
        self.assertEqual(row.days_since_visit, 0)
        self.assertEqual(row.days_since_order, 4)
        self.assertEqual(row.recent_events, 4)
        self.assertEqual(row.active_days, 6)
        self.assertEqual(row.inactive, 1)

    def test_future_can_change_only_the_label(self):
        past = [
            (i, d, "view", None) for i, count in [(2, 5), (3, 4)] for d in range(40, 40 + count)
        ]
        before = snapshot(make_log(past), 70)
        future = [(i, 70, "addtocart", None) for i in [2, 3] for _ in range(201)]
        after = snapshot(make_log(past + future), 70)
        self.assertEqual(list(after.index), [2])
        pd.testing.assert_frame_equal(before[list(FEATURES)], after[list(FEATURES)])
        self.assertEqual((before.loc[2, "inactive"], after.loc[2, "inactive"]), (1, 0))
        self.assertEqual(before.loc[2, "days_since_order"], 60)

    def test_bot_filter_uses_only_the_observation_period(self):
        log = make_log([(i, 40, "view", None) for i in [200, 201] for _ in range(i)])
        self.assertEqual(list(snapshot(log, 70).index), [200])

    def test_disjoint_train_and_test_visitors(self):
        rows = [(1, 0, "view", None), (1, 150, "view", None)]
        for visitor in range(1, 201):
            for day in (71, 74, 75, 78, 79, 81, 82, 83, 84, 85):
                rows.append((visitor, day, "view", None))
            if visitor % 2:
                rows.append((visitor, 100, "view", None))
            if visitor % 3:
                rows.append((visitor, 140, "view", None))
        train, test, cutoff = split(make_log(rows))
        self.assertTrue(train.index.intersection(test.index).empty)
        self.assertEqual(cutoff, 90)
        self.assertEqual(len(train) + len(test), 200)

    def test_short_dataset_fails_instead_of_partial_labels(self):
        with self.assertRaises(ValueError):
            split(make_log([(4, 0, "view", None), (5, 100, "view", None)]))

    def test_portable_scorer_matches_sklearn(self):
        x = pd.DataFrame(np.random.default_rng(42).uniform(0, 30, (100, 8)), columns=FEATURES)
        y = np.arange(100) % 2
        clf = make_pipeline(StandardScaler(), LogisticRegression()).fit(x, y)
        model = to_model(clf, "fixture")
        predictions = [model.predict(row).score for row in x.to_dict("records")]
        np.testing.assert_allclose(predictions, clf.predict_proba(x)[:, 1], rtol=0, atol=1e-12)
        self.assertEqual(evaluate(y, np.array(predictions))["top_decile_size"], 10)


class CapacityTests(TestCase):
    def test_capacity_matches_original_decile_metric(self):
        from scoring.capacity import capacity_table

        labels = np.array([1, 0, 1, 0, 0, 1, 1, 1, 1, 0])
        scores = np.linspace(0, 1, len(labels))
        rows = {r["percent"]: r for r in capacity_table(labels, scores)}
        self.assertEqual(
            rows[10]["precision"], 100 * evaluate(labels, scores)["precision_at_top_decile"]
        )
        self.assertEqual(rows[100]["recall"], 100)
        self.assertEqual(rows[50]["returned"], 1)
        self.assertEqual(rows[50]["inactive"], 4)

    def test_empty_cohorts_and_invalid_scores(self):
        from scoring.capacity import capacity_table

        for scores in [np.array([]), np.array([np.nan]), np.array([0, 1])]:
            with self.assertRaises(ValueError):
                capacity_table(np.array([0]), scores)
        self.assertEqual(capacity_table(np.array([0]), np.array([0.1]))[0]["recall"], 0)
