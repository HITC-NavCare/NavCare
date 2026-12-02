"""Counts billed usage during one API request (Routes elements), for the cost estimate.

The endpoint calls start_request(); code that calls a billed API adds to the meter.
Outside a request (scripts, tests) there is no meter and nothing is counted.
"""

import contextvars

_meter = contextvars.ContextVar("cost_meter", default=None)


def start_request():
    """A fresh meter for the current request. Returns it, so the caller can read it later."""
    meter = {"route_requests": 0, "route_elements": 0}
    _meter.set(meter)
    return meter


def add_route_elements(count):
    """One Routes matrix request with `count` billed elements."""
    meter = _meter.get()
    if meter is not None:
        meter["route_requests"] += 1
        meter["route_elements"] += count