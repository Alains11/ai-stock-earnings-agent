"""Unit tests for registry-driven model selection (model_registry.py)."""

import io
import json
import sys
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import model_registry  # noqa: E402
from model_registry import DEFAULT_MODEL, select_model, select_model_info  # noqa: E402

DEFAULT = "fallback-model:latest"


@pytest.fixture(autouse=True)
def clean_registry_env(monkeypatch):
    monkeypatch.delenv("LOOP_REGISTRY_URL", raising=False)
    monkeypatch.delenv("LOOP_REGISTRY_FILE", raising=False)


def write_registry(tmp_path, data):
    path = tmp_path / "registry.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def test_no_registry_falls_back_to_default():
    assert select_model(default=DEFAULT) == DEFAULT
    assert select_model() == DEFAULT_MODEL
    assert select_model_info(default=DEFAULT) == {
        "model": DEFAULT,
        "source": "default",
        "registry": None,
    }


@pytest.mark.parametrize(
    "data,expected",
    [
        ({"model": "m1", "status": "promoted"}, "m1"),
        ({"model_name": "m2", "gate_passed": True}, "m2"),
        ({"name": "m3", "state": "active"}, "m3"),
        ({"model": {"name": "m4"}, "status": "promoted"}, "m4"),
        ({"active": {"model": "m5", "status": "promoted"}}, "m5"),
        ({"active_model": "m6"}, "m6"),
        ({"model": "m7"}, "m7"),  # bare active record, no gate fields
        ({"model": "m8", "gate": {"passed": True}}, "m8"),
        ([{"model": "m9", "promoted": True}], "m9"),
        ({"models": [{"model": "m10", "gate_status": "passed"}]}, "m10"),
    ],
)
def test_flexible_shapes_select_eligible_model(tmp_path, data, expected):
    path = write_registry(tmp_path, data)
    info = select_model_info(default=DEFAULT, registry_file=path)
    assert info == {"model": expected, "source": "registry", "registry": path}


@pytest.mark.parametrize(
    "data",
    [
        {"model": "m1", "status": "candidate"},
        {"model": "m1", "gate_passed": False},
        {"model": "m1", "status": "promoted", "gate_passed": False},
        {"active": {"model": "m1", "status": "failed"}},
        [{"model": "m1"}],  # list entries need an explicit gate marker
        {"models": [{"model": "m1", "status": "pending"}]},
        {"model": "m1", "status": "promoted", "repo": "other-repo"},
        {"model": "m1", "status": "promoted", "pillar": "verify"},
        {"status": "promoted"},  # no model name anywhere
        "just-a-string",
        42,
    ],
)
def test_ineligible_or_malformed_falls_back(tmp_path, data):
    path = write_registry(tmp_path, data)
    assert select_model(default=DEFAULT, registry_file=path) == DEFAULT


def test_promoted_beats_gate_passed_and_order_breaks_ties(tmp_path):
    data = {
        "models": [
            {"model": "gate-only", "gate_passed": True},
            {"model": "promoted-first", "status": "promoted"},
            {"model": "promoted-second", "status": "promoted"},
        ]
    }
    assert select_model(default=DEFAULT, registry_file=write_registry(tmp_path, data)) == "promoted-first"


def test_missing_and_corrupt_file_fall_back(tmp_path):
    assert select_model(default=DEFAULT, registry_file=str(tmp_path / "nope.json")) == DEFAULT
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert select_model(default=DEFAULT, registry_file=str(bad)) == DEFAULT


def test_env_file_and_url_precedence(tmp_path, monkeypatch):
    path = write_registry(tmp_path, {"model": "from-file", "status": "promoted"})
    monkeypatch.setenv("LOOP_REGISTRY_FILE", path)
    monkeypatch.setenv("LOOP_REGISTRY_URL", "http://registry.invalid")
    assert select_model(default=DEFAULT) == "from-file"  # file wins over URL


def test_registry_url_fetches_active_endpoint(monkeypatch):
    seen = {}

    class FakeResponse(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout=None):
        seen["url"] = request.full_url
        seen["timeout"] = timeout
        return FakeResponse(json.dumps({"model": "from-url", "status": "promoted"}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    assert select_model(default=DEFAULT, registry_url="http://registry.example:8000/") == "from-url"
    assert seen["url"] == "http://registry.example:8000/api/registry/active"
    # A URL already ending in the active path is used as-is.
    select_model(default=DEFAULT, registry_url="http://registry.example/api/registry/active")
    assert seen["url"] == "http://registry.example/api/registry/active"


def test_registry_url_failure_falls_back(monkeypatch):
    def boom(request, timeout=None):
        raise OSError("connection refused")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    info = select_model_info(default=DEFAULT, registry_url="http://registry.example")
    assert info["model"] == DEFAULT
    assert info["source"] == "default"


def test_config_wiring_uses_registry_then_default(tmp_path, monkeypatch):
    import config

    monkeypatch.delenv("MODEL_NAME", raising=False)
    assert config.get_model_config()["model_name"] == DEFAULT_MODEL
    assert config.get_model_config()["model_source"] == "default"

    path = write_registry(tmp_path, {"model": "registry-model", "status": "promoted"})
    monkeypatch.setenv("LOOP_REGISTRY_FILE", path)
    cfg = config.get_model_config()
    assert cfg["model_name"] == "registry-model"
    assert cfg["model_source"] == "registry"

    # MODEL_NAME is the fallback default when the registry has nothing eligible.
    monkeypatch.setenv("MODEL_NAME", "env-model")
    monkeypatch.setenv(
        "LOOP_REGISTRY_FILE",
        write_registry(tmp_path, {"model": "candidate", "status": "candidate"}),
    )
    assert config.get_model_config()["model_name"] == "env-model"
    assert model_registry.REPO == "ai-stock-earnings-agent"
