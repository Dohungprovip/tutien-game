REALM_TITLES = [
    (7, 'realm_7', 'Siêu Phàm Chân Nhân', '#71d7ff'),
    (8, 'realm_8', 'Nhập Thánh Tôn Giả', '#8ec5ff'),
    (9, 'realm_9', 'Thánh Vương', '#b58cff'),
    (10, 'realm_10', 'Phản Hư Tôn Giả', '#c57cff'),
    (11, 'realm_11', 'Hư Vương', '#e17bff'),
    (12, 'realm_12', 'Đạo Nguyên Tôn Giả', '#ffbd69'),
    (13, 'realm_13', 'Đế Tôn', '#ffd86e'),
    (14, 'realm_14', 'Ngụy Đế', '#ff9b68'),
    (15, 'realm_15', 'Đại Đế', '#ff6767'),
]

PROFESSION_TIERS = [
    (1, 9, 'Phàm cấp'), (10, 18, 'Địa cấp'), (19, 27, 'Thiên cấp'),
    (28, 36, 'Huyền cấp'), (37, 45, 'Linh cấp'), (46, 54, 'Thánh cấp'),
    (55, 63, 'Thánh Vương cấp'), (64, 72, 'Phản Hư cấp'),
    (73, 81, 'Hư Vương cấp'), (82, 90, 'Đạo Nguyên cấp'), (91, 100, 'Đế cấp'),
]

PROF_COLORS = ['#d8e2ea','#69bfff','#7e9cff','#b77cff','#63e1b0','#ffca65','#ffab6e','#ff886e','#ff6c91','#d96fff','#ffd85c']

async def init_titles(db):
    cols={r['name'] for r in await (await db._conn.execute('PRAGMA table_info(nguoi_choi)')).fetchall()}
    if 'danh_hieu_key' not in cols:
        await db._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN danh_hieu_key TEXT NOT NULL DEFAULT ''")
    await db._conn.commit()

async def _realm_order(db, user_id):
    r=await (await db._conn.execute('''SELECT cr.realm_order FROM nguoi_choi n
      LEFT JOIN cultivation_realm cr ON cr.id=n.cultivation_realm_id WHERE n.user_id=?''',(user_id,))).fetchone()
    return int(r['realm_order'] or 1) if r else 1

async def _profession_caps(db,user_id):
    rows=await (await db._conn.execute("SELECT loai,cap FROM nghe_nghiep_tu_vi WHERE user_id=? AND loai IN ('luyen_dan','luyen_khi')",(user_id,))).fetchall()
    out={'luyen_dan':1,'luyen_khi':1}
    for r in rows: out[str(r['loai'])]=max(1,int(r['cap'] or 1))
    return out

def _profession_titles(kind, cap):
    role='Đan Sư' if kind=='luyen_dan' else 'Luyện Khí Sư'
    icon='🔥' if kind=='luyen_dan' else '🔨'
    prefix='dan' if kind=='luyen_dan' else 'khi'
    out=[]
    for i,(lo,hi,tier) in enumerate(PROFESSION_TIERS):
        if cap < lo: break
        out.append({'key':f'{prefix}_{i+1}','ten':f'{tier} {role}','loai':kind,'icon':icon,'mau':PROF_COLORS[i],'mo_ta':f'Danh hiệu {role} đạt {tier}.'})
    return out

async def available_titles(db,user_id):
    order=await _realm_order(db,user_id)
    out=[]
    if order>=7:
        for need,key,name,color in REALM_TITLES:
            if order>=need:
                out.append({'key':key,'ten':name,'loai':'canh_gioi','icon':'☯','mau':color,'mo_ta':'Mở khi đạt đại cảnh giới tương ứng.'})
    # Danh hiệu nghề chỉ được phép sử dụng từ Thần Du trở lên.
    if order>=6:
        caps=await _profession_caps(db,user_id)
        out.extend(_profession_titles('luyen_dan',caps['luyen_dan']))
        out.extend(_profession_titles('luyen_khi',caps['luyen_khi']))
    return out

async def equipped_title(db,user_id,validate=True):
    p=await (await db._conn.execute('SELECT danh_hieu_key FROM nguoi_choi WHERE user_id=?',(user_id,))).fetchone()
    key=str(p['danh_hieu_key'] or '') if p else ''
    if not key:return None
    titles=await available_titles(db,user_id)
    found=next((x for x in titles if x['key']==key),None)
    if not found and validate:
        await db._conn.execute("UPDATE nguoi_choi SET danh_hieu_key='' WHERE user_id=?",(user_id,));await db._conn.commit()
    return found

async def titles_payload(db,user_id):
    titles=await available_titles(db,user_id)
    equipped=await equipped_title(db,user_id)
    return {'rows':titles,'equipped':equipped,'equipped_key':equipped['key'] if equipped else ''}

async def equip_title(db,user_id,key):
    key=str(key or '').strip()
    if not key:
        await db._conn.execute("UPDATE nguoi_choi SET danh_hieu_key='' WHERE user_id=?",(user_id,)); await db._conn.commit()
        return True,'Đã tháo danh hiệu.'
    titles=await available_titles(db,user_id)
    found=next((x for x in titles if x['key']==key),None)
    if not found:return False,'Danh hiệu này chưa được mở khóa.'
    await db._conn.execute('UPDATE nguoi_choi SET danh_hieu_key=? WHERE user_id=?',(key,user_id)); await db._conn.commit()
    return True,f"Đã trang bị danh hiệu {found['ten']}."
