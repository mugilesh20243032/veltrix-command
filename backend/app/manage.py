"""Account management from the command line (run inside the backend container).

    python -m backend.app.manage create-user  --email you@example.com --admin [--name "You"] [--password ...]
    python -m backend.app.manage create-user  --email friend@example.com
    python -m backend.app.manage list-users
    python -m backend.app.manage set-password --email you@example.com
    python -m backend.app.manage promote      --email you@example.com      (make an administrator)
    python -m backend.app.manage demote       --email you@example.com
    python -m backend.app.manage deactivate   --email you@example.com      (cannot log in; --reactivate undoes it)
    python -m backend.app.manage seed-test-accounts                        (development only)

Without --password the password is asked for without echo. The "admin" role is the account plan "owner".
"""
import argparse
import getpass
import secrets
import sys

from sqlmodel import Session, SQLModel, select

from backend.app.config import settings
from backend.app.models.entities import User
from backend.app.security.auth import hash_password, is_valid_email, normalize_email, validate_password

ADMIN_PLAN = "owner"
USER_PLAN = "free"
TEST_ACCOUNTS = (("admin@veltrix.test", "Test Admin", True), ("user1@veltrix.test", "Test User One", False),
                 ("user2@veltrix.test", "Test User Two", False))


def _session() -> Session:
    from backend.app.main import engine
    from backend.app.models.schema_upgrade import upgrade_schema
    SQLModel.metadata.create_all(engine)
    upgrade_schema(engine)
    return Session(engine)


def _find(session: Session, email: str) -> User:
    user = session.exec(select(User).where(User.email == normalize_email(email))).first()
    if not user:
        raise SystemExit(f"No account with the email {normalize_email(email)}.")
    return user


def create_user(session: Session, email: str, password: str, admin: bool = False, name: str = "") -> User:
    email = normalize_email(email)
    if not is_valid_email(email):
        raise SystemExit("That is not a valid email address.")
    problem = validate_password(password, email)
    if problem:
        raise SystemExit(problem)
    if session.exec(select(User).where(User.email == email)).first():
        raise SystemExit(f"An account for {email} already exists.")
    user = User(email=email, password_hash=hash_password(password), display_name=name.strip() or None,
                plan=ADMIN_PLAN if admin else USER_PLAN)
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def _ask_password(confirm: bool = True) -> str:
    first = getpass.getpass("Password: ")
    if confirm and getpass.getpass("Repeat password: ") != first:
        raise SystemExit("The passwords do not match.")
    return first


def seed_test_accounts(session: Session) -> list:
    """Admin plus two ordinary users with random passwords, for trying the login screens. Never on a production setup."""
    if settings.ENV.lower() in {"production", "prod", "staging"}:
        raise SystemExit("Refusing to create throw-away test accounts when ENV is production/staging.")
    made = []
    for email, name, admin in TEST_ACCOUNTS:
        if session.exec(select(User).where(User.email == email)).first():
            made.append((email, None, admin))
            continue
        password = secrets.token_urlsafe(12) + "-Aa1"
        create_user(session, email, password, admin=admin, name=name)
        made.append((email, password, admin))
    return made


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="manage", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("create-user", "set-password", "promote", "demote", "deactivate"):
        p = sub.add_parser(name)
        p.add_argument("--email", required=True)
        if name in ("create-user", "set-password"):
            p.add_argument("--password", help="omit to be asked without echo")
        if name == "create-user":
            p.add_argument("--admin", action="store_true")
            p.add_argument("--name", default="")
        if name == "deactivate":
            p.add_argument("--reactivate", action="store_true")
    sub.add_parser("list-users")
    sub.add_parser("seed-test-accounts")
    args = parser.parse_args(argv)

    with _session() as session:
        if args.command == "create-user":
            user = create_user(session, args.email, args.password or _ask_password(), admin=args.admin, name=args.name)
            print(f"Created {'administrator' if args.admin else 'user'} {user.email}")
        elif args.command == "set-password":
            user = _find(session, args.email)
            password = args.password or _ask_password()
            problem = validate_password(password, user.email)
            if problem:
                raise SystemExit(problem)
            user.password_hash = hash_password(password)
            session.add(user)
            session.commit()
            print(f"Password changed for {user.email}")
        elif args.command in ("promote", "demote"):
            user = _find(session, args.email)
            user.plan = ADMIN_PLAN if args.command == "promote" else USER_PLAN
            session.add(user)
            session.commit()
            print(f"{user.email} is now {'an administrator' if user.plan == ADMIN_PLAN else 'an ordinary user'}. "
                  "Tokens already issued keep the old role until they expire; sign in again.")
        elif args.command == "deactivate":
            user = _find(session, args.email)
            user.is_active = bool(args.reactivate)
            session.add(user)
            session.commit()
            print(f"{user.email} {'can log in again' if user.is_active else 'can no longer log in'}.")
        elif args.command == "list-users":
            rows = session.exec(select(User).order_by(User.created_at)).all()
            if not rows:
                print("No accounts yet. Create one with: python -m backend.app.manage create-user --email you@example.com --admin")
            for u in rows:
                print(f"{u.email:36} {'admin' if u.plan == ADMIN_PLAN else 'user ':5} {'active' if u.is_active else 'DISABLED'}  {u.display_name or ''}")
        elif args.command == "seed-test-accounts":
            for email, password, admin in seed_test_accounts(session):
                role = "admin" if admin else "user "
                print(f"{role}  {email:24} " + (f"password: {password}" if password else "(already exists, password unchanged)"))
            print("\nThese are for local testing only. Change or deactivate them before hosting.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
