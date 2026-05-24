from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, HttpUrl


HttpMethod = Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
TaskStatus = Literal["pending", "processing", "succeeded", "failed"]


class NotificationCreate(BaseModel):
    event_id: str = Field(min_length=1, max_length=128)
    target_url: HttpUrl
    method: HttpMethod = "POST"
    headers: dict[str, str] = Field(default_factory=dict)
    body: Any = None
    max_attempts: int = Field(default=5, ge=1, le=20)


class NotificationResponse(BaseModel):
    id: int
    event_id: str
    target_url: str
    method: str
    headers: dict[str, str] | None
    body: Any
    status: str
    attempt_count: int
    max_attempts: int
    next_retry_at: datetime | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime


class RetryResponse(BaseModel):
    id: int
    status: str
    next_retry_at: datetime | None
