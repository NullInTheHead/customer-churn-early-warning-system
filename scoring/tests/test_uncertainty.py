from unittest import TestCase

import numpy as np

from scoring.uncertainty import paired_intervals


class RankingIntervalTests(TestCase):
    def test_same_predictions_cancel_within_draws(self):
        y = [1, 0, 1, 0, 1, 0]
        scores = [0.9, 0.4, 0.3, 0.9, 0.4, 0.1]
        result = paired_intervals(y, {"a": scores, "b": scores}, seed=1, draws=40)
        self.assertEqual(result["differences"]["b_minus_a"], {"low": 0, "high": 0})
        self.assertLess(result["auc"]["a"]["low"], result["auc"]["a"]["high"])
        self.assertEqual(
            result, paired_intervals(y, {"a": scores, "b": scores}, seed=1, draws=40)
        )

    def test_one_positive_unequal_classes_and_ties(self):
        y = [0, 1, 0, 0]
        scores = {"tied": [0.3] * 4, "perfect": y, "reversed": [1, 0, 1, 1]}
        result = paired_intervals(y, scores, seed=9, draws=6)
        self.assertEqual(result["auc"]["tied"], {"low": 0.5, "high": 0.5})
        self.assertEqual(
            result["differences"]["reversed_minus_perfect"], {"low": -1, "high": -1}
        )

    def test_require_matched_scores_and_both_outcomes(self):
        for y, pred in (([1, 1], [0, 1]), ([1, 0], [0]), ([0, 1], [np.nan, 0])):
            with self.subTest(y=y, pred=pred), self.assertRaises(ValueError):
                paired_intervals(y, {"a": pred}, seed=42, draws=5)
