import pandas as pd
import pytest

from ml.graph import (
    account_features,
    build_graph,
    distance_to_known,
    evaluate_mule_precision,
    louvain,
    mule_score,
    precision_at_k,
)
from simulator import SimConfig, Simulator


def mk(rows):
    return pd.DataFrame(rows, columns=["event_time", "payer_id", "payee_id", "amount", "device_id"]).assign(
        event_time=lambda d: pd.to_datetime(d["event_time"]))


@pytest.fixture
def toy():
    rows = []
    for i in range(6):   # fan-in to M1, M1 forwards almost everything to M2
        rows.append(("2026-09-01 10:00", f"U{i}", "M1", 1000.0, f"D{i}"))
    rows.append(("2026-09-01 10:05", "M1", "M2", 5800.0, "DM"))
    rows += [("2026-09-01 11:00", "A", "B", 50.0, "DA"), ("2026-09-01 11:01", "B", "A", 40.0, "DB")]
    rows.append(("2026-09-05 11:00", "Z", "M1", 10.0, "DZ"))
    return mk(rows)


def test_window_and_graph(toy):
    g = build_graph(toy, end=pd.Timestamp("2026-09-02"))
    assert "Z" not in g and g["M1"]["M2"]["weight"] == 5800.0
    assert g.nodes["dev:DA"]["kind"] == "device"


def test_features(toy):
    g = build_graph(toy)
    f = account_features(g, known_mules={"M2"})
    assert f.loc["M1", "in_degree"] == 7 and f.loc["M1", "out_degree"] == 1
    assert f.loc["M1", "flow_through"] == pytest.approx(5800 / 6010)
    assert f.loc["M2", "dist_to_known_mule"] == 0.0 and f.loc["M1", "dist_to_known_mule"] == 1.0 and f.loc["U0", "dist_to_known_mule"] == 2.0
    assert f.loc["A", "dist_to_known_mule"] == 99.0
    assert not any(str(i).startswith("dev:") for i in f.index)
    assert mule_score(f).idxmax() in {"M1", "M2"}


def test_distance_and_louvain(toy):
    g = build_graph(toy)
    assert distance_to_known(g, {"M2"})["U3"] == 2
    comms = louvain(g)
    assert any({"A", "B"} <= c for c in comms)
    assert not any({"A", "M1"} <= c for c in comms)


def test_precision_at_k():
    s = pd.Series({"a": 0.9, "b": 0.8, "c": 0.1, "d": 0.7})
    m = pd.Series({"a": True, "b": False, "c": True, "d": True})
    assert precision_at_k(s, m, 2) == 0.5
    assert precision_at_k(s, m, 2, exclude={"b"}) == 1.0


def test_mule_precision_beats_base_rate_on_simulator():
    sim = Simulator(SimConfig(n_users=3_000, days=4, seed=2,
                              scenario_rates={"mule_ring_layering": 60.0, "cash_out_fan_out": 40.0}))
    txns = pd.concat([d for _, d in sim.run()], ignore_index=True)
    res = evaluate_mule_precision(txns, sim.accounts(), k=20)
    assert 0 <= res["precision_at_k"] <= 1
    assert res["precision_at_k"] >= res["base_rate"]
