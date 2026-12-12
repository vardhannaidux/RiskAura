from pathlib import Path

import yaml

WF = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml"


def load():
    return yaml.safe_load(WF.read_text())


def test_jobs_and_steps():
    wf = load()
    jobs = wf["jobs"]
    assert {"lint-test", "docker-build", "dashboard"} <= set(jobs)
    runs = " ".join(s.get("run", "") for s in jobs["lint-test"]["steps"])
    assert "ruff check ." in runs and "pytest" in runs


def test_docker_matrix_covers_all_services_and_does_not_push():
    job = load()["jobs"]["docker-build"]
    assert set(job["strategy"]["matrix"]["service"]) == {"gateway", "feature", "scoring", "case", "realtime"}
    build = next(s for s in job["steps"] if "build-push-action" in s.get("uses", ""))
    assert build["with"]["push"] is False


def test_least_privilege_and_no_secrets():
    wf = load()
    assert wf["permissions"] == {"contents": "read"}
    assert "secrets." not in WF.read_text()


def test_dockerfile_exists_for_build():
    assert (WF.parents[2] / "infra" / "docker" / "service.Dockerfile").exists()
