from __future__ import annotations

from pydantic import BaseModel


class ItemCreate(BaseModel):
    name: str
    quantity: int
    tag: str


class LoginRequest(BaseModel):
    username: str
    password: str

