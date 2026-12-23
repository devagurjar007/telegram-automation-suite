"""Common pagination and response schemas."""

from __future__ import annotations

from pydantic import BaseModel


class PageResponse[T](BaseModel):
    items: list[T]
    total: int
    limit: int
    offset: int


class MessageResponse(BaseModel):
    message: str
