from __future__ import annotations

import os
import sqlite3
from pathlib import Path

OPEN_CONNECTIONS = 0


def db_path() -> Path:
    return Path(os.getenv("APP_DB_PATH", "app.db")).resolve()


def connect() -> sqlite3.Connection:
    global OPEN_CONNECTIONS
    conn = sqlite3.connect(str(db_path()), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    OPEN_CONNECTIONS += 1
    return conn


def close(conn: sqlite3.Connection) -> None:
    global OPEN_CONNECTIONS
    conn.close()
    OPEN_CONNECTIONS -= 1


def init_db() -> None:
    conn = connect()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                tag TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT OR IGNORE INTO users (id, username, password) VALUES (1, 'admin', 'secret')"
        )
        conn.commit()
    finally:
        close(conn)

