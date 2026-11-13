"""Account endpoints: register, login, who am I."""
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from backend.app.api.routes import get_session
from backend.app.config import settings
from backend.app.models.entities import User
from backend.app.security.auth import (
    DUMMY_HASH, create_access_token, hash_password, is_valid_email, normalize_email, validate_password, verify_password,
)
from backend.app.security.dependencies import Principal, require_user
from backend.app.security.rate_limit import SlidingWindowLimiter

logger = logging.getLogger(__name__)
auth_router = APIRouter(prefix="/auth", tags=["Auth"])

# Brute-force and signup-abuse protection (per client address, and per address+email for logins).
login_limiter = SlidingWindowLimiter(max_events=5, window_seconds=60)
register_limiter = SlidingWindowLimiter(max_events=10, window_seconds=3600)


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


class RegisterRequest(Credentials):
    display_name: str = Field(default="", max_length=80)


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _public(user: User) -> dict:
    return {"id": user.id, "email": user.email, "display_name": user.display_name, "plan": user.plan}


def _token_response(user: User) -> dict:
    return {
        "access_token": create_access_token(user.id, user.plan),
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_TTL_MINUTES * 60,
        "user": _public(user),
    }


def _too_many(retry_after: float) -> HTTPException:
    return HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts. Try again later.",
                         headers={"Retry-After": str(int(retry_after) + 1)})


@auth_router.get("/mode")
def auth_mode():
    """What the sign-in screen needs before anyone is signed in: whether to ask for a login at all, and whether to offer sign-up."""
    return {"mode": settings.AUTH_MODE, "login_required": settings.AUTH_MODE == "required",
            "registration_open": settings.ALLOW_REGISTRATION}


@auth_router.post("/register", status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, request: Request, session: Session = Depends(get_session)):
    allowed, retry = register_limiter.hit(_client_ip(request))
    if not allowed:
        raise _too_many(retry)

    if not settings.ALLOW_REGISTRATION:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sign-up is closed on this server.")
    email = normalize_email(body.email)
    if not is_valid_email(email):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Enter a valid email address.")
    problem = validate_password(body.password, email)
    if problem:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, problem)
    if session.exec(select(User).where(User.email == email)).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.")

    owners = {normalize_email(e) for e in settings.OWNER_EMAILS.split(",") if e.strip()}
    user = User(email=email, password_hash=hash_password(body.password), display_name=body.display_name.strip() or None,
                plan="owner" if email in owners else "free")
    session.add(user)
    session.commit()
    session.refresh(user)
    logger.info("Registered user %s", user.id)
    return _token_response(user)


@auth_router.post("/login")
def login(body: Credentials, request: Request, session: Session = Depends(get_session)):
    email = normalize_email(body.email)
    key = f"{_client_ip(request)}|{email}"
    allowed, retry = login_limiter.peek(key)
    if not allowed:
        raise _too_many(retry)

    user = session.exec(select(User).where(User.email == email)).first()
    # Always run one scrypt verification so a missing account is not distinguishable by response time.
    ok = verify_password(body.password, user.password_hash if user else DUMMY_HASH)
    if not (user and ok and user.is_active):
        login_limiter.hit(key)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password.", headers={"WWW-Authenticate": "Bearer"})

    login_limiter.reset(key)
    user.last_login_at = datetime.now(timezone.utc)
    session.add(user)
    session.commit()
    return _token_response(user)


@auth_router.get("/me")
def me(principal: Principal = Depends(require_user), session: Session = Depends(get_session)):
    if principal.is_local_owner:
        return {"id": principal.user_id, "email": principal.email, "display_name": "Local owner", "plan": principal.plan}
    user = session.get(User, principal.user_id)
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Account not found.", headers={"WWW-Authenticate": "Bearer"})
    return _public(user)
