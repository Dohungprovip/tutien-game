"""V122 · Chợ Đen mở rộng: quyền giao dịch (isopenshop), nhiều loại tiền, bộ lọc, lịch sử; Ngân Hàng chờ rút.

Chạy lại nhiều lần vẫn an toàn. Cột isopenshop: lúc thêm cột, mọi tài khoản đã có được đặt 1;
tài khoản tạo sau đó mặc định 0 (admin đổi thành 1 để cho phép giao dịch ở Chợ Đen).
"""
import json
import time

VERSION = 122


async def _cols(c, table: str) -> set[str]:
    return {r['name'] for r in await (await c.execute(f'PRAGMA table_info({table})')).fetchall()}


async def init_v122(db):
    c = db._conn
    if 'isopenshop' not in await _cols(c, 'nguoi_choi'):
        await c.execute('ALTER TABLE nguoi_choi ADD COLUMN isopenshop INTEGER NOT NULL DEFAULT 0')
        await c.execute('UPDATE nguoi_choi SET isopenshop=1')     # tài khoản đã tạo trước bản này: được giao dịch
    cols = await _cols(c, 'cho_den_rao_ban')
    if 'tien_te' not in cols:
        await c.execute('ALTER TABLE cho_den_rao_ban ADD COLUMN tien_te INTEGER NOT NULL DEFAULT 900001')
    if 'type_vp' not in cols:
        await c.execute('ALTER TABLE cho_den_rao_ban ADD COLUMN type_vp INTEGER NOT NULL DEFAULT 0')
        await c.execute('UPDATE cho_den_rao_ban SET type_vp=COALESCE((SELECT type FROM vat_pham_dinh_nghia v WHERE v.id_vp=cho_den_rao_ban.id_vp),0)')
    await c.execute('CREATE INDEX IF NOT EXISTS idx_cho_den_item_history ON cho_den_rao_ban(id_vp,trang_thai,ket_thuc_at DESC)')
    menu = [{'key': 'cho_den_mua', 'ten': 'Xem hàng', 'icon': '🏮', 'kieu': 'cho_den'},
            {'key': 'cho_den_ban', 'ten': 'Treo bán', 'icon': '🪙', 'kieu': 'cho_den_ban'},
            {'key': 'cho_den_lich_su', 'ten': 'Lịch sử giao dịch', 'icon': '📜', 'kieu': 'cho_den_lich_su'}]
    await c.execute("UPDATE dia_diem_thanh SET menu_json=? WHERE key='cho_den'", (json.dumps(menu, ensure_ascii=False),))
    if 'gui_luc' not in await _cols(c, 'ngan_hang_so_du'):
        await c.execute('ALTER TABLE ngan_hang_so_du ADD COLUMN gui_luc INTEGER NOT NULL DEFAULT 0')
    await c.execute('INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)', (VERSION, 'cho_den_mo_rong', int(time.time())))
    await c.commit()
