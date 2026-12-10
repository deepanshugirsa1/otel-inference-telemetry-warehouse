# Architecture

```
inference gateway (OTLP/gRPC)
        │   gen_ai.* semantic conventions + serving attributes
        ▼
OpenTelemetry Collector            otel/collector-config.yaml
  memory_limiter → strip prompt/completion text → batch
        ├── clickhouse exporter  → otel_traces (MergeTree, 90d TTL)   [production]
        └── file exporter        → spans.otlp.jsonl                   [local]
        ▼
src/load.py          exactly-once on span_id · late arrivals flagged · batch ledger
        ▼
raw_spans (DuckDB locally, ClickHouse in production)
        ▼
dbt   stg_inference_requests   one row per request, three spans joined on trace_id
        ├── mart_inference_latency      p50/p95/p99 by model × replica × 5 min
        ├── mart_inference_throughput   requests/sec, tokens/sec by model × minute
        ├── mart_token_usage            billable tokens by tenant × model × hour
        ├── mart_unit_economics         $/request, $/successful request, $/1K tokens
        └── mart_cold_start             scale-from-zero rate and p95 penalty
        ▼
semantic/metrics.yaml   one definition per metric, with grain and re-aggregation rules
src/quality.py          freshness SLA, orphan spans, uniqueness, distribution sanity
```

## Decisions worth defending

**Prompt and completion text is dropped at the collector, not in the warehouse.**
Token counts are the billable fact; prompt bodies are a privacy liability and a
cardinality problem. The processor that strips them is in the committed config.

**Percentiles are never re-aggregated.** `semantic/metrics.yaml` marks
`p95_latency_ms` as `reaggregation: forbidden`. Averaging five-minute p95s
across an hour is the most common wrong number in a latency dashboard; marking
it in the semantic layer is cheaper than catching it in review.

**Ratios are sums over sums.** `error_rate` and `cost_per_successful_request_usd`
are `ratio_of_sums`, not the mean of per-window ratios, so a window with three
requests cannot outvote one with three thousand.

**Failures are paid for.** GPU cost stays in the numerator of
`cost_per_successful_request_usd` and out of the denominator. A test asserts
the two cost metrics cannot invert.

**Batched requests divide GPU seconds by batch size.** Otherwise a batch of
eight bills eight times for one forward pass.

**Late spans are flagged, never dropped and never zero-filled.** A span that
arrives after the watermark lands with `is_late_arrival = true` so a window can
be recomputed knowingly.
