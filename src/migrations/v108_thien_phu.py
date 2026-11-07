"""V108: bảng thien_phu_nguoi_choi cho Bảng Thiên Phú. Chạy lại nhiều lần vẫn an toàn."""
import time

from src.features.thien_phu.service import init_thien_phu

VERSION = 108


async def init_v108(db):
    await init_thien_phu(db)
    # Người chơi đã có trước V108: đỉnh Thiên Phú = vị trí tu vi hiện tại.
    await db._conn.execute("""INSERT OR IGNORE INTO thien_phu_nguoi_choi(user_id,phan_bo_json,dinh_realm_order,dinh_stage,updated_at)
        SELECT n.user_id,'{}',COALESCE(r.realm_order,1),MAX(1,COALESCE(n.cultivation_stage,1)),?
        FROM nguoi_choi n LEFT JOIN cultivation_realm r ON r.id=n.cultivation_realm_id""", (int(time.time()),))
    await db._conn.execute('CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY,name TEXT NOT NULL,applied_at INTEGER NOT NULL)')
    await db._conn.execute('INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)',
                           (VERSION, 'thien_phu', int(time.time())))
    await db._conn.commit()
