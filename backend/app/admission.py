"""Bound the number of active and waiting model inferences per worker."""

from __future__ import annotations

import asyncio

from app.errors import ServiceBusy


class InferenceAdmission:
    """A semaphore plus a bounded admission count prevents unlimited waiters."""

    def __init__(self, concurrency: int, queue_limit: int, wait_seconds: float) -> None:
        self._semaphore = asyncio.Semaphore(concurrency)
        self._lock = asyncio.Lock()
        self._max_admitted = concurrency + queue_limit
        self._wait_seconds = wait_seconds
        self._admitted = 0
        self._has_permit = False

    async def __aenter__(self) -> InferenceAdmission:
        async with self._lock:
            if self._admitted >= self._max_admitted:
                raise ServiceBusy()
            self._admitted += 1
        try:
            if self._wait_seconds == 0:
                if self._semaphore.locked():
                    raise TimeoutError
                await self._semaphore.acquire()
            else:
                await asyncio.wait_for(self._semaphore.acquire(), timeout=self._wait_seconds)
            self._has_permit = True
            return self
        except TimeoutError as exc:
            await self._decrement_admitted()
            raise ServiceBusy() from exc
        except BaseException:
            await self._decrement_admitted()
            raise

    async def __aexit__(self, exc_type: object, exc: object, traceback: object) -> None:
        if self._has_permit:
            self._semaphore.release()
            self._has_permit = False
        await self._decrement_admitted()

    async def _decrement_admitted(self) -> None:
        async with self._lock:
            self._admitted -= 1
