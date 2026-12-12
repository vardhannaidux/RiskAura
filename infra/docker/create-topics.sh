#!/bin/bash
# Creates Risk Aura Kafka topics. Keyed by payer_id so one user's events stay ordered.
set -euo pipefail
BS=kafka:29092
K=/opt/kafka/bin/kafka-topics.sh

create() {
  "$K" --bootstrap-server "$BS" --create --if-not-exists --topic "$1" \
       --partitions "$2" --replication-factor 1 --config retention.ms="$3"
}

DAY=86400000
create txn.raw        6 $((7*DAY))
create txn.enriched   6 $((7*DAY))
create txn.features   6 $((7*DAY))
create txn.decision   6 $((30*DAY))
create alerts         3 $((30*DAY))
create labels         3 -1
create txn.dlq        1 $((30*DAY))
create sim.control    1 $((1*DAY))

"$K" --bootstrap-server "$BS" --list
