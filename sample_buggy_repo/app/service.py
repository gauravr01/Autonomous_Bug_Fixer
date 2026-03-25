from __future__ import annotations

import asyncio
import sqlite3

from . import db


def create_item(name: str, quantity: int, tag: str) -> int:
    if not name:
        raise ValueError("name cannot be empty")
    # BUG 2: missing name validation; empty string accepted.
    if quantity < 0:
        raise ValueError("quantity must be >= 0")
    conn = db.connect()
    try:
        cur = conn.execute(
            "INSERT INTO items (name, quantity, tag) VALUES (?, ?, ?)",
            (name, quantity, tag),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        db.close(conn)


def get_item(item_id: int) -> sqlite3.Row | None:
    conn = db.connect()
    try:
        cur = conn.execute("SELECT id, name, quantity, tag FROM items WHERE id = ?", (item_id,))
        return cur.fetchone()
    finally:
        db.close(conn)


def list_items(page: int, size: int) -> list[sqlite3.Row]:
    conn = db.connect()
    try:
        cur = conn.execute("SELECT id, name, quantity, tag FROM items ORDER BY id")
        rows = list(cur.fetchall())
    finally:
        db.close(conn)
    start = (page - 1) * size
    # BUG 1: off-by-one, should be start + size
    end = start + size
    return rows[start:end]


def to_api_item(row: sqlite3.Row) -> dict:
    # BUG 4: data transformation drops/corrupts tag.
    return {
        "id": row["id"],
        "name": row["name"],
        "quantity": row["quantity"],
        "tag": row["tag"],
    }


async def enrich_item_async(payload: dict) -> dict:
    await asyncio.sleep(0.001)
    updated = dict(payload)
    updated["enriched"] = True
    return updated


def reset_items() -> None:
    conn = db.connect()
    try:
        conn.execute("DELETE FROM items")
        conn.commit()
    finally:
        db.close(conn)


def leak_ping() -> int:
    # BUG 6: resource leak, connection never closed.
    conn = db.connect()
    try:
        conn.execute("SELECT 1").fetchone()
        return db.OPEN_CONNECTIONS
    finally:
        db.close(conn)
