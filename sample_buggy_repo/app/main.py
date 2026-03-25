from __future__ import annotations

from fastapi import FastAPI, HTTPException

from . import db, security, service
from .models import ItemCreate, LoginRequest

app = FastAPI(title="Sample Buggy Service")


@app.on_event("startup")
def _startup() -> None:
    db.init_db()


@app.post("/items")
def create_item(payload: ItemCreate) -> dict:
    try:
        item_id = service.create_item(payload.name, payload.quantity, payload.tag)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    row = service.get_item(item_id)
    if row is None:
        raise HTTPException(status_code=500, detail="item create failed")
    return service.to_api_item(row)


@app.get("/items")
def list_items(page: int = 1, size: int = 10) -> dict:
    if page < 1 or size < 1:
        raise HTTPException(status_code=400, detail="invalid pagination")
    rows = service.list_items(page, size)
    return {"items": [service.to_api_item(r) for r in rows], "count": len(rows)}


@app.get("/items/{item_id}")
def get_item(item_id: int) -> dict:
    row = service.get_item(item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="not found")
    return service.to_api_item(row)


@app.post("/items/{item_id}/enrich")
async def enrich_item(item_id: int) -> dict:
    row = service.get_item(item_id)
    if row is None:
        raise HTTPException(status_code=404, detail="not found")
    payload = service.to_api_item(row)
    # BUG 3: missing await.
    enriched = await service.enrich_item_async(payload)
    return {"item": enriched}


@app.post("/auth/login")
def login(payload: LoginRequest) -> dict:
    ok = security.authenticate(payload.username, payload.password)
    if not ok:
        raise HTTPException(status_code=401, detail="invalid credentials")
    return {"token": "ok-token"}


@app.post("/admin/reset")
def reset() -> dict:
    service.reset_items()
    return {"ok": True}


@app.get("/metrics/open-connections")
def open_connections() -> dict:
    return {"open_connections": db.OPEN_CONNECTIONS}


@app.post("/health/db-ping")
def db_ping() -> dict:
    count = service.leak_ping()
    return {"open_connections": count}
