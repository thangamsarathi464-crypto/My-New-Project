"""Make a password hash for the .env file.

Run:  python make_password.py
"""
import getpass

from werkzeug.security import generate_password_hash

password = getpass.getpass("New password: ")
if len(password) < 6:
    raise SystemExit("Use at least 6 characters.")

print("\nPaste this into .env (keep the single quotes):\n")
print(f"'{generate_password_hash(password, method='pbkdf2:sha256')}'")
