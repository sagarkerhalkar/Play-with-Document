"""Admin commands for Next Topper Studio.

Run from the app folder with the app's Python, for example:
    .venv\\Scripts\\python.exe manage.py stats
    .venv\\Scripts\\python.exe manage.py users
    .venv\\Scripts\\python.exe manage.py grant-premium someone@example.com 30
    .venv\\Scripts\\python.exe manage.py reset-password someone@example.com
"""
from __future__ import annotations

import datetime as dt
import getpass
import sys

import accounts


def _fmt(ts: int) -> str:
    return dt.datetime.fromtimestamp(ts).strftime("%d %b %Y") if ts else "-"


def main(argv: list[str]) -> int:
    if not argv or argv[0] in {"-h", "--help", "help"}:
        print(__doc__)
        return 0
    cmd, args = argv[0], argv[1:]
    if cmd == "stats":
        s = accounts.stats()
        print(f"Users: {s['users']}\nPremium users: {s['premium_users']}\nTotal paid: Rs {s['revenue_inr']:.2f}")
        return 0
    if cmd == "users":
        for u in accounts.list_users():
            premium = _fmt(u["premium_until"]) if u["premium_until"] > dt.datetime.now().timestamp() else "free"
            print(f"{u['id']:>5}  {u['email']:<40} {premium:<12} joined {_fmt(u['created_at'])}")
        return 0
    if cmd == "grant-premium" and len(args) == 2:
        user = accounts.get_user_by_email(args[0])
        if not user:
            print("No account with that email.")
            return 1
        until = accounts.extend_premium(user.id, int(args[1]))
        print(f"Premium for {user.email} now lasts until {_fmt(until)}.")
        return 0
    if cmd == "reset-password" and len(args) == 1:
        user = accounts.get_user_by_email(args[0])
        if not user:
            print("No account with that email.")
            return 1
        pw = getpass.getpass("New password (min 8 characters): ")
        accounts.set_password(user.id, pw)
        print("Password changed. Tell the user their new password and ask them to change it after logging in.")
        return 0
    print("Unknown command. Run: python manage.py help")
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except accounts.AuthError as exc:
        print(exc)
        sys.exit(1)
