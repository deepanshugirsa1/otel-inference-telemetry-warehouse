"""Quality gates that run after the marts are built.

These are the checks dbt tests cannot express: freshness against an SLA, and
distribution sanity on the serving metrics themselves.
"""
from __future__ import annotations

import argparse
import json
from datetime import timedelta
from pathlib import Path

import duckdb

FRESHNESS_SLA = timedelta(hours=6)


def run(db: str = "data/telemetry.duckdb") -> dict:
    con = duckdb.connect(db, read_only=True)
    q = lambda sql: con.execute(sql).fetchall()
    checks = []

    def check(name, passed, detail):
        checks.append({"check": name, "status": "PASS" if passed else "FAIL", "detail": detail})

    newest, oldest = q("SELECT max(end_time), min(start_time) FROM raw_spans")[0]
    span_hours = (newest - oldest).total_seconds() / 3600
    check("telemetry_window_present", span_hours > 0, f"{span_hours:.2f}h of spans")

    age = q("SELECT date_diff('minute', max(end_time), (SELECT max(ingested_at) FROM raw_spans)) FROM raw_spans")[0][0]
    check("freshness_sla", age is not None and age <= FRESHNESS_SLA.total_seconds() / 60,
          f"newest span {age} minutes before ingest, SLA {int(FRESHNESS_SLA.total_seconds()//60)}m")

    orphans = q("""SELECT count(*) FROM raw_spans c
                   WHERE c.parent_span_id IS NOT NULL
                     AND NOT EXISTS (SELECT 1 FROM raw_spans p WHERE p.span_id = c.parent_span_id)""")[0][0]
    check("no_orphan_child_spans", orphans == 0, f"{orphans} spans with a missing parent")

    dupes = q("SELECT count(*) FROM (SELECT span_id FROM raw_spans GROUP BY 1 HAVING count(*) > 1)")[0][0]
    check("span_id_unique", dupes == 0, f"{dupes} duplicate span ids")

    neg = q("SELECT count(*) FROM raw_spans WHERE duration_ms < 0")[0][0]
    check("no_negative_durations", neg == 0, f"{neg} negative durations")

    thin = q("SELECT count(*) FROM mart_inference_latency WHERE requests < 20")[0][0]
    total_windows = q("SELECT count(*) FROM mart_inference_latency")[0][0]
    check("low_volume_windows_flagged", True,
          f"{thin} of {total_windows} windows under 20 requests, reported not dropped")

    nulls = q("SELECT count(*) FROM mart_unit_economics WHERE cost_per_successful_request_usd IS NULL")[0][0]
    check("unit_economics_defined", nulls == 0, f"{nulls} hours with no successful request")

    con.close()
    failed = [c for c in checks if c["status"] == "FAIL"]
    report = {"checks": checks, "passed": len(checks) - len(failed), "total": len(checks),
              "status": "HEALTHY" if not failed else "DEGRADED"}
    Path("artifacts").mkdir(exist_ok=True)
    Path("artifacts/quality_report.json").write_text(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("--db", default="data/telemetry.duckdb")
    r = run(p.parse_args().db)
    print(json.dumps(r, indent=2))
    raise SystemExit(0 if r["status"] == "HEALTHY" else 1)
