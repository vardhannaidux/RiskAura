"""T37: promotion needs a better PR-AUC *and* a lower expected cost on the same frozen test week."""
import numpy as np
import pandas as pd

from ml.retrain import expected_cost, promote_if_better

N, N_FRAUD = 200, 20


def _test_week() -> pd.DataFrame:
    y = np.r_[np.ones(N_FRAUD, dtype=int), np.zeros(N - N_FRAUD, dtype=int)]
    amount = np.r_[np.full(N_FRAUD, 10.0), np.full(N - N_FRAUD, 100.0)]  # small frauds: approving them is cheap
    return pd.DataFrame({"label_is_fraud": y, "amount": amount, "amount_feature": amount})


class ScoreModel:
    """Fixed scores aligned with the test frame; CalibratedGBM-compatible surface."""

    def __init__(self, scores: np.ndarray):
        self.scores = np.asarray(scores, dtype=float)

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        return self.scores


class FakeRegistry:
    def __init__(self, champion: ScoreModel | None = None):
        self._champ = champion
        self.registered: list[dict] = []

    def champion(self):
        if self._champ is None:
            return None
        return self._champ, {"pr_auc": 0.0}

    def register(self, model, metrics, meta):
        self.registered.append(metrics)
        self._champ = model
        return str(len(self.registered))


def _scores(fraud: float, legit: float) -> np.ndarray:
    return np.r_[np.full(N_FRAUD, fraud), np.full(N - N_FRAUD, legit)]


def test_first_model_becomes_champion_without_gate():
    reg = FakeRegistry()
    r = promote_if_better(reg, ScoreModel(_scores(0.5, 0.1)), _test_week())
    assert r.promoted and r.reason == "no champion yet" and r.version == "1"


def test_better_on_both_metrics_is_promoted():
    week = _test_week()
    reg = FakeRegistry(ScoreModel(_scores(0.5, 0.5)))  # constant: weak PR-AUC, costly (everything reviewed)
    r = promote_if_better(reg, ScoreModel(_scores(0.9, 0.1)), week)
    assert r.promoted and r.version == "1"
    assert r.challenger["expected_cost"] < r.champion["expected_cost"]
    assert reg.registered[-1]["expected_cost"] == 0.0


def test_better_pr_auc_but_higher_cost_is_rejected():
    week = _test_week()
    reg = FakeRegistry(ScoreModel(_scores(0.5, 0.5)))
    # Perfect ranking, but legit payments declined at 0.85 cost 50 each in false declines.
    r = promote_if_better(reg, ScoreModel(_scores(0.9, 0.85)), week)
    assert r.challenger["pr_auc"] > r.champion["pr_auc"]
    assert not r.promoted and "expected_cost not lower" in r.reason
    assert reg.registered == []


def test_lower_cost_but_worse_pr_auc_is_rejected():
    week = _test_week()
    # Champion ranks perfectly but reviews every fraud (cost 20 each = 400).
    reg = FakeRegistry(ScoreModel(_scores(0.5, 0.1)))
    # Challenger approves frauds that are ranked below legit payments: cheaper but worse ranking.
    challenger = ScoreModel(_scores(0.05, 0.1))
    r = promote_if_better(reg, challenger, week)
    assert r.challenger["expected_cost"] < r.champion["expected_cost"]
    assert r.challenger["pr_auc"] < r.champion["pr_auc"]
    assert not r.promoted and r.reason.startswith("pr_auc gain")


def test_expected_cost_uses_frozen_policy():
    week = _test_week()
    assert expected_cost(ScoreModel(_scores(0.9, 0.1)), week) == 0.0
    assert expected_cost(ScoreModel(_scores(0.5, 0.1)), week) == 20.0 * N_FRAUD
