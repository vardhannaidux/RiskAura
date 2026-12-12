from pathlib import Path

import pytest
import yaml

K8S = Path(__file__).resolve().parents[1] / "infra" / "k8s"
FILES = sorted(K8S.glob("*.yaml"))


def docs():
    out = []
    for f in FILES:
        if f.name == "kind-config.yaml":
            continue
        out += [(f.name, d) for d in yaml.safe_load_all(f.read_text()) if d]
    return out


def test_all_manifests_parse_and_have_kind():
    assert FILES
    for name, d in docs():
        if name != "kustomization.yaml":
            assert d.get("kind") and d["metadata"]["name"], name


def test_kustomization_lists_existing_files():
    k = yaml.safe_load((K8S / "kustomization.yaml").read_text())
    for r in k["resources"]:
        assert (K8S / r).exists(), r


def test_five_services_and_scoring_hpa():
    deploys = {d["metadata"]["name"] for _, d in docs() if d["kind"] == "Deployment"}
    assert {"gateway", "feature", "scoring", "case", "realtime"} <= deploys
    hpa = next(d for _, d in docs() if d["kind"] == "HorizontalPodAutoscaler")
    assert hpa["spec"]["scaleTargetRef"]["name"] == "scoring" and hpa["spec"]["minReplicas"] >= 2


@pytest.mark.parametrize("kind", ["Deployment", "StatefulSet"])
def test_workloads_have_resources_and_namespace(kind):
    for _, d in docs():
        if d["kind"] == kind:
            assert d["metadata"]["namespace"] == "riskaura"
            for c in d["spec"]["template"]["spec"]["containers"]:
                assert "requests" in c["resources"], d["metadata"]["name"]


def test_no_secret_values_committed():
    text = "".join(f.read_text() for f in FILES)
    assert "kind: Secret" not in text
    assert "JWT_SECRET" in text and "secretKeyRef" in text
