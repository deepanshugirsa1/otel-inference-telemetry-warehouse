# OpenTelemetry Inference Telemetry Warehouse

Turns OpenTelemetry spans from a model-inference service into the metrics a
consumption-priced platform actually runs on: **latency percentiles, served
throughput, token usage, cold-start cost, and dollars per successful
inference** — with the metric definitions, quality gates and tests that keep
those numbers honest.

OTLP in, governed marts out:

```
inference gateway ──OTLP──► OTel Collector ──► raw_spans ──dbt──► latency · throughput
                                                                   tokens  · unit economics
                                                                   cold start
```

## Measured run

`python run_demo.py 20000` on a container, end to end:

| | |
|---|---|
| Requests simulated | **20,000** (60,000 spans: request, queue wait, model execute) |
| Ingest throughput | **53,484 spans/sec** |
| Replay of the same file | **0 inserted, 60,000 duplicates skipped** — exactly-once on `span_id` |
| dbt build | **PASS=29, 0 errors** (1 view, 5 tables, 23 tests) in 5.46s |
| Quality gates | **HEALTHY, 7/7** |
| Unit tests | **7 passed** |

What the marts found in that run:

- Fleet p50 **185.7 ms**, p95 **1,629.9 ms**, p99 **3,853.1 ms**, error rate **2.05%**.
- One replica, `llama-3.1-70b-instruct-2`, running **1.57× the p95 of its best
  peer** over 1,656 requests — a per-replica regression that a fleet-wide
  average hides completely. It owns the worst five-minute window at
  **4,327 ms p95**.
- Cold starts are **3.2–3.9%** of requests and cost **3.1–4.0 seconds** at p95.
- Cost per successful request by model, with the GPU time burned on failures
  reported separately rather than folded in.

The per-replica regression is deliberately injected by the generator, and
finding it is the point: the mart is cut by replica because that is the grain at
which this class of problem is visible.

## Why these metrics

A platform that bills by consumption has three questions, and an average
answers none of them.

1. **What does the slow tail cost?** Percentiles by model *and replica*, never
   fleet averages, and never a percentile averaged across windows —
   `semantic/metrics.yaml` marks that re-aggregation forbidden.
2. **What does an inference cost?** GPU seconds divided by batch size, priced by
   GPU type, divided by *successful* requests. Failures are paid for, so they
   stay in the numerator and out of the denominator. A dbt test asserts those
   two metrics can never invert.
3. **What is scale-to-zero worth?** Cold-start rate next to the p95 latency
   penalty it imposes, so the saving and its cost sit on one row.

## Layout

```
otel/collector-config.yaml   OTLP receivers, prompt-text stripping, ClickHouse + file exporters
src/generate_spans.py        synthetic OTLP/JSON spans, gen_ai.* semantic conventions
src/load.py                  exactly-once ingest, late-arrival flagging, batch ledger
src/quality.py               freshness SLA, orphan spans, uniqueness, distribution sanity
src/report.py                what an on-call engineer would want to read
warehouse/duckdb_ddl.sql     landing tables
warehouse/clickhouse_ddl.sql MergeTree + ReplacingMergeTree, the production path
dbt/                         staging model, five marts, 23 tests
semantic/metrics.yaml        one definition per metric: grain, aggregation, re-aggregation rule
docs/ARCHITECTURE.md         the decisions and why
docs/METRICS.md              every metric, its grain, and its edge cases
```

## Run it

```bash
pip install -r requirements.txt
python run_demo.py 20000     # generate, load, replay, dbt build, gates, report
pytest tests/ -q
```

Artifacts land in `artifacts/`: `benchmark.json`, `quality_report.json`,
`report.json`. CI runs the whole thing on every push and on a daily schedule,
and **fails the build if the quality gates are not HEALTHY**.

## What is and is not exercised

Stated plainly, because a reviewer will check.

- **Spans are synthetic.** `src/generate_spans.py` emits them in OTLP/JSON with
  the GenAI semantic conventions. This is not a traffic capture, and the
  latency, error and cold-start distributions are modelled, not observed.
- **DuckDB is the measured engine.** `warehouse/clickhouse_ddl.sql` and the
  collector's ClickHouse exporter are written and schema-reviewed; no
  ClickHouse server was run against them.
- **The collector config is not executed in CI.** The file exporter's output
  format is reproduced by the generator, so the loader parses the shape the
  collector writes, but the collector itself is not started here.
- **53,484 spans/sec is single-process ingest into a local file-backed
  database**, not cluster capacity.
- **Exactly-once means an idempotent sink keyed on `span_id`**, not broker-level
  delivery semantics.

## Next

Run the collector and ClickHouse under Docker Compose and re-measure the ingest
path end to end; add a sequential change-point check on p95 so a replica
regression opens an alert instead of waiting to be queried.
