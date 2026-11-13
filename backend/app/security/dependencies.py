"""FastAPI dependencies for authentication.

AUTH_MODE decides how strict the API is:
  off       local development: nobody logs in, every request acts as the local owner
  optional  a valid token identifies the user; anonymous requests are allowed (public demo)
  required  every route except health and /auth/* needs a valid token (hosted product)
"""
from dataclasses import dataclass
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.requests import HTTPConnection
from sqlmodel import Session

from backend.app.config import settings
from backend.app.security.auth import AuthError, decode_access_token

# Reachable without a token even when AUTH_MODE=required.
PUBLIC_PATH_PREFIXES = ("/api/auth/", "/api/system/health", "/docs", "/openapi.json", "/redoc")


@dataclass(frozen=True)
class Principal:
    """Who is making the request."""
    user_id: str
    email: str
    plan: str
    is_local_owner: bool = False
    is_anonymous: bool = False


LOCAL_OWNER = Principal(user_id="local", email="local@localhost", plan="owner", is_local_owner=True)
ANONYMOUS = Principal(user_id="anonymous", email="", plan="anonymous", is_anonymous=True)


def _bearer_token(conn: HTTPConnection) -> Optional[str]:
    header = conn.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip() or None
    if conn.scope.get("type") == "websocket":
        # Browsers cannot set headers on WebSocket connections, so allow the token as a query parameter there only.
        return conn.query_params.get("token")
    return None


def _unauthorized(detail: str = "Authentication required") -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"})


def principal_from_request(conn: HTTPConnection) -> Optional[Principal]:
    """Resolve the caller from the token alone (no database access). None if there is no valid token."""
    token = _bearer_token(conn)
    if not token:
        return None
    try:
        claims = decode_access_token(token)
    except AuthError:
        return None
    return Principal(user_id=claims["sub"], email="", plan=claims.get("plan", "free"))


def auth_gate(conn: HTTPConnection) -> None:
    """Router-level gate. Only enforces anything when AUTH_MODE=required."""
    if settings.AUTH_MODE != "required":
        return
    path = conn.scope.get("path", "")
    if path.startswith(PUBLIC_PATH_PREFIXES):
        return
    if principal_from_request(conn) is None:
        raise _unauthorized()


def current_principal(conn: HTTPConnection) -> Principal:
    """Who is calling, honouring AUTH_MODE. Use this in routes that need an identity."""
    if settings.AUTH_MODE == "off":
        return LOCAL_OWNER
    principal = principal_from_request(conn)
    if principal is not None:
        return principal
    if settings.AUTH_MODE == "optional":
        return ANONYMOUS
    raise _unauthorized()


def require_user(principal: Principal = Depends(current_principal)) -> Principal:
    """Like current_principal, but anonymous callers are rejected even in optional mode."""
    if principal.is_anonymous:
        raise _unauthorized()
    return principal


def require_admin(principal: Principal = Depends(current_principal)) -> Principal:
    """Platform-owner routes (self-improvement, governance, system telemetry). They act on the platform itself, not on one
    user's data, so an ordinary account must never reach them. 401 when not signed in, 403 when signed in without the plan."""
    if principal.is_anonymous:
        raise _unauthorized()
    if not (principal.is_local_owner or principal.plan == "owner"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This area is for the platform owner.")
    return principal
