"""Emit OTLP/JSON spans for a model-inference gateway.

Shape matches what an OpenTelemetry Collector file exporter writes: one JSON
object per line, each with resourceSpans -> scopeSpans -> spans. Attributes
follow the OpenTelemetry GenAI semantic conventions (gen_ai.*) plus serving
attributes a model-inference platform adds (replica, GPU, queue wait, batching).

Data is synthetic and deterministic (seeded). It is not a traffic capture.
"""
from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

NS = 1_000_000_000

MODELS = [
    # name, gpu, params for latency (ms), cost/hour USD
    ("llama-3.1-8b-instruct", "A10G", 38.0, 11.0, 1.21),
    ("llama-3.1-70b-instruct", "A100", 95.0, 34.0, 4.10),
    ("whisper-large-v3", "A10G", 61.0, 19.0, 1.21),
    ("embed-bge-large", "T4", 9.5, 3.0, 0.53),
]
TENANTS = ["acme", "northwind", "globex", "initech", "umbrella"]
FINISH = ["stop", "length", "tool_calls"]


def _hex(rng: random.Random, n: int) -> str:
    return "".join(rng.choice("0123456789abcdef") for _ in range(n))


def _attr(key: str, value):
    if isinstance(value, bool):
        return {"key": key, "value": {"boolValue": value}}
    if isinstance(value, int):
        return {"key": key, "value": {"intValue": str(value)}}
    if isinstance(value, float):
        return {"key": key, "value": {"doubleValue": value}}
    return {"key": key, "value": {"stringValue": str(value)}}


def _span(name, trace_id, span_id, parent, start_ns, dur_ns, attrs, error=False, kind="SPAN_KIND_INTERNAL"):
    s = {
        "traceId": trace_id,
        "spanId": span_id,
        "name": name,
        "kind": kind,
        "startTimeUnixNano": str(start_ns),
        "endTimeUnixNano": str(start_ns + dur_ns),
        "attributes": [_attr(k, v) for k, v in attrs.items()],
        "status": {"code": "STATUS_CODE_ERROR", "message": "upstream_timeout"}
        if error
        else {"code": "STATUS_CODE_OK"},
    }
    if parent:
        s["parentSpanId"] = parent
    return s


def generate(requests: int, seed: int, start_epoch_s: int | None, window_s: int, out: Path) -> dict:
    """start_epoch_s=None anchors the window so it ends now, keeping freshness real."""
    if start_epoch_s is None:
        start_epoch_s = int(time.time()) - window_s
    rng = random.Random(seed)
    # one replica set per model; a regression is injected on one replica mid-window
    replicas = {m[0]: [f"{m[0]}-{i}" for i in range(3)] for m in MODELS}
    regressed_replica = replicas[MODELS[1][0]][2]
    regression_start = start_epoch_s + int(window_s * 0.6)

    lines, n_spans, n_err, n_cold = [], 0, 0, 0
    for _ in range(requests):
        model, gpu, base_ms, per_tok_ms, cost_hr = rng.choice(MODELS)
        replica = rng.choice(replicas[model])
        tenant = rng.choice(TENANTS)
        t0 = start_epoch_s + rng.random() * window_s

        in_tok = max(8, int(rng.lognormvariate(5.6, 0.75)))
        out_tok = max(1, int(rng.lognormvariate(4.4, 0.85)))

        cold = rng.random() < 0.035
        queue_ms = rng.expovariate(1 / 7.0)
        if cold:
            queue_ms += rng.uniform(1800, 4200)  # scale-from-zero container start
            n_cold += 1

        exec_ms = base_ms + per_tok_ms * (out_tok / 10.0) * rng.uniform(0.85, 1.25)
        if replica == regressed_replica and t0 >= regression_start:
            exec_ms *= 2.35  # the regression the mart must surface
        tok_ms = rng.uniform(0.4, 2.1)

        error = rng.random() < 0.021
        if error:
            exec_ms *= rng.uniform(1.4, 3.0)
            n_err += 1

        trace_id, root_id = _hex(rng, 32), _hex(rng, 16)
        start_ns = int(t0 * NS)
        total_ms = queue_ms + tok_ms + exec_ms

        root_attrs = {
            "gen_ai.system": "baseten",
            "gen_ai.operation.name": "chat" if "embed" not in model else "embeddings",
            "gen_ai.request.model": model,
            "gen_ai.request.max_tokens": 1024,
            "gen_ai.usage.input_tokens": in_tok,
            "gen_ai.usage.output_tokens": out_tok,
            "gen_ai.response.finish_reasons": rng.choice(FINISH),
            "inference.tenant_id": tenant,
            "inference.replica_id": replica,
            "inference.gpu_type": gpu,
            "inference.gpu_cost_usd_per_hour": cost_hr,
            "inference.cold_start": cold,
            "inference.batch_size": rng.choice([1, 1, 1, 2, 4, 8]),
            "http.response.status_code": 503 if error else 200,
        }
        spans = [
            _span("inference.request", trace_id, root_id, None, start_ns,
                  int(total_ms * 1e6), root_attrs, error, "SPAN_KIND_SERVER"),
            _span("inference.queue_wait", trace_id, _hex(rng, 16), root_id, start_ns,
                  int(queue_ms * 1e6), {"inference.replica_id": replica, "inference.cold_start": cold}),
            _span("inference.model_execute", trace_id, _hex(rng, 16), root_id,
                  start_ns + int((queue_ms + tok_ms) * 1e6), int(exec_ms * 1e6),
                  {"inference.replica_id": replica, "inference.gpu_type": gpu,
                   "gen_ai.request.model": model}, error),
        ]
        n_spans += len(spans)
        lines.append({
            "resourceSpans": [{
                "resource": {"attributes": [
                    _attr("service.name", "inference-gateway"),
                    _attr("service.version", "2026.12.1"),
                    _attr("deployment.environment", "production"),
                    _attr("cloud.region", "us-west-2"),
                ]},
                "scopeSpans": [{
                    "scope": {"name": "baseten.inference", "version": "1.4.0"},
                    "spans": spans,
                }],
            }]
        })

    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as fh:
        for line in lines:
            fh.write(json.dumps(line) + "\n")
    return {"requests": requests, "spans": n_spans, "errors": n_err, "cold_starts": n_cold,
            "regressed_replica": regressed_replica}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--requests", type=int, default=20000)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--start-epoch", type=int, default=None)  # default: window ends now
    p.add_argument("--window-seconds", type=int, default=3600)
    p.add_argument("--out", type=Path, default=Path("data/spans.otlp.jsonl"))
    a = p.parse_args()
    print(json.dumps(generate(a.requests, a.seed, a.start_epoch, a.window_seconds, a.out), indent=2))
