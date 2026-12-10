-- Latency distribution per model, replica and five-minute window.
-- Percentiles, never averages: an average hides the tail that pages someone.
select
    model,
    replica_id,
    gpu_type,
    five_minute_bucket,
    count(*)                                                     as requests,
    sum(case when is_error then 1 else 0 end)                    as errors,
    sum(case when is_error then 1 else 0 end) * 1.0 / count(*)   as error_rate,
    quantile_cont(total_ms,   0.50)                              as p50_total_ms,
    quantile_cont(total_ms,   0.95)                              as p95_total_ms,
    quantile_cont(total_ms,   0.99)                              as p99_total_ms,
    quantile_cont(queue_ms,   0.95)                              as p95_queue_ms,
    quantile_cont(execute_ms, 0.95)                              as p95_execute_ms,
    max(total_ms)                                                as max_total_ms
from {{ ref('stg_inference_requests') }}
group by 1, 2, 3, 4
