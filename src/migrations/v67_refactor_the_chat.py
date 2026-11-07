"""V67 - source cleanup + Thể Chất.

Only legacy structures that have been replaced by current runtime systems are removed.
The migration is idempotent and records completion in schema_migrations.
"""
from __future__ import annotations

import time

from src.features.the_chat.service import init_the_chat_system

VERSION = 67
LEGACY_TABLES = (
    "nhiem_vu_ngay",          # replaced by nhiem_vu_hang_ngay_cau_hinh + JSON/player event progress
    "nhiem_vu_tuan",          # legacy counter system, no active route
    "doi_lu_de_nghi",         # replaced by yeu_cau_quan_he
    "su_kien",                # replaced by su_kien_server
    "broadcast_chat",         # legacy bot broadcast tracking, web chat uses chat_the_gioi
    "tong_mon_chien",         # abandoned legacy duel table; current sect systems do not read it
    "thien_kiep",             # legacy one-off table; current event uses su_kien_server key=thien_kiep
)

LEGACY_PLAYER_COLUMNS = (
    "tu_vi_tuan",
    "tuan_hien_tai",
    "nhiem_vu_chinh_idx",
    "nhiem_vu_chinh_tien_do",
    "doi_lu_id",
    "danh_hieu_dat_duoc",
    "danh_hieu_dang_dung",
    "last_hp_regen",          # replaced by last_natural_regen_time
    "debuff_atk_phan_tram",
    "debuff_het_han",
)


async def _table_exists(db, name: str) -> bool:
    row = await (await db._conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    )).fetchone()
    return bool(row)


async def _column_names(db, table: str) -> set[str]:
    return {str(r["name"]) for r in await (await db._conn.execute(f"PRAGMA table_info({table})")).fetchall()}


async def _drop_legacy_player_columns(db) -> list[str]:
    removed: list[str] = []
    cols = await _column_names(db, "nguoi_choi")
    for col in LEGACY_PLAYER_COLUMNS:
        if col not in cols:
            continue
        try:
            await db._conn.execute(f'ALTER TABLE nguoi_choi DROP COLUMN "{col}"')
            removed.append(col)
            cols.discard(col)
        except Exception:
            # Older SQLite builds may not support DROP COLUMN. Runtime no longer relies on
            # these fields, so leaving them in an old DB is safer than rebuilding the table.
            pass
    return removed


async def init_v67(db) -> dict:
    await db._conn.execute("""CREATE TABLE IF NOT EXISTS schema_migrations(
      version INTEGER PRIMARY KEY,
      name TEXT NOT NULL,
      applied_at INTEGER NOT NULL
    )""")

    await init_the_chat_system(db)

    done = await (await db._conn.execute(
        "SELECT 1 FROM schema_migrations WHERE version=?", (VERSION,)
    )).fetchone()
    if done:
        return {"version": VERSION, "already_applied": True}

    dropped_tables: list[str] = []
    for table in LEGACY_TABLES:
        if await _table_exists(db, table):
            await db._conn.execute(f'DROP TABLE "{table}"')
            dropped_tables.append(table)

    dropped_columns = await _drop_legacy_player_columns(db)

    await db._conn.execute(
        "INSERT OR REPLACE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)",
        (VERSION, "refactor_the_chat", int(time.time())),
    )
    await db._conn.commit()
    return {
        "version": VERSION,
        "already_applied": False,
        "dropped_tables": dropped_tables,
        "dropped_columns": dropped_columns,
    }
