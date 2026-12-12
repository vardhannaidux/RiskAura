# Scaling for a 5x traffic spike (T58)

## What scales and on what

| Deployment | Signal | Min / max | Manifest |
|---|---|---|---|
| `scoring` | CPU 60% (HPA) | 2 / 12 | `infra/k8s/hpa.yaml` |
| `feature` | CPU 60% (HPA) | 2 / 12 | `infra/k8s/hpa.yaml` |
| `scoring`, `feature` | Kafka consumer lag (2000 records per replica) plus CPU 60% (KEDA, optional) | 2 / 12 | `infra/k8s/optional/keda.yaml` |

Scoring is CPU-bound and latency-critical, so CPU is the right signal. Feature is I/O-bound on Redis, so
CPU alone under-reports load when Redis is slow. Consumer lag is the better signal for it, which is why the
KEDA manifest exists. Both are optional in the sense that the default install uses only the HPA.

Scale-up is fast: no stabilisation window, and each 30 s period may add 4 pods or double the count,
whichever is larger. Scale-down waits 5 minutes and removes one pod per minute, so a spike that
returns to base does not flap.

## Limits

* **Partitions cap feature replicas.** Each replica of a consumer group owns some partitions of `txn.raw`.
  Replicas above the partition count sit idle, so `maxReplicas: 12` needs at least 12 partitions on
  `txn.raw`, and `txn.features` needs at least as many for scoring.
* **Redis and Postgres do not scale with the HPA.** Feature replicas share one Redis, and every replica
  writes to the Postgres `feature_history`. Under a 5x spike check Redis CPU and connections before the
  feature pods. The Redis outage path (T57) keeps features correct but adds Postgres load.
* **Metrics need metrics-server** for the HPA, and **KEDA** for the optional manifest. Neither is installed
  by `kubectl apply -k infra/k8s`.

## Demo on kind

1. Create the cluster and deploy as in `infra/k8s/README.md`, including metrics-server.
2. Watch the autoscalers in one terminal:
   `kubectl -n riskaura get hpa -w`
3. Find the replica counts in another:
   `kubectl -n riskaura get deploy scoring feature -w`
4. Start the spike against the gateway (port-forward it if needed). The analyst token comes from
   `services.common.auth.create_token`, signed with the `JWT_SECRET` in the cluster:

   ```bash
   kubectl -n riskaura port-forward svc/gateway 8000:8000 &
   LOAD_TOKEN=$(python -c "from services.common.auth import create_token; print(create_token('loadtest', 'analyst'))") \
     locust -f load/spike.py --headless --host http://localhost:8000 --only-summary
   ```

   `load/spike.py` runs 4 minutes at 20 users, 2 minutes at 100 users (5x), then 4 minutes at 20 again.
   Tune the numbers with `SPIKE_BASE_USERS`, `SPIKE_MULTIPLIER`, `SPIKE_STEADY_S`, `SPIKE_SPIKE_S` and
   `SPIKE_COOLDOWN_S`.
5. Expected: during the spike the HPA raises `scoring` and `feature` from 2 towards 8-10 replicas within
   a few minutes, p99 latency rises and then falls back, and after the spike the replicas drop back to 2
   after the 5-minute stabilisation window.

For the lag-based variant, remove the HPAs, apply `infra/k8s/optional/keda.yaml` and repeat the demo.
`kubectl -n riskaura get scaledobject -w` shows the trigger values.

## Checking the manifests

`tests/test_scaling.py` parses every manifest, checks that each autoscaler and ScaledObject targets a
Deployment that exists, and checks the Kafka topics and consumer groups against `services/common/events.py`
and the feature and scoring services. It does not run a cluster.
