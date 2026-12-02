"""Estimated cost of one request: Gemini model tokens (v2) and Google Routes elements (both).

- Model tokens and Routes elements only, not the total request cost (Cloud Run, Firestore,
  credits and free tiers are left out). Routes is priced at the list rate per element, so
  the monthly free elements are not subtracted: this is the marginal cost of a request.
- Cached-token counts are not recorded, so all input is priced at the full rate. This may
  overestimate input cost.
- Priced: gemini-3.8-flash, Vertex AI Standard PayGo, global endpoint, verified on
  VERTEX_PRICING_URL. Other models, locations and dates give unknown.
- Priced: Routes Compute Route Matrix (Pro, TRAFFIC_AWARE) per element, verified on
  ROUTES_PRICING_URL. Dates before ROUTES_PRICE_FIRST_SEEN give unknown.
- Missing, invalid or incomplete usage, or no price for the model, location and date, gives
  None, never 0. A recorded zero (no model call) gives 0.
- Incomplete: any model call that failed (it may still have been billed) or answered without
  token counts. Older records without these counts, or from before 2026-11-22, are unknown.
- `on` is the Cloud Billing day, which starts at midnight US Pacific Time. A date is taken as
  that day; an aware datetime is converted to it; a naive datetime is rejected as ambiguous.
"""

import math
from collections import defaultdict
from datetime import date, datetime
from zoneinfo import ZoneInfo

VERTEX_PRICING_URL = "https://cloud.google.com/vertex-ai/generative-ai/pricing"
TOKENS_PER_PRICE_UNIT = 1_000_000
CURRENCY = "USD"
# https://cloud.google.com/billing/docs/how-to/reports: billing days start at midnight Pacific.
# The pricing page does not say which time zone its Jan 1 change uses; the billing day is assumed.
BILLING_TIMEZONE = ZoneInfo("America/Los_Angeles")

ROUTES_PRICING_URL = "https://developers.google.com/maps/billing-and-pricing/pricing"
ELEMENTS_PER_ROUTES_PRICE_UNIT = 1_000
# Rows: sku, from, until (dates, None = open), usd_per_thousand_elements, source, checked_on.
# Compute Route Matrix with routingPreference TRAFFIC_AWARE is billed at the Pro rate. As for
# Gemini, a price starts on the day it was first seen on the page; earlier dates are unknown.
ROUTES_PRICE_FIRST_SEEN = date(2026, 11, 30)  # set to the day you verify the price
ROUTES_PRICE_CHECKED_ON = date(2026, 11, 30)
ROUTES_PRICES = (
    {"sku": "compute_route_matrix_pro",
     "from": ROUTES_PRICE_FIRST_SEEN, "until": None,
     "usd_per_thousand_elements": 10.0,
     "source": ROUTES_PRICING_URL, "checked_on": ROUTES_PRICE_CHECKED_ON},
)
ROUTES_SKU = "compute_route_matrix_pro"


# Rows: model, location, from, until (dates, None = open), input_per_million,
# output_per_million (output includes thinking tokens), source, checked_on.
# Standard PayGo, global. The page gives no start date for the introductory price, so it starts
# on the day it was first seen there; earlier dates are unknown.
PRICES_FIRST_SEEN = date(2026, 11, 22)
PRICES_CHECKED_ON = date(2026, 11, 24)
GEMINI_PRICES = (
    {"model": "gemini-3.8-flash", "location": "global",
     "from": PRICES_FIRST_SEEN, "until": date(2026, 12, 31),
     "input_per_million": 0.75, "output_per_million": 3.75,
     "source": VERTEX_PRICING_URL, "checked_on": PRICES_CHECKED_ON},
    {"model": "gemini-3.8-flash", "location": "global",
     "from": date(2027, 1, 1), "until": None,
     "input_per_million": 1.50, "output_per_million": 7.50,
     "source": VERTEX_PRICING_URL, "checked_on": PRICES_CHECKED_ON},
)

# Whole numbers in model_usage. calls_without_usage and failed_calls are calls whose usage
# was not reported.
COUNT_FIELDS = ("model_calls", "calls_without_usage", "failed_calls", "prompt_tokens",
                "output_tokens")


def gemini_price(model, location, on, prices=GEMINI_PRICES):
    """The price row for a model and Vertex AI location on a date, or None if there is none."""
    on = _as_date(on)
    for price in prices:
        if (price["model"], price["location"]) != (model, location):
            continue
        if (price["from"] is None or price["from"] <= on) and (
            price["until"] is None or on <= price["until"]
        ):
            return price
    return None


def estimate_gemini_cost(model_usage, location, on, prices=GEMINI_PRICES):
    """Estimate one request's Gemini token cost from its model_usage.

    location is the Vertex AI location used (GEMINI_LOCATION; model_usage does not record it).
    on is the date of the request, since prices change over time.
    Returns {"estimated_usd": float or None, "unknown_reason": str or None, "price": row or None}.
    """
    on = _as_date(on)
    if model_usage is None:
        return _unknown("no model usage recorded")
    if not isinstance(model_usage, dict):
        return _unknown("model usage is not an object")

    model = model_usage.get("model")
    if not isinstance(model, str) or not model:
        return _unknown("model missing")
    counts = {}
    for field in COUNT_FIELDS:
        value = model_usage.get(field)
        if value is None:
            return _unknown(f"{field} missing")
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return _unknown(f"{field} is not a whole number: {value!r}")
        counts[field] = value
    unaccounted = counts["calls_without_usage"] + counts["failed_calls"]
    if unaccounted:
        return _unknown(f"{unaccounted} of {counts['model_calls']} model calls have unknown usage "
                        f"({counts['failed_calls']} failed, {counts['calls_without_usage']} "
                        "without token counts)")
    if counts["model_calls"] and not (counts["prompt_tokens"] or counts["output_tokens"]):
        return _unknown(f"{counts['model_calls']} model calls but no tokens recorded")

    price = gemini_price(model, location, on, prices)
    if price is None:
        return _unknown(f"no known price for model {model!r} in {location!r} on {on.isoformat()}")

    usd = (counts["prompt_tokens"] * price["input_per_million"]
           + counts["output_tokens"] * price["output_per_million"]) / TOKENS_PER_PRICE_UNIT
    return {"estimated_usd": usd, "unknown_reason": None, "price": price}


def summarize(estimates):
    """Total and average over the known estimates only, with the count of unknown ones.

    Both are None when no estimate is known. A non-zero unknown count means the total is partial.
    """
    known = [e["estimated_usd"] for e in estimates if e["estimated_usd"] is not None]
    total = math.fsum(known) if known else None
    return {
        "requests": len(estimates),
        "known": len(known),
        "unknown": len(estimates) - len(known),
        "known_total_usd": total,
        "known_average_usd": total / len(known) if known else None,
    }


def price_table_problems(prices=GEMINI_PRICES):
    """Rows that end before they start, and overlapping rows for the same model and location.

    from/until None means open-ended (from the start, or for good). An empty list means valid.
    """
    problems = []
    groups = defaultdict(list)
    for row in prices:
        if row["from"] and row["until"] and row["until"] < row["from"]:
            problems.append(f"{row['model']} in {row['location']}: ends {row['until']} "
                            f"before it starts {row['from']}")
        groups[(row["model"], row["location"])].append(row)
    for (model, location), rows in groups.items():
        rows.sort(key=lambda row: row["from"] or date.min)
        for earlier, later in zip(rows, rows[1:]):
            open_ended = earlier["until"] is None or later["from"] is None
            if open_ended or earlier["until"] >= later["from"]:
                problems.append(f"{model} in {location}: the rows from {earlier['from']} and "
                                f"{later['from']} overlap")
    return problems


def _as_date(on):
    """The Cloud Billing day for `on` (see the module docstring)."""
    if isinstance(on, datetime):  # also a date, but cannot be compared with one
        if on.tzinfo is None or on.utcoffset() is None:
            raise TypeError("on is a datetime without a timezone; pass an aware one or a date")
        return on.astimezone(BILLING_TIMEZONE).date()
    if isinstance(on, date):
        return on
    raise TypeError(f"on must be a date or an aware datetime, not {type(on).__name__}")


def _unknown(reason):
    return {"estimated_usd": None, "unknown_reason": reason, "price": None}


def routes_price(sku, on, prices=ROUTES_PRICES):
    """The price row for a Routes SKU on a date, or None if there is none."""
    on = _as_date(on)
    for price in prices:
        if price["sku"] != sku:
            continue
        if (price["from"] is None or price["from"] <= on) and (
            price["until"] is None or on <= price["until"]
        ):
            return price
    return None


def estimate_routes_cost(elements, on, sku=ROUTES_SKU, prices=ROUTES_PRICES):
    """Estimate one request's Routes cost from the billed elements it used.

    Returns {"estimated_usd": float or None, "unknown_reason": str or None, "price": row or None}.
    Zero elements (no Routes call, or every drive time from the cache) gives 0.
    """
    on = _as_date(on)
    if isinstance(elements, bool) or not isinstance(elements, int) or elements < 0:
        return _unknown(f"route elements is not a whole number: {elements!r}")
    if elements == 0:
        return {"estimated_usd": 0.0, "unknown_reason": None, "price": None}
    price = routes_price(sku, on, prices)
    if price is None:
        return _unknown(f"no known price for {sku!r} on {on.isoformat()}")
    usd = elements * price["usd_per_thousand_elements"] / ELEMENTS_PER_ROUTES_PRICE_UNIT
    return {"estimated_usd": usd, "unknown_reason": None, "price": price}