"""Read the marts and print what an on-call engineer would want to see."""
from __future__ import annotations

import json
from pathlib import Path

import duckdb


def run(db: str = "data/telemetry.duckdb") -> dict:
    con = duckdb.connect(db, read_only=True)
    fetch = lambda sql: con.execute(sql).fetchall()

    overall = fetch("""
        SELECT count(*), quantile_cont(total_ms,0.50), quantile_cont(total_ms,0.95),
               quantile_cont(total_ms,0.99), avg(case when is_error then 1.0 else 0 end)
        FROM stg_inference_requests""")[0]

    worst = fetch("""
        SELECT model, replica_id, five_minute_bucket, requests, p95_total_ms
        FROM mart_inference_latency WHERE requests >= 20
        ORDER BY p95_total_ms DESC LIMIT 1""")[0]

    # the regression: one replica's p95 against its peers on the same model
    drift = fetch("""
        WITH r AS (
          SELECT model, replica_id, quantile_cont(total_ms,0.95) AS p95, count(*) AS n
          FROM stg_inference_requests GROUP BY 1,2),
        ranked AS (
          SELECT model, replica_id, p95, n, min(p95) OVER (PARTITION BY model) AS best_peer_p95
          FROM r)
        SELECT model, replica_id, p95, n, p95 / best_peer_p95 AS ratio_to_best
        FROM ranked ORDER BY ratio_to_best DESC LIMIT 1""")[0]

    econ = fetch("""
        SELECT model, sum(gpu_cost_usd), sum(gpu_cost_usd)/sum(successful_requests),
               sum(wasted_gpu_cost_usd)
        FROM mart_unit_economics GROUP BY 1 ORDER BY 2 DESC""")

    cold = fetch("SELECT model, cold_start_rate, cold_start_p95_penalty_ms FROM mart_cold_start ORDER BY 3 DESC")
    con.close()

    out = {
        "requests": overall[0],
        "p50_ms": round(overall[1], 1), "p95_ms": round(overall[2], 1), "p99_ms": round(overall[3], 1),
        "error_rate": round(overall[4], 4),
        "worst_window": {"model": worst[0], "replica": worst[1],
                         "window": str(worst[2]), "requests": worst[3],
                         "p95_ms": round(worst[4], 1)},
        "replica_drift": {"model": drift[0], "replica": drift[1], "p95_ms": round(drift[2], 1),
                          "requests": drift[3], "times_slower_than_best_peer": round(drift[4], 2)},
        "unit_economics": [{"model": m, "gpu_cost_usd": round(c, 4),
                            "cost_per_successful_request_usd": round(cs, 6),
                            "wasted_on_failures_usd": round(w, 4)} for m, c, cs, w in econ],
        "cold_start": [{"model": m, "rate": round(r, 4), "p95_penalty_ms": round(p, 1)}
                       for m, r, p in cold],
    }
    Path("artifacts").mkdir(exist_ok=True)
    Path("artifacts/report.json").write_text(json.dumps(out, indent=2))
    return out


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
