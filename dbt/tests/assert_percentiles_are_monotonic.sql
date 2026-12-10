-- p50 <= p95 <= p99, always. A percentile that inverts means the window was
-- aggregated twice or the source rows were double counted.
select model, replica_id, five_minute_bucket, p50_total_ms, p95_total_ms, p99_total_ms
from {{ ref('mart_inference_latency') }}
where p50_total_ms > p95_total_ms
   or p95_total_ms > p99_total_ms
