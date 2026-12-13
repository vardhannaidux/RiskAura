#!/bin/bash
# Prepare ephemeral state in /tmp, then hand over to supervisord (which runs every process).
set -euo pipefail
mkdir -p /tmp/kafka-logs /tmp/redis /tmp/nginx /tmp/log

# Secrets come from the Space settings; refuse to start a public demo with the dev defaults.
: "${JWT_SECRET:?set JWT_SECRET as a Space secret}"
: "${RISKAURA_DEV_PASSWORD:?set RISKAURA_DEV_PASSWORD as a Space secret}"
export POSTGRES_PASSWORD="${POSTGRES_PASSWORD:-$(head -c 24 /dev/urandom | base64 | tr -dc A-Za-z0-9)}"

# Postgres: fresh cluster on every start, schema from db/init
if [ ! -s /tmp/pg/PG_VERSION ]; then
  echo "$POSTGRES_PASSWORD" > /tmp/pgpass
  initdb -D /tmp/pg -U riskaura --pwfile=/tmp/pgpass -A scram-sha-256 >/tmp/log/initdb.log
  rm -f /tmp/pgpass
  pg_ctl -D /tmp/pg -o "-k /tmp -c listen_addresses=localhost" -w start >/tmp/log/pg-init.log
  PGPASSWORD="$POSTGRES_PASSWORD" createdb -h localhost -U riskaura riskaura
  for f in /app/db/init/*.sql; do PGPASSWORD="$POSTGRES_PASSWORD" psql -q -h localhost -U riskaura -d riskaura -f "$f"; done
  pg_ctl -D /tmp/pg -w stop >/dev/null
fi

# Kafka (KRaft, single node)
cat > /tmp/kafka.properties <<KCONF
process.roles=broker,controller
node.id=1
controller.quorum.voters=1@localhost:9093
listeners=PLAINTEXT://localhost:9092,CONTROLLER://localhost:9093
advertised.listeners=PLAINTEXT://localhost:9092
controller.listener.names=CONTROLLER
listener.security.protocol.map=PLAINTEXT:PLAINTEXT,CONTROLLER:PLAINTEXT
log.dirs=/tmp/kafka-logs
num.partitions=3
offsets.topic.replication.factor=1
transaction.state.log.replication.factor=1
transaction.state.log.min.isr=1
auto.create.topics.enable=false
log.retention.hours=24
KCONF
if [ ! -f /tmp/kafka-logs/meta.properties ]; then
  "$KAFKA_HOME/bin/kafka-storage.sh" format -t "$("$KAFKA_HOME/bin/kafka-storage.sh" random-uuid)" \
    -c /tmp/kafka.properties >/tmp/log/kafka-format.log
fi

export POSTGRES_PASSWORD
exec supervisord -c /app/deploy/supervisord.conf
