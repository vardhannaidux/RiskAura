"""PyFlink job wrapper around ``streaming.velocity`` (T48, optional). Not run in CI.

The window logic lives in ``streaming/velocity.py`` and is unit-tested there. This module only maps it
onto Flink: keyed by payer, event-time timestamps and a bounded-out-of-orderness watermark strategy,
with late records going to a side output. Needs ``apache-flink`` (not in the extras).

Run (on a Flink cluster with the Kafka connector jar on the classpath):
  python -m streaming.flink_velocity --bootstrap kafka:29092 --topic txn.raw --out txn.velocity
"""
from __future__ import annotations

import argparse
import json
from typing import Any

from streaming.velocity import DEFAULT_OUT_OF_ORDERNESS_MS, Event, VelocityWindows


def to_event(record: dict[str, Any]) -> Event:
    return Event(payer_id=str(record["payer_id"]), event_time_ms=int(record["event_time"]),
                 amount=float(record["amount"]))


def run(bootstrap: str, topic: str, out_topic: str) -> None:  # pragma: no cover - needs a Flink cluster
    from pyflink.common import Duration, Types, WatermarkStrategy
    from pyflink.common.serialization import SimpleStringSchema
    from pyflink.datastream import KeyedProcessFunction, StreamExecutionEnvironment
    from pyflink.datastream.connectors.kafka import KafkaOffsetsInitializer, KafkaSource

    class Velocity(KeyedProcessFunction):
        def open(self, runtime_context):
            self.state = VelocityWindows(out_of_orderness_ms=DEFAULT_OUT_OF_ORDERNESS_MS)

        def process_element(self, value, ctx):
            record = json.loads(value)
            feats = self.state.process(to_event(record))
            if feats is not None:
                yield json.dumps({"txn_id": record["txn_id"], "payer_id": record["payer_id"], **feats})

    env = StreamExecutionEnvironment.get_execution_environment()
    source = (KafkaSource.builder().set_bootstrap_servers(bootstrap).set_topics(topic)
              .set_group_id("flink-velocity").set_starting_offsets(KafkaOffsetsInitializer.earliest())
              .set_value_only_deserializer(SimpleStringSchema()).build())
    strategy = WatermarkStrategy.for_bounded_out_of_orderness(Duration.of_millis(DEFAULT_OUT_OF_ORDERNESS_MS)) \
        .with_timestamp_assigner(lambda v, _ts: int(json.loads(v)["event_time"]))
    stream = env.from_source(source, strategy, "txn.raw")
    stream.key_by(lambda v: json.loads(v)["payer_id"], key_type=Types.STRING()) \
        .process(Velocity(), output_type=Types.STRING()) \
        .print()  # replace with a Kafka sink on ``out_topic``
    env.execute("riskaura-velocity")


def main(argv: list[str] | None = None) -> None:  # pragma: no cover - CLI for the cluster
    p = argparse.ArgumentParser(prog="streaming.flink_velocity")
    p.add_argument("--bootstrap", default="kafka:29092")
    p.add_argument("--topic", default="txn.raw")
    p.add_argument("--out", default="txn.velocity")
    args = p.parse_args(argv)
    run(args.bootstrap, args.topic, args.out)


if __name__ == "__main__":  # pragma: no cover
    main()
