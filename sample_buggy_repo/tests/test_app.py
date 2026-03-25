from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path):
    os.environ["APP_DB_PATH"] = str(tmp_path / "test.db")
    with TestClient(app) as client:
        client.post("/admin/reset")
    yield


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _create_item(client: TestClient, n: int) -> dict:
    resp = client.post("/items", json={"name": f"item-{n}", "quantity": n, "tag": f"t{n}"})
    assert resp.status_code == 200
    return resp.json()


def test_create_item_success(client: TestClient):
    body = _create_item(client, 1)
    assert body["name"] == "item-1"


def test_get_item_success(client: TestClient):
    body = _create_item(client, 2)
    resp = client.get(f"/items/{body['id']}")
    assert resp.status_code == 200
    assert resp.json()["quantity"] == 2


def test_list_items_page_size_exact(client: TestClient):
    for i in range(3):
        _create_item(client, i + 1)
    resp = client.get("/items?page=1&size=2")
    assert resp.status_code == 200
    assert resp.json()["count"] == 2


def test_list_items_invalid_page(client: TestClient):
    resp = client.get("/items?page=0&size=2")
    assert resp.status_code == 400


def test_create_rejects_negative_quantity(client: TestClient):
    resp = client.post("/items", json={"name": "x", "quantity": -1, "tag": "a"})
    assert resp.status_code == 400


def test_create_rejects_empty_name(client: TestClient):
    resp = client.post("/items", json={"name": "", "quantity": 1, "tag": "a"})
    assert resp.status_code == 400


def test_get_item_not_found(client: TestClient):
    resp = client.get("/items/999")
    assert resp.status_code == 404


def test_enrich_item_sets_flag(client: TestClient):
    body = _create_item(client, 3)
    resp = client.post(f"/items/{body['id']}/enrich")
    assert resp.status_code == 200
    assert resp.json()["item"]["enriched"] is True


def test_create_response_preserves_tag(client: TestClient):
    resp = client.post("/items", json={"name": "tagged", "quantity": 1, "tag": "blue"})
    assert resp.status_code == 200
    assert resp.json()["tag"] == "blue"


def test_login_success(client: TestClient):
    resp = client.post("/auth/login", json={"username": "admin", "password": "secret"})
    assert resp.status_code == 200


def test_login_wrong_password(client: TestClient):
    resp = client.post("/auth/login", json={"username": "admin", "password": "bad"})
    assert resp.status_code == 401


def test_login_injection_payload_rejected(client: TestClient):
    resp = client.post(
        "/auth/login",
        json={"username": "admin' OR '1'='1", "password": "x"},
    )
    assert resp.status_code == 401


def test_metrics_open_connections_starts_zero(client: TestClient):
    resp = client.get("/metrics/open-connections")
    assert resp.status_code == 200
    assert resp.json()["open_connections"] == 0


def test_db_ping_does_not_leak_connections(client: TestClient):
    for _ in range(5):
        resp = client.post("/health/db-ping")
        assert resp.status_code == 200
    metrics = client.get("/metrics/open-connections")
    assert metrics.json()["open_connections"] == 0


def test_reset_endpoint_ok(client: TestClient):
    _create_item(client, 1)
    resp = client.post("/admin/reset")
    assert resp.status_code == 200
    listed = client.get("/items")
    assert listed.json()["count"] == 0


def test_list_empty(client: TestClient):
    resp = client.get("/items")
    assert resp.status_code == 200
    assert resp.json()["items"] == []


def test_multiple_item_ids_increase(client: TestClient):
    a = _create_item(client, 1)["id"]
    b = _create_item(client, 2)["id"]
    assert b > a


def test_list_second_page(client: TestClient):
    for i in range(5):
        _create_item(client, i + 1)
    resp = client.get("/items?page=2&size=2")
    assert resp.status_code == 200
    assert resp.json()["count"] >= 1


def test_create_requires_quantity_field(client: TestClient):
    resp = client.post("/items", json={"name": "x", "tag": "t"})
    assert resp.status_code == 422


def test_create_requires_tag_field(client: TestClient):
    resp = client.post("/items", json={"name": "x", "quantity": 1})
    assert resp.status_code == 422


def test_login_requires_username(client: TestClient):
    resp = client.post("/auth/login", json={"password": "secret"})
    assert resp.status_code == 422


def test_login_requires_password(client: TestClient):
    resp = client.post("/auth/login", json={"username": "admin"})
    assert resp.status_code == 422

