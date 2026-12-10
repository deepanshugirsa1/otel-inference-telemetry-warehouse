-- Landing table for OTLP spans. One row per span, keyed by span_id.
CREATE TABLE IF NOT EXISTS raw_spans (
    span_id            VARCHAR PRIMARY KEY,
    trace_id           VARCHAR NOT NULL,
    parent_span_id     VARCHAR,
    span_name          VARCHAR NOT NULL,
    span_kind          VARCHAR NOT NULL,
    service_name       VARCHAR NOT NULL,
    environment        VARCHAR,
    cloud_region       VARCHAR,
    scope_name         VARCHAR,
    start_time         TIMESTAMP NOT NULL,
    end_time           TIMESTAMP NOT NULL,
    duration_ms        DOUBLE NOT NULL,
    status_code        VARCHAR NOT NULL,
    attributes         JSON NOT NULL,
    ingest_batch_id    VARCHAR NOT NULL,
    ingested_at        TIMESTAMP NOT NULL,
    is_late_arrival    BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS ingest_batches (
    ingest_batch_id    VARCHAR PRIMARY KEY,
    source_file        VARCHAR NOT NULL,
    spans_read         BIGINT  NOT NULL,
    spans_inserted     BIGINT  NOT NULL,
    duplicates_skipped BIGINT  NOT NULL,
    late_arrivals      BIGINT  NOT NULL,
    started_at         TIMESTAMP NOT NULL,
    finished_at        TIMESTAMP NOT NULL,
    spans_per_second   DOUBLE  NOT NULL
);
