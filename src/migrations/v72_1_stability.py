from __future__ import annotations

import time

VERSION = 721


async def _columns(db, table: str) -> set[str]:
    return {str(x['name']) for x in await (await db._conn.execute(f'PRAGMA table_info({table})')).fetchall()}


async def _add_column(db, table: str, name: str, definition: str):
    cols = await _columns(db, table)
    if name not in cols:
        await db._conn.execute(f'ALTER TABLE {table} ADD COLUMN {name} {definition}')


async def init_v72_1(db):
    c = db._conn

    # Optimistic version cho inventory JSON. Tiến độ vẫn nằm trong nguoi_choi.
    await _add_column(db, 'nguoi_choi', 'inventory_version', 'INTEGER NOT NULL DEFAULT 0')

    # Giới hạn Thần Hồn theo đại cảnh giới, cấu hình DB thay vì hard-code trong service.
    await _add_column(db, 'than_hon_cau_hinh', 'realm_order_yeu_cau', 'INTEGER NOT NULL DEFAULT 6')
    required = {
        1: 6, 2: 6, 3: 7, 4: 8, 5: 9,
        6: 10, 7: 11, 8: 12, 9: 13, 10: 14,
    }
    for cap, realm_order in required.items():
        await c.execute('UPDATE than_hon_cau_hinh SET realm_order_yeu_cau=? WHERE cap=?', (realm_order, cap))

    # Snapshot Thiên Kiếp: khóa đúng cảnh giới nguồn/đích và chỉ số lúc bắt đầu.
    for name, definition in {
        'source_realm_id': 'INTEGER NOT NULL DEFAULT 0',
        'target_next_realm_id': 'INTEGER NOT NULL DEFAULT 0',
        'combat_stats_json': "TEXT NOT NULL DEFAULT '{}'",
        'base_damage_percent': 'REAL NOT NULL DEFAULT 0',
        'difficulty_percent': 'REAL NOT NULL DEFAULT 0',
    }.items():
        await _add_column(db, 'thien_kiep_thu_thach', name, definition)

    # Tâm Ma cũng khóa cảnh giới nguồn để không dùng thử thách cũ sau khi trạng thái player thay đổi.
    for name, definition in {
        'source_realm_id': 'INTEGER NOT NULL DEFAULT 0',
        'target_next_realm_id': 'INTEGER NOT NULL DEFAULT 0',
    }.items():
        await _add_column(db, 'tam_ma_thu_thach', name, definition)

    # Dọn trường hợp legacy có nhiều pending trước khi tạo unique partial indexes.
    for table in ('tam_ma_thu_thach', 'thien_kiep_thu_thach'):
        rows = await (await c.execute(
            f"SELECT user_id,MAX(id) keep_id FROM {table} WHERE trang_thai='pending' GROUP BY user_id HAVING COUNT(*)>1"
        )).fetchall()
        now = int(time.time())
        for r in rows:
            await c.execute(
                f"UPDATE {table} SET trang_thai='cancelled',resolved_at=COALESCE(NULLIF(resolved_at,0),?),updated_at=? "
                f"WHERE user_id=? AND trang_thai='pending' AND id<>?",
                (now, now, int(r['user_id']), int(r['keep_id']))
            )

    # Kỳ Ngộ cũng chỉ cho một pending/player.
    rows = await (await c.execute(
        "SELECT user_id,MAX(id) keep_id FROM nguoi_choi_ky_ngo WHERE trang_thai='pending' GROUP BY user_id HAVING COUNT(*)>1"
    )).fetchall()
    now = int(time.time())
    for r in rows:
        await c.execute(
            "UPDATE nguoi_choi_ky_ngo SET trang_thai='dismissed',resolved_at=? "
            "WHERE user_id=? AND trang_thai='pending' AND id<>?",
            (now, int(r['user_id']), int(r['keep_id']))
        )

    await c.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_tam_ma_pending_user ON tam_ma_thu_thach(user_id) WHERE trang_thai='pending'")
    await c.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_thien_kiep_pending_user ON thien_kiep_thu_thach(user_id) WHERE trang_thai='pending'")
    await c.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_ky_ngo_pending_user ON nguoi_choi_ky_ngo(user_id) WHERE trang_thai='pending'")

    await c.execute(
        'INSERT OR REPLACE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)',
        (VERSION, 'v72_1_stability_integration', int(time.time()))
    )
    await c.commit()
    return {'version': VERSION}
