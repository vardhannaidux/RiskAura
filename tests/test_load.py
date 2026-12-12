from pathlib import Path

from load.run_load import to_markdown


def test_locustfile_defines_both_paths():
    src = Path("load/locustfile.py").read_text(encoding="utf-8")
    assert '"/v1/score"' in src and '"/v1/transactions"' in src and "constant_throughput" in src


def test_markdown_table():
    md = to_markdown([{"target_rps": 100, "users": 20, "endpoint": "POST /v1/score", "requests": 3000,
                       "failures": 3, "rps": 49.8, "p50_ms": 12, "p95_ms": 30, "p99_ms": 55, "avg_ms": 14}])
    assert "| 100 | POST /v1/score | 49.8 | 12 | 30 | 55 | 0.1% |" in md
