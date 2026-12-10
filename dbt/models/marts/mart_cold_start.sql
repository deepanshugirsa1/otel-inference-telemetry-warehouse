-- Scale-from-zero cost, stated as the latency penalty it imposes.
with by_state as (
    select
        model,
        is_cold_start,
        count(*)                        as requests,
        quantile_cont(total_ms, 0.50)   as p50_total_ms,
        quantile_cont(total_ms, 0.95)   as p95_total_ms
    from {{ ref('stg_inference_requests') }}
    group by 1, 2
)
select
    c.model,
    sum(c.requests)                                                      as requests,
    sum(case when c.is_cold_start then c.requests else 0 end)            as cold_start_requests,
    sum(case when c.is_cold_start then c.requests else 0 end) * 1.0
        / nullif(sum(c.requests), 0)                                     as cold_start_rate,
    max(case when c.is_cold_start then c.p95_total_ms end)               as cold_p95_total_ms,
    max(case when not c.is_cold_start then c.p95_total_ms end)           as warm_p95_total_ms,
    max(case when c.is_cold_start then c.p95_total_ms end)
      - max(case when not c.is_cold_start then c.p95_total_ms end)       as cold_start_p95_penalty_ms
from by_state c
group by 1
