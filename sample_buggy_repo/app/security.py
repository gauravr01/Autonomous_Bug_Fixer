from __future__ import annotations

from . import db


def authenticate(username: str, password: str) -> bool:
    conn = db.connect()
    try:
        # BUG 5: SQL injection vulnerability.
        sql = "SELECT id FROM users WHERE username = ? AND password = ?"
        row = conn.execute(sql, (username, password)).fetchone()
        return row is not None
    finally:
        db.close(conn)
