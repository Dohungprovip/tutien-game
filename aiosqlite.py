"""Tiny local compatibility shim used by this web build.
It implements the subset of aiosqlite used by database.py with sqlite3.
Good for a small private/demo server; install real aiosqlite for larger deployments.
"""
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
        return self._cursor.fetchone()
    async def fetchall(self):
        return self._cursor.fetchall()
    async def close(self):
        self._cursor.close()

class Connection:
    def __init__(self, conn):
        self._conn = conn
    @property
    def row_factory(self):
        return self._conn.row_factory
    @row_factory.setter
    def row_factory(self, value):
        self._conn.row_factory = value
    async def execute(self, sql, parameters=()):
        return Cursor(self._conn.execute(sql, parameters))
    async def executescript(self, sql):
        self._conn.executescript(sql)
    async def executemany(self, sql, seq):
        return Cursor(self._conn.executemany(sql, seq))
    async def commit(self):
        self._conn.commit()
    async def rollback(self):
        self._conn.rollback()
    async def close(self):
        self._conn.close()

async def connect(database, *args, **kwargs):
    kwargs.setdefault('check_same_thread', False)
    return Connection(sqlite3.connect(database, *args, **kwargs))
