"""Criterion 6 (docs/canary.md) from request_log: v2 model cost per request for one canary step.

Run from the repo root, with the step's start and end (Montréal time if no offset is given):
  python -m app.quality.cost_report --since 2026-12-01T14:00 --until 2026-12-01T14:10
  python -m app.quality.cost_report --hours 1

Model tokens only (app/cost_estimates.py). v1 makes no model call, so its model cost is 0;
Routes and other spend are criterion 7 (billing report).
"""

import argparse
from collections import Counter
from collections import defaultdict
import sys
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo



from app import cost_estimates

THRESHOLD_USD = 0.05  # criterion 6
WENT_TO_V2 = ("v2", "v1_fallback")  # docs/canary.md, "How requests are counted"
MONTREAL = ZoneInfo("America/Montreal")


def request_cost(doc):
    """One request's estimate, in the shape cost_estimates.summarize expects."""
    if doc.get("engine") == "v1":
        return {"estimated_usd": 0.0}  # no model call
    return {"estimated_usd": doc.get("model_cost_usd")}  # None when the estimate is unknown


def criterion_6(docs):
    """Summary of the requests that went to v2, with the criterion 6 verdict."""
    summary = cost_estimates.summarize(
        [request_cost(doc) for doc in docs if doc.get("engine") in WENT_TO_V2]
    )
    average = summary["known_average_usd"]
    if summary["requests"] == 0:
        verdict = "NO DATA"
    elif average is not None and average > THRESHOLD_USD:
        verdict = "ROLLBACK"  # known average already over the limit
    elif summary["unknown"]:
        verdict = "HOLD"  # a pass on part of the requests is not a pass
    else:
        verdict = "PASS"
    return {**summary, "verdict": verdict}


def v1_requests(docs):
    return sum(1 for doc in docs if doc.get("engine") == "v1")


def read_request_log(client, since, until):
    from google.cloud.firestore_v1.base_query import FieldFilter

    query = (
        client.collection("request_log")
        .where(filter=FieldFilter("timestamp", ">=", since))
        .where(filter=FieldFilter("timestamp", "<", until))
    )
    return [snapshot.to_dict() for snapshot in query.stream()]


def format_report(result, v1_count, since, until):
    def usd(value, digits):
        return "unknown" if value is None else f"${value:.{digits}f}"

    return "\n".join([
        f"Criterion 6, requests from {since.isoformat()} to {until.isoformat()}",
        f"  went to v2 (v2 + v1_fallback): {result['requests']}",
        f"  known cost: {result['known']}, unknown cost: {result['unknown']}",
        f"  known total: {usd(result['known_total_usd'], 4)}",
        f"  v2 cost/request (known average): {usd(result['known_average_usd'], 4)}"
        f" (limit ${THRESHOLD_USD:.2f})",
        f"  v1 requests: {v1_count}, model cost $0 (no model call)",
        f"  verdict: {result['verdict']}",
    ])


def parse_time(text):
    moment = datetime.fromisoformat(text)
    return moment if moment.tzinfo else moment.replace(tzinfo=MONTREAL)

def unknown_reasons(docs):
    """How often each model_cost_unknown reason appears among requests that went to v2."""
    return Counter(
        f"{doc.get('model_cost_unknown') or 'no reason recorded'} (status {doc.get('status')})"
        for doc in docs
        if doc.get("engine") in WENT_TO_V2 and doc.get("model_cost_usd") is None
    )


def by_engine(docs):
    """Per engine: estimated cost per request and total (model + Routes), and latency share."""
    groups = defaultdict(list)
    for doc in docs:
        groups[doc.get("engine")].append(doc)
    total_latency = sum(doc.get("latency_ms") or 0 for doc in docs)
    result = {}
    for engine in ("v1", "v2", "v1_fallback"):
        group = groups.get(engine, [])
        summary = cost_estimates.summarize(
            [{"estimated_usd": doc.get("estimated_cost_usd")} for doc in group]
        )
        latency = sum(doc.get("latency_ms") or 0 for doc in group)
        result[engine] = {**summary,
                          "latency_share": latency / total_latency if total_latency else None}
    return result


def main(argv=None, client=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    parser.add_argument("--since", type=parse_time, help="start of the step (ISO time)")
    parser.add_argument("--until", type=parse_time, help="end of the step (ISO time, default now)")
    parser.add_argument("--hours", type=float, default=1, help="without --since: look back this many hours")
    args = parser.parse_args(argv)

    until = args.until or datetime.now(timezone.utc)
    since = args.since or until - timedelta(hours=args.hours)
    if client is None:
        from google.cloud import firestore

        client = firestore.Client()
    try:
        docs = read_request_log(client, since, until)
    except Exception as error:
        print(f"Firestore read failed: {error}", file=sys.stderr)
        return 1

    print(format_report(criterion_6(docs), v1_requests(docs), since, until))
    for reason, count in unknown_reasons(docs).most_common():
        print(f"  unknown: {count} × {reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())