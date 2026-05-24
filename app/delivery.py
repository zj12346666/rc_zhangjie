import httpx
from pydantic import BaseModel

from app.models import NotificationTask


class DeliveryResult(BaseModel):
    succeeded: bool
    retryable: bool = False
    error: str | None = None


def should_retry_status(status_code: int) -> bool:
    return status_code in {408, 429} or 500 <= status_code <= 599


async def deliver(task: NotificationTask, timeout_seconds: float) -> DeliveryResult:
    headers = task.headers_json or {}
    method = task.method.upper()

    try:
        async with httpx.AsyncClient(timeout=timeout_seconds) as client:
            response = await client.request(
                method=method,
                url=task.target_url,
                headers=headers,
                json=task.body_json if method != "GET" else None,
                params=task.body_json if method == "GET" and isinstance(task.body_json, dict) else None,
            )
    except httpx.HTTPError as exc:
        return DeliveryResult(
            succeeded=False,
            retryable=True,
            error=f"http_error: {exc.__class__.__name__}: {exc}",
        )

    if 200 <= response.status_code <= 299:
        return DeliveryResult(succeeded=True)

    if should_retry_status(response.status_code):
        return DeliveryResult(
            succeeded=False,
            retryable=True,
            error=f"retryable_status: {response.status_code}",
        )

    return DeliveryResult(
        succeeded=False,
        retryable=False,
        error=f"non_retryable_status: {response.status_code}",
    )
