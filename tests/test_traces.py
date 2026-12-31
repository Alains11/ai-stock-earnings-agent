"""Unit tests for the Loop trace contract (traces.py)."""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from traces import (  # noqa: E402
    TRACE_FIELDS,
    emit_action_trace,
    emit_trace,
    make_trace,
    read_traces,
    validate_trace,
)


def test_make_trace_defaults_and_exact_fields():
    trace = make_trace("ai-stock-earnings-agent", "operate", "digest.generated")
    assert set(trace) == set(TRACE_FIELDS)
    assert trace["severity"] == "info"
    assert trace["payload"] == {}
    assert len(trace["trace_id"]) == 32  # uuid4 hex
    int(trace["trace_id"], 16)
    assert trace["timestamp"].endswith("Z")
    datetime.fromisoformat(trace["timestamp"].replace("Z", "+00:00"))
    assert validate_trace(trace) is True


def test_make_trace_explicit_values_and_timestamp_normalization():
    trace = make_trace(
        "repo-x",
        "verify",
        "gate.checked",
        severity="warning",
        payload={"passed": True},
        trace_id="abc123",
        timestamp=datetime(2026, 12, 31, 4, 0, tzinfo=timezone.utc),
    )
    assert trace["trace_id"] == "abc123"
    assert trace["timestamp"] == "2026-12-31T04:00:00Z"
    offset = make_trace("r", "govern", "a.b", timestamp="2026-12-31T06:00:00+02:00")
    assert offset["timestamp"] == "2026-12-31T04:00:00Z"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"repo": "", "pillar": "operate", "event": "a.b"},
        {"repo": "r", "pillar": "sideways", "event": "a.b"},
        {"repo": "r", "pillar": "operate", "event": ""},
        {"repo": "r", "pillar": "operate", "event": "notdotted"},
        {"repo": "r", "pillar": "operate", "event": "a.b", "severity": "loud"},
        {"repo": "r", "pillar": "operate", "event": "a.b", "payload": ["x"]},
        {"repo": "r", "pillar": "operate", "event": "a.b", "payload": {"x": object()}},
        {"repo": "r", "pillar": "operate", "event": "a.b", "timestamp": "yesterday"},
    ],
)
def test_make_trace_rejects_invalid(kwargs):
    with pytest.raises(ValueError):
        make_trace(**kwargs)


def test_validate_trace_rejects_shape_errors():
    good = make_trace("r", "operate", "a.b")
    with pytest.raises(ValueError):
        validate_trace("not-a-dict")
    with pytest.raises(ValueError):
        validate_trace({k: v for k, v in good.items() if k != "payload"})
    with pytest.raises(ValueError):
        validate_trace({**good, "extra": 1})
    with pytest.raises(ValueError):
        validate_trace({**good, "payload": "nope"})
    with pytest.raises(ValueError):
        validate_trace({**good, "severity": "fatal"})


def test_emit_and_read_round_trip(tmp_path):
    path = tmp_path / "nested" / "traces.jsonl"
    first = make_trace("ai-stock-earnings-agent", "operate", "digest.generated", payload={"n": 1})
    second = make_trace("ai-stock-earnings-agent", "operate", "share_link.created")
    emit_trace(path, first)
    emit_trace(path, second)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line) for line in lines] == [first, second]
    assert read_traces(path) == [first, second]
    assert read_traces(tmp_path / "missing.jsonl") == []


def test_read_traces_rejects_corrupt_line(tmp_path):
    path = tmp_path / "traces.jsonl"
    emit_trace(path, make_trace("r", "operate", "a.b"))
    with path.open("a", encoding="utf-8") as fh:
        fh.write('{"pillar": "operate"}\n')
    with pytest.raises(ValueError, match=":2:"):
        read_traces(path)


def test_emit_action_trace_env_path_and_never_raises(tmp_path, monkeypatch):
    path = tmp_path / "actions.jsonl"
    monkeypatch.setenv("LOOP_TRACE_PATH", str(path))
    trace = emit_action_trace("digest.generated", {"output": "2026-12.md"})
    assert trace["repo"] == "ai-stock-earnings-agent"
    assert trace["pillar"] == "operate"
    assert read_traces(path) == [trace]
    # A directory as the trace path must not break the caller.
    monkeypatch.setenv("LOOP_TRACE_PATH", str(tmp_path))
    assert emit_action_trace("digest.generated") is None
