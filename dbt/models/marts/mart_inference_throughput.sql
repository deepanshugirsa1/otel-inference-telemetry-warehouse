-- Served throughput per model per minute: requests and tokens, not bytes.
select
    model,
    minute_bucket,
    count(*)                                   as requests,
    count(*) / 60.0                            as requests_per_second,
    sum(output_tokens)                         as output_tokens,
    sum(output_tokens) / 60.0                  as output_tokens_per_second,
    sum(input_tokens)  / 60.0                  as input_tokens_per_second,
    sum(gpu_seconds)   / 60.0                  as mean_concurrent_gpu_streams,
    count(distinct replica_id)                 as active_replicas
from {{ ref('stg_inference_requests') }}
group by 1, 2
