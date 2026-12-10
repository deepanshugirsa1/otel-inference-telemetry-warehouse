select model, hour_bucket, gpu_cost_usd, gpu_seconds
from {{ ref('mart_unit_economics') }}
where gpu_cost_usd < 0 or gpu_seconds < 0
