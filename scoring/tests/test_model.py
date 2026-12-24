import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scoring.model import FEATURES, MODEL, Model, Prediction


class PortableModelTests(TestCase):
    def setUp(self):
        self.model = Model.load()
        self.values = dict.fromkeys(FEATURES, 0)

    def test_report_is_bound_to_our_model(self):
        report = json.loads((MODEL.parents[1] / "reports/evaluation.json").read_text())
        self.assertEqual(report["model_sha256"], hashlib.sha256(MODEL.read_bytes()).hexdigest())
        self.assertLess(report["max_serving_error"], 1e-12)
        self.assertEqual(report["model"], self.model.version)

    def test_unknown_fields_and_future_labels_are_rejected(self):
        for key in ("inactive", "visitorid", "predicted_score"):
            with self.assertRaises(ValueError):
                self.model.predict({**self.values, key: 1})

    def test_invalid_features(self):
        for val in (float("nan"), float("inf"), -1, True, "5", 1_000_001):
            with self.assertRaises(ValueError):
                self.model.predict({**self.values, "active_days": val})

    def test_invalid_model_rejected_at_load(self):
        config = json.loads(MODEL.read_text())
        config["terms"]["events"]["scale"] = 0
        with TemporaryDirectory() as directory:
            path = Path(directory) / "model.json"
            path.write_text(json.dumps(config))
            with self.assertRaises(ValueError):
                Model.load(path)

    def test_thresholds(self):
        for score, tier in [
            (0, "low"),
            (0.599, "low"),
            (0.60, "medium"),
            (0.85, "high"),
        ]:
            self.assertEqual(Prediction(score, {}).tier, tier)

    def test_large_log_odds_are_stable(self):
        for field in ("days_since_visit", "active_days"):
            score = self.model.predict({**self.values, field: 100_000}).score
            self.assertTrue(0 <= score <= 1)
