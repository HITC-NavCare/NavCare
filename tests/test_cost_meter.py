from app import cost_meter
from app.services import nearest_hospital_getter
from app import cost_estimates
from datetime import date

import pytest

@pytest.fixture(autouse=True)
def no_meter():
    """Each test starts outside a request, and leaves no meter behind."""
    token = cost_meter._meter.set(None)
    yield
    cost_meter._meter.reset(token)


class FakeResponse:
    def __init__(self, elements):
        self._elements = elements

    def raise_for_status(self):
        pass

    def json(self):
        return self._elements


def fake_post(destination_count):
    elements = [
        {"destinationIndex": i, "condition": "ROUTE_EXISTS", "duration": "600s",
         "distanceMeters": 5000}
        for i in range(destination_count)
    ]
    return lambda *args, **kwargs: FakeResponse(elements)


def test_counts_elements_across_calls_in_one_request(monkeypatch):
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "test-key")
    meter = cost_meter.start_request()

    monkeypatch.setattr(nearest_hospital_getter.requests, "post", fake_post(15))
    nearest_hospital_getter.get_drive_times(45.5, -73.6, [(45.5, -73.6)] * 15)
    monkeypatch.setattr(nearest_hospital_getter.requests, "post", fake_post(5))
    nearest_hospital_getter.get_drive_times(45.5, -73.6, [(45.5, -73.6)] * 5)

    assert meter == {"route_requests": 2, "route_elements": 20}  # v2 searching twice


def test_a_new_request_starts_from_zero():
    cost_meter.start_request()
    cost_meter.add_route_elements(15)

    assert cost_meter.start_request() == {"route_requests": 0, "route_elements": 0}


def test_no_meter_outside_a_request_counts_nothing():
    cost_meter.add_route_elements(15)  # e.g. a script calling get_drive_times: must not fail

def test_routes_cost_for_a_full_matrix():
    result = cost_estimates.estimate_routes_cost(15, cost_estimates.ROUTES_PRICE_FIRST_SEEN)

    assert result["estimated_usd"] == pytest.approx(0.15)  # 15 × $10 / 1000
    assert result["price"]["sku"] == "compute_route_matrix_pro"


def test_zero_elements_cost_zero_even_without_a_price():
    result = cost_estimates.estimate_routes_cost(0, date(2020, 1, 1))

    assert result["estimated_usd"] == 0.0


def test_before_the_price_was_first_seen_is_unknown():
    result = cost_estimates.estimate_routes_cost(15, date(2026, 1, 1))

    assert result["estimated_usd"] is None
    assert "no known price" in result["unknown_reason"]


def test_invalid_element_count_is_unknown():
    assert cost_estimates.estimate_routes_cost(-1, date(2026, 12, 1))["estimated_usd"] is None
    assert cost_estimates.estimate_routes_cost(True, date(2026, 12, 1))["estimated_usd"] is None