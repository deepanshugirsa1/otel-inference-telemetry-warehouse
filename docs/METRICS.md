# Metric definitions

Source of truth is `semantic/metrics.yaml`. This file is the prose version.

| Metric | Grain | Definition | Edge cases |
|---|---|---|---|
| `p50/p95/p99_total_ms` | model × replica × 5 min | `quantile_cont` over end-to-end request duration, queue time included | Errors included — a slow failure still held the GPU. Never averaged across windows. |
| `p95_queue_ms` | model × replica × 5 min | Queue-wait span only | Cold starts dominate this tail; see `mart_cold_start` before concluding the scheduler is at fault. |
| `error_rate` | model × replica × 5 min | `sum(errors) / sum(requests)` | Ratio of sums, never the mean of per-window ratios. |
| `output_tokens_per_second` | model × minute | `sum(output_tokens) / 60` | A partial trailing minute understates throughput; windows under 20 requests are flagged `low_volume`. |
| `cost_per_request_usd` | model × gpu × hour | `sum(gpu_cost_usd) / count(*)` | GPU seconds are divided by batch size. |
| `cost_per_successful_request_usd` | model × gpu × hour | `sum(gpu_cost_usd) / sum(successful_requests)` | Failures stay in the numerator. Null, never infinity, in an hour with no successes. |
| `cost_per_1k_output_tokens_usd` | model × gpu × hour | `sum(gpu_cost_usd) * 1000 / sum(output_tokens)` | Undefined for embedding models with no output tokens. |
| `cold_start_rate` | model | `cold_start_requests / requests` | A deploy inflates this for one window; read it next to `requests`. |
| `cold_start_p95_penalty_ms` | model | cold p95 minus warm p95 | Needs both cohorts present; null if a model never cold-started. |

## Tests that defend these

Four singular dbt tests, run on every build:

- `assert_percentiles_are_monotonic` — p50 ≤ p95 ≤ p99, or the window was aggregated twice.
- `assert_cost_per_success_covers_failures` — cost per success ≥ cost per request.
- `assert_no_negative_cost_or_tokens`.
- `assert_token_usage_ties_to_requests` — the token mart and the latency mart must agree on request counts.
