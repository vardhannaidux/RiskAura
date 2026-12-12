"""Runs the simulator day by day and writes Parquet output."""
from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from .agents import Population
from .camouflage import apply_camouflage
from .config import SimConfig
from .drift import apply_fraud_drift
from .normal import COLUMNS, normal_day
from .scenarios import SCENARIOS, ScenarioContext


class Simulator:
    def __init__(self, cfg: SimConfig):
        self.cfg = cfg
        self.rng = np.random.default_rng(cfg.seed)
        self.pop = Population.build(cfg, self.rng)
        self.extra_accounts: list[dict] = []

    def inject(self, scenario: str, day_idx: int = 0, count: int = 1) -> pd.DataFrame:
        """Run one named scenario on demand (used by the attack-control API)."""
        if scenario not in SCENARIOS:
            raise KeyError(f"unknown scenario {scenario!r}; choose from {sorted(SCENARIOS)}")
        d = self.cfg.start + timedelta(days=day_idx)
        strength = self.cfg.drift(day_idx)
        ctx = ScenarioContext(self.pop, d, self.rng, drift=strength)
        for _ in range(count):
            SCENARIOS[scenario](ctx)
        self.extra_accounts.extend(ctx.new_accounts)
        rows = pd.DataFrame(ctx.rows, columns=COLUMNS)
        rows = apply_fraud_drift(rows, strength, self.rng, self.pop.mules)
        rows = apply_camouflage(rows, self.cfg.camouflage, self.rng, self.pop.users, self.pop.mules)
        return rows.sort_values("event_time", ignore_index=True)

    def day(self, day_idx: int) -> pd.DataFrame:
        d = self.cfg.start + timedelta(days=day_idx)
        legit = normal_day(self.pop, d, self.rng)
        ctx = ScenarioContext(self.pop, d, self.rng, drift=self.cfg.drift(day_idx))
        for name, rate in self.cfg.scenario_rates.items():
            for _ in range(self.rng.poisson(rate * self.cfg.scale())):
                SCENARIOS[name](ctx)
        self.extra_accounts.extend(ctx.new_accounts)
        fraud = apply_fraud_drift(pd.DataFrame(ctx.rows, columns=COLUMNS), self.cfg.drift(day_idx),
                                  self.rng, self.pop.mules)
        fraud = apply_camouflage(fraud, self.cfg.camouflage, self.rng, self.pop.users, self.pop.mules)
        out = pd.concat([legit, fraud], ignore_index=True) if len(fraud) else legit
        out["event_time"] = pd.to_datetime(out["event_time"]).dt.floor("ms")
        out["label_is_fraud"] = out["label_is_fraud"].astype(bool)
        out["sim_changed_recently"] = out["sim_changed_recently"].astype(bool)
        out["pin_attempts"] = out["pin_attempts"].astype("int32")
        return out.sort_values("event_time", kind="stable", ignore_index=True)

    def run(self) -> Iterator[tuple[int, pd.DataFrame]]:
        for i in range(self.cfg.days):
            yield i, self.day(i)

    def accounts(self) -> pd.DataFrame:
        acc = self.pop.accounts_table()
        acc["fraud_role"] = np.where(acc["is_mule"], "mule", "none")
        if self.extra_accounts:
            acc = pd.concat([acc, pd.DataFrame(self.extra_accounts)], ignore_index=True)
        return acc

    def write(self, out_dir: str | Path, progress: bool = True) -> dict:
        out = Path(out_dir)
        (out / "transactions").mkdir(parents=True, exist_ok=True)
        stats = {"days": 0, "txns": 0, "fraud": 0, "by_scenario": {}}
        for i, df in self.run():
            d = self.cfg.start + timedelta(days=i)
            df.to_parquet(out / "transactions" / f"day={d:%Y-%m-%d}.parquet", index=False)
            n_f = int(df["label_is_fraud"].sum())
            stats["days"] += 1
            stats["txns"] += len(df)
            stats["fraud"] += n_f
            for k, v in df.loc[df["label_is_fraud"], "label_scenario"].value_counts().items():
                stats["by_scenario"][k] = stats["by_scenario"].get(k, 0) + int(v)
            if progress:
                print(f"  {d}  txns={len(df):>7}  fraud={n_f:>4}  ({n_f / max(1, len(df)):.3%})", flush=True)
        self.accounts().to_parquet(out / "accounts.parquet", index=False)
        self.pop.users.to_parquet(out / "users.parquet", index=False)
        stats["fraud_rate"] = stats["fraud"] / max(1, stats["txns"])
        return stats
