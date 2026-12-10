-- Cost per successful request must be at least cost per request: failures are
-- paid for but not counted in the denominator. If this inverts, the error flag
-- and the cost attribution disagree.
select model, hour_bucket, cost_per_request_usd, cost_per_successful_request_usd
from {{ ref('mart_unit_economics') }}
where cost_per_successful_request_usd < cost_per_request_usd - 1e-12
