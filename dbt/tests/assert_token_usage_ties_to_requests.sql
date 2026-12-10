-- The token mart and the latency mart must agree on how many requests exist.
with a as (select sum(requests) as n from {{ ref('mart_token_usage') }}),
     b as (select sum(requests) as n from {{ ref('mart_inference_latency') }})
select a.n as token_mart_requests, b.n as latency_mart_requests
from a cross join b where a.n <> b.n
