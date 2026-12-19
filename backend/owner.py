"""Local account creation, reset and emergency session revocation."""
import argparse
import getpass
from backend.db import connection, migrate
from backend.security import hash_password, normalize_email


def provision(email, password, reset=False):
    email, stored = normalize_email(email), hash_password(password)
    with connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(75203403)")
        existing = conn.execute("SELECT id FROM owner_account WHERE id=1").fetchone()
        if existing and not reset:
            raise ValueError("Owner exists. Use reset-owner.")
        if existing:
            conn.execute("UPDATE owner_account SET email=%s,password_hash=%s WHERE id=1", (email, stored))
        else:
            conn.execute("INSERT INTO owner_account VALUES (1,%s,%s)", (email, stored))
        conn.execute("DELETE FROM sessions")
        conn.execute("UPDATE login_throttle SET failures=0,window_start=now() WHERE id=1")


def revoke_sessions():
    with connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(75203403)")
        conn.execute("DELETE FROM sessions")
        conn.execute("UPDATE login_throttle SET failures=0,window_start=now() WHERE id=1")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["create-owner","reset-owner","revoke-sessions","migrate"])
    command = parser.parse_args().command
    migrate()
    if command == "migrate":
        print("Migrations applied.")
    elif command == "revoke-sessions":
        revoke_sessions()
        print("Sessions revoked.")
    else:
        try:
            email = input("Owner email: ")
            password = getpass.getpass("Password (12–128 characters): ")
            if password != getpass.getpass("Repeat password: "):
                raise ValueError("Passwords do not match")
            provision(email, password, reset=command=="reset-owner")
        except ValueError as exc:
            parser.exit(1, str(exc)+"\n")
        print("Owner saved; previous sessions revoked.")


if __name__ == "__main__":
    main()
