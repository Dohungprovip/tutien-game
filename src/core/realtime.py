"""Realtime event hub cho WebSocket.

Hub chỉ giữ connection trong RAM; dữ liệu game vẫn lấy từ SQLite/API bình thường.
Khi WebSocket lỗi/mất kết nối, frontend tự rơi về polling nên không ảnh hưởng gameplay.
"""
from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from typing import Any

from fastapi import WebSocket

LOGGER = logging.getLogger("tutien.realtime")


class RealtimeHub:
    def __init__(self) -> None:
        self._users: dict[int, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def connect(self, user_id: int, websocket: WebSocket) -> None:
        async with self._lock:
            self._users[int(user_id)].add(websocket)

    async def disconnect(self, user_id: int, websocket: WebSocket) -> None:
        async with self._lock:
            sockets = self._users.get(int(user_id))
            if not sockets:
                return
            sockets.discard(websocket)
            if not sockets:
                self._users.pop(int(user_id), None)

    async def _safe_send(self, websocket: WebSocket, payload: dict[str, Any]) -> bool:
        try:
            await websocket.send_json(payload)
            return True
        except Exception:
            return False

    async def send_user(self, user_id: int, payload: dict[str, Any]) -> int:
        uid = int(user_id)
        async with self._lock:
            sockets = list(self._users.get(uid, ()))
        if not sockets:
            return 0
        results = await asyncio.gather(*(self._safe_send(ws, payload) for ws in sockets))
        dead = [ws for ws, ok in zip(sockets, results) if not ok]
        if dead:
            async with self._lock:
                current = self._users.get(uid)
                if current:
                    for ws in dead:
                        current.discard(ws)
                    if not current:
                        self._users.pop(uid, None)
        return sum(1 for ok in results if ok)

    async def broadcast(self, payload: dict[str, Any]) -> int:
        async with self._lock:
            snapshot = [(uid, ws) for uid, sockets in self._users.items() for ws in sockets]
        if not snapshot:
            return 0
        results = await asyncio.gather(*(self._safe_send(ws, payload) for _, ws in snapshot))
        dead = [(uid, ws) for (uid, ws), ok in zip(snapshot, results) if not ok]
        if dead:
            async with self._lock:
                for uid, ws in dead:
                    current = self._users.get(uid)
                    if current:
                        current.discard(ws)
                        if not current:
                            self._users.pop(uid, None)
        return sum(1 for ok in results if ok)

    async def online_connections(self) -> int:
        async with self._lock:
            return sum(len(v) for v in self._users.values())

    async def online_users(self) -> int:
        async with self._lock:
            return len(self._users)

    async def has_user(self, user_id: int) -> bool:
        async with self._lock:
            return bool(self._users.get(int(user_id)))
