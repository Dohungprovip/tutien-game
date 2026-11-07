"""Bọc connection SQLite/aiosqlite để transaction không bị coroutine khác chen vào.

SQLite connection dùng chung có một transaction state chung. Nếu Task A UPDATE rồi
chưa COMMIT mà Task B UPDATE/COMMIT, câu lệnh của B có thể vô tình nằm trong transaction
của A. V72.2 giữ một gate cho cả transaction, kể cả transaction *implicit* do sqlite3
mở sau INSERT/UPDATE/DELETE.
"""
from __future__ import annotations

import asyncio
import re

_BEGIN_RE = re.compile(r"^\s*BEGIN\b", re.I)
# SELECT thuần có thể chạy trên kết nối đọc riêng (WAL cho phép đọc song song với ghi).
_READ_RE = re.compile(r"^\s*SELECT\b", re.I)
# Hàm trạng thái riêng của từng kết nối: phải hỏi đúng kết nối ghi.
_CONN_STATE_RE = re.compile(r"\b(?:last_insert_rowid|changes|total_changes)\s*\(", re.I)
_END_RE = re.compile(r"^\s*(COMMIT|END|ROLLBACK)\b", re.I)

# Bảng "định nghĩa" ít đổi (cảnh giới, vật phẩm, phẩm cấp, chỉ số, giá shop). Mọi lệnh ghi vào các
# bảng này tăng def_gen để cache đọc (Database.def_fetchone/def_fetchall) tự mất hiệu lực.
_DEF_TABLES = (
    "cultivation_realm", "cultivation_stage", "vat_pham_dinh_nghia", "vat_pham_option_mac_dinh",
    "vat_pham_chi_so", "pham_cap_vat_pham", "do_tinh_khiet_vat_pham", "type_vp",
    "cau_hinh_gia_shop_loai", "cau_hinh_gia_shop_chi_so",
)
# Ghi vào bảng nguoi_choi làm mất hiệu lực cache get_player trong request (xem Database.get_player).
# \b không khớp nguoi_choi_ky_nang, nguoi_choi_ban_do... vì "_" là ký tự chữ.
_PLAYER_WRITE_RE = re.compile(
    r"^\s*(?:UPDATE|INSERT|DELETE|REPLACE|ALTER|DROP|CREATE)\b.*?\bnguoi_choi\b", re.I | re.S,
)
_DEF_WRITE_RE = re.compile(
    r"^\s*(?:UPDATE|INSERT|DELETE|REPLACE|ALTER|DROP|CREATE)\b.*?\b(?:" + "|".join(_DEF_TABLES) + r")\b",
    re.I | re.S,
)


class _BufferedCursor:
    """Kết quả SELECT đã đọc hết ngay trên kết nối đọc. Câu lệnh kết thúc tức thì nên kết nối đọc
    không giữ snapshot cũ (task vừa ghi + commit luôn đọc lại thấy dữ liệu mới)."""
    rowcount = -1
    lastrowid = None

    def __init__(self, rows):
        self._rows = rows
        self._pos = 0

    async def fetchone(self):
        if self._pos >= len(self._rows):
            return None
        row = self._rows[self._pos]
        self._pos += 1
        return row

    async def fetchall(self):
        rows = self._rows[self._pos:]
        self._pos = len(self._rows)
        return rows

    async def close(self):
        self._pos = len(self._rows)

    def __aiter__(self):
        return self

    async def __anext__(self):
        row = await self.fetchone()
        if row is None:
            raise StopAsyncIteration
        return row


class SerializedConnection:
    def __init__(self, conn):
        self._conn = conn
        self._gate = asyncio.Lock()
        self._tx_owner: asyncio.Task | None = None
        # def_gen: phiên bản dữ liệu định nghĩa. def_dirty: đang có ghi chưa commit/rollback -> không dùng cache.
        self.def_gen = 0
        self.def_dirty = False
        # player_gen/player_dirty: như trên nhưng cho bảng nguoi_choi.
        self.player_gen = 0
        self.player_dirty = False
        # Kết nối chỉ-đọc (WAL). Rỗng = mọi truy vấn đi qua kết nối ghi như trước.
        self._readers = []
        self._reader_rr = 0

    def attach_readers(self, readers):
        self._readers = list(readers)

    def _pick_reader(self, text: str, task):
        """Trả kết nối đọc cho SELECT thuần ngoài transaction của chính task này; ngược lại None.
        Task đang giữ transaction phải đọc trên kết nối ghi để thấy dữ liệu chưa commit của nó."""
        if not self._readers or not _READ_RE.match(text) or _CONN_STATE_RE.search(text):
            return None
        if task is not None and self._tx_owner is task:
            return None
        reader = self._readers[self._reader_rr % len(self._readers)]
        self._reader_rr += 1
        return reader

    def _note_write(self, sql):
        text = str(sql or "")
        if _DEF_WRITE_RE.match(text):
            self.def_gen += 1
            self.def_dirty = True
        if _PLAYER_WRITE_RE.match(text):
            self.player_gen += 1
            self.player_dirty = True

    def _settle_def(self):
        if self.def_dirty:
            self.def_gen += 1
            self.def_dirty = False
        if self.player_dirty:
            self.player_gen += 1
            self.player_dirty = False

    @property
    def row_factory(self):
        return self._conn.row_factory

    @row_factory.setter
    def row_factory(self, value):
        self._conn.row_factory = value

    def _in_transaction(self) -> bool:
        try:
            return bool(self._conn.in_transaction)
        except Exception:
            try:
                return bool(self._conn._conn.in_transaction)
            except Exception:
                return False

    def _mark_owner(self, task: asyncio.Task | None):
        if task is not None and self._tx_owner is None:
            self._tx_owner = task
            task.add_done_callback(self._owner_done)

    async def execute(self, sql, parameters=()):
        text = str(sql or "")
        self._note_write(text)
        task = asyncio.current_task()
        reader = self._pick_reader(text, task)
        if reader is not None:
            return _BufferedCursor(await reader.execute_fetchall(sql, parameters))

        # Re-entrant within the same transaction owner.
        if task is not None and self._tx_owner is task:
            if _BEGIN_RE.match(text):
                # Surface SQLite's normal nested-transaction error instead of deadlocking.
                return await self._conn.execute(sql, parameters)
            if _END_RE.match(text):
                try:
                    return await self._conn.execute(sql, parameters)
                finally:
                    self._finish_owner(task)
            return await self._conn.execute(sql, parameters)

        await self._gate.acquire()
        keep_gate = False
        try:
            cur = await self._conn.execute(sql, parameters)
            if _BEGIN_RE.match(text) or self._in_transaction():
                self._mark_owner(task)
                keep_gate = self._tx_owner is task
            return cur
        except Exception:
            raise
        finally:
            if not keep_gate and self._gate.locked():
                self._gate.release()

    async def executemany(self, sql, seq):
        self._note_write(sql)
        task = asyncio.current_task()
        if task is not None and self._tx_owner is task:
            return await self._conn.executemany(sql, seq)
        await self._gate.acquire()
        keep_gate = False
        try:
            cur = await self._conn.executemany(sql, seq)
            if self._in_transaction():
                self._mark_owner(task)
                keep_gate = self._tx_owner is task
            return cur
        finally:
            if not keep_gate and self._gate.locked():
                self._gate.release()

    async def executescript(self, sql):
        self.def_gen += 1
        self.def_dirty = True
        self.player_gen += 1
        self.player_dirty = True
        task = asyncio.current_task()
        if task is not None and self._tx_owner is task:
            result = await self._conn.executescript(sql)
            # executescript may implicitly end an existing transaction.
            if not self._in_transaction():
                self._finish_owner(task)
            return result
        await self._gate.acquire()
        keep_gate = False
        try:
            result = await self._conn.executescript(sql)
            if self._in_transaction():
                self._mark_owner(task)
                keep_gate = self._tx_owner is task
            return result
        finally:
            if not keep_gate and self._gate.locked():
                self._gate.release()

    async def commit(self):
        task = asyncio.current_task()
        if task is not None and self._tx_owner is task:
            try:
                return await self._conn.commit()
            finally:
                self._settle_def()
                self._finish_owner(task)
        await self._gate.acquire()
        try:
            return await self._conn.commit()
        finally:
            self._settle_def()
            if self._gate.locked():
                self._gate.release()

    async def rollback(self):
        task = asyncio.current_task()
        if task is not None and self._tx_owner is task:
            try:
                return await self._conn.rollback()
            finally:
                self._settle_def()
                self._finish_owner(task)
        await self._gate.acquire()
        try:
            return await self._conn.rollback()
        finally:
            self._settle_def()
            if self._gate.locked():
                self._gate.release()

    async def close(self):
        readers, self._readers = self._readers, []
        for reader in readers:
            try:
                await reader.close()
            except Exception:
                pass
        if self._tx_owner is not None:
            try:
                await self._conn.rollback()
            except Exception:
                pass
            self._tx_owner = None
            if self._gate.locked():
                try:
                    self._gate.release()
                except RuntimeError:
                    pass
        return await self._conn.close()

    def _finish_owner(self, task):
        if self._tx_owner is task:
            self._tx_owner = None
            if self._gate.locked():
                self._gate.release()

    def _owner_done(self, task):
        if self._tx_owner is task:
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(self._recover_abandoned(task))
            except RuntimeError:
                pass

    async def _recover_abandoned(self, task):
        if self._tx_owner is not task:
            return
        try:
            await self._conn.rollback()
        except Exception:
            pass
        finally:
            self._settle_def()
            self._finish_owner(task)

    def __getattr__(self, name):
        return getattr(self._conn, name)
