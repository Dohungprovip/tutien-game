import time

VERSION = 724


async def _columns(db, table: str) -> set[str]:
    rows = await (await db._conn.execute(f'PRAGMA table_info({table})')).fetchall()
    return {str(r['name']) for r in rows}


async def init_v72_4(db):
    cols = await _columns(db, 'nguoi_choi')
    if 'thien_loi_phan_phe_started_at' not in cols:
        await db._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN thien_loi_phan_phe_started_at INTEGER NOT NULL DEFAULT 0")
    if 'thien_loi_phan_phe_until' not in cols:
        await db._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN thien_loi_phan_phe_until INTEGER NOT NULL DEFAULT 0")
    if hasattr(db, '_player_columns_cache'):
        db._player_columns_cache = None
    await db._conn.execute('CREATE INDEX IF NOT EXISTS idx_nguoi_choi_thien_loi_phan_phe_until ON nguoi_choi(thien_loi_phan_phe_until)')
    await db._conn.execute('CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY,name TEXT NOT NULL,applied_at INTEGER NOT NULL)')
    await db._conn.execute(
        'INSERT OR REPLACE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)',
        (VERSION, 'v72_4_thien_loi_phan_phe', int(time.time())),
    )
    await db._conn.commit()
