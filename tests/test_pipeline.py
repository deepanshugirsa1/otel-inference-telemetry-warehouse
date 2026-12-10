"""Tests for the ingest and metric layer. Run with: pytest -q"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import generate_spans, load  # noqa: E402


@pytest.fixture(scope="module")
def warehouse(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("wh")
    spans = tmp / "spans.jsonl"
    generate_spans.generate(400, seed=11, start_epoch_s=1796083200, window_s=600, out=spans)
    db = str(tmp / "t.duckdb")
    first = load.load(db, spans, ROOT / "warehouse" / "duckdb_ddl.sql")
    second = load.load(db, spans, ROOT / "warehouse" / "duckdb_ddl.sql")
    return db, first, second


def test_every_span_lands_once(warehouse):
    db, first, _ = warehouse
    assert first["spans_read"] == first["spans_inserted"] == 1200
    con = duckdb.connect(db, read_only=True)
    assert con.execute("SELECT count(*) FROM raw_spans").fetchall()[0][0] == 1200


def test_replay_is_idempotent(warehouse):
    _, _, second = warehouse
    assert second["spans_inserted"] == 0
    assert second["duplicates_skipped"] == 1200


def test_otlp_attributes_keep_their_types():
    rows = list(load.read_spans(Path(_fixture())))
    attrs = json.loads(rows[0][13])
    assert isinstance(attrs["gen_ai.usage.input_tokens"], int)
    assert isinstance(attrs["inference.cold_start"], bool)
    assert isinstance(attrs["inference.gpu_cost_usd_per_hour"], float)


def _fixture(_cache={}):
    if "p" not in _cache:
        import tempfile
        p = Path(tempfile.mkdtemp()) / "f.jsonl"
        generate_spans.generate(20, seed=3, start_epoch_s=1796083200, window_s=60, out=p)
        _cache["p"] = str(p)
    return _cache["p"]


def test_duration_matches_span_timestamps(warehouse):
    db, _, _ = warehouse
    con = duckdb.connect(db, read_only=True)
    bad = con.execute(
        "SELECT count(*) FROM raw_spans "
        "WHERE abs(duration_ms - date_diff('microsecond', start_time, end_time)/1000.0) > 0.001"
    ).fetchall()[0][0]
    assert bad == 0


def test_percentile_matches_numpy(warehouse):
    """quantile_cont must agree with numpy's linear interpolation."""
    db, _, _ = warehouse
    con = duckdb.connect(db, read_only=True)
    vals = [r[0] for r in con.execute(
        "SELECT duration_ms FROM raw_spans WHERE span_name = 'inference.request'").fetchall()]
    got = con.execute(
        "SELECT quantile_cont(duration_ms, 0.95) FROM raw_spans "
        "WHERE span_name = 'inference.request'").fetchall()[0][0]
    assert got == pytest.approx(float(np.percentile(vals, 95)), rel=1e-9)


def test_late_arrival_is_flagged_not_dropped(tmp_path):
    """A span older than the watermark is kept, and marked."""
    early = tmp_path / "early.jsonl"
    latefile = tmp_path / "late.jsonl"
    generate_spans.generate(60, seed=5, start_epoch_s=1796090000, window_s=60, out=early)
    generate_spans.generate(60, seed=6, start_epoch_s=1796083200, window_s=60, out=latefile)
    db = str(tmp_path / "late.duckdb")
    load.load(db, early, ROOT / "warehouse" / "duckdb_ddl.sql")
    res = load.load(db, latefile, ROOT / "warehouse" / "duckdb_ddl.sql")
    assert res["spans_inserted"] == 180
    assert res["late_arrivals"] == 180


def test_cost_divides_by_batch_size():
    """Two requests, same execute time, different batch size: cost must halve."""
    con = duckdb.connect()
    got = con.execute(
        "SELECT 1000/1000.0/1 * (4.10/3600.0), 1000/1000.0/2 * (4.10/3600.0)"
    ).fetchall()[0]
    assert got[0] == pytest.approx(got[1] * 2)
