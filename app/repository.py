from datetime import datetime, timedelta, timezone

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.models import NotificationTask
from app.schemas import NotificationCreate


PENDING = "pending"
PROCESSING = "processing"
SUCCEEDED = "succeeded"
FAILED = "failed"


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def create_task(db: Session, data: NotificationCreate) -> NotificationTask:
    now = utcnow()
    task = NotificationTask(
        event_id=data.event_id,
        target_url=str(data.target_url),
        method=data.method,
        headers_json=data.headers,
        body_json=data.body,
        status=PENDING,
        attempt_count=0,
        max_attempts=data.max_attempts,
        next_retry_at=now,
        last_error=None,
        created_at=now,
        updated_at=now,
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return task


def get_task(db: Session, task_id: int) -> NotificationTask | None:
    return db.get(NotificationTask, task_id)


def list_due_tasks(db: Session, limit: int) -> list[NotificationTask]:
    stmt: Select[tuple[NotificationTask]] = (
        select(NotificationTask)
        .where(NotificationTask.status == PENDING)
        .where(NotificationTask.next_retry_at <= utcnow())
        .order_by(NotificationTask.next_retry_at.asc(), NotificationTask.id.asc())
        .limit(limit)
    )
    return list(db.scalars(stmt))


def mark_processing(db: Session, task_id: int) -> NotificationTask | None:
    task = db.get(NotificationTask, task_id)
    if task is None or task.status != PENDING:
        return None
    task.status = PROCESSING
    task.updated_at = utcnow()
    db.commit()
    db.refresh(task)
    return task


def mark_succeeded(db: Session, task_id: int) -> NotificationTask | None:
    task = db.get(NotificationTask, task_id)
    if task is None:
        return None
    task.status = SUCCEEDED
    task.next_retry_at = None
    task.last_error = None
    task.updated_at = utcnow()
    db.commit()
    db.refresh(task)
    return task


def mark_retry_or_failed(db: Session, task_id: int, error: str) -> NotificationTask | None:
    task = db.get(NotificationTask, task_id)
    if task is None:
        return None

    now = utcnow()
    task.attempt_count += 1
    task.last_error = error[:4000]
    task.updated_at = now

    if task.attempt_count >= task.max_attempts:
        task.status = FAILED
        task.next_retry_at = None
    else:
        task.status = PENDING
        task.next_retry_at = now + retry_delay(task.attempt_count)

    db.commit()
    db.refresh(task)
    return task


def mark_failed(db: Session, task_id: int, error: str) -> NotificationTask | None:
    task = db.get(NotificationTask, task_id)
    if task is None:
        return None
    task.status = FAILED
    task.last_error = error[:4000]
    task.next_retry_at = None
    task.updated_at = utcnow()
    db.commit()
    db.refresh(task)
    return task


def reset_for_manual_retry(db: Session, task_id: int) -> NotificationTask | None:
    task = db.get(NotificationTask, task_id)
    if task is None:
        return None
    task.status = PENDING
    task.next_retry_at = utcnow()
    task.last_error = None
    task.updated_at = utcnow()
    db.commit()
    db.refresh(task)
    return task


def retry_delay(attempt_count: int) -> timedelta:
    seconds = min(60 * (2 ** max(attempt_count - 1, 0)), 3600)
    return timedelta(seconds=seconds)
