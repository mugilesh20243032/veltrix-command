"""Accounts, tokens, the global auth gate, rate limiting and the startup safety checks."""
import base64
import json
import time

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine
from starlette.websockets import WebSocketDisconnect

from backend.app.api import auth as auth_api
from backend.app.api.routes import get_session
from backend.app.config import DEFAULT_SECRET_KEY, Settings, cors_origin_list, settings, validate_security_settings
from backend.app.main import app
from backend.app.models.entities import User
from backend.app.security import auth
from backend.app.security.rate_limit import SlidingWindowLimiter

SECRET = "unit-test-secret-" + "k" * 40
GOOD_PASSWORD = "correct horse battery"


@pytest.fixture
def client(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)

    def override():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = override
    monkeypatch.setattr(settings, "SECRET_KEY", SECRET)
    monkeypatch.setattr(settings, "AUTH_MODE", "off")
    auth_api.login_limiter.clear()
    auth_api.register_limiter.clear()
    c = TestClient(app)
    c.engine = engine
    yield c
    app.dependency_overrides.pop(get_session, None)
    auth_api.login_limiter.clear()
    auth_api.register_limiter.clear()


def _register(client, email="ada@example.com", password=GOOD_PASSWORD):
    return client.post("/api/auth/register", json={"email": email, "password": password})


# ── passwords ────────────────────────────────────────────────────────────────

def test_password_hash_verifies_and_is_salted():
    h1, h2 = auth.hash_password(GOOD_PASSWORD), auth.hash_password(GOOD_PASSWORD)
    assert h1 != h2 and auth.verify_password(GOOD_PASSWORD, h1) and auth.verify_password(GOOD_PASSWORD, h2)
    assert not auth.verify_password("wrong password!", h1)
    assert GOOD_PASSWORD not in h1


def test_verify_rejects_malformed_hashes():
    for junk in ("", "plain", "scrypt$1$2", "bcrypt$1$1$1$a$b", "scrypt$x$y$z$a$b"):
        assert auth.verify_password("anything-long-enough", junk) is False


@pytest.mark.parametrize("password,fragment", [
    ("short", "at least"), ("aaaaaaaaaaaa", "repetitive"), ("ada@example.com", "email"),
])
def test_weak_passwords_are_rejected(password, fragment):
    assert fragment in auth.validate_password(password, "ada@example.com")


def test_good_password_passes():
    assert auth.validate_password(GOOD_PASSWORD, "ada@example.com") is None


# ── tokens ───────────────────────────────────────────────────────────────────

def test_token_round_trip():
    claims = auth.decode_access_token(auth.create_access_token("u1", "pro"))
    assert claims["sub"] == "u1" and claims["plan"] == "pro" and claims["typ"] == "access"


def test_expired_token_is_rejected():
    with pytest.raises(auth.AuthError):
        auth.decode_access_token(auth.create_access_token("u1", ttl_minutes=-1))


def test_token_signed_with_another_key_is_rejected():
    forged = jwt.encode({"sub": "u1", "iat": int(time.time()), "exp": int(time.time()) + 600, "typ": "access"}, "attacker-key" * 4, algorithm="HS256")
    with pytest.raises(auth.AuthError):
        auth.decode_access_token(forged)


def test_alg_none_token_is_rejected():
    def seg(obj):
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()
    unsigned = f"{seg({'alg': 'none', 'typ': 'JWT'})}.{seg({'sub': 'admin', 'iat': 1, 'exp': 9999999999, 'typ': 'access'})}."
    with pytest.raises(auth.AuthError):
        auth.decode_access_token(unsigned)


def test_tampered_payload_is_rejected():
    head, _payload, sig = auth.create_access_token("u1").split(".")
    evil = base64.urlsafe_b64encode(json.dumps({"sub": "admin", "iat": 1, "exp": 9999999999, "typ": "access"}).encode()).rstrip(b"=").decode()
    with pytest.raises(auth.AuthError):
        auth.decode_access_token(f"{head}.{evil}.{sig}")


def test_wrong_token_type_is_rejected():
    refresh = jwt.encode({"sub": "u1", "iat": int(time.time()), "exp": int(time.time()) + 600, "typ": "refresh"}, SECRET, algorithm="HS256")
    with pytest.raises(auth.AuthError):
        auth.decode_access_token(refresh)


# ── register / login / me ────────────────────────────────────────────────────

def test_register_login_and_me(client, monkeypatch):
    r = _register(client)
    assert r.status_code == 201 and r.json()["user"]["email"] == "ada@example.com" and r.json()["user"]["plan"] == "free"
    assert "password" not in json.dumps(r.json()).lower()

    login = client.post("/api/auth/login", json={"email": "ADA@Example.com ", "password": GOOD_PASSWORD})
    assert login.status_code == 200
    token = login.json()["access_token"]

    monkeypatch.setattr(settings, "AUTH_MODE", "optional")   # real identities apply (off = everyone is the local owner)
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200 and me.json()["email"] == "ada@example.com"


def test_passwords_are_never_stored_in_clear(client):
    _register(client)
    with Session(client.engine) as s:
        stored = s.exec(__import__("sqlmodel").select(User)).first().password_hash
    assert GOOD_PASSWORD not in stored and stored.startswith("scrypt$")


def test_duplicate_email_is_rejected_case_insensitively(client):
    assert _register(client).status_code == 201
    assert _register(client, email="ADA@example.com").status_code == 409


def test_register_validates_input(client):
    assert _register(client, email="not-an-email").status_code == 422
    assert _register(client, password="short").status_code == 422


def test_wrong_password_and_unknown_user_look_identical(client):
    _register(client)
    wrong = client.post("/api/auth/login", json={"email": "ada@example.com", "password": "not the password"})
    unknown = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "not the password"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_inactive_account_cannot_log_in(client):
    _register(client)
    with Session(client.engine) as s:
        user = s.exec(__import__("sqlmodel").select(User)).first()
        user.is_active = False
        s.add(user)
        s.commit()
    assert client.post("/api/auth/login", json={"email": "ada@example.com", "password": GOOD_PASSWORD}).status_code == 401


def test_login_is_rate_limited_per_address_and_email(client):
    _register(client)
    bad = {"email": "ada@example.com", "password": "wrong password!!"}
    for _ in range(5):
        assert client.post("/api/auth/login", json=bad).status_code == 401
    blocked = client.post("/api/auth/login", json=bad)
    assert blocked.status_code == 429 and int(blocked.headers["Retry-After"]) >= 1
    # even the right password is refused while locked out
    assert client.post("/api/auth/login", json={"email": "ada@example.com", "password": GOOD_PASSWORD}).status_code == 429
    # a different account is not affected
    assert client.post("/api/auth/login", json={"email": "other@example.com", "password": "whatever long"}).status_code == 401


def test_successful_login_clears_the_failure_count(client):
    _register(client)
    for _ in range(3):
        client.post("/api/auth/login", json={"email": "ada@example.com", "password": "wrong password!!"})
    assert client.post("/api/auth/login", json={"email": "ada@example.com", "password": GOOD_PASSWORD}).status_code == 200
    for _ in range(5):
        assert client.post("/api/auth/login", json={"email": "ada@example.com", "password": "wrong password!!"}).status_code == 401


def test_registration_is_rate_limited(client):
    for i in range(10):
        assert _register(client, email=f"user{i}@example.com").status_code == 201
    assert _register(client, email="one-too-many@example.com").status_code == 429


# ── the global gate ──────────────────────────────────────────────────────────

def test_everything_is_open_when_auth_is_off(client):
    assert client.get("/api/agents").status_code == 200
    me = client.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["plan"] == "owner"


def test_required_mode_blocks_anonymous_requests(client, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_MODE", "required")
    blocked = client.get("/api/agents")
    assert blocked.status_code == 401 and blocked.headers["WWW-Authenticate"] == "Bearer"
    assert client.get("/api/insights/runtime").status_code == 401
    assert client.post("/api/conversations", json={"message": "hi"}).status_code == 401
    assert client.delete("/api/tasks").status_code == 401


def test_required_mode_keeps_health_and_auth_public(client, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_MODE", "required")
    assert client.get("/api/system/health").status_code == 200
    assert _register(client).status_code == 201


def test_required_mode_accepts_a_valid_token_and_rejects_bad_ones(client, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_MODE", "required")
    token = _register(client).json()["access_token"]
    assert client.get("/api/agents", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert client.get("/api/agents", headers={"Authorization": "Bearer garbage"}).status_code == 401
    assert client.get("/api/agents", headers={"Authorization": f"Basic {token}"}).status_code == 401
    expired = auth.create_access_token("someone", ttl_minutes=-5)
    assert client.get("/api/agents", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


def test_a_token_in_the_query_string_is_not_accepted_for_http(client, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_MODE", "required")
    token = _register(client).json()["access_token"]
    assert client.get(f"/api/agents?token={token}").status_code == 401


def test_optional_mode_allows_anonymous_but_me_requires_a_user(client, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_MODE", "optional")
    assert client.get("/api/agents").status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_websocket_is_gated_in_required_mode(client, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_MODE", "required")
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/telemetry"):
            pass


def test_websocket_accepts_a_token_query_parameter(client, monkeypatch):
    monkeypatch.setattr(settings, "AUTH_MODE", "required")
    token = _register(client).json()["access_token"]
    with client.websocket_connect(f"/ws/telemetry?token={token}") as ws:
        assert "telemetry" in ws.receive_json()


# ── CORS ─────────────────────────────────────────────────────────────────────

def test_cors_allows_only_listed_origins(client):
    ok = client.options("/api/agents", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    bad = client.options("/api/agents", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in bad.headers


def test_cors_list_never_contains_a_wildcard():
    s = Settings(CORS_ORIGINS="*, https://app.example.com ,")
    assert cors_origin_list(s) == ["https://app.example.com"]


# ── startup safety ───────────────────────────────────────────────────────────

def _settings(**kw):
    return Settings(**{"ENV": "development", "AUTH_MODE": "off", "SECRET_KEY": DEFAULT_SECRET_KEY, **kw})


def test_local_development_may_use_the_default_secret():
    validate_security_settings(_settings())


@pytest.mark.parametrize("kw", [{"AUTH_MODE": "required"}, {"AUTH_MODE": "optional"}, {"ENV": "production"}, {"ENV": "staging"}])
def test_hosted_modes_refuse_the_default_secret(kw):
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        validate_security_settings(_settings(**kw))


def test_hosted_modes_refuse_a_short_secret():
    with pytest.raises(RuntimeError):
        validate_security_settings(_settings(AUTH_MODE="required", SECRET_KEY="too-short"))


def test_hosted_mode_accepts_a_strong_secret():
    validate_security_settings(_settings(AUTH_MODE="required", SECRET_KEY=SECRET))


def test_unknown_auth_mode_is_rejected():
    with pytest.raises(RuntimeError, match="AUTH_MODE"):
        validate_security_settings(_settings(AUTH_MODE="sometimes"))


# ── rate limiter ─────────────────────────────────────────────────────────────

def test_sliding_window_limiter():
    now = [100.0]
    lim = SlidingWindowLimiter(max_events=3, window_seconds=10, clock=lambda: now[0])
    assert [lim.hit("a")[0] for _ in range(3)] == [True, True, True]
    allowed, retry = lim.hit("a")
    assert allowed is False and retry == pytest.approx(10.0)
    assert lim.hit("b")[0] is True                      # keys are independent
    now[0] += 10.1
    assert lim.hit("a")[0] is True                      # the window slid
    lim.reset("a")
    assert lim.peek("a") == (True, 0.0)
