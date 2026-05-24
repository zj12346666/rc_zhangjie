from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import Base, engine, get_db
from app.models import NotificationTask
from app.repository import create_task, get_task, reset_for_manual_retry
from app.schemas import NotificationCreate, NotificationResponse, RetryResponse
from app.worker import worker


def to_response(task: NotificationTask) -> NotificationResponse:
    return NotificationResponse(
        id=task.id,
        event_id=task.event_id,
        target_url=task.target_url,
        method=task.method,
        headers=task.headers_json,
        body=task.body_json,
        status=task.status,
        attempt_count=task.attempt_count,
        max_attempts=task.max_attempts,
        next_retry_at=task.next_retry_at,
        last_error=task.last_error,
        created_at=task.created_at,
        updated_at=task.updated_at,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    if get_settings().worker_enabled:
        worker.start()
    yield
    await worker.stop()


app = FastAPI(
    title="API Notification Service",
    description="MVP service for reliable HTTP notification delivery.",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post(
    "/notifications",
    response_model=NotificationResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def submit_notification(payload: NotificationCreate, db: Session = Depends(get_db)) -> NotificationResponse:
    task = create_task(db, payload)
    return to_response(task)


@app.get("/notifications/{task_id}", response_model=NotificationResponse)
def read_notification(task_id: int, db: Session = Depends(get_db)) -> NotificationResponse:
    task = get_task(db, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="notification task not found")
    return to_response(task)


@app.post("/notifications/{task_id}/retry", response_model=RetryResponse)
def retry_notification(task_id: int, db: Session = Depends(get_db)) -> RetryResponse:
    task = reset_for_manual_retry(db, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="notification task not found")
    return RetryResponse(id=task.id, status=task.status, next_retry_at=task.next_retry_at)
