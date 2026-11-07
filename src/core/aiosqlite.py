"""Fallback tương thích aiosqlite khi VPS chưa cài package ngoài.

V72.2 không gọi sqlite3 trực tiếp trên event loop nữa: các thao tác I/O được đẩy
sang worker thread bằng asyncio.to_thread và được tuần tự hoá trên một connection.
Nếu `aiosqlite` thật đã được cài, database.py vẫn ưu tiên package đó.
"""
from __future__ import annotations

import asyncio
import sqlite3

Row = sqlite3.Row


class Cursor:
    def __init__(self, cursor):
        self._cursor = cursor

    @property
    def lastrowid(self):
        return self._cursor.lastrowid

    @property
    def rowcount(self):
        return self._cursor.rowcount

    async def fetchone(self):
        return await asyncio.to_thread(self._cursor.fetchone)

    async def fetchall(self):
        return await asyncio.to_thread(self._cursor.fetchall)

    async def close(self):
        await asyncio.to_thread(self._cursor.close)


class Connection:
    def __init__(self, conn):
        self._conn = conn
        self._op_lock = asyncio.Lock()

    async def _retry_locked(self, fn, *args):
        delay = 0.05
        for attempt in range(9):
            try:
                return await asyncio.to_thread(fn, *args)
            except sqlite3.OperationalError as e:
                msg = str(e).lower()
                if 'locked' not in msg and 'busy' not in msg:
                    raise
                if attempt == 8:
                    raise
                await asyncio.sleep(delay)
                delay = min(1.0, delay * 2)

    @property
    def in_transaction(self):
        return self._conn.in_transaction

    @property
    def row_factory(self):
        return self._conn.row_factory

    @row_factory.setter
    def row_factory(self, value):
        self._conn.row_factory = value

    async def execute(self, sql, parameters=()):
        async with self._op_lock:
            return Cursor(await self._retry_locked(self._conn.execute, sql, parameters))

    async def execute_fetchall(self, sql, parameters=()):
        def run():
            cur = self._conn.execute(sql, parameters)
            try:
                return cur.fetchall()
            finally:
                cur.close()
        async with self._op_lock:
            return await self._retry_locked(run)

    async def executescript(self, sql):
        async with self._op_lock:
            await self._retry_locked(self._conn.executescript, sql)

    async def executemany(self, sql, seq):
        async with self._op_lock:
            return Cursor(await self._retry_locked(self._conn.executemany, sql, seq))

    async def commit(self):
        async with self._op_lock:
            await self._retry_locked(self._conn.commit)

    async def rollback(self):
        async with self._op_lock:
            try:
                await self._retry_locked(self._conn.rollback)
            except sqlite3.OperationalError:
                pass

    async def close(self):
        async with self._op_lock:
            await asyncio.to_thread(self._conn.close)


async def connect(database, *args, **kwargs):
    kwargs.setdefault('check_same_thread', False)
    kwargs.setdefault('timeout', 30.0)
    conn = await asyncio.to_thread(sqlite3.connect, database, *args, **kwargs)
    await asyncio.to_thread(conn.execute, 'PRAGMA busy_timeout=30000')
    return Connection(conn)
