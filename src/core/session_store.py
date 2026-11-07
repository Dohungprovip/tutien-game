"""In-memory session store có TTL và giới hạn kích thước.

Không ghi token đăng nhập xuống SQLite để tránh tăng write load. Store này vẫn giữ
khả năng tương thích kiểu ``dict`` với code cũ (get/items/pop/assignment), nhưng mỗi
phiên tự có created_at/last_seen/expires_at và được thu hồi khi quá hạn.
"""
from __future__ import annotations

import time
from typing import Callable


class ExpiringSessionStore:
    def __init__(self, ttl_seconds: int, max_entries: int = 100_000, clock: Callable[[], float] | None = None):
        self.ttl_seconds = max(60, int(ttl_seconds))
        self.max_entries = max(100, int(max_entries))
        self._clock = clock or time.time
        self._data: dict[str, dict] = {}

    def _now(self) -> int:
        return int(self._clock())

    def _expired(self, value: dict, now: int) -> bool:
        return int(value.get("expires_at", 0) or 0) <= now

    def cleanup(self) -> int:
        now = self._now()
        expired = [token for token, value in self._data.items() if self._expired(value, now)]
        for token in expired:
            self._data.pop(token, None)
        return len(expired)

    def _enforce_limit(self) -> None:
        if len(self._data) <= self.max_entries:
            return
        self.cleanup()
        overflow = len(self._data) - self.max_entries
        if overflow <= 0:
            return
        oldest = sorted(
            self._data.items(),
            key=lambda kv: int(kv[1].get("last_seen", kv[1].get("created_at", 0)) or 0),
        )[:overflow]
        for token, _ in oldest:
            self._data.pop(token, None)

    def __setitem__(self, token: str, value: dict) -> None:
        now = self._now()
        session = dict(value or {})
        session.setdefault("created_at", now)
        session["last_seen"] = now
        session["expires_at"] = now + self.ttl_seconds
        self._data[str(token)] = session
        self._enforce_limit()

    def get(self, token: str, default=None, *, touch: bool = True):
        token = str(token)
        value = self._data.get(token)
        if value is None:
            return default
        now = self._now()
        if self._expired(value, now):
            self._data.pop(token, None)
            return default
        if touch:
            value["last_seen"] = now
            value["expires_at"] = now + self.ttl_seconds
        return value

    def peek(self, token: str, default=None):
        return self.get(token, default, touch=False)

    def pop(self, token: str, default=None):
        return self._data.pop(str(token), default)

    def items(self):
        self.cleanup()
        return self._data.items()

    def values(self):
        self.cleanup()
        return self._data.values()

    def keys(self):
        self.cleanup()
        return self._data.keys()

    def clear(self) -> None:
        self._data.clear()

    def revoke_user(self, user_id: int) -> int:
        uid = int(user_id)
        tokens = [token for token, value in self._data.items() if int(value.get("user_id", -1)) == uid]
        for token in tokens:
            self._data.pop(token, None)
        return len(tokens)

    def __len__(self) -> int:
        self.cleanup()
        return len(self._data)

    def __contains__(self, token: object) -> bool:
        if not isinstance(token, str):
            return False
        return self.peek(token) is not None


# =====================================================================
# V103 · Phiên đăng nhập bền vững
# ---------------------------------------------------------------------
# Giữ nguyên API đồng bộ kiểu dict (get / [] / pop / revoke_user) để code cũ không đổi,
# nhưng ghi phiên xuống SQLite theo lô (mỗi lần flush) để khởi động lại server
# không đăng xuất toàn bộ người chơi.
# - Chỉ lưu SHA-256 của token, không lưu token gốc.
# - Gia hạn trượt (last_seen) được gom và ghi định kỳ, không ghi mỗi request.
# =====================================================================
import hashlib


def _token_hash(token: str) -> str:
    return hashlib.sha256(str(token).encode("utf-8")).hexdigest()


class PersistentSessionStore(ExpiringSessionStore):
    TABLE = "web_phien_dang_nhap"

    def __init__(self, ttl_seconds: int, max_entries: int = 100_000, clock=None):
        super().__init__(ttl_seconds, max_entries, clock)
        self._dirty: set[str] = set()
        self._deleted: set[str] = set()

    # Khóa nội bộ là hash của token.
    def __setitem__(self, token: str, value: dict) -> None:
        h = _token_hash(token)
        super().__setitem__(h, value)
        self._dirty.add(h)
        self._deleted.discard(h)

    def get(self, token: str, default=None, *, touch: bool = True):
        h = _token_hash(token)
        before = self._data.get(h)
        value = super().get(h, default, touch=touch)
        if value is not default and touch:
            self._dirty.add(h)
        elif before is not None and value is default:
            self._deleted.add(h)  # hết hạn
        return value

    def pop(self, token: str, default=None):
        h = _token_hash(token)
        self._deleted.add(h)
        self._dirty.discard(h)
        return self._data.pop(h, default)

    def cleanup(self) -> int:
        now = self._now()
        expired = [h for h, v in self._data.items() if self._expired(v, now)]
        for h in expired:
            self._data.pop(h, None)
            self._deleted.add(h)
            self._dirty.discard(h)
        return len(expired)

    def revoke_user(self, user_id: int) -> int:
        uid = int(user_id)
        hashes = [h for h, v in self._data.items() if int(v.get("user_id", -1)) == uid]
        for h in hashes:
            self._data.pop(h, None)
            self._deleted.add(h)
            self._dirty.discard(h)
        self._revoked_users = getattr(self, "_revoked_users", set()) | {uid}
        return len(hashes)

    def __contains__(self, token: object) -> bool:
        if not isinstance(token, str):
            return False
        return self.peek(token) is not None

    async def ensure_table(self, conn) -> None:
        await conn.execute(f"""CREATE TABLE IF NOT EXISTS {self.TABLE}(
            token_hash TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL,
            last_seen INTEGER NOT NULL,
            expires_at INTEGER NOT NULL
        )""")
        await conn.execute(f"CREATE INDEX IF NOT EXISTS idx_{self.TABLE}_user ON {self.TABLE}(user_id)")
        await conn.execute(f"CREATE INDEX IF NOT EXISTS idx_{self.TABLE}_exp ON {self.TABLE}(expires_at)")
        await conn.commit()

    async def load(self, conn) -> int:
        """Nạp các phiên còn hạn từ SQLite khi khởi động."""
        await self.ensure_table(conn)
        now = self._now()
        await conn.execute(f"DELETE FROM {self.TABLE} WHERE expires_at<=?", (now,))
        await conn.commit()
        rows = await (await conn.execute(
            f"SELECT token_hash,user_id,name,created_at,last_seen,expires_at FROM {self.TABLE} ORDER BY last_seen DESC LIMIT ?",
            (self.max_entries,),
        )).fetchall()
        for r in rows:
            self._data[str(r[0])] = {
                "user_id": int(r[1]), "name": str(r[2] or ""),
                "created_at": int(r[3]), "last_seen": int(r[4]), "expires_at": int(r[5]),
            }
        return len(rows)

    async def flush(self, conn) -> int:
        """Ghi thay đổi đang chờ xuống SQLite (gọi định kỳ và khi tắt server)."""
        dirty, deleted = self._dirty, self._deleted
        revoked = getattr(self, "_revoked_users", set())
        if not dirty and not deleted and not revoked:
            return 0
        self._dirty, self._deleted, self._revoked_users = set(), set(), set()
        rows = []
        for h in dirty:
            v = self._data.get(h)
            if v:
                rows.append((h, int(v.get("user_id", 0)), str(v.get("name", "")), int(v.get("created_at", 0)),
                             int(v.get("last_seen", 0)), int(v.get("expires_at", 0))))
        try:
            for uid in revoked:
                await conn.execute(f"DELETE FROM {self.TABLE} WHERE user_id=?", (uid,))
            if deleted:
                await conn.executemany(f"DELETE FROM {self.TABLE} WHERE token_hash=?", [(h,) for h in deleted])
            if rows:
                await conn.executemany(
                    f"""INSERT INTO {self.TABLE}(token_hash,user_id,name,created_at,last_seen,expires_at)
                        VALUES(?,?,?,?,?,?) ON CONFLICT(token_hash) DO UPDATE SET
                        last_seen=excluded.last_seen, expires_at=excluded.expires_at""",
                    rows,
                )
            await conn.commit()
        except Exception:
            # Ghi lỗi thì giữ lại để lần sau ghi tiếp.
            self._dirty |= dirty
            self._deleted |= deleted
            self._revoked_users = getattr(self, "_revoked_users", set()) | revoked
            raise
        return len(rows) + len(deleted)
