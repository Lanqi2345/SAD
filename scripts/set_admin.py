"""Grant management privileges to an explicitly named, registered account."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import select

from app.models import User
from app.repositories.db import SessionLocal


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("email")
    args = parser.parse_args()
    with SessionLocal.begin() as db:
        account = db.scalar(select(User).where(User.email == args.email.strip().lower()).with_for_update())
        if not account:
            parser.error("register this account first")
        account.admin = True


if __name__ == "__main__":
    main()

