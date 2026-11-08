"""Password hashing and access tokens.

Passwords use scrypt from the standard library (memory-hard, no extra dependency). Tokens are HS256 JWTs signed
with SECRET_KEY; decoding pins the algorithm, requires an expiry, and rejects anything unsigned or tampered.
"""
import base64
import hashlib
import hmac
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import jwt

from backend.app.config import settings

# scrypt cost: N=2**15 uses about 32 MiB and ~70 ms; strong enough for logins, cheap enough to serve.
_N, _R, _P = 2 ** 15, 8, 1
_ALGORITHM = "HS256"
_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,24}$")

MIN_PASSWORD_LENGTH = 10


class AuthError(Exception):
    """A credential or token problem that callers translate into a 401."""


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def is_valid_email(email: str) -> bool:
    return bool(_EMAIL_RE.match(normalize_email(email)))


def validate_password(password: str, email: str = "") -> Optional[str]:
    """Return a human-readable problem, or None if the password is acceptable."""
    if not password or len(password) < MIN_PASSWORD_LENGTH:
        return f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
    if len(password) > 256:
        return "Password is too long."
    if email and password.strip().lower() == normalize_email(email):
        return "Password must not be the same as the email address."
    if len(set(password)) < 4:
        return "Password is too repetitive."
    return None


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=32, maxmem=128 * 1024 * 1024)
    return f"scrypt${_N}${_R}${_P}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, digest_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(digest_b64)
        actual = hashlib.scrypt(password.encode("utf-8"), salt=base64.b64decode(salt_b64), n=int(n), r=int(r), p=int(p),
                                dklen=len(expected), maxmem=128 * 1024 * 1024)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


# Used when the email is unknown so a missing account takes as long as a wrong password (no timing leak).
DUMMY_HASH = hash_password("not-a-real-password-for-timing-only")


def create_access_token(user_id: str, plan: str = "free", ttl_minutes: Optional[int] = None) -> str:
    now = datetime.now(timezone.utc)
    ttl = ttl_minutes if ttl_minutes is not None else settings.ACCESS_TOKEN_TTL_MINUTES
    claims = {"sub": user_id, "plan": plan, "typ": "access", "iat": now, "exp": now + timedelta(minutes=ttl)}
    return jwt.encode(claims, settings.SECRET_KEY, algorithm=_ALGORITHM)


def decode_access_token(token: str) -> Dict[str, Any]:
    """Return the claims of a valid access token, or raise AuthError."""
    try:
        claims = jwt.decode(token, settings.SECRET_KEY, algorithms=[_ALGORITHM], options={"require": ["exp", "sub", "iat"]})
    except jwt.PyJWTError as exc:
        raise AuthError(str(exc)) from exc
    if claims.get("typ") != "access":
        raise AuthError("wrong token type")
    return claims
