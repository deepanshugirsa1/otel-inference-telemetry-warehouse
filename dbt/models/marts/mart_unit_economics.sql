-- What a consumption-priced inference platform actually runs on.
-- cost_per_successful_request divides total GPU cost (failures included, because
-- a failed request still occupies the GPU) by successful requests only.
select
    model,
    gpu_type,
    hour_bucket,
    count(*)                                                    as requests,
    sum(case when not is_error then 1 else 0 end)               as successful_requests,
    sum(gpu_seconds)                                            as gpu_seconds,
    sum(gpu_cost_usd)                                           as gpu_cost_usd,
    sum(gpu_cost_usd) / nullif(count(*), 0)                     as cost_per_request_usd,
    sum(gpu_cost_usd)
        / nullif(sum(case when not is_error then 1 else 0 end), 0) as cost_per_successful_request_usd,
    sum(gpu_cost_usd) * 1000.0 / nullif(sum(output_tokens), 0)  as cost_per_1k_output_tokens_usd,
    sum(gpu_cost_usd) - sum(case when not is_error then gpu_cost_usd else 0 end)
                                                                as wasted_gpu_cost_usd
from {{ ref('stg_inference_requests') }}
group by 1, 2, 3
