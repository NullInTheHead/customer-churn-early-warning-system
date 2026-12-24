"""The serving process needs only the standard library and a reviewed JSON file."""

import json
from dataclasses import dataclass
from math import exp, fsum, isfinite
from pathlib import Path

MODEL = Path(__file__).with_name("model.json")
FEATURES = (
    "days_since_visit",
    "events",
    "active_days",
    "recent_events",
    "cart_adds",
    "orders",
    "days_since_order",
    "span_days",
)
LOOKBACK = 60
WINDOW = 30
MIN_EVENTS = 5
MAX_DAILY = 200


@dataclass(frozen=True)
class Prediction:
    score: float
    contributions: dict[str, float]

    @property
    def tier(self):
        # Triage bands are a review policy, not calibrated probabilities.
        if self.score >= 0.85:
            return "high"
        if self.score >= 0.60:
            return "medium"
        return "low"


@dataclass(frozen=True)
class Model:
    version: str
    intercept: float
    terms: dict[str, dict[str, float]]

    @classmethod
    def load(cls, path=MODEL):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        model = cls(**data)
        if set(model.terms) != set(FEATURES) or not isfinite(model.intercept):
            raise ValueError("Unexpected model structure")
        for term in model.terms.values():
            if (
                set(term) != {"mean", "scale", "weight"}
                or not all(map(isfinite, term.values()))
                or term["scale"] <= 0
            ):
                raise ValueError("Invalid model coefficient")
        return model

    def predict(self, features):
        if set(features) != set(FEATURES):
            raise ValueError("Supply the eight observation fields only")
        values = {}
        for name, term in self.terms.items():
            x = features[name]
            if (
                isinstance(x, bool)
                or not isinstance(x, (float, int))
                or not 0 <= x <= 1_000_000
            ):
                raise ValueError(f"Invalid value for {name}")
            values[name] = (x - term["mean"]) / term["scale"] * term["weight"]
        z = self.intercept + fsum(values.values())
        # Two stable forms of the sigmoid avoid overflow on large inputs.
        score = 1 / (1 + exp(-z)) if z >= 0 else exp(z) / (1 + exp(z))
        return Prediction(score, values)
