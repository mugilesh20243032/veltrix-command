"""The account command line: creating administrators and users, and the throw-away test accounts."""
import pytest
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from backend.app import manage
from backend.app.config import settings
from backend.app.models.entities import User
from backend.app.security.auth import verify_password

PASSWORD = "correct horse battery"


@pytest.fixture
def session(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        monkeypatch.setattr(manage, "_session", lambda: Session(engine))
        yield s


def run(*argv):
    return manage.main(list(argv))


def users(session):
    session.expire_all()
    return {u.email: u for u in session.exec(select(User)).all()}


def test_an_administrator_and_a_user_get_different_roles(session, capsys):
    run("create-user", "--email", "Boss@Example.com", "--password", PASSWORD, "--admin", "--name", "Boss")
    run("create-user", "--email", "ann@example.com", "--password", PASSWORD)
    found = users(session)
    assert found["boss@example.com"].plan == "owner" and found["ann@example.com"].plan == "free"
    assert verify_password(PASSWORD, found["ann@example.com"].password_hash) and PASSWORD not in found["ann@example.com"].password_hash
    assert "administrator" in capsys.readouterr().out


@pytest.mark.parametrize("email,password,fragment", [("not-an-email", PASSWORD, "valid email"), ("a@example.com", "short", "at least"),
                                                      ("a@example.com", "aaaaaaaaaaaa", "repetitive")])
def test_bad_input_is_refused_and_creates_nothing(session, email, password, fragment):
    with pytest.raises(SystemExit) as stop:
        run("create-user", "--email", email, "--password", password)
    assert fragment in str(stop.value) and users(session) == {}


def test_the_same_email_cannot_be_created_twice(session):
    run("create-user", "--email", "ann@example.com", "--password", PASSWORD)
    with pytest.raises(SystemExit, match="already exists"):
        run("create-user", "--email", "ANN@example.com", "--password", PASSWORD)


def test_promote_demote_and_deactivate(session):
    run("create-user", "--email", "ann@example.com", "--password", PASSWORD)
    run("promote", "--email", "ann@example.com")
    assert users(session)["ann@example.com"].plan == "owner"
    run("demote", "--email", "ann@example.com")
    assert users(session)["ann@example.com"].plan == "free"
    run("deactivate", "--email", "ann@example.com")
    assert users(session)["ann@example.com"].is_active is False
    run("deactivate", "--email", "ann@example.com", "--reactivate")
    assert users(session)["ann@example.com"].is_active is True
    with pytest.raises(SystemExit, match="No account"):
        run("promote", "--email", "nobody@example.com")


def test_set_password_replaces_the_hash(session):
    run("create-user", "--email", "ann@example.com", "--password", PASSWORD)
    run("set-password", "--email", "ann@example.com", "--password", "another long passphrase")
    assert verify_password("another long passphrase", users(session)["ann@example.com"].password_hash)
    assert not verify_password(PASSWORD, users(session)["ann@example.com"].password_hash)


def test_test_accounts_have_one_admin_two_users_and_random_passwords(session, capsys):
    run("seed-test-accounts")
    found = users(session)
    assert [(e, u.plan) for e, u in sorted(found.items())] == [("admin@veltrix.test", "owner"), ("user1@veltrix.test", "free"), ("user2@veltrix.test", "free")]
    out = capsys.readouterr().out
    passwords = [line.split("password: ")[1].strip() for line in out.splitlines() if "password: " in line]
    assert len(passwords) == 3 and len(set(passwords)) == 3
    assert all(verify_password(p, u.password_hash) for p, (_, u) in zip(passwords, sorted(found.items())))


def test_seeding_twice_never_changes_an_existing_password(session, capsys):
    run("seed-test-accounts")
    before = {e: u.password_hash for e, u in users(session).items()}
    capsys.readouterr()
    run("seed-test-accounts")
    assert {e: u.password_hash for e, u in users(session).items()} == before
    assert "already exists" in capsys.readouterr().out


def test_test_accounts_are_refused_on_a_production_setup(session, monkeypatch):
    monkeypatch.setattr(settings, "ENV", "production")
    with pytest.raises(SystemExit, match="Refusing"):
        run("seed-test-accounts")
    assert users(session) == {}


def test_listing_shows_roles_without_any_password_material(session, capsys):
    run("create-user", "--email", "boss@example.com", "--password", PASSWORD, "--admin")
    capsys.readouterr()
    run("list-users")
    out = capsys.readouterr().out
    assert "boss@example.com" in out and "admin" in out and "scrypt" not in out and PASSWORD not in out
