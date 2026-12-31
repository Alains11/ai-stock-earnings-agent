"""Unit tests for expiring share links and scheduled unlock."""

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from share_links import (
    create_share_link,
    is_unlocked,
    resolve_shared_digest,
    verify_share_token,
)

NOW = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)
SECRET = "test-secret"


def test_unlocked_link_round_trip():
    link = create_share_link("reports/2026-12.md", secret=SECRET, now=NOW)
    assert link.expires_at == NOW + timedelta(hours=48)
    status = verify_share_token(link.token, secret=SECRET, now=NOW)
    assert status.status == "unlocked"
    assert status.digest == "2026-12.md"


def test_locked_until_scheduled_unlock_then_full_window():
    unlock = NOW + timedelta(days=2)
    link = create_share_link("2026-12.md", secret=SECRET, unlock_at=unlock, now=NOW)
    assert link.expires_at == unlock + timedelta(hours=48)
    assert verify_share_token(link.token, secret=SECRET, now=NOW).status == "locked"
    assert verify_share_token(link.token, secret=SECRET, now=unlock).status == "unlocked"


def test_expired_after_ttl():
    link = create_share_link("2026-12.md", secret=SECRET, ttl_hours=1, now=NOW)
    later = NOW + timedelta(hours=1)
    assert verify_share_token(link.token, secret=SECRET, now=later).status == "expired"


def test_tampered_and_wrong_secret_are_invalid():
    link = create_share_link("2026-12.md", secret=SECRET, now=NOW)
    body, sig = link.token.split(".", 1)
    assert verify_share_token(f"{body}x.{sig}", secret=SECRET, now=NOW).status == "invalid"
    assert verify_share_token(link.token, secret="other", now=NOW).status == "invalid"
    assert verify_share_token("not-a-token", secret=SECRET, now=NOW).status == "invalid"


def test_is_unlocked():
    assert is_unlocked(None, NOW)
    assert is_unlocked(NOW, NOW)
    assert not is_unlocked(NOW + timedelta(seconds=1), NOW)


def test_resolve_shared_digest(tmp_path):
    (tmp_path / "2026-12.md").write_text("# digest", encoding="utf-8")
    link = create_share_link("2026-12.md", secret=SECRET, now=NOW)
    assert resolve_shared_digest(link.token, tmp_path, secret=SECRET, now=NOW).name == "2026-12.md"
    locked = create_share_link(
        "2026-12.md", secret=SECRET, unlock_at=NOW + timedelta(days=1), now=NOW
    )
    with pytest.raises(PermissionError):
        resolve_shared_digest(locked.token, tmp_path, secret=SECRET, now=NOW)
    missing = create_share_link("nope.md", secret=SECRET, now=NOW)
    with pytest.raises(FileNotFoundError):
        resolve_shared_digest(missing.token, tmp_path, secret=SECRET, now=NOW)


def test_secret_from_env(monkeypatch):
    monkeypatch.setenv("DIGEST_SHARE_SECRET", SECRET)
    link = create_share_link("2026-12.md", now=NOW, base_url="https://example.com/")
    assert link.url.startswith("https://example.com/share/")
    assert verify_share_token(link.token, now=NOW).status == "unlocked"
    monkeypatch.delenv("DIGEST_SHARE_SECRET")
    with pytest.raises(ValueError):
        create_share_link("2026-12.md", now=NOW)
