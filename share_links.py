"""Expiring, HMAC-signed share links for generated digest files.

Podcasts-style delivery: a digest unlocks at a scheduled time, and a share
link grants anyone-with-the-link access for a limited window (48 hours by
default) after unlock. Tokens are stdlib-only: base64url(JSON payload) +
"." + base64url(HMAC-SHA256 signature). The payload carries only the digest
file name, unlock time, and expiry -- never file contents or paths outside
the reports directory.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, Union

DEFAULT_TTL_HOURS = 48
SECRET_ENV_VAR = "DIGEST_SHARE_SECRET"


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def get_secret(secret: Optional[str] = None) -> str:
    resolved = secret or os.environ.get(SECRET_ENV_VAR, "")
    if not resolved:
        raise ValueError(f"share secret required: pass secret or set {SECRET_ENV_VAR}")
    return resolved


def is_unlocked(unlock_at: Optional[datetime], now: Optional[datetime] = None) -> bool:
    """True when the scheduled unlock time has arrived (or none was set)."""
    if unlock_at is None:
        return True
    return _aware(now or datetime.now(timezone.utc)) >= _aware(unlock_at)


@dataclass(frozen=True)
class ShareLink:
    digest: str
    unlock_at: Optional[datetime]
    expires_at: datetime
    token: str
    url: Optional[str] = None


@dataclass(frozen=True)
class ShareStatus:
    status: str  # "unlocked" | "locked" | "expired" | "invalid"
    digest: Optional[str] = None
    unlock_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None


def create_share_link(
    digest_path: Union[str, Path],
    secret: Optional[str] = None,
    unlock_at: Optional[datetime] = None,
    ttl_hours: float = DEFAULT_TTL_HOURS,
    now: Optional[datetime] = None,
    base_url: Optional[str] = None,
) -> ShareLink:
    """Create a signed token for a digest file name.

    The link expires ``ttl_hours`` after the later of now and unlock_at, so
    a link minted before the scheduled unlock still gets its full window.
    """
    if ttl_hours <= 0:
        raise ValueError("ttl_hours must be positive")
    name = Path(digest_path).name
    if not name:
        raise ValueError("digest_path must name a file")
    issued = _aware(now or datetime.now(timezone.utc))
    unlock = _aware(unlock_at) if unlock_at else None
    expires = max(issued, unlock or issued) + timedelta(hours=ttl_hours)
    payload = {
        "digest": name,
        "unlock_at": unlock.isoformat() if unlock else None,
        "expires_at": expires.isoformat(),
        "iat": issued.isoformat(),
    }
    body = _b64encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
    signature = hmac.new(get_secret(secret).encode(), body.encode(), hashlib.sha256).digest()
    token = f"{body}.{_b64encode(signature)}"
    url = f"{base_url.rstrip('/')}/share/{token}" if base_url else None
    return ShareLink(digest=name, unlock_at=unlock, expires_at=expires, token=token, url=url)


def verify_share_token(
    token: str,
    secret: Optional[str] = None,
    now: Optional[datetime] = None,
) -> ShareStatus:
    """Verify signature, then report locked / unlocked / expired."""
    try:
        body, signature = token.split(".", 1)
        expected = hmac.new(get_secret(secret).encode(), body.encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(_b64decode(signature), expected):
            return ShareStatus(status="invalid")
        payload = json.loads(_b64decode(body))
        digest = str(payload["digest"])
        expires = _aware(datetime.fromisoformat(payload["expires_at"]))
        unlock = (
            _aware(datetime.fromisoformat(payload["unlock_at"]))
            if payload.get("unlock_at")
            else None
        )
    except Exception:
        return ShareStatus(status="invalid")
    if Path(digest).name != digest:
        return ShareStatus(status="invalid")
    current = _aware(now or datetime.now(timezone.utc))
    if current >= expires:
        return ShareStatus("expired", digest, unlock, expires)
    if not is_unlocked(unlock, current):
        return ShareStatus("locked", digest, unlock, expires)
    return ShareStatus("unlocked", digest, unlock, expires)


def resolve_shared_digest(
    token: str,
    reports_dir: Union[str, Path],
    secret: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Path:
    """Return the digest path for a valid, unlocked, unexpired token."""
    status = verify_share_token(token, secret=secret, now=now)
    if status.status == "invalid":
        raise ValueError("invalid share link")
    if status.status == "locked":
        raise PermissionError(f"digest unlocks at {status.unlock_at.isoformat()}")
    if status.status == "expired":
        raise PermissionError(f"share link expired at {status.expires_at.isoformat()}")
    path = Path(reports_dir) / str(status.digest)
    if not path.is_file():
        raise FileNotFoundError(f"digest not found: {status.digest}")
    return path
