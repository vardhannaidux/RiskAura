from pathlib import Path

DOC = Path(__file__).resolve().parents[1] / "docs" / "threat-model.md"


def test_threat_model_covers_every_component():
    t = DOC.read_text()
    for part in ("Gateway", "Feature service", "Scoring", "Case service", "Realtime service",
                 "Attack-control API", "Kafka", "Infrastructure", "Top residual risks"):
        assert part in t, part
    for letter in ("Spoofing", "Tampering", "Repudiation", "Information disclosure", "Denial of service",
                   "Elevation of privilege"):
        assert letter in t, letter
