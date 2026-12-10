-- Production path. The OpenTelemetry Collector's clickhouse exporter writes
-- otel_traces; this file defines the table it targets and the one materialized
-- view the marts read. Written and schema-reviewed; the measured engine in this
-- repository is DuckDB (see README, "What is and is not exercised").

CREATE TABLE IF NOT EXISTS otel_traces
(
    Timestamp          DateTime64(9) CODEC(Delta, ZSTD(1)),
    TraceId            String CODEC(ZSTD(1)),
    SpanId             String CODEC(ZSTD(1)),
    ParentSpanId       String CODEC(ZSTD(1)),
    SpanName           LowCardinality(String) CODEC(ZSTD(1)),
    SpanKind           LowCardinality(String) CODEC(ZSTD(1)),
    ServiceName        LowCardinality(String) CODEC(ZSTD(1)),
    Duration           Int64 CODEC(ZSTD(1)),
    StatusCode         LowCardinality(String) CODEC(ZSTD(1)),
    SpanAttributes     Map(LowCardinality(String), String) CODEC(ZSTD(1)),
    ResourceAttributes Map(LowCardinality(String), String) CODEC(ZSTD(1))
)
ENGINE = MergeTree
PARTITION BY toDate(Timestamp)
ORDER BY (ServiceName, SpanName, toUnixTimestamp(Timestamp))
TTL toDateTime(Timestamp) + INTERVAL 90 DAY
SETTINGS index_granularity = 8192;

-- Deduplication on replay: the collector can resend a batch after a restart.
CREATE TABLE IF NOT EXISTS inference_requests
(
    span_id        String,
    start_time     DateTime64(3),
    model          LowCardinality(String),
    replica_id     LowCardinality(String),
    gpu_type       LowCardinality(String),
    tenant_id      LowCardinality(String),
    total_ms       Float64,
    queue_ms       Float64,
    execute_ms     Float64,
    input_tokens   UInt32,
    output_tokens  UInt32,
    cold_start     UInt8,
    is_error       UInt8,
    gpu_cost_usd_per_hour Float64,
    ingested_at    DateTime64(3)
)
ENGINE = ReplacingMergeTree(ingested_at)
PARTITION BY toDate(start_time)
ORDER BY (model, replica_id, span_id);
