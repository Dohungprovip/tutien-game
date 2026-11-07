from __future__ import annotations

import time

VERSION = 71


async def _columns(db, table: str) -> set[str]:
    return {str(x['name']) for x in await (await db._conn.execute(f'PRAGMA table_info({table})')).fetchall()}


async def _seed_configs(db):
    rows = [
        (1, 'Thối Thể', 3, 0.14), (2, 'Khai Nguyên', 3, 0.15), (3, 'Khí Động', 4, 0.16), (4, 'Luyện Khí', 4, 0.17),
        (5, 'Trúc Cơ', 5, 0.18), (6, 'Kim Đan', 5, 0.20), (7, 'Nguyên Anh', 6, 0.22), (8, 'Hóa Thần', 6, 0.24),
        (9, 'Luyện Hư', 7, 0.26), (10, 'Hợp Thể', 7, 0.28), (11, 'Đại Thừa', 8, 0.30), (12, 'Độ Kiếp', 8, 0.32),
        (13, 'Tiên Nhân', 9, 0.35), (14, 'Chân Tiên', 9, 0.38), (15, 'Đại Đế', 9, 0.42),
    ]
    for order, ten, waves, base in rows:
        await db._conn.execute(
            'INSERT OR REPLACE INTO thien_kiep_cau_hinh(realm_order,ten,waves,base_damage_percent,dao_tam_reward) VALUES(?,?,?,?,?)',
            (order, ten, waves, base, 30 + order * 2),
        )


async def init_v71(db):
    cols = await _columns(db, 'nguoi_choi')
    c = db._conn
    if 'dao_tam' not in cols:
        await c.execute('ALTER TABLE nguoi_choi ADD COLUMN dao_tam INTEGER NOT NULL DEFAULT 300')
    if 'dao_tam_toi_da' not in cols:
        await c.execute('ALTER TABLE nguoi_choi ADD COLUMN dao_tam_toi_da INTEGER NOT NULL DEFAULT 1000')
    if 'last_tinh_tam' not in cols:
        await c.execute('ALTER TABLE nguoi_choi ADD COLUMN last_tinh_tam INTEGER NOT NULL DEFAULT 0')
    if 'tam_ma_da_thang' not in cols:
        await c.execute('ALTER TABLE nguoi_choi ADD COLUMN tam_ma_da_thang INTEGER NOT NULL DEFAULT 0')
    if 'thien_kiep_da_thang' not in cols:
        await c.execute('ALTER TABLE nguoi_choi ADD COLUMN thien_kiep_da_thang INTEGER NOT NULL DEFAULT 0')
    await c.executescript('''
    CREATE TABLE IF NOT EXISTS dao_tam_nhat_ky(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id INTEGER NOT NULL,
      loai TEXT NOT NULL DEFAULT 'system',
      delta INTEGER NOT NULL DEFAULT 0,
      mo_ta TEXT NOT NULL DEFAULT '',
      created_at INTEGER NOT NULL DEFAULT 0,
      FOREIGN KEY(user_id) REFERENCES nguoi_choi(user_id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS tam_ma_thu_thach(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id INTEGER NOT NULL,
      target_realm_id INTEGER,
      target_name TEXT NOT NULL DEFAULT 'Tâm Ma',
      demon_hp INTEGER NOT NULL DEFAULT 0,
      demon_hp_max INTEGER NOT NULL DEFAULT 0,
      stability INTEGER NOT NULL DEFAULT 50,
      turn INTEGER NOT NULL DEFAULT 0,
      max_turn INTEGER NOT NULL DEFAULT 3,
      trang_thai TEXT NOT NULL DEFAULT 'pending',
      log_json TEXT NOT NULL DEFAULT '[]',
      reward_json TEXT NOT NULL DEFAULT '{}',
      created_at INTEGER NOT NULL DEFAULT 0,
      updated_at INTEGER NOT NULL DEFAULT 0,
      resolved_at INTEGER NOT NULL DEFAULT 0,
      FOREIGN KEY(user_id) REFERENCES nguoi_choi(user_id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS thien_kiep_cau_hinh(
      realm_order INTEGER PRIMARY KEY,
      ten TEXT NOT NULL,
      waves INTEGER NOT NULL DEFAULT 3,
      base_damage_percent REAL NOT NULL DEFAULT 0.16,
      dao_tam_reward INTEGER NOT NULL DEFAULT 30
    );
    CREATE TABLE IF NOT EXISTS thien_kiep_thu_thach(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id INTEGER NOT NULL,
      target_realm_id INTEGER,
      target_name TEXT NOT NULL DEFAULT 'Thiên Kiếp',
      wave INTEGER NOT NULL DEFAULT 1,
      max_wave INTEGER NOT NULL DEFAULT 3,
      current_hp INTEGER NOT NULL DEFAULT 0,
      current_hp_max INTEGER NOT NULL DEFAULT 0,
      trang_thai TEXT NOT NULL DEFAULT 'pending',
      hard_mode INTEGER NOT NULL DEFAULT 0,
      log_json TEXT NOT NULL DEFAULT '[]',
      reward_json TEXT NOT NULL DEFAULT '{}',
      created_at INTEGER NOT NULL DEFAULT 0,
      updated_at INTEGER NOT NULL DEFAULT 0,
      resolved_at INTEGER NOT NULL DEFAULT 0,
      FOREIGN KEY(user_id) REFERENCES nguoi_choi(user_id) ON DELETE CASCADE
    );
    CREATE INDEX IF NOT EXISTS idx_dao_tam_nhat_ky_user_time ON dao_tam_nhat_ky(user_id,id DESC);
    CREATE INDEX IF NOT EXISTS idx_tam_ma_pending_user ON tam_ma_thu_thach(user_id,trang_thai,id DESC);
    CREATE INDEX IF NOT EXISTS idx_thien_kiep_pending_user ON thien_kiep_thu_thach(user_id,trang_thai,id DESC);
    CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY,name TEXT NOT NULL,applied_at INTEGER NOT NULL);
    ''')
    await _seed_configs(db)
    now = int(time.time())
    await c.execute('UPDATE nguoi_choi SET dao_tam=COALESCE(NULLIF(dao_tam,0),300), dao_tam_toi_da=COALESCE(NULLIF(dao_tam_toi_da,0),1000)')
    await c.execute('INSERT OR REPLACE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)', (VERSION, 'dao_tam_tam_ma_thien_kiep', now))
    await c.commit()
    return {'version': VERSION}
