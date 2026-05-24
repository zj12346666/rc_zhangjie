import asyncio
import contextlib
import logging

from app.config import get_settings
from app.database import SessionLocal
from app.delivery import deliver
from app.repository import list_due_tasks, mark_failed, mark_processing, mark_retry_or_failed, mark_succeeded


logger = logging.getLogger(__name__)


class DeliveryWorker:
    def __init__(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self._stopped = asyncio.Event()

    def start(self) -> None:
        if self._task is None:
            self._stopped.clear()
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        self._stopped.set()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _run(self) -> None:
        settings = get_settings()
        while not self._stopped.is_set():
            try:
                await self.run_once()
            except Exception:
                logger.exception("delivery worker loop failed")
            await asyncio.sleep(settings.worker_interval_seconds)

    async def run_once(self) -> None:
        settings = get_settings()
        with SessionLocal() as db:
            tasks = list_due_tasks(db, settings.max_claim_batch_size)

        for task in tasks:
            with SessionLocal() as db:
                claimed = mark_processing(db, task.id)
            if claimed is None:
                continue

            result = await deliver(claimed, settings.http_timeout_seconds)

            with SessionLocal() as db:
                if result.succeeded:
                    mark_succeeded(db, claimed.id)
                elif result.retryable:
                    mark_retry_or_failed(db, claimed.id, result.error or "unknown_error")
                else:
                    mark_failed(db, claimed.id, result.error or "unknown_error")


worker = DeliveryWorker()
