"""T58: autoscaling manifests parse and reference real deployments; the Locust spike shape is correct."""
import json
import subprocess
import sys
from pathlib import Path

import yaml

from load.shapes import users_at
from services.common.events import TOPIC_FEATURES, TOPIC_RAW
from services.common.models import Transaction

ROOT = Path(__file__).resolve().parents[1]
K8S = ROOT / "infra" / "k8s"


def _docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def _deployments() -> set[str]:
    out: set[str] = set()
    for f in [K8S / "services.yaml", K8S / "infra.yaml"]:
        out |= {d["metadata"]["name"] for d in _docs(f) if d["kind"] in ("Deployment", "StatefulSet")}
    return out


def test_hpa_manifest_parses_and_targets_existing_deployments():
    hpas = [d for d in _docs(K8S / "hpa.yaml") if d["kind"] == "HorizontalPodAutoscaler"]
    assert {h["metadata"]["name"] for h in hpas} == {"scoring", "feature"}
    deploys = _deployments()
    for h in hpas:
        target = h["spec"]["scaleTargetRef"]
        assert target["kind"] == "Deployment"
        assert target["name"] in deploys and target["name"] == h["metadata"]["name"]
        assert h["spec"]["minReplicas"] >= 2 and h["spec"]["maxReplicas"] >= 5 * h["spec"]["minReplicas"]
        cpu = [m for m in h["spec"]["metrics"] if m["type"] == "Resource" and m["resource"]["name"] == "cpu"]
        assert cpu and cpu[0]["resource"]["target"]["averageUtilization"] <= 70


def test_every_hpa_has_a_pdb_for_its_workload():
    pdbs = {d["spec"]["selector"]["matchLabels"]["app"] for d in _docs(K8S / "hpa.yaml")
            if d["kind"] == "PodDisruptionBudget"}
    assert {"scoring", "feature"} <= pdbs


def test_keda_optional_manifest_parses_and_matches_topics_and_groups():
    path = K8S / "optional" / "keda.yaml"
    objs = _docs(path)
    assert objs and all(o["kind"] == "ScaledObject" and o["apiVersion"] == "keda.sh/v1alpha1" for o in objs)
    deploys = _deployments()
    by_name = {o["metadata"]["name"]: o for o in objs}
    assert set(by_name) == {"feature", "scoring"}
    for name, o in by_name.items():
        assert o["spec"]["scaleTargetRef"]["name"] in deploys
        assert o["spec"]["minReplicaCount"] >= 2
        kafka = [t["metadata"] for t in o["spec"]["triggers"] if t["type"] == "kafka"]
        assert len(kafka) == 1
    assert by_name["feature"]["spec"]["triggers"][0]["metadata"]["topic"] == TOPIC_RAW
    assert by_name["feature"]["spec"]["triggers"][0]["metadata"]["consumerGroup"] == "feature-features"
    assert by_name["scoring"]["spec"]["triggers"][0]["metadata"]["topic"] == TOPIC_FEATURES
    assert by_name["scoring"]["spec"]["triggers"][0]["metadata"]["consumerGroup"] == "scoring"


def test_keda_manifest_is_not_applied_by_default():
    kustomization = yaml.safe_load((K8S / "kustomization.yaml").read_text())
    assert not any("optional" in r or "keda" in r for r in kustomization["resources"])


def test_spike_shape_is_steady_then_five_times_for_two_minutes_then_steady():
    assert users_at(0, base=20) == 20
    assert users_at(239, base=20, steady=240) == 20
    assert users_at(240, base=20, steady=240, spike=120) == 100
    assert users_at(359, base=20, steady=240, spike=120) == 100
    assert users_at(360, base=20, steady=240, spike=120, cooldown=240) == 20
    assert users_at(599, base=20, steady=240, spike=120, cooldown=240) == 20
    assert users_at(600, base=20, steady=240, spike=120, cooldown=240) is None


def test_spike_locust_file_defines_shape_and_user():
    # Run in a subprocess: importing locust monkey-patches threading for the whole process.
    code = (
        "import json, random, sys; sys.path.insert(0, '.');"
        "from load import spike;"
        "from locust import HttpUser, LoadTestShape;"
        "assert issubclass(spike.SpikeShape, LoadTestShape);"
        "assert issubclass(spike.GatewayUser, HttpUser);"
        "assert callable(spike.SpikeShape().tick);"
        "print(json.dumps(spike.make_txn(random.Random(1))))"
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True,
                         timeout=120, check=False)
    assert out.returncode == 0, out.stderr[-800:]
    # the generated payload passes the gateway's schema
    Transaction.model_validate(json.loads(out.stdout))
