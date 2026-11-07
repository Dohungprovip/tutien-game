"""Rate limiter nhẹ trong RAM cho các endpoint dễ bị spam.

Không dùng Redis để giữ deployment đơn giản. Khi chạy nhiều worker, mỗi worker có quota riêng.
"""
from __future__ import annotations

import asyncio
import time
from collections import defaultdict, deque


class SlidingWindowRateLimiter:
    def __init__(self):
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()
        self._last_cleanup = 0.0

    async def allow(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - max(1, int(window_seconds))
        async with self._lock:
            q = self._hits[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= max(1, int(limit)):
                retry = max(1, int(window_seconds - (now - q[0])))
                return False, retry
            q.append(now)
            # Dọn key rỗng định kỳ, tránh RAM tăng vô hạn do IP ngẫu nhiên.
            if now - self._last_cleanup > 300:
                self._last_cleanup = now
                empty = []
                for k, dq in self._hits.items():
                    while dq and dq[0] <= now - 600:
                        dq.popleft()
                    if not dq:
                        empty.append(k)
                for k in empty:
                    self._hits.pop(k, None)
            return True, 0

    async def is_blocked(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        """V102: chỉ kiểm tra, không tính thêm lượt."""
        now = time.monotonic()
        cutoff = now - max(1, int(window_seconds))
        async with self._lock:
            q = self._hits.get(key)
            if not q:
                return False, 0
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= max(1, int(limit)):
                return True, max(1, int(window_seconds - (now - q[0])))
            return False, 0

    async def record(self, key: str) -> None:
        async with self._lock:
            self._hits[key].append(time.monotonic())

    async def reset(self, key: str) -> None:
        async with self._lock:
            self._hits.pop(key, None)
