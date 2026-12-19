import logging

import mysql.connector

from config import DB_CONFIG

logger = logging.getLogger(__name__)


def get_db_connection():
    """Return a MySQL connection, or None if the database is unreachable."""
    try:
        return mysql.connector.connect(**DB_CONFIG)
    except mysql.connector.Error as error:
        logger.error("Database connection error: %s", error)
        return None
