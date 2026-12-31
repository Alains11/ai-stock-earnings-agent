"""Loop trace contract (identical across all suite repos).

Traces are JSONL events with exactly these fields:

- ``trace_id``: str, uuid4 hex by default
- ``repo``: str, non-empty (this repo: ``"ai-stock-earnings-agent"``)
- ``pillar``: ``"operate"`` | ``"verify"`` | ``"govern"``
- ``event``: str, dotted, non-empty (e.g. ``"digest.generated"``)
- ``severity``: ``"debug"`` | ``"info"`` | ``"warning"`` | ``"error"`` |
  ``"critical"`` (default ``"info"``)
- ``payload``: dict (default ``{}``)
- ``timestamp``: ISO-8601 UTC, e.g. ``2026-12-31T04:00:00Z``

Helpers: :func:`make_trace`, :func:`validate_trace`, :func:`emit_trace`,
:func:`read_traces`. :func:`emit_action_trace` is this repo's convenience
wrapper: pillar ``"operate"``, path from ``LOOP_TRACE_PATH`` (default
``traces.jsonl``), and it never raises, so tracing cannot break the
main flow.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

REPO = "ai-stock-earnings-agent"
PILLAR = "operate"
PILLARS = ("operate", "verify", "govern")
SEVERITIES = ("debug", "info", "warning", "error", "critical")
TRACE_FIELDS = (
    "trace_id",
    "repo",
    "pillar",
    "event",
    "severity",
    "payload",
    "timestamp",
)
TRACE_PATH_ENV_VAR = "LOOP_TRACE_PATH"
DEFAULT_TRACE_PATH = "traces.jsonl"

_EVENT_RE = re.compile(r"^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)+$")


def _format_timestamp(value: Union[str, datetime]) -> str:
    if isinstance(value, datetime):
        moment = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    elif isinstance(value, str) and value.strip():
        try:
            moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"timestamp is not ISO-8601: {value!r}") from exc
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
    else:
        raise ValueError(f"timestamp must be an ISO-8601 string or datetime, got {value!r}")
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def validate_trace(obj: Any) -> bool:
    """Return True if ``obj`` satisfies the trace contract, else raise ValueError."""
    if not isinstance(obj, dict):
        raise ValueError(f"trace must be a dict, got {type(obj).__name__}")
    if set(obj) != set(TRACE_FIELDS):
        raise ValueError(
            f"trace fields must be exactly {list(TRACE_FIELDS)}, got {sorted(obj)}"
        )
    if not isinstance(obj["trace_id"], str) or not obj["trace_id"].strip():
        raise ValueError("trace_id must be a non-empty string")
    if not isinstance(obj["repo"], str) or not obj["repo"].strip():
        raise ValueError("repo must be a non-empty string")
    if obj["pillar"] not in PILLARS:
        raise ValueError(f"pillar must be one of {PILLARS}, got {obj['pillar']!r}")
    if not isinstance(obj["event"], str) or not _EVENT_RE.match(obj["event"]):
        raise ValueError(f"event must be a dotted string, got {obj['event']!r}")
    if obj["severity"] not in SEVERITIES:
        raise ValueError(f"severity must be one of {SEVERITIES}, got {obj['severity']!r}")
    if not isinstance(obj["payload"], dict):
        raise ValueError(f"payload must be a dict, got {type(obj['payload']).__name__}")
    try:
        json.dumps(obj["payload"])
    except (TypeError, ValueError) as exc:
        raise ValueError(f"payload must be JSON-serializable: {exc}") from exc
    _format_timestamp(obj["timestamp"])  # raises ValueError if not ISO-8601
    if not isinstance(obj["timestamp"], str):
        raise ValueError("timestamp must be an ISO-8601 string")
    return True


def make_trace(
    repo: str,
    pillar: str,
    event: str,
    severity: str = "info",
    payload: Optional[Dict[str, Any]] = None,
    trace_id: Optional[str] = None,
    timestamp: Optional[Union[str, datetime]] = None,
) -> Dict[str, Any]:
    """Build (and validate) one trace event dict."""
    trace = {
        "trace_id": trace_id if trace_id is not None else uuid.uuid4().hex,
        "repo": repo,
        "pillar": pillar,
        "event": event,
        "severity": severity,
        "payload": dict(payload) if payload is not None else {},
        "timestamp": _format_timestamp(
            timestamp if timestamp is not None else datetime.now(timezone.utc)
        ),
    }
    validate_trace(trace)
    return trace


def emit_trace(path: Union[str, Path], trace: Dict[str, Any]) -> Dict[str, Any]:
    """Validate ``trace`` and append it as one JSON line to ``path``."""
    validate_trace(trace)
    target = Path(path)
    if target.parent and str(target.parent) not in ("", "."):
        target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(trace, sort_keys=True) + "\n")
    return trace


def read_traces(path: Union[str, Path]) -> List[Dict[str, Any]]:
    """Read and validate all traces from a JSONL file ([] if it does not exist)."""
    target = Path(path)
    if not target.is_file():
        return []
    traces: List[Dict[str, Any]] = []
    for lineno, line in enumerate(target.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
            validate_trace(obj)
        except ValueError as exc:
            raise ValueError(f"{target}:{lineno}: invalid trace: {exc}") from exc
        traces.append(obj)
    return traces


def emit_action_trace(
    event: str,
    payload: Optional[Dict[str, Any]] = None,
    severity: str = "info",
    path: Optional[Union[str, Path]] = None,
) -> Optional[Dict[str, Any]]:
    """Emit an ``operate`` action trace for this repo; never raises.

    Path resolution: explicit ``path``, else ``LOOP_TRACE_PATH``, else
    ``traces.jsonl`` in the current directory. Returns the trace, or
    ``None`` if tracing failed for any reason.
    """
    try:
        target = path or os.environ.get(TRACE_PATH_ENV_VAR) or DEFAULT_TRACE_PATH
        return emit_trace(target, make_trace(REPO, PILLAR, event, severity, payload))
    except Exception:
        return None
