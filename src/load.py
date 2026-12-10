"""Load OTLP/JSON spans into the warehouse.

Guarantees:
  * exactly-once on span_id   - replaying a file inserts nothing
  * late arrivals are flagged - never silently dropped, never zero-filled
  * every batch is recorded   - spans read, inserted, skipped, and the rate
"""
from __future__ import annotations

import argparse
import json
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import duckdb
import pandas as pd

LATE_THRESHOLD = timedelta(minutes=5)
COLUMNS = ["span_id", "trace_id", "parent_span_id", "span_name", "span_kind",
           "service_name", "environment", "cloud_region", "scope_name",
           "start_time", "end_time", "duration_ms", "status_code", "attributes"]


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _flatten(attrs: list[dict] | None) -> dict:
    out: dict = {}
    for a in attrs or []:
        v = a.get("value", {})
        if "intValue" in v:
            out[a["key"]] = int(v["intValue"])
            continue
        for k in ("stringValue", "boolValue", "doubleValue"):
            if k in v:
                out[a["key"]] = v[k]
                break
    return out


def _ts(ns: str) -> datetime:
    return datetime.fromtimestamp(int(ns) / 1e9, tz=timezone.utc).replace(tzinfo=None)


def read_spans(path: Path):
    """Yield one tuple per span from an OTLP/JSON lines file."""
    with path.open() as fh:
        for line in fh:
            if not line.strip():
                continue
            for rs in json.loads(line)["resourceSpans"]:
                res = _flatten(rs["resource"]["attributes"])
                for ss in rs["scopeSpans"]:
                    scope = ss.get("scope", {}).get("name")
                    for sp in ss["spans"]:
                        start, end = _ts(sp["startTimeUnixNano"]), _ts(sp["endTimeUnixNano"])
                        yield (
                            sp["spanId"], sp["traceId"], sp.get("parentSpanId"),
                            sp["name"], sp["kind"], res.get("service.name"),
                            res.get("deployment.environment"), res.get("cloud.region"), scope,
                            start, end, (end - start).total_seconds() * 1000.0,
                            sp["status"]["code"], json.dumps(_flatten(sp.get("attributes"))),
                        )


def load(db: str = "data/telemetry.duckdb",
         source: Path = Path("data/spans.otlp.jsonl"),
         ddl: Path = Path("warehouse/duckdb_ddl.sql")) -> dict:
    con = duckdb.connect(db)
    con.execute(ddl.read_text()).fetchall()

    batch_id, started = str(uuid.uuid4()), _now()
    t0 = time.perf_counter()

    incoming = pd.DataFrame(read_spans(source), columns=COLUMNS)
    spans_read = len(incoming)

    watermark = con.execute("SELECT max(end_time) FROM raw_spans").fetchall()[0][0]
    cutoff = (watermark - LATE_THRESHOLD) if watermark else None

    incoming["ingest_batch_id"] = batch_id
    incoming["ingested_at"] = started
    incoming["is_late_arrival"] = (
        incoming["end_time"] < cutoff if cutoff is not None else False
    )

    con.register("incoming", incoming)
    # Dedupe inside the batch, then anti-join the table: a span is written once, ever.
    con.execute(
        """
        INSERT INTO raw_spans
        SELECT span_id, trace_id, parent_span_id, span_name, span_kind, service_name,
               environment, cloud_region, scope_name, start_time, end_time, duration_ms,
               status_code, attributes, ingest_batch_id, ingested_at, is_late_arrival
        FROM (
            SELECT *, row_number() OVER (PARTITION BY span_id ORDER BY end_time DESC) AS rn
            FROM incoming
        )
        WHERE rn = 1
          AND span_id NOT IN (SELECT span_id FROM raw_spans)
        """
    ).fetchall()
    inserted = con.execute(
        "SELECT count(*) FROM raw_spans WHERE ingest_batch_id = ?", [batch_id]
    ).fetchall()[0][0]
    late = con.execute(
        "SELECT count(*) FROM raw_spans WHERE ingest_batch_id = ? AND is_late_arrival",
        [batch_id],
    ).fetchall()[0][0]

    elapsed = time.perf_counter() - t0
    rate = round(spans_read / elapsed, 1)
    con.execute(
        "INSERT INTO ingest_batches VALUES (?,?,?,?,?,?,?,?,?)",
        [batch_id, str(source), spans_read, inserted, spans_read - inserted, late,
         started, _now(), rate],
    ).fetchall()
    con.close()
    return {"batch_id": batch_id, "spans_read": spans_read, "spans_inserted": inserted,
            "duplicates_skipped": spans_read - inserted, "late_arrivals": late,
            "elapsed_s": round(elapsed, 2), "spans_per_second": rate}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/telemetry.duckdb")
    p.add_argument("--source", type=Path, default=Path("data/spans.otlp.jsonl"))
    a = p.parse_args()
    print(json.dumps(load(a.db, a.source), indent=2))
