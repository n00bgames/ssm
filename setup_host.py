"""Run from a trusted terminal. The web server has no initial registration route."""
import argparse
from contextlib import closing
import getpass
import sqlite3
import sys
import warnings

import ssm_auth as auth
from seed_analytics import connect


def main():
    parser = argparse.ArgumentParser(description="Set up the SSM host account.")
    parser.add_argument("--db", default="seed.sqlite3")
    parser.add_argument("--reset-password", action="store_true", help="Reset an existing host and revoke its sessions")
    args = parser.parse_args()
    if not sys.stdin.isatty():
        parser.error("Use an interactive terminal. Do not pipe credentials.")
    warnings.simplefilter("error", getpass.GetPassWarning)
    try:
        with closing(connect(args.db)) as db:
            auth.initialize(db)
            if auth.ready(db) != args.reset_password:
                parser.error("Host already configured. Use --reset-password for recovery."
                             if not args.reset_password else "Create the host first.")
            username = input("Host username: ")
            email = "" if args.reset_password else input("Host email (optional): ")
            auth.profile(username, email)
            password = getpass.getpass("New password (15–256 characters): ")
            if password != getpass.getpass("Confirm password: "):
                parser.error("Passwords do not match.")
            auth.setup_host(db, username, password, email, reset=args.reset_password)
    except (ValueError, getpass.GetPassWarning, sqlite3.Error, EOFError) as exc:
        parser.error(str(exc))
    print("Host password reset. Sign in again." if args.reset_password else "Host created. Sign in to manage access.")


if __name__ == "__main__":
    main()
