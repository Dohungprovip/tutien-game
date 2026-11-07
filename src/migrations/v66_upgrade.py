import json
import time

PILL_TYPE = 10
RECIPE_TYPE = 14

# 14 lần chuyển từ cảnh giới hiện tại sang cảnh giới kế tiếp.
# Mỗi viên cho +25% cố định, chỉ đúng mốc cảnh giới và không áp dụng Độ Kiếp.
REALM_PILLS = [
    {
        'target_order': 2, 'name': 'Khai Nguyên Đan', 'grade': 1, 'recipe_id': 6601, 'pill_id': 970201,
        'success': 62, 'explode': 18, 'ingredients': [(30001,3,1),(30005,2,1),(30009,1,1),(30010,2,1)]
    },
    {
        'target_order': 3, 'name': 'Khí Động Đan', 'grade': 1, 'recipe_id': 6602, 'pill_id': 970202,
        'success': 60, 'explode': 20, 'ingredients': [(30003,3,1),(30006,2,1),(30008,2,1),(30012,1,1)]
    },
    {
        'target_order': 4, 'name': 'Ly Hợp Đan', 'grade': 2, 'recipe_id': 6603, 'pill_id': 970203,
        'success': 58, 'explode': 22, 'ingredients': [(30046,3,1),(30047,2,1),(30049,2,1),(30054,2,1)]
    },
    {
        'target_order': 5, 'name': 'Chân Nguyên Đan', 'grade': 2, 'recipe_id': 6604, 'pill_id': 970204,
        'success': 56, 'explode': 24, 'ingredients': [(30052,4,1),(30055,2,1),(30056,2,1),(30057,2,1)]
    },
    {
        'target_order': 6, 'name': 'Thần Du Đan', 'grade': 3, 'recipe_id': 6605, 'pill_id': 970205,
        'success': 54, 'explode': 26, 'ingredients': [(30088,4,2),(30090,3,2),(30093,2,2),(30096,2,2)]
    },
    {
        'target_order': 7, 'name': 'Siêu Phàm Đan', 'grade': 4, 'recipe_id': 6606, 'pill_id': 970206,
        'success': 52, 'explode': 28, 'ingredients': [(30124,4,2),(30127,3,2),(30130,2,2),(30131,2,2)]
    },
    {
        'target_order': 8, 'name': 'Nhập Thánh Đan', 'grade': 5, 'recipe_id': 6607, 'pill_id': 970207,
        'success': 50, 'explode': 30, 'ingredients': [(30154,4,2),(30156,3,2),(30161,3,2),(30164,2,2)]
    },
    {
        'target_order': 9, 'name': 'Thánh Vương Đan', 'grade': 6, 'recipe_id': 6608, 'pill_id': 970208,
        'success': 48, 'explode': 31, 'ingredients': [(30187,5,3),(30188,4,3),(30190,3,3),(30195,2,3)]
    },
    {
        'target_order': 10, 'name': 'Phản Hư Đan', 'grade': 7, 'recipe_id': 6609, 'pill_id': 970209,
        'success': 46, 'explode': 32, 'ingredients': [(30213,5,3),(30217,4,3),(30218,3,3),(30222,2,3)]
    },
    {
        'target_order': 11, 'name': 'Hư Vương Đan', 'grade': 8, 'recipe_id': 6610, 'pill_id': 970210,
        'success': 44, 'explode': 33, 'ingredients': [(30238,5,3),(30240,4,3),(30243,3,3),(30246,2,3)]
    },
    {
        'target_order': 12, 'name': 'Đạo Nguyên Đan', 'grade': 9, 'recipe_id': 6611, 'pill_id': 970211,
        'success': 42, 'explode': 34, 'ingredients': [(30257,6,3),(30260,4,3),(30261,3,3),(30265,3,3)]
    },
    {
        'target_order': 13, 'name': 'Đế Tôn Đan', 'grade': 10, 'recipe_id': 6612, 'pill_id': 970212,
        'success': 40, 'explode': 35, 'ingredients': [(30275,6,3),(30277,5,3),(30279,4,3),(30284,3,3)]
    },
    {
        'target_order': 14, 'name': 'Ngụy Đế Đan', 'grade': 11, 'recipe_id': 6613, 'pill_id': 970213,
        'success': 38, 'explode': 36, 'ingredients': [(30289,7,3),(30291,6,3),(30293,4,3),(30298,3,3)]
    },
    {
        'target_order': 15, 'name': 'Đại Đế Đan', 'grade': 11, 'recipe_id': 6614, 'pill_id': 970214,
        'success': 34, 'explode': 40, 'ingredients': [(30289,8,3),(30296,6,3),(30297,5,3),(30299,4,3),(30300,3,3)]
    },
]


def _slug(name: str) -> str:
    table = str.maketrans({
        'Đ':'D','đ':'d','á':'a','à':'a','ả':'a','ã':'a','ạ':'a','ă':'a','ắ':'a','ằ':'a','ẳ':'a','ẵ':'a','ặ':'a','â':'a','ấ':'a','ầ':'a','ẩ':'a','ẫ':'a','ậ':'a',
        'é':'e','è':'e','ẻ':'e','ẽ':'e','ẹ':'e','ê':'e','ế':'e','ề':'e','ể':'e','ễ':'e','ệ':'e',
        'í':'i','ì':'i','ỉ':'i','ĩ':'i','ị':'i','ó':'o','ò':'o','ỏ':'o','õ':'o','ọ':'o','ô':'o','ố':'o','ồ':'o','ổ':'o','ỗ':'o','ộ':'o','ơ':'o','ớ':'o','ờ':'o','ở':'o','ỡ':'o','ợ':'o',
        'ú':'u','ù':'u','ủ':'u','ũ':'u','ụ':'u','ư':'u','ứ':'u','ừ':'u','ử':'u','ữ':'u','ự':'u','ý':'y','ỳ':'y','ỷ':'y','ỹ':'y','ỵ':'y',
        'Á':'A','À':'A','Ả':'A','Ã':'A','Ạ':'A','Ă':'A','Ắ':'A','Ằ':'A','Ẳ':'A','Ẵ':'A','Ặ':'A','Â':'A','Ấ':'A','Ầ':'A','Ẩ':'A','Ẫ':'A','Ậ':'A',
        'É':'E','È':'E','Ẻ':'E','Ẽ':'E','Ẹ':'E','Ê':'E','Ế':'E','Ề':'E','Ể':'E','Ễ':'E','Ệ':'E',
        'Í':'I','Ì':'I','Ỉ':'I','Ĩ':'I','Ị':'I','Ó':'O','Ò':'O','Ỏ':'O','Õ':'O','Ọ':'O','Ô':'O','Ố':'O','Ồ':'O','Ổ':'O','Ỗ':'O','Ộ':'O','Ơ':'O','Ớ':'O','Ờ':'O','Ở':'O','Ỡ':'O','Ợ':'O',
        'Ú':'U','Ù':'U','Ủ':'U','Ũ':'U','Ụ':'U','Ư':'U','Ứ':'U','Ừ':'U','Ử':'U','Ữ':'U','Ự':'U','Ý':'Y','Ỳ':'Y','Ỷ':'Y','Ỹ':'Y','Ỵ':'Y'
    })
    out=''.join(ch.lower() if ch.isalnum() else '_' for ch in name.translate(table))
    while '__' in out: out=out.replace('__','_')
    return out.strip('_')


async def _cols(db, table: str):
    return {str(r['name']) for r in await (await db._conn.execute(f'PRAGMA table_info({table})')).fetchall()}


async def _realm_name(c, order: int) -> str:
    row=await (await c.execute('SELECT name FROM cultivation_realm WHERE realm_order=?',(int(order),))).fetchone()
    return str(row['name']) if row else f'Cảnh giới {order}'


async def _grade_name(c, grade: int) -> str:
    row=await (await c.execute('SELECT ten FROM pham_cap_vat_pham WHERE id=?',(int(grade),))).fetchone()
    return str(row['ten']) if row else f'Phẩm cấp {grade}'


async def _ingredient_description(c, specs):
    parts=[]
    for herb_id, qty, purity_id in specs:
        herb=await (await c.execute('SELECT ten FROM vat_pham_dinh_nghia WHERE id_vp=?',(int(herb_id),))).fetchone()
        purity=await (await c.execute('SELECT ten FROM do_tinh_khiet_vat_pham WHERE id=?',(int(purity_id),))).fetchone()
        parts.append(f"{str(herb['ten']) if herb else ('Thảo dược #'+str(herb_id))} x{qty} ({str(purity['ten']) if purity else 'Hạ phẩm'} trở lên)")
    return '; '.join(parts)


async def init_v66(db):
    c=db._conn
    first_seed=not bool(await (await c.execute("SELECT 1 FROM cau_hinh WHERE key='v66_canh_gioi_dan_seeded' LIMIT 1")).fetchone())

    player_cols=await _cols(db,'nguoi_choi')
    if 'dot_pha_bonus_muc_tieu' not in player_cols:
        await c.execute('ALTER TABLE nguoi_choi ADD COLUMN dot_pha_bonus_muc_tieu INTEGER NOT NULL DEFAULT 0')

    buff_cols=await _cols(db,'linh_dan_buff_nguoi_choi')
    if 'target_realm_order' not in buff_cols:
        await c.execute('ALTER TABLE linh_dan_buff_nguoi_choi ADD COLUMN target_realm_order INTEGER NOT NULL DEFAULT 0')

    now=int(time.time())
    pill_ids=[]
    for spec in REALM_PILLS:
        target=int(spec['target_order'])
        source=target-1
        source_name=await _realm_name(c,source)
        target_name=await _realm_name(c,target)
        grade=int(spec['grade'])
        grade_name=await _grade_name(c,grade)
        pill_id=int(spec['pill_id'])
        recipe_id=int(spec['recipe_id'])
        pill_ids.append(pill_id)
        key=f"canh_gioi_dan_{_slug(target_name)}"
        recipe_key=f"ct_{key}"
        recipe_item_id=71000+recipe_id

        desc=(f"{spec['name']} chỉ dùng khi đang ở {source_name} để chuẩn bị Đột Phá lên {target_name}. "
              f"Tăng cố định +25% tỷ lệ Đột Phá cho đúng lần phá cảnh này. Không cộng dồn nhiều viên và hoàn toàn không ảnh hưởng Độ Kiếp.")
        await c.execute('''INSERT INTO vat_pham_dinh_nghia
            (id_vp,key,ten,type,do_tinh_khiet,canh_gioi_yeu_cau,tao_boi_admin,drop_rate,admin_only,hidden,cho_phep_stack,mo_ta,pham_cap_id,do_tinh_khiet_id)
            VALUES(?,?,?,?,20,?,0,0,0,0,1,?,?,1)
            ON CONFLICT(id_vp) DO UPDATE SET key=excluded.key,ten=excluded.ten,type=excluded.type,
              canh_gioi_yeu_cau=excluded.canh_gioi_yeu_cau,tao_boi_admin=0,drop_rate=0,admin_only=0,hidden=0,
              cho_phep_stack=1,mo_ta=excluded.mo_ta,pham_cap_id=excluded.pham_cap_id''',
            (pill_id,key,str(spec['name']),PILL_TYPE,max(0,source-1),desc,grade))

        effects=[{
            'key':'breakthrough_bonus_percent','value':25.0,'fixed':1,
            'source_realm_order':source,'source_realm_name':source_name,
            'target_realm_order':target,'target_realm_name':target_name,
        }]
        effect_desc=f"Tỷ lệ Đột Phá vào {target_name} +25.0%. Cố định, chỉ một lần, không áp dụng cho Độ Kiếp."
        await c.execute('''INSERT INTO dan_duoc_hieu_ung(temp_id,effects_json,duration_seconds,mo_ta_hieu_ung,active,updated_at)
            VALUES(?,?,0,?,1,?) ON CONFLICT(temp_id) DO UPDATE SET effects_json=excluded.effects_json,duration_seconds=0,
            mo_ta_hieu_ung=excluded.mo_ta_hieu_ung,active=1,updated_at=excluded.updated_at''',
            (pill_id,json.dumps(effects,ensure_ascii=False,separators=(',',':')),effect_desc,now))

        ingredients=[]
        for pos,(herb_id,qty,purity_id) in enumerate(spec['ingredients'],1):
            ingredients.append({
                'thu_tu':pos,'thao_duoc_id':int(herb_id),'so_luong':int(qty),
                'pham_cap_toi_thieu':grade,'do_tinh_khiet_toi_thieu':int(purity_id)
            })
        material_desc=await _ingredient_description(c,spec['ingredients'])
        recipe_desc=(f"Đan phương luyện {spec['name']} ({grade_name}). Dùng khi {source_name} chuẩn bị Đột Phá lên {target_name}; "
                     f"thành đan cho +25% tỷ lệ Đột Phá, không ảnh hưởng Độ Kiếp. "
                     f"Công thức yêu cầu đúng thứ tự. Nguyên liệu: {material_desc}. "
                     f"Tỷ lệ cơ bản {spec['success']}% thành đan, {spec['explode']}% nổ lò; sản lượng 1 viên.")
        await c.execute('''INSERT INTO dan_duoc_cong_thuc
            (id,key,ten_cong_thuc,pham_cap_id,nguyen_lieu,dan_id,ti_le_thanh_cong,ti_le_no_lo,so_dan_min,so_dan_max,mo_ta,trang_thai)
            VALUES(?,?,?,?,?,?,?,?,1,1,?,1)
            ON CONFLICT(id) DO UPDATE SET key=excluded.key,ten_cong_thuc=excluded.ten_cong_thuc,pham_cap_id=excluded.pham_cap_id,
              nguyen_lieu=excluded.nguyen_lieu,dan_id=excluded.dan_id,ti_le_thanh_cong=excluded.ti_le_thanh_cong,
              ti_le_no_lo=excluded.ti_le_no_lo,so_dan_min=1,so_dan_max=1,mo_ta=excluded.mo_ta,trang_thai=1''',
            (recipe_id,recipe_key,str(spec['name']),grade,json.dumps(ingredients,ensure_ascii=False,separators=(',',':')),
             pill_id,float(spec['success']),float(spec['explode']),recipe_desc))

        recipe_item_key=f'dan_phuong_item_{recipe_key}'
        recipe_item_desc=f"Đan Phương · {spec['name']}. {recipe_desc}"
        await c.execute('''INSERT INTO vat_pham_dinh_nghia
            (id_vp,key,ten,type,do_tinh_khiet,canh_gioi_yeu_cau,tao_boi_admin,drop_rate,admin_only,hidden,cho_phep_stack,mo_ta,pham_cap_id,do_tinh_khiet_id,cong_thuc_id)
            VALUES(?,?,?,?,20,?,0,1,0,0,0,?,?,1,?)
            ON CONFLICT(id_vp) DO UPDATE SET key=excluded.key,ten=excluded.ten,type=excluded.type,canh_gioi_yeu_cau=excluded.canh_gioi_yeu_cau,
              tao_boi_admin=0,drop_rate=1,admin_only=0,hidden=0,cho_phep_stack=0,mo_ta=excluded.mo_ta,
              pham_cap_id=excluded.pham_cap_id,do_tinh_khiet_id=1,cong_thuc_id=excluded.cong_thuc_id''',
            (recipe_item_id,recipe_item_key,f"Đan Phương · {spec['name']}",RECIPE_TYPE,max(0,grade-1),recipe_item_desc,grade,recipe_id))

    # Thành phẩm không được sinh tự nhiên ở quầy Đan dược. Đan phương vẫn là ứng viên shop bình thường.
    if pill_ids:
        ph=','.join('?'*len(pill_ids))
        await c.execute(f'DELETE FROM itemshop WHERE temp_id IN ({ph})',pill_ids)
        await c.execute(f'DELETE FROM shop_thanh_stock WHERE temp_id IN ({ph})',pill_ids)

    # Lần đầu nâng cấp: xóa stock đan phương chu kỳ hiện tại để 14 đan phương mới có thể xuất hiện ngay khi mở shop.
    if first_seed:
        await c.execute('DELETE FROM shop_thanh_stock WHERE tab_id=109')

    await c.execute("INSERT INTO cau_hinh(key,value) VALUES('v66_canh_gioi_dan_seeded','1') ON CONFLICT(key) DO UPDATE SET value='1'")
    await c.commit()
