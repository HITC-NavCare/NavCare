import pytest

from app.quality import cost_report


def v2(cost):
    return {"engine": "v2", "model_cost_usd": cost}


def test_pass_when_every_cost_is_known_and_within_limit():
    result = cost_report.criterion_6([v2(0.02), v2(0.03), {"engine": "v1"}])

    assert result["requests"] == 2  # v1 is not part of criterion 6
    assert result["known_average_usd"] == pytest.approx(0.025)
    assert result["verdict"] == "PASS"


def test_fallbacks_count_as_v2():
    fallback = {"engine": "v1_fallback", "model_cost_usd": 0.01}

    result = cost_report.criterion_6([v2(0.03), fallback])

    assert result["requests"] == 2
    assert result["known_average_usd"] == pytest.approx(0.02)


def test_rollback_when_known_average_is_over_the_limit():
    assert cost_report.criterion_6([v2(0.06), v2(0.05)])["verdict"] == "ROLLBACK"


def test_exactly_at_the_limit_passes():
    assert cost_report.criterion_6([v2(0.05)])["verdict"] == "PASS"  # threshold is <= $0.05


def test_hold_when_any_cost_is_unknown():
    unknown = {"engine": "v2", "status": 503, "model_cost_unknown": "no model usage recorded"}

    result = cost_report.criterion_6([v2(0.02), unknown])

    assert result["unknown"] == 1
    assert result["known_average_usd"] == pytest.approx(0.02)  # unknown is not counted as $0
    assert result["verdict"] == "HOLD"


def test_no_v2_requests():
    assert cost_report.criterion_6([{"engine": "v1"}])["verdict"] == "NO DATA"

def test_by_engine_costs_and_latency_shares():
    docs = [
        {"engine": "v1", "estimated_cost_usd": 0.15, "latency_ms": 1_000},
        {"engine": "v1", "estimated_cost_usd": 0.15, "latency_ms": 1_000},
        {"engine": "v2", "estimated_cost_usd": 0.17, "latency_ms": 16_000},
        {"engine": "v2", "latency_ms": 2_000},  # cost unknown: no estimated_cost_usd
        {"engine": "v1_fallback", "estimated_cost_usd": 0.16, "latency_ms": 60_000},
    ]

    result = cost_report.by_engine(docs)

    # v1: two requests at $0.15 each.
    assert result["v1"]["requests"] == 2
    assert result["v1"]["known_total_usd"] == pytest.approx(0.30)
    assert result["v1"]["known_average_usd"] == pytest.approx(0.15)
    # v2: the unknown one is counted, not treated as $0.
    assert result["v2"]["requests"] == 2
    assert result["v2"]["unknown"] == 1
    assert result["v2"]["known_average_usd"] == pytest.approx(0.17)
    assert result["v1_fallback"]["known_total_usd"] == pytest.approx(0.16)
    # Latency shares out of 80,000 ms in total, for splitting Cloud Run cost.
    assert result["v1"]["latency_share"] == pytest.approx(2_000 / 80_000)
    assert result["v2"]["latency_share"] == pytest.approx(18_000 / 80_000)
    assert result["v1_fallback"]["latency_share"] == pytest.approx(60_000 / 80_000)


def test_by_engine_shares_add_up_to_one():
    docs = [
        {"engine": "v1", "estimated_cost_usd": 0.15, "latency_ms": 500},
        {"engine": "v2", "estimated_cost_usd": 0.20, "latency_ms": 9_500},
    ]

    result = cost_report.by_engine(docs)

    assert sum(row["latency_share"] for row in result.values()) == pytest.approx(1.0)


def test_by_engine_with_no_requests():
    result = cost_report.by_engine([])

    for engine in ("v1", "v2", "v1_fallback"):
        assert result[engine]["requests"] == 0
        assert result[engine]["known_average_usd"] is None
        assert result[engine]["latency_share"] is None


def test_by_engine_missing_latency_counts_as_zero():
    docs = [
        {"engine": "v1", "estimated_cost_usd": 0.15, "latency_ms": None},  # e.g. an early 500
        {"engine": "v2", "estimated_cost_usd": 0.20, "latency_ms": 4_000},
    ]

    result = cost_report.by_engine(docs)

    assert result["v1"]["latency_share"] == 0
    assert result["v2"]["latency_share"] == pytest.approx(1.0)