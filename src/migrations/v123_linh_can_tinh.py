"""V123 · Linh Căn Tinh: 20 vật phẩm (5 hệ x 4 bậc Hạ-Cực) cần để nâng phẩm Linh Căn. Chạy lại an toàn."""
import time

from src.services.linh_can_service import ELEMENTS, TIERS, TIER_NAMES, item_id, item_name

VERSION = 123
TIER_PURITY = {'ha': 20, 'trung': 55, 'thuong': 85, 'cuc': 110}


async def init_v123(db):
    c = db._conn
    for tier in TIERS:
        for he in ELEMENTS:
            desc = (f"Tinh hoa Linh Căn hệ {ELEMENTS[he]}, bậc {TIER_NAMES[tier]}. "
                    f"Cần 1 viên khi nâng phẩm Linh Căn {ELEMENTS[he]} đang ở {TIER_NAMES[tier]} (kèm phí Linh Thạch). "
                    "Rơi rất hiếm từ quái Thủ Lĩnh; quái cảnh giới càng cao càng rơi bậc cao.")
            await c.execute('''INSERT INTO vat_pham_dinh_nghia
                (id_vp,key,ten,type,do_tinh_khiet,canh_gioi_yeu_cau,tao_boi_admin,drop_rate,admin_only,hidden,cho_phep_stack,mo_ta,pham_cap_id,do_tinh_khiet_id)
                VALUES(?,?,?,7,?,0,0,0,0,0,1,?,?,?)
                ON CONFLICT(id_vp) DO UPDATE SET key=excluded.key,ten=excluded.ten,type=7,do_tinh_khiet=excluded.do_tinh_khiet,
                  drop_rate=0,admin_only=0,hidden=0,cho_phep_stack=1,mo_ta=excluded.mo_ta,pham_cap_id=excluded.pham_cap_id,do_tinh_khiet_id=excluded.do_tinh_khiet_id''',
                (item_id(he, tier), f'linh_can_tinh_{he}_{tier}', item_name(he, tier), TIER_PURITY[tier], desc,
                 TIERS.index(tier) + 1, TIERS.index(tier) + 1))
    await c.execute('INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)', (VERSION, 'linh_can_tinh', int(time.time())))
    await c.commit()
