"""Action traces emitted by app.py digest / share-link actions."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app  # noqa: E402
from share_links import create_share_link  # noqa: E402
from traces import read_traces  # noqa: E402

SECRET = "test-secret-for-traces"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for var in ("LOOP_REGISTRY_URL", "LOOP_REGISTRY_FILE", "MODEL_NAME"):
        monkeypatch.delenv(var, raising=False)


def run_main(monkeypatch, argv):
    monkeypatch.setattr(sys, "argv", ["app.py", *argv])
    app.main()


def test_monthly_digest_emits_trace(tmp_path, monkeypatch, capsys):
    trace_path = tmp_path / "traces.jsonl"
    monkeypatch.setenv("LOOP_TRACE_PATH", str(trace_path))
    monkeypatch.setattr(app, "run_monthly_digest", lambda month=None, fortune500_path=None: "# digest")
    output = tmp_path / "reports" / "2026-12.md"
    run_main(monkeypatch, ["--monthly", "--month", "2026-12", "--output", str(output)])
    assert output.read_text(encoding="utf-8") == "# digest"
    assert "Report written" in capsys.readouterr().out
    traces = read_traces(trace_path)
    assert len(traces) == 1
    assert traces[0]["repo"] == "ai-stock-earnings-agent"
    assert traces[0]["pillar"] == "operate"
    assert traces[0]["event"] == "digest.generated"
    assert traces[0]["payload"] == {
        "output": "2026-12.md",
        "monthly": True,
        "month": "2026-12",
        "bytes": len("# digest"),
    }


def test_share_link_created_trace_never_contains_token(tmp_path, monkeypatch, capsys):
    trace_path = tmp_path / "traces.jsonl"
    monkeypatch.setenv("LOOP_TRACE_PATH", str(trace_path))
    monkeypatch.setenv("DIGEST_SHARE_SECRET", SECRET)
    run_main(
        monkeypatch,
        ["--output", str(tmp_path / "2026-12.md"), "--share-link", "--unlock-at", "2027-01-01T12:00:00Z"],
    )
    printed = capsys.readouterr().out
    traces = read_traces(trace_path)
    assert [t["event"] for t in traces] == ["share_link.created"]
    assert traces[0]["payload"]["digest"] == "2026-12.md"
    assert traces[0]["payload"]["ttl_hours"] == 48
    token = printed.splitlines()[0].strip()
    assert token and token not in trace_path.read_text(encoding="utf-8")


def test_share_link_resolved_and_failed_traces(tmp_path, monkeypatch, capsys):
    trace_path = tmp_path / "traces.jsonl"
    monkeypatch.setenv("LOOP_TRACE_PATH", str(trace_path))
    monkeypatch.setenv("DIGEST_SHARE_SECRET", SECRET)
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "2026-12.md").write_text("# digest", encoding="utf-8")
    link = create_share_link("2026-12.md", secret=SECRET)
    run_main(
        monkeypatch,
        ["--output", "unused", "--verify-share-token", link.token, "--reports-dir", str(reports)],
    )
    assert "2026-12.md" in capsys.readouterr().out
    with pytest.raises(ValueError):
        run_main(
            monkeypatch,
            ["--output", "unused", "--verify-share-token", "bad.token", "--reports-dir", str(reports)],
        )
    traces = read_traces(trace_path)
    assert [t["event"] for t in traces] == ["share_link.resolved", "share_link.resolve_failed"]
    assert traces[0]["payload"] == {"digest": "2026-12.md"}
    assert traces[1]["severity"] == "warning"


def test_unwritable_trace_path_never_breaks_digest(tmp_path, monkeypatch):
    monkeypatch.setenv("LOOP_TRACE_PATH", str(tmp_path))  # a directory
    monkeypatch.setattr(app, "run_monthly_digest", lambda month=None, fortune500_path=None: "# ok")
    output = tmp_path / "out.md"
    run_main(monkeypatch, ["--monthly", "--output", str(output)])
    assert output.read_text(encoding="utf-8") == "# ok"


def test_cli_registry_and_trace_flags_set_env(tmp_path, monkeypatch):
    import os

    trace_path = tmp_path / "flag-traces.jsonl"
    monkeypatch.setattr(app, "run_monthly_digest", lambda month=None, fortune500_path=None: "# ok")
    run_main(
        monkeypatch,
        [
            "--monthly",
            "--output",
            str(tmp_path / "out.md"),
            "--model",
            "flag-model",
            "--registry-file",
            str(tmp_path / "registry.json"),
            "--trace-path",
            str(trace_path),
        ],
    )
    assert os.environ["MODEL_NAME"] == "flag-model"
    assert os.environ["LOOP_REGISTRY_FILE"].endswith("registry.json")
    assert [t["event"] for t in read_traces(trace_path)] == ["digest.generated"]
    for var in ("MODEL_NAME", "LOOP_REGISTRY_FILE", "LOOP_TRACE_PATH"):
        monkeypatch.delenv(var, raising=False)
