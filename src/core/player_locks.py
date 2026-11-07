"""Khoá asyncio dùng chung cho các thao tác player/inventory.

V72.2: dùng re-entrant lock theo asyncio Task để service có thể gọi lồng nhau
mà không tự deadlock (ví dụ buy -> đồng bộ inventory -> inventory_lock lần nữa).
"""
from __future__ import annotations

import asyncio
from collections import defaultdict
from contextlib import asynccontextmanager


class ReentrantAsyncLock:
    def __init__(self):
        self._lock = asyncio.Lock()
        self._owner: asyncio.Task | None = None
        self._depth = 0

    def locked(self) -> bool:
        return self._lock.locked()

    async def acquire(self) -> bool:
        task = asyncio.current_task()
        if task is not None and self._owner is task:
            self._depth += 1
            return True
        await self._lock.acquire()
        self._owner = task
        self._depth = 1
        return True

    def release(self) -> None:
        task = asyncio.current_task()
        if self._owner is not task:
            raise RuntimeError("ReentrantAsyncLock release bởi task không sở hữu lock")
        self._depth -= 1
        if self._depth <= 0:
            self._depth = 0
            self._owner = None
            self._lock.release()

    async def __aenter__(self):
        await self.acquire()
        return self

    async def __aexit__(self, exc_type, exc, tb):
        self.release()
        return False


_player_locks: dict[int, ReentrantAsyncLock] = defaultdict(ReentrantAsyncLock)
_inventory_locks: dict[int, ReentrantAsyncLock] = defaultdict(ReentrantAsyncLock)


def player_lock(user_id: int) -> ReentrantAsyncLock:
    return _player_locks[int(user_id)]


def inventory_lock(user_id: int) -> ReentrantAsyncLock:
    return _inventory_locks[int(user_id)]


@asynccontextmanager
async def lock_players(*user_ids: int, inventory: bool = False):
    """Khoá nhiều player theo thứ tự cố định để tránh deadlock hai chiều."""
    ids = sorted({int(x) for x in user_ids})
    locks = [inventory_lock(x) if inventory else player_lock(x) for x in ids]
    try:
        for lock in locks:
            await lock.acquire()
        yield
    finally:
        for lock in reversed(locks):
            lock.release()
