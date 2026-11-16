"""Write the sample files the manual test cases need into one account's own workspace folder.

    docker exec -w /app ai_org_backend python -m backend.app.make_fixtures user1@veltrix.test

The files come from the verification suites (backend/app/verification/suites), so the manual test plan and the automated checks
use exactly the same material. Safe to run again: it overwrites only these sample files.
"""
import logging
import sys

logging.disable(logging.CRITICAL)

from sqlmodel import select

from backend.app.main import get_db_session
from backend.app.models.entities import User
from backend.app.security.auth import normalize_email
from backend.app.tools.impl._common import workspace_dir
from backend.app.verification.runner import write_fixtures
from backend.app.verification.store import SUITES_DIR


def main(argv) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    email = normalize_email(argv[1])
    with get_db_session() as session:
        user = session.exec(select(User).where(User.email == email)).first()
    if not user:
        print(f"No account with the email {email}. Create it first (python -m backend.app.manage create-user ...).")
        return 1
    folder = workspace_dir(user.id)
    written, clashes = {}, []
    for suite_file in sorted(SUITES_DIR.glob("*.yaml")):
        for case in _cases(suite_file):
            for rel, content in (case.get("files") or {}).items():
                if rel in written and written[rel] != content:
                    clashes.append(rel)
                written[rel] = content
            write_fixtures(case, folder)
    print(f"Wrote {len(written)} sample files (and any audio/image fixtures) into the workspace of {email}.")
    print(f"Folder inside the container: {folder}")
    if clashes:
        print("Warning: these paths are used by more than one case with different content (the last one wins):", ", ".join(sorted(set(clashes))))
    return 0


def _cases(path):
    import yaml
    return yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]


if __name__ == "__main__":
    sys.exit(main(sys.argv))
