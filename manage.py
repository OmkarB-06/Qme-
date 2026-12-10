#!/usr/bin/env python3
"""Administration commands.

  python manage.py create-superadmin --email you@example.com --name "Your Name"
  python manage.py reset-admin-password --email you@example.com
  python manage.py list-admins
  python manage.py migrate
  python manage.py send-test-mail --to you@example.com

Passwords are typed at a hidden prompt (or supplied through the QME_ADMIN_PASSWORD environment variable
for automation) and stored only as salted hashes.
"""
import argparse
import getpass
import os
import sys

from werkzeug.security import generate_password_hash

from backend import config, db, mailer
from backend.security import iso, password_problem, valid_email


def _password(email, name):
    pw = os.environ.get("QME_ADMIN_PASSWORD")
    if not pw:
        pw = getpass.getpass("Password (10-128 characters): ")
        if pw != getpass.getpass("Repeat password: "):
            sys.exit("Passwords do not match.")
    problem = password_problem(pw, email=email, name=name)
    if problem:
        sys.exit(problem)
    return pw


def create_superadmin(a):
    email = a.email.strip().lower()
    if not valid_email(email):
        sys.exit("Enter a valid e-mail address.")
    pw = _password(email, a.name)
    with db.transaction() as data:
        members = data["admin_content"].setdefault("admin_members", [])
        if any(m["email"] == email for m in members):
            sys.exit("An administrator with this e-mail already exists. Use reset-admin-password.")
        from backend import permissions as P
        members.append({"id": db.next_counter(data, "admin_members"), "name": a.name.strip(), "email": email, "password_hash": generate_password_hash(pw),
                        "role": "super_admin", "permissions": list(P.ALL_PERMISSIONS), "active": True, "epoch": 0, "created_at": iso(), "created_by": "manage.py"})
        db.log_admin(data, "manage.py", "Created Super Admin", email)
    print("Super Admin created: %s  ->  sign in at /admin/login" % email)


def reset_password(a):
    email = a.email.strip().lower()
    pw = _password(email, "")
    with db.transaction() as data:
        m = next((x for x in data["admin_content"].get("admin_members", []) if x["email"] == email), None)
        if not m:
            sys.exit("No such administrator.")
        m["password_hash"], m["epoch"] = generate_password_hash(pw), m.get("epoch", 0) + 1
        db.log_admin(data, "manage.py", "Reset admin password", email)
    print("Password updated; existing sessions for that admin were ended.")


def list_admins(_a):
    for m in db.read()["admin_content"].get("admin_members", []):
        print("%-4s %-32s %-12s %s" % (m["id"], m["email"], m["role"], "active" if m.get("active", True) else "disabled"))
    if config.ADMIN_EMAIL:
        print("env  %-32s super_admin   (bootstrap account from ADMIN_EMAIL)" % config.ADMIN_EMAIL)


def migrate(_a):
    print("Schema version:", db.init())


def send_test_mail(a):
    ok, err = mailer.send_mail(a.to, "Question Me test e-mail", "If you can read this, e-mail delivery works.")
    print("Sent." if ok else "Failed: " + err)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("create-superadmin"); s.add_argument("--email", required=True); s.add_argument("--name", required=True); s.set_defaults(fn=create_superadmin)
    s = sub.add_parser("reset-admin-password"); s.add_argument("--email", required=True); s.set_defaults(fn=reset_password)
    s = sub.add_parser("list-admins"); s.set_defaults(fn=list_admins)
    s = sub.add_parser("migrate"); s.set_defaults(fn=migrate)
    s = sub.add_parser("send-test-mail"); s.add_argument("--to", required=True); s.set_defaults(fn=send_test_mail)
    args = p.parse_args()
    args.fn(args)
