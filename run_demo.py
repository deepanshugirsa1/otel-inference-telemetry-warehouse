#!/usr/bin/env python3
"""End-to-end: generate OTLP spans -> load -> dbt build -> quality gates -> report.

Writes artifacts/benchmark.json, artifacts/quality_report.json, artifacts/report.json.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from src import generate_spans, load, quality, report  # noqa: E402

REQUESTS = int(sys.argv[1]) if len(sys.argv) > 1 else 20000
SPANS = Path("data/spans.otlp.jsonl")
DB = "data/telemetry.duckdb"


def step(name: str):
    print(f"\n=== {name}")


def main() -> int:
    Path("data").mkdir(exist_ok=True)
    Path(DB).unlink(missing_ok=True)

    step("generate OTLP spans")
    t = time.perf_counter()
    gen = generate_spans.generate(REQUESTS, seed=7, start_epoch_s=None,
                                  window_s=3600, out=SPANS)
    gen_s = time.perf_counter() - t
    print(json.dumps(gen))

    step("load into warehouse")
    first = load.load(DB, SPANS)
    print(json.dumps(first))

    step("replay the same file (must insert nothing)")
    replay = load.load(DB, SPANS)
    print(json.dumps(replay))
    assert replay["spans_inserted"] == 0, "replay was not idempotent"

    step("dbt build")
    t = time.perf_counter()
    proc = subprocess.run(
        ["dbt", "build", "--no-use-colors"], cwd="dbt",
        env={**__import__("os").environ, "DBT_PROFILES_DIR": "."},
        capture_output=True, text=True,
    )
    dbt_s = time.perf_counter() - t
    tail = [l for l in proc.stdout.splitlines() if "PASS=" in l or "ERROR=" in l]
    print("\n".join(tail) or proc.stdout[-600:])
    if proc.returncode != 0:
        return proc.returncode

    step("quality gates")
    q = quality.run(DB)
    print(json.dumps({"status": q["status"], "passed": q["passed"], "total": q["total"]}))

    step("report")
    r = report.run(DB)
    print(json.dumps(r, indent=2))

    bench = {
        "requests_generated": gen["requests"],
        "spans_generated": gen["spans"],
        "generate_seconds": round(gen_s, 2),
        "ingest_spans_per_second": first["spans_per_second"],
        "ingest_seconds": first["elapsed_s"],
        "replay_spans_inserted": replay["spans_inserted"],
        "replay_duplicates_skipped": replay["duplicates_skipped"],
        "dbt_build_seconds": round(dbt_s, 2),
        "dbt_summary": tail[-1].split("] ")[-1] if tail else None,
        "quality_status": q["status"],
        "quality_checks_passed": f'{q["passed"]}/{q["total"]}',
    }
    Path("artifacts").mkdir(exist_ok=True)
    Path("artifacts/benchmark.json").write_text(json.dumps(bench, indent=2))
    step("benchmark")
    print(json.dumps(bench, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
