# Vendored fallback copy. Delete once loop-core is published and depended on.
"""Registry-driven model selection (Loop "operate" pillar).

The model used for narrative generation is chosen here when a registry is
configured, otherwise the caller's current default is kept:

- ``LOOP_REGISTRY_URL``: base URL of the registry service; the active
  record is fetched with ``GET {url}/api/registry/active`` (if the value
  already ends with that path it is used as-is).
- ``LOOP_REGISTRY_FILE``: path to a JSON file with the same shapes.
  If both are set, the file wins (local override); explicit arguments
  win over both.
- Neither set, fetch/parse failure, or no eligible entry: fall back to
  ``default`` (``MODEL_NAME`` env or ``llama3.2-16k:latest`` via
  :func:`config.get_model_config`). Selection never raises.

Only gate-passed / promoted models are eligible. Flexible shapes:

- Single record: ``{"model": "x", "status": "promoted"}`` -- the model
  name may be under ``model``, ``model_name``, ``model_id``, ``name``,
  or ``id``, and may itself be a nested record dict.
- Wrapped record: ``{"active": {...}}``, ``{"active_model": {...}}``,
  ``{"current": {...}}``, ``{"data": {...}}`` (or a bare model string).
- List of records: ``{"models": [...]}``, ``{"entries": [...]}``,
  ``{"registry": [...]}``, ``{"items": [...]}``, or a top-level list.

Eligibility markers (any one suffices, a negative marker always rejects):

- ``status`` / ``state`` / ``stage`` / ``gate_status`` in
  ``promoted``, ``active``, ``production``, ``gate_passed``,
  ``gate-passed``, ``passed``, ``approved``;
- truthy ``gate_passed`` / ``gatePassed`` / ``passed_gate`` /
  ``promoted`` / ``active`` / ``is_active``;
- ``gate`` as ``{"passed": true}`` / ``{"status": "passed"}`` or the
  string ``"passed"`` / ``"promoted"``.

A bare single record with no gate fields at all is treated as the
registry's active record (that is what ``/api/registry/active``
returns); entries in a list must carry an explicit eligibility marker.
Entries naming a different ``repo`` or ``pillar`` than this repo /
``"operate"`` are skipped. Among eligible entries, ``promoted`` beats
``active`` beats merely gate-passed; ties keep registry order.
"""

from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO = "ai-stock-earnings-agent"
PILLAR = "operate"
DEFAULT_MODEL = "llama3.2-16k:latest"
REGISTRY_URL_ENV_VAR = "LOOP_REGISTRY_URL"
REGISTRY_FILE_ENV_VAR = "LOOP_REGISTRY_FILE"
ACTIVE_PATH = "/api/registry/active"

_MODEL_KEYS = ("model", "model_name", "model_id", "name", "id")
_WRAPPER_KEYS = ("active", "active_model", "current", "data")
_LIST_KEYS = ("models", "entries", "registry", "items", "records")
_STATUS_KEYS = ("status", "state", "stage", "gate_status", "promotion_status")
_FLAG_KEYS = ("gate_passed", "gatePassed", "passed_gate", "promoted", "active", "is_active")
# Lower tier wins.
_STATUS_TIERS = {
    "promoted": 0,
    "production": 0,
    "active": 1,
    "gate_passed": 2,
    "gate-passed": 2,
    "passed": 2,
    "approved": 2,
}
_NEGATIVE_STATUSES = {
    "candidate",
    "draft",
    "pending",
    "failed",
    "rejected",
    "archived",
    "deprecated",
    "retired",
    "inactive",
    "disabled",
}


def _status_tier(entry: dict[str, Any]) -> tuple[int | None, bool]:
    """Return (tier or None, saw_any_gate_field) for one registry entry."""
    saw_gate_field = False
    best: int | None = None
    for key in _STATUS_KEYS:
        value = entry.get(key)
        if isinstance(value, str) and value.strip():
            saw_gate_field = True
            normalized = value.strip().lower()
            if normalized in _NEGATIVE_STATUSES:
                return None, True
            tier = _STATUS_TIERS.get(normalized)
            if tier is not None and (best is None or tier < best):
                best = tier
    gate = entry.get("gate")
    if gate is not None:
        saw_gate_field = True
        if isinstance(gate, dict):
            if gate.get("passed") is False:
                return None, True
            gate_status = gate.get("status")
            if isinstance(gate_status, str) and gate_status.strip().lower() in _NEGATIVE_STATUSES:
                return None, True
            if gate.get("passed") is True or (
                isinstance(gate_status, str)
                and gate_status.strip().lower() in _STATUS_TIERS
            ):
                best = 2 if best is None else min(best, 2)
        elif isinstance(gate, str) and gate.strip().lower() in _STATUS_TIERS:
            best = 2 if best is None else min(best, 2)
        elif gate is False:
            return None, True
    for key in _FLAG_KEYS:
        if key in entry:
            saw_gate_field = True
            if entry[key] is False:
                return None, True
            if entry[key]:
                tier = 0 if key == "promoted" else 1 if key in ("active", "is_active") else 2
                best = tier if best is None else min(best, tier)
    return best, saw_gate_field


def _entry_model(entry: Any) -> str | None:
    if isinstance(entry, str):
        return entry.strip() or None
    if not isinstance(entry, dict):
        return None
    for key in _MODEL_KEYS:
        value = entry.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, dict):
            nested = _entry_model(value)
            if nested:
                return nested
    return None


def _matches_this_repo(entry: dict[str, Any]) -> bool:
    repo = entry.get("repo")
    if isinstance(repo, str) and repo.strip() and repo.strip() != REPO:
        return False
    pillar = entry.get("pillar")
    if isinstance(pillar, str) and pillar.strip() and pillar.strip() != PILLAR:
        return False
    return True


def _eligible_model(entry: Any, *, bare_record_ok: bool) -> tuple[int, str] | None:
    """(tier, model) if entry is gate-passed/promoted for this repo, else None."""
    if isinstance(entry, str):
        return (1, entry.strip()) if bare_record_ok and entry.strip() else None
    if not isinstance(entry, dict) or not _matches_this_repo(entry):
        return None
    model = _entry_model(entry)
    if not model:
        return None
    # Gate fields may live on a nested model record instead of the entry.
    tier, saw_gate_field = _status_tier(entry)
    if tier is None and not saw_gate_field:
        for key in _MODEL_KEYS:
            nested = entry.get(key)
            if isinstance(nested, dict):
                tier, saw_gate_field = _status_tier(nested)
                if saw_gate_field:
                    break
    if tier is not None:
        return tier, model
    if not saw_gate_field and bare_record_ok:
        return 1, model
    return None


def _candidates(data: Any) -> list[tuple[int, str]]:
    """All eligible (tier, model) candidates in registry order."""
    if isinstance(data, list):
        found = [_eligible_model(item, bare_record_ok=False) for item in data]
        return [item for item in found if item is not None]
    if not isinstance(data, dict):
        return []
    for key in _LIST_KEYS:
        value = data.get(key)
        if isinstance(value, list):
            found = [_eligible_model(item, bare_record_ok=False) for item in value]
            return [item for item in found if item is not None]
    for key in _WRAPPER_KEYS:
        if key in data:
            wrapped = _eligible_model(data[key], bare_record_ok=True)
            if wrapped:
                return [wrapped]
            # Wrapper present but ineligible: do not fall through to the
            # outer dict, which might name a different model.
            if isinstance(data[key], (dict, str)):
                return []
    single = _eligible_model(data, bare_record_ok=True)
    return [single] if single else []


def _fetch_registry(url: str, timeout: float) -> Any:
    endpoint = url.rstrip("/")
    if not endpoint.endswith(ACTIVE_PATH):
        endpoint += ACTIVE_PATH
    request = urllib.request.Request(endpoint, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def select_model_info(
    default: str | None = None,
    registry_url: str | None = None,
    registry_file: str | None = None,
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Pick a model from the registry, falling back to ``default``.

    Returns ``{"model": str, "source": "registry"|"default",
    "registry": <url-or-file-or-None>}``. Never raises.
    """
    fallback = (default or "").strip() or DEFAULT_MODEL
    url = registry_url if registry_url is not None else os.environ.get(REGISTRY_URL_ENV_VAR)
    file = (
        registry_file if registry_file is not None else os.environ.get(REGISTRY_FILE_ENV_VAR)
    )
    source_ref: str | None = None
    try:
        if file:
            source_ref = str(file)
            data = json.loads(Path(file).read_text(encoding="utf-8"))
        elif url:
            source_ref = str(url)
            data = _fetch_registry(str(url), timeout)
        else:
            return {"model": fallback, "source": "default", "registry": None}
        candidates = _candidates(data)
    except Exception:
        return {"model": fallback, "source": "default", "registry": source_ref}
    if not candidates:
        return {"model": fallback, "source": "default", "registry": source_ref}
    _, model = min(enumerate(candidates), key=lambda pair: (pair[1][0], pair[0]))[1]
    return {"model": model, "source": "registry", "registry": source_ref}


def select_model(
    default: str | None = None,
    registry_url: str | None = None,
    registry_file: str | None = None,
    timeout: float = 5.0,
) -> str:
    """Registry-selected model name, or ``default`` when unavailable/ineligible."""
    return select_model_info(default, registry_url, registry_file, timeout)["model"]
