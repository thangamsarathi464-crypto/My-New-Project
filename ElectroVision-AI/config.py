"""Central settings. Values come from the .env file, never from the code."""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent / ".env")
except ImportError:  # python-dotenv not installed: fall back to real env vars
    pass

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "user": os.getenv("DB_USER", ""),
    "password": os.getenv("DB_PASSWORD", ""),
    "database": os.getenv("DB_NAME", "electronics_db"),
}

SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    raise RuntimeError(
        "SECRET_KEY is missing. Copy .env.example to .env and fill it in."
    )

# username -> {password hash, role}
USERS = {}

if os.getenv("OWNER_USERNAME") and os.getenv("OWNER_PASSWORD_HASH"):
    USERS[os.getenv("OWNER_USERNAME")] = {
        "hash": os.getenv("OWNER_PASSWORD_HASH"),
        "role": "owner",
    }

if os.getenv("SHOP_USERNAME") and os.getenv("SHOP_PASSWORD_HASH"):
    USERS[os.getenv("SHOP_USERNAME")] = {
        "hash": os.getenv("SHOP_PASSWORD_HASH"),
        "role": "shopkeeper",
    }

LOW_STOCK_LIMIT = 5
