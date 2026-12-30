"""Passwords, JWT tokens, rate limiting and the admin guard."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
from collections import deque
from typing import Annotated

import jwt
from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from .config import settings, utcnow
from .db import get_db
from .models import Player

PBKDF2_ROUNDS = 150_000


# ------------------------------------------------------------------ passwords
def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), PBKDF2_ROUNDS)
    return digest.hex(), salt


def verify_password(password: str, pass_hash: str, salt: str) -> bool:
    digest, _ = hash_password(password, salt)
    return hmac.compare_digest(digest, pass_hash)


# --------------------------------------------------------------------- tokens
def issue_token(player: Player) -> str:
    now = int(time.time())
    payload = {
        "sub": player.id,
        "gst": bool(player.is_guest),
        "iat": now,
        "exp": now + settings.jwt_ttl_days * 86400,
        "iss": "deepdive",
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def read_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=["HS256"], issuer="deepdive")
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail={"code": "token_expired"}) from exc
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail={"code": "bad_token"}) from exc


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail={"code": "missing_token"})
    return authorization.split(" ", 1)[1].strip()


def current_player(
    authorization: Annotated[str | None, Header()] = None,
    db: Session = Depends(get_db),
) -> Player:
    claims = read_token(_bearer(authorization))
    player = db.get(Player, str(claims.get("sub", "")))
    if player is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail={"code": "unknown_player"})
    return player


PlayerDep = Annotated[Player, Depends(current_player)]


def require_admin(x_admin_token: Annotated[str | None, Header()] = None) -> None:
    if not settings.admin_token:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail={"code": "admin_disabled"})
    if not x_admin_token or not hmac.compare_digest(x_admin_token, settings.admin_token):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail={"code": "bad_admin_token"})


# -------------------------------------------------------------- rate limiting
_buckets: dict[str, deque] = {}
_MAX_BUCKETS = 20000


def _hit(key: str, limit: int) -> bool:
    now = time.time()
    bucket = _buckets.get(key)
    if bucket is None:
        if len(_buckets) > _MAX_BUCKETS:      # keep memory flat on a tiny instance
            _buckets.clear()
        bucket = deque()
        _buckets[key] = bucket
    while bucket and now - bucket[0] > settings.rl_window_seconds:
        bucket.popleft()
    if len(bucket) >= limit:
        return False
    bucket.append(now)
    return True


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[0].strip()[:46]
    return (request.client.host if request.client else "")[:46]


def rate_limit(request: Request, kind: str) -> None:
    limits = {
        "read": settings.rl_read_per_minute,
        "write": settings.rl_write_per_minute,
        "submit": settings.rl_submit_per_minute,
        "auth": 20,
    }
    limit = limits.get(kind, 60)
    if not _hit(f"{kind}:{client_ip(request)}", limit):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                            detail={"code": "rate_limited", "retry_after": settings.rl_window_seconds})


def reset_rate_limits() -> None:
    """Used by the test suite."""
    _buckets.clear()


# ------------------------------------------------------------------ helpers
def new_player_id() -> str:
    return "p_" + os.urandom(9).hex()


def touch(player: Player) -> None:
    player.last_seen = utcnow()
