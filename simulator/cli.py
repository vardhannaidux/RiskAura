"""Command line: python -m simulator.cli {generate,replay,attack,scenarios}"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .config import SimConfig
from .engine import Simulator
from .scenarios import SCENARIOS


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="simulator", description="Risk Aura UPI simulator")
    sub = p.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="generate N days of labelled transactions to Parquet")
    g.add_argument("--users", type=int, default=50_000)
    g.add_argument("--days", type=int, default=56)
    g.add_argument("--seed", type=int, default=42)
    g.add_argument("--out", default="data/simulated")
    g.add_argument("--drift-start-day", type=int, default=None,
                   help="enable the concept-drift injector from this day index")
    g.add_argument("--drift-rate", type=float, default=None,
                   help="fraction of full fraud drift gained per day (e.g. 0.1 = fully drifted after 10 days)")

    g.add_argument("--camouflage", type=float, default=0.0,
                   help="0-1: fraud mimics victims' amount/hour/channel and spreads hops out (harder fraud)")

    r = sub.add_parser("replay", help="stream saved days into Kafka")
    r.add_argument("--in", dest="inp", default="data/simulated/transactions")
    r.add_argument("--bootstrap", default="localhost:9092")
    r.add_argument("--speed", type=float, default=10.0, help="1-50x real time; 0 = as fast as possible")
    r.add_argument("--max-events", type=int, default=None)
    r.add_argument("--include-labels", action="store_true", help="keep ground-truth columns (testing only)")

    a = sub.add_parser("attack", help="generate one scenario on demand and print/save it")
    a.add_argument("scenario", choices=sorted(SCENARIOS))
    a.add_argument("--count", type=int, default=1)
    a.add_argument("--users", type=int, default=50_000)
    a.add_argument("--out", default=None, help="optional Parquet path")

    sub.add_parser("scenarios", help="list fraud scenarios")

    args = p.parse_args(argv)

    if args.cmd == "generate":
        cfg = SimConfig(n_users=args.users, days=args.days, seed=args.seed,
                        drift_start_day=args.drift_start_day, drift_rate=args.drift_rate,
                        camouflage=args.camouflage)
        print(f"Generating {cfg.days} days for {cfg.n_users} users, {cfg.merchants} merchants, "
              f"{cfg.mules} mules -> {args.out}")
        stats = Simulator(cfg).write(args.out)
        Path(args.out, "stats.json").write_text(json.dumps(stats, indent=2))
        print(json.dumps(stats, indent=2))

    elif args.cmd == "replay":
        from .replay import replay
        paths = sorted(Path(args.inp).glob("*.parquet"))
        if not paths:
            raise SystemExit(f"no parquet files in {args.inp}")
        n = replay(paths, args.bootstrap, args.speed, args.include_labels, args.max_events)
        print(f"sent {n} events")

    elif args.cmd == "attack":
        sim = Simulator(SimConfig(n_users=args.users, days=1))
        df = sim.inject(args.scenario, count=args.count)
        if args.out:
            df.to_parquet(args.out, index=False)
        print(df[["event_time", "payer_id", "payee_id", "amount", "txn_type", "device_id", "city"]]
              .to_string(max_rows=40))
        print(f"\n{len(df)} transactions ({int(df['label_is_fraud'].sum())} fraud)")

    elif args.cmd == "scenarios":
        for name in SCENARIOS:
            print(name)


if __name__ == "__main__":
    main()
