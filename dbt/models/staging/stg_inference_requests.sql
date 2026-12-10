-- One row per inference request, assembled from the three spans of its trace.
-- Grain: trace_id (asserted unique downstream).
with root as (
    select
        trace_id,
        span_id,
        start_time,
        duration_ms                                                      as total_ms,
        status_code = 'STATUS_CODE_ERROR'                                as is_error,
        json_extract_string(attributes, '$."gen_ai.request.model"')      as model,
        json_extract_string(attributes, '$."gen_ai.operation.name"')     as operation,
        json_extract_string(attributes, '$."inference.tenant_id"')       as tenant_id,
        json_extract_string(attributes, '$."inference.replica_id"')      as replica_id,
        json_extract_string(attributes, '$."inference.gpu_type"')        as gpu_type,
        cast(json_extract_string(attributes, '$."gen_ai.usage.input_tokens"')  as integer) as input_tokens,
        cast(json_extract_string(attributes, '$."gen_ai.usage.output_tokens"') as integer) as output_tokens,
        cast(json_extract_string(attributes, '$."inference.batch_size"')       as integer) as batch_size,
        cast(json_extract_string(attributes, '$."inference.gpu_cost_usd_per_hour"') as double) as gpu_cost_usd_per_hour,
        json_extract_string(attributes, '$."inference.cold_start"') = 'true'  as is_cold_start
    from {{ source('telemetry', 'raw_spans') }}
    where span_name = 'inference.request'
),
queue as (
    select trace_id, sum(duration_ms) as queue_ms
    from {{ source('telemetry', 'raw_spans') }} where span_name = 'inference.queue_wait' group by 1
),
execute as (
    select trace_id, sum(duration_ms) as execute_ms
    from {{ source('telemetry', 'raw_spans') }} where span_name = 'inference.model_execute' group by 1
)
select
    r.*,
    coalesce(q.queue_ms, 0)                                   as queue_ms,
    coalesce(e.execute_ms, 0)                                 as execute_ms,
    r.total_ms - coalesce(q.queue_ms, 0) - coalesce(e.execute_ms, 0) as overhead_ms,
    r.input_tokens + r.output_tokens                          as total_tokens,
    -- GPU seconds this request actually occupied, shared across a batched call
    coalesce(e.execute_ms, 0) / 1000.0 / nullif(r.batch_size, 0) as gpu_seconds,
    (coalesce(e.execute_ms, 0) / 1000.0 / nullif(r.batch_size, 0))
        * (r.gpu_cost_usd_per_hour / 3600.0)                  as gpu_cost_usd,
    date_trunc('minute', r.start_time)                        as minute_bucket,
    time_bucket(interval '5 minutes', r.start_time)           as five_minute_bucket,
    date_trunc('hour', r.start_time)                          as hour_bucket
from root r
left join queue   q on q.trace_id = r.trace_id
left join execute e on e.trace_id = r.trace_id
