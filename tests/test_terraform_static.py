import re
from pathlib import Path

TF = Path(__file__).resolve().parents[1] / "infra" / "terraform"
TEXT = "\n".join(p.read_text() for p in sorted(TF.glob("*.tf")))


def test_braces_balanced():
    for p in TF.glob("*.tf"):
        t = p.read_text()
        assert t.count("{") == t.count("}"), p.name
        assert t.count("[") == t.count("]"), p.name


def test_required_resources_present():
    for r in ("aws_instance", "aws_s3_bucket", "aws_db_instance", "aws_cloudwatch_metric_alarm"):
        assert f'resource "{r}"' in TEXT, r


def test_security_posture():
    assert "publicly_accessible         = false" in TEXT
    assert "manage_master_user_password = true" in TEXT
    assert 'http_tokens = "required"' in TEXT
    assert "block_public_acls       = true" in TEXT
    assert "storage_encrypted           = true" in TEXT
    # the only world-open CIDR allowed is egress; no ingress from 0.0.0.0/0
    for block in re.findall(r"ingress \{.*?\n  \}", TEXT, flags=re.DOTALL):
        assert "0.0.0.0/0" not in block


def test_no_hardcoded_secrets_or_account_ids():
    assert not re.search(r"(password|secret_key|access_key)\s*=\s*\"[^\"]+\"", TEXT, flags=re.IGNORECASE)
    assert not re.search(r"AKIA[0-9A-Z]{16}", TEXT)
    assert not re.search(r"\b\d{12}\b", TEXT)


def test_billing_alarm_uses_us_east_1_provider_and_allowed_cidr_has_no_default():
    assert 'alias  = "billing"' in TEXT and 'region = "us-east-1"' in TEXT
    var = re.search(r'variable "allowed_cidr" \{.*?\n\}', TEXT, flags=re.DOTALL).group(0)
    assert not re.search(r"^\s*default\s*=", var, flags=re.MULTILINE)
