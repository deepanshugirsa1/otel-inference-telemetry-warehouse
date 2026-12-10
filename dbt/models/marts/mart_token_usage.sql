-- Token consumption per tenant and model per hour. The billable grain.
select
    tenant_id,
    model,
    hour_bucket,
    count(*)                                        as requests,
    sum(input_tokens)                               as input_tokens,
    sum(output_tokens)                              as output_tokens,
    sum(input_tokens + output_tokens)               as total_tokens,
    sum(output_tokens) * 1.0 / count(*)             as mean_output_tokens_per_request,
    quantile_cont(output_tokens, 0.95)              as p95_output_tokens
from {{ ref('stg_inference_requests') }}
group by 1, 2, 3
