"""V121 · Chợ Đen, Ngân Hàng, phạt tử vong. Chạy lại nhiều lần vẫn an toàn."""
import json
import time

from src.services.cho_den_service import init_cho_den
from src.services.ngan_hang_service import init_ngan_hang
from src.services.tu_vong_service import init_tu_vong

VERSION = 121

LOCATIONS = [
    {'key': 'cho_den', 'ten': 'Chợ Đen', 'thu_tu': 90, 'mo_ta': 'Đạo hữu tự treo giá mua bán vật phẩm; phí 10% trên tiền bán.',
     'npc': ('npc_cho_den', 'Lão Quỷ Chợ Đen', '🏮', 'cho_den',
             'Ở đây không hỏi xuất xứ, chỉ hỏi giá. Treo hàng thì giá không dưới bảy phần giá Thành Trì; bán được, lão lấy một phần mười.'),
     'menu': [{'key': 'cho_den_mua', 'ten': 'Xem hàng', 'icon': '🏮', 'kieu': 'cho_den'},
              {'key': 'cho_den_ban', 'ten': 'Treo bán', 'icon': '🪙', 'kieu': 'cho_den_ban'}]},
    {'key': 'ngan_hang', 'ten': 'Ngân Hàng', 'thu_tu': 91, 'mo_ta': 'Gửi mọi loại tiền tệ, không giới hạn; rút ra mất phí 2%.',
     'npc': ('npc_ngan_hang', 'Chưởng Quỹ Tiền Trang', '🏦', 'ngan_hang',
             'Tiền gửi ở tiền trang không ai cướp được, kể cả khi đạo hữu bị đột kích hay tử trận. Rút ra, tiền trang thu hai phần trăm.'),
     'menu': [{'key': 'ngan_hang', 'ten': 'Gửi / Rút tiền', 'icon': '🏦', 'kieu': 'ngan_hang'}]},
]


async def init_v121(db):
    await init_cho_den(db)
    await init_ngan_hang(db)
    await init_tu_vong(db)
    c = db._conn
    for loc in LOCATIONS:
        nkey, nten, avatar, loai, loi_chao = loc['npc']
        npc = await (await c.execute('SELECT id_npc FROM npc_template WHERE key=? LIMIT 1', (nkey,))).fetchone()
        if npc:
            npc_id = int(npc['id_npc'])
        else:
            cur = await c.execute('INSERT INTO npc_template(key,ten_npc,avatar,loai_npc,loi_chao,mo_ta) VALUES(?,?,?,?,?,?)',
                                  (nkey, nten, avatar, loai, loi_chao, loc['mo_ta']))
            npc_id = int(cur.lastrowid)
        menu = json.dumps(loc['menu'], ensure_ascii=False)
        row = await (await c.execute('SELECT id FROM dia_diem_thanh WHERE key=? LIMIT 1', (loc['key'],))).fetchone()
        if row:
            await c.execute('UPDATE dia_diem_thanh SET ten=?,npc_id=?,thu_tu=?,mo_ta=?,menu_json=? WHERE id=?',
                            (loc['ten'], npc_id, loc['thu_tu'], loc['mo_ta'], menu, int(row['id'])))
        else:
            await c.execute('INSERT INTO dia_diem_thanh(key,ten,npc_id,thu_tu,mo_ta,menu_json) VALUES(?,?,?,?,?,?)',
                            (loc['key'], loc['ten'], npc_id, loc['thu_tu'], loc['mo_ta'], menu))
    await c.execute('CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY,name TEXT NOT NULL,applied_at INTEGER NOT NULL)')
    await c.execute('INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)', (VERSION, 'cho_den_ngan_hang', int(time.time())))
    await c.commit()
