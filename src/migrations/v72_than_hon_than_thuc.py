from __future__ import annotations

import time

VERSION = 72


async def _columns(db, table: str) -> set[str]:
    return {str(x['name']) for x in await (await db._conn.execute(f'PRAGMA table_info({table})')).fetchall()}


async def _seed_levels(db):
    # cap, ten, exp_can_de_nang_cap_tiep, linh_thach_can, than_thuc_max,
    # atk%, def%, hp%, may_man_flat
    # EXP cần để lên cấp tiếp theo = gốc x3; chỉ số cộng thêm (atk/def/hp %, may mắn) = gốc x5.
    rows = [
        (1, 'Linh Thức Sơ Khai', 360, 3000, 120, 5.0, 5.0, 7.5, 5),
        (2, 'Thần Niệm Ngưng Tụ', 570, 6000, 170, 10.0, 10.0, 15.0, 10),
        (3, 'Thức Hải Khai Mở', 840, 10000, 230, 15.0, 15.0, 22.5, 15),
        (4, 'Thần Hồn Ổn Cố', 1170, 16000, 300, 20.0, 20.0, 30.0, 20),
        (5, 'Thức Hải Hóa Triều', 1590, 24000, 380, 25.0, 25.0, 37.5, 25),
        (6, 'Thần Niệm Xuất Khiếu', 2100, 34000, 470, 30.0, 30.0, 45.0, 30),
        (7, 'Thần Hồn Như Ngọc', 2700, 46000, 570, 35.0, 35.0, 52.5, 35),
        (8, 'Vạn Niệm Quy Nhất', 3450, 60000, 680, 40.0, 40.0, 60.0, 40),
        (9, 'Thần Thức Thông Huyền', 4350, 78000, 800, 45.0, 45.0, 67.5, 45),
        (10, 'Thần Hồn Viên Mãn', 0, 0, 950, 50.0, 50.0, 75.0, 50),
    ]
    for row in rows:
        await db._conn.execute('''
            INSERT OR REPLACE INTO than_hon_cau_hinh(
                cap,ten,exp_can,linh_thach_can,than_thuc_toi_da,
                atk_percent,def_percent,hp_percent,may_man_bonus
            ) VALUES(?,?,?,?,?,?,?,?,?)
        ''', row)


async def _seed_settings(db):
    rows = {
        'than_hon_mo_canh_gioi_order': '6',
        'luyen_than_cooldown_seconds': '300',
        'luyen_than_noi_nang_cost': '500',
        'luyen_than_exp_base': '22',
        'luyen_than_than_thuc_base': '28',
        'than_thuc_tham_do_cost': '30',
        'than_thuc_regen_interval_seconds': '60',
        'than_thuc_regen_amount': '2',
    }
    for key, value in rows.items():
        await db._conn.execute('INSERT OR IGNORE INTO cau_hinh(key,value) VALUES(?,?)', (key, value))


async def init_v72(db):
    c = db._conn
    additions = {
        # V72 Thần Hồn / Thần Thức: toàn bộ tiến độ trực tiếp của nhân vật nằm trong nguoi_choi.
        'nguyen_than_cap': "INTEGER NOT NULL DEFAULT 0",
        'nguyen_than_exp': "INTEGER NOT NULL DEFAULT 0",
        'than_thuc': "INTEGER NOT NULL DEFAULT 0",
        'than_thuc_toi_da': "INTEGER NOT NULL DEFAULT 0",
        'last_luyen_than': "INTEGER NOT NULL DEFAULT 0",
        'last_than_thuc_regen': "INTEGER NOT NULL DEFAULT 0",
        'than_thuc_tham_do_lan': "INTEGER NOT NULL DEFAULT 0",
        # Trạng thái player 1:1 được gom về cùng bảng để tránh các bảng player_* rời rạc.
        'linh_can_chi_tiet_json': "TEXT NOT NULL DEFAULT '[]'",
        'diem_danh_ngay_hien_tai': "INTEGER NOT NULL DEFAULT 1",
        'diem_danh_lan_cuoi_ngay': "TEXT NOT NULL DEFAULT ''",
        'diem_danh_tong_lan': "INTEGER NOT NULL DEFAULT 0",
        'diem_danh_updated_at': "INTEGER NOT NULL DEFAULT 0",
        'hanh_trinh_khoi_dao_started_at': "INTEGER NOT NULL DEFAULT 0",
        'hanh_trinh_khoi_dao_claimed_json': "TEXT NOT NULL DEFAULT '[]'",
        'hanh_trinh_khoi_dao_updated_at': "INTEGER NOT NULL DEFAULT 0",
    }
    if hasattr(db, 'ensure_nguoi_choi_columns'):
        await db.ensure_nguoi_choi_columns(additions)
    else:
        cols = await _columns(db, 'nguoi_choi')
        for name, definition in additions.items():
            if name not in cols:
                await c.execute(f'ALTER TABLE nguoi_choi ADD COLUMN {name} {definition}')

    await c.executescript('''
    CREATE TABLE IF NOT EXISTS than_hon_cau_hinh(
      cap INTEGER PRIMARY KEY,
      ten TEXT NOT NULL,
      exp_can INTEGER NOT NULL DEFAULT 0,
      linh_thach_can INTEGER NOT NULL DEFAULT 0,
      than_thuc_toi_da INTEGER NOT NULL DEFAULT 100,
      atk_percent REAL NOT NULL DEFAULT 0,
      def_percent REAL NOT NULL DEFAULT 0,
      hp_percent REAL NOT NULL DEFAULT 0,
      may_man_bonus INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS than_hon_nhat_ky(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id INTEGER NOT NULL,
      loai TEXT NOT NULL DEFAULT 'system',
      mo_ta TEXT NOT NULL DEFAULT '',
      exp_delta INTEGER NOT NULL DEFAULT 0,
      than_thuc_delta INTEGER NOT NULL DEFAULT 0,
      linh_thach_delta INTEGER NOT NULL DEFAULT 0,
      created_at INTEGER NOT NULL DEFAULT 0,
      FOREIGN KEY(user_id) REFERENCES nguoi_choi(user_id) ON DELETE CASCADE
    );
    CREATE INDEX IF NOT EXISTS idx_than_hon_log_user_time ON than_hon_nhat_ky(user_id,id DESC);
    CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY,name TEXT NOT NULL,applied_at INTEGER NOT NULL);
    ''')
    await _seed_levels(db)
    await _seed_settings(db)
    await c.execute(
        'INSERT OR REPLACE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)',
        (VERSION, 'than_hon_than_thuc_player_core', int(time.time())),
    )
    await c.commit()
    return {'version': VERSION}
