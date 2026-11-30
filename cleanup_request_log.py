"""One-off: delete request_log documents written by the pytest run on 2026-11-25 (~7:39 PM)."""

import sys
from datetime import datetime, timezone

from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

# 7:30-7:50 PM Montréal time on Nov 25 = 00:30-00:50 UTC on Nov 26.
START = datetime(2026, 11, 26, 0, 30, tzinfo=timezone.utc)
END = datetime(2026, 11, 26, 0, 50, tzinfo=timezone.utc)
KEEP = {
    "31888034-4933-47db-be7e-0381745e7e9f",
}

client = firestore.Client(project="project-69a1b17d-f37d-485c-912")
query = (
    client.collection("request_log")
    .where(filter=FieldFilter("timestamp", ">=", START))
    .where(filter=FieldFilter("timestamp", "<", END))
)
docs = list(query.stream())
docs = [snapshot for snapshot in docs if snapshot.id not in KEEP]
for snapshot in docs:
    data = snapshot.to_dict()
    model = (data.get("model_usage") or {}).get("model")
    print(snapshot.id, data.get("status"), data.get("engine"), data.get("latency_ms"), model)
print(f"{len(docs)} documents in the window")

if "--delete" in sys.argv:
    for snapshot in docs:
        snapshot.reference.delete()
    print(f"Deleted {len(docs)} documents")