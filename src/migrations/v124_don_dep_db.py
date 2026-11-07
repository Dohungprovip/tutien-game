"""V124 · Dọn DB: xóa bảng/cột không còn code nào đọc. Chạy lại an toàn (chỉ xóa khi còn tồn tại)."""
import time

VERSION = 124
DEAD_TABLES = ('lich_luyen_o_quai', 'nguoi_choi_ban_do', 'nguoi_choi_cay_ky_nang', 'cau_hinh_mua_lai', 'cau_hinh_drop_quai')
DEAD_COLUMNS = {
    'ban_do': ('anh_nen',),
    'itemshop': ('gioi_han_mua', 'pham_cap_toi_da'),
    'pvp_tran_dau': tuple(f'buff_{k}_{s}' for s in (1, 2) for k in ('atk', 'def', 'speed', 'crit_rate', 'crit_damage')),
}


async def init_v124(db):
    c = db._conn
    for t in DEAD_TABLES:
        await c.execute(f'DROP TABLE IF EXISTS {t}')
    for table, cols in DEAD_COLUMNS.items():
        have = {r['name'] for r in await (await c.execute(f'PRAGMA table_info({table})')).fetchall()}
        for col in cols:
            if col in have:
                await c.execute(f'ALTER TABLE {table} DROP COLUMN {col}')
    await c.execute('INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)', (VERSION, 'don_dep_db', int(time.time())))
    await c.commit()
