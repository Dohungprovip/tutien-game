import json

CATALOG_FLAG = 'v32_vo_luyen_catalog_seeded'

GRADE_DISTRIBUTION = [300,260,220,190,160,140,120,80,55,45,30]
MINERAL_DISTRIBUTION = [36,32,28,26,24,22,20,18,14,12,8]
HERB_DISTRIBUTION = [45,40,36,32,30,27,24,21,18,15,12]
PILL_DISTRIBUTION = [35,30,26,22,20,18,15,12,9,8,5]
GRADE_KEYS = ['pham','dia','thien','huyen','linh','thanh','thanh_vuong','phan_hu','hu_vuong','dao_nguyen','de']
GRADE_NAMES = ['Phàm','Địa','Thiên','Huyền','Linh','Thánh','Thánh Vương','Phản Hư','Hư Vương','Đạo Nguyên','Đế']
GRADE_REQUIRE = [0,1,2,3,4,6,8,9,10,11,12]
FORGE_RATES = [94,92,89,86,82,78,73,68,63,57,50]
ALCHEMY_RATES = [90,88,85,82,78,74,69,64,59,53,46]

SLOT_META = {
    1: ('vu_khi','Vũ Khí',['Kiếm','Đao','Thương','Kích','Côn','Phiến','Cung','Luân','Chùy','Trượng']),
    2: ('dau_khoi','Đầu Khôi',['Khôi','Quan','Miện','Trâm','Mão','Ngọc Quan']),
    3: ('giap','Giáp',['Giáp','Bào','Y','Khải','Linh Y','Chiến Bào']),
    4: ('ho_uyen','Hộ Uyển',['Hộ Uyển','Thủ Giáp','Uyển Luân','Linh Thủ','Hộ Thủ']),
    5: ('hai','Hài',['Hài','Ngoa','Vân Ngoa','Linh Hài','Phong Ngoa']),
    6: ('phap_bao','Pháp Bảo',['Ấn','Kính','Châu','Đỉnh','Tháp','Chung','Kỳ','Hồ','Luân','Ngọc'])
}

PREFIXES = [
    'Lăng Tiêu','Huyết Chiến','Phong Vũ','Cửu Âm','Hắc Phong','Tinh La','Hằng La','Hư Không','Tinh Giới','Ma Vực',
    'Dương Viêm','Nguyệt Hoa','Tử Tinh','Long Cốt','Phượng Viêm','Thiên Lôi','Băng Phách','Huyền Minh','Càn Khôn','Đế Uy',
    'Đạo Nguyên','Thánh Linh','Tinh Hà','Vạn Kiếm','Hỗn Độn','Thái Hư','Vô Cực','Thiên Khung','Địa Mạch','Xích Tiêu',
    'Thanh Minh','Kim Ô','Ngân Nguyệt','Tử Điện','Hắc Diệu','Bạch Hồng','Thương Lan','Vân Hải','Thiên Tinh','Huyền Dương'
]
CORES = [
    'Liệt Không','Trấn Nhạc','Phá Quân','Ngưng Sương','Thiên Viêm','Huyền Phong','Tụ Linh','Trảm Tinh','Khóa Hư','Định Hải',
    'Ngự Lôi','Phục Ma','Trấn Hồn','Hộ Mệnh','Toái Nguyệt','Khai Thiên','Bất Diệt','Vạn Tượng','Thái Sơ','Hỗn Nguyên',
    'Tinh Thần','Đế Quang','Thánh Huyết','Long Uy','Phượng Minh','Cửu Chuyển','Luân Hồi','Thiên Cương','Địa Sát','Vô Ảnh',
    'Huyền Sát','Thanh Vân','Tử Hà','Xích Dương','Băng Tâm','Lôi Cực','Phong Ảnh','Kim Cương','Mộc Linh','Thủy Nguyệt'
]
SUFFIXES = ['Sơ Thức','Nhất Chuyển','Nhị Chuyển','Tam Chuyển','Tứ Chuyển','Ngũ Chuyển','Lục Chuyển','Thất Chuyển','Bát Chuyển','Cửu Chuyển','Viên Mãn','Chân Ý']

MINERAL_BASES = [
    'Huyền Thiết','Tinh Thiết','Xích Đồng','Bạch Ngân','Tử Kim','Hắc Diệu Thạch','Tinh Cương','Nguyệt Ngân','Lôi Tinh','Hỏa Tinh',
    'Băng Tinh','Phong Tinh','Thổ Tinh','Mộc Tinh','Thủy Tinh','Kim Tinh','Long Cốt Khoáng','Phượng Huyết Thạch','Thiên Thanh Thạch','Địa Tâm Thiết',
    'Hư Không Tinh','Tinh Không Sa','Hỗn Nguyên Thạch','Thái Hư Ngọc','Càn Khôn Tinh','Đế Lưu Kim','Thánh Linh Tinh','Đạo Nguyên Thạch','Hư Vương Tinh','Phản Hư Sa'
]
MINERAL_ADJ = ['Thô','Tinh Luyện','Huyền Văn','Linh Tủy','Thiên Mạch','Địa Tâm','Tinh Hà','Cổ Mạch','Vạn Niên','Thái Sơ','Hỗn Độn','Đế Quang']

HERB_COLORS = ['Thanh','Bích','Xích','Tử','Bạch','Hắc','Kim','Ngân','Lam','Huyền','Ngọc','Tinh','Thiên','Địa','Vân']
HERB_CORES = ['Linh Chi','Huyết Sâm','Nguyệt Hoa','Dương Thảo','Băng Tâm Hoa','Hỏa Linh Thảo','Thanh Linh Diệp','Tụ Hồn Quả','Dưỡng Mạch Đằng','Ngưng Thần Lan','Long Huyết Thảo','Phượng Vĩ Hoa','Tinh Thần Quả','Hư Không Đằng','Địa Tâm Liên','Thiên Lôi Thảo','Cửu Chuyển Căn','Huyền Âm Quả','Thái Dương Hoa','Vạn Linh Chi']
HERB_SUFFIXES = ['Mầm','Lá','Hoa','Quả','Căn','Tủy','Nhụy','Hạt','Đằng','Tinh']

PILL_FAMILIES = [
    'Tụ Linh','Hồi Nguyên','Hồi Huyết','Dưỡng Mạch','Tẩy Tủy','Cường Thể','Ngưng Thần','Dưỡng Hồn','Thanh Tâm','Bạo Nguyên',
    'Hộ Mạch','Phá Chướng','Thông Huyền','Tụ Khí','Ngưng Nguyên','Thăng Linh','Huyết Khí','Thánh Tức','Hư Linh','Đạo Nguyên',
    'Đế Tức','Long Huyết','Phượng Tủy','Thiên Lôi','Băng Tâm','Hỏa Linh','Tinh Thần','Hư Không','Càn Khôn','Vạn Linh'
]
PILL_EPITHETS = ['Sơ','Chân','Huyền','Linh','Thánh','Vương','Hư','Đạo','Đế','Cửu Chuyển','Viên Mãn','Thái Sơ']


def _equip_name(global_i:int, grade_i:int, slot:int)->str:
    p=PREFIXES[(global_i*7 + grade_i*3 + slot) % len(PREFIXES)]
    c=CORES[(global_i*11 + grade_i*5 + slot*2) % len(CORES)]
    noun=SLOT_META[slot][2][(global_i+grade_i) % len(SLOT_META[slot][2])]
    s=SUFFIXES[(global_i//17 + grade_i + slot) % len(SUFFIXES)]
    return f'{p} {c} {noun} · {s}'


def _mineral_name(i:int, grade_i:int)->str:
    b=MINERAL_BASES[(i*5+grade_i*3)%len(MINERAL_BASES)]
    a=MINERAL_ADJ[(i*7+grade_i)%len(MINERAL_ADJ)]
    return f'{b} · {a}'


def _herb_name(i:int, grade_i:int)->str:
    a=HERB_COLORS[(i*3+grade_i)%len(HERB_COLORS)]
    b=HERB_CORES[(i*7+grade_i*2)%len(HERB_CORES)]
    c=HERB_SUFFIXES[(i*11+grade_i)%len(HERB_SUFFIXES)]
    return f'{a} {b} · {c}'


def _pill_name(i:int, grade_i:int)->str:
    f=PILL_FAMILIES[(i*5+grade_i)%len(PILL_FAMILIES)]
    e=PILL_EPITHETS[(i*7+grade_i)%len(PILL_EPITHETS)]
    return f'{f} Đan · {e}'


def _base_opts(slot:int, grade:int, variant:int):
    # Giá trị cố định; option % chỉ xuất hiện qua random affix khi luyện ra Thượng/Cực phẩm.
    atk=[10,18,30,45,70,105,155,225,320,440,600][grade-1]
    de=[8,14,22,34,52,78,115,165,230,315,430][grade-1]
    hp=[80,150,280,520,950,1800,3300,6000,11000,22000,45000][grade-1]
    spd=[1,2,3,4,5,7,9,12,16,20,25][grade-1]
    # Biến thiên ±~12% để 1600 template không hoàn toàn giống nhau.
    scale=0.92 + ((variant*13)%17)/100.0
    def n(v): return max(1, int(round(v*scale)))
    if slot==1: return [(3,n(atk)),(7,max(1,n(spd)//2))]
    if slot==2: return [(1,n(hp*0.55)),(5,n(de*0.65))]
    if slot==3: return [(1,n(hp)),(5,n(de))]
    if slot==4: return [(3,n(atk*0.38)),(5,n(de*0.55))]
    if slot==5: return [(1,n(hp*0.35)),(7,n(spd))]
    return [(1,n(hp*0.45)),(3,n(atk*0.45)),(5,n(de*0.35))]


def _json_load(v, default):
    if isinstance(v,(list,dict)): return v
    try:return json.loads(v or json.dumps(default))
    except Exception:return default


async def _clean_json_holdings(conn, removed:set[int]):
    if not removed:return
    # Player inventory/equipment.
    rows=await (await conn.execute('SELECT user_id,nhan_khong_gian,da_trang_bi FROM nguoi_choi')).fetchall()
    for r in rows:
        changed=False; vals={}
        for col in ('nhan_khong_gian','da_trang_bi'):
            arr=_json_load(r[col],[]); new=[]
            for x in arr:
                if isinstance(x,dict) and int(x.get('id_vp',-1)) in removed:
                    changed=True; continue
                new.append(x)
            vals[col]=new
        if changed:
            await conn.execute('UPDATE nguoi_choi SET nhan_khong_gian=?,da_trang_bi=? WHERE user_id=?',(
                json.dumps(vals['nhan_khong_gian'],ensure_ascii=False,separators=(',',':')),
                json.dumps(vals['da_trang_bi'],ensure_ascii=False,separators=(',',':')),int(r['user_id'])))
    # Tông môn warehouse JSON.
    try:
        rows=await (await conn.execute('SELECT id,kho_vat_pham FROM mon_phai')).fetchall()
        for r in rows:
            arr=_json_load(r['kho_vat_pham'],[]); new=[x for x in arr if not (isinstance(x,dict) and int(x.get('id_vp',-1)) in removed)]
            if len(new)!=len(arr): await conn.execute('UPDATE mon_phai SET kho_vat_pham=? WHERE id=?',(json.dumps(new,ensure_ascii=False,separators=(',',':')),int(r['id'])))
    except Exception: pass
    # Bảo Các snapshots.
    try:
        rows=await (await conn.execute('SELECT id,item_json FROM tong_mon_bao_cac')).fetchall()
        for r in rows:
            x=_json_load(r['item_json'],{})
            if isinstance(x,dict) and int(x.get('id_vp',-1)) in removed:
                await conn.execute('DELETE FROM tong_mon_bao_cac WHERE id=?',(int(r['id']),))
    except Exception: pass


async def seed_v32_catalog(conn):
    # Flag exists only after v32 was applied successfully. Never overwrite later admin edits.
    flag=await (await conn.execute("SELECT value FROM cau_hinh WHERE key=?",(CATALOG_FLAG,))).fetchone()
    if flag and str(flag['value'])=='1':
        return

    await conn.execute('INSERT OR IGNORE INTO type_vp(id_type,ten_type,mo_ta) VALUES(13,\'khoang_vat\',\'Khoáng vật\')')
    await conn.execute('INSERT OR IGNORE INTO type_vp(id_type,ten_type,mo_ta) VALUES(17,\'ban_ve\',\'Bản vẽ bắt buộc để Luyện Khí một trang bị cụ thể\')')
    await conn.execute('INSERT OR IGNORE INTO type_vp(id_type,ten_type,mo_ta) VALUES(9,\'thao_duoc\',\'Thảo dược dùng cho luyện đan\')')
    await conn.execute('INSERT OR IGNORE INTO type_vp(id_type,ten_type,mo_ta) VALUES(10,\'dan_duoc\',\'Đan dược thành phẩm\')')
    await conn.executescript('''
    CREATE TABLE IF NOT EXISTS luyen_khi_cong_thuc(
      id INTEGER PRIMARY KEY AUTOINCREMENT,key TEXT NOT NULL UNIQUE,ten_cong_thuc TEXT NOT NULL,
      pham_cap_id INTEGER NOT NULL DEFAULT 1,nguyen_lieu TEXT NOT NULL DEFAULT '[]',thanh_pham_id INTEGER NOT NULL,
      ban_ve_id INTEGER,ti_le_thanh_cong REAL NOT NULL DEFAULT 100,so_luong_min INTEGER NOT NULL DEFAULT 1,
      so_luong_max INTEGER NOT NULL DEFAULT 1,mo_ta TEXT NOT NULL DEFAULT '',trang_thai INTEGER NOT NULL DEFAULT 1,
      FOREIGN KEY(pham_cap_id) REFERENCES pham_cap_vat_pham(id),
      FOREIGN KEY(thanh_pham_id) REFERENCES vat_pham_dinh_nghia(id_vp),
      FOREIGN KEY(ban_ve_id) REFERENCES vat_pham_dinh_nghia(id_vp));
    ''')

    # Replace the old forging catalog completely: equipment + ore + blueprints + forge recipes.
    old_rows=await (await conn.execute('SELECT id_vp FROM vat_pham_dinh_nghia WHERE type BETWEEN 1 AND 6 OR type IN (13,17)')).fetchall()
    old_ids={int(r['id_vp']) for r in old_rows}
    await _clean_json_holdings(conn,old_ids)
    try: await conn.execute('UPDATE lich_su_luyen_khi SET cong_thuc_id=NULL WHERE cong_thuc_id IS NOT NULL')
    except Exception: pass
    await conn.execute('DELETE FROM luyen_khi_cong_thuc')
    if old_ids:
        marks=','.join('?' for _ in old_ids); args=tuple(sorted(old_ids))
        await conn.execute(f'DELETE FROM itemshop WHERE temp_id IN ({marks})',args)
        await conn.execute(f'DELETE FROM vat_pham_option_mac_dinh WHERE temp_id IN ({marks})',args)
        await conn.execute(f'DELETE FROM vat_pham_dinh_nghia WHERE id_vp IN ({marks})',args)

    # Remove any half-applied V32 ranges before deterministic re-seed.
    ranges=[(10001,11600),(20001,20240),(30001,30300),(40001,40200),(50001,51600)]
    for lo,hi in ranges:
        await conn.execute('DELETE FROM itemshop WHERE temp_id BETWEEN ? AND ?',(lo,hi))
        await conn.execute('DELETE FROM vat_pham_option_mac_dinh WHERE temp_id BETWEEN ? AND ?',(lo,hi))
        await conn.execute('DELETE FROM vat_pham_dinh_nghia WHERE id_vp BETWEEN ? AND ?',(lo,hi))

    # 240 minerals, explicitly beginning at 20001.
    minerals_by_grade=[]; mid=20001; global_m=0
    purity_by_grade=[1,1,1,2,2,2,2,3,3,3,3]
    for gi,count in enumerate(MINERAL_DISTRIBUTION,1):
        arr=[]
        for j in range(count):
            name=_mineral_name(global_m,gi-1); key=f'kv_{GRADE_KEYS[gi-1]}_{j+1:03d}'
            # Cycle purity around the grade baseline so the same tier offers better/worse ore quality.
            base=purity_by_grade[gi-1]; purity=max(1,min(4,base + (1 if j%11==0 else 0)))
            await conn.execute('''INSERT INTO vat_pham_dinh_nghia(id_vp,key,ten,type,do_tinh_khiet,canh_gioi_yeu_cau,tao_boi_admin,drop_rate,admin_only,hidden,cho_phep_stack,mo_ta,pham_cap_id,do_tinh_khiet_id)
                                  VALUES(?,?,?,13,100,?,0,1,0,0,1,?,?,?)''',
                               (mid,key,name,GRADE_REQUIRE[gi-1],f'Khoáng vật {GRADE_NAMES[gi-1]} cấp dùng cho Luyện Khí. ID khoáng vật V32.',gi,purity))
            arr.append(mid); mid+=1; global_m+=1
        minerals_by_grade.append(arr)

    # 1600 equipment + 1600 blueprints. High grade counts intentionally taper sharply from Phản Hư upward.
    eqid=10001; bvid=50001; global_e=0; recipe_rows=[]
    for gi,count in enumerate(GRADE_DISTRIBUTION,1):
        mins=minerals_by_grade[gi-1]
        for j in range(count):
            slot=(j%6)+1; name=_equip_name(global_e,gi-1,slot)
            key=f'tb_{GRADE_KEYS[gi-1]}_{SLOT_META[slot][0]}_{j+1:04d}'
            await conn.execute('''INSERT INTO vat_pham_dinh_nghia(id_vp,key,ten,type,do_tinh_khiet,canh_gioi_yeu_cau,tao_boi_admin,drop_rate,admin_only,hidden,cho_phep_stack,mo_ta,pham_cap_id,do_tinh_khiet_id)
                                  VALUES(?,?,?, ?,100,?,0,0,0,0,0,?,?,1)''',
                               (eqid,key,name,slot,GRADE_REQUIRE[gi-1],f'Trang bị {GRADE_NAMES[gi-1]} cấp phong cách Võ Luyện. Chỉ trang bị luyện ra đạt Thượng phẩm/Cực phẩm mới nhận dòng hiếm.',gi))
            for oid,val in _base_opts(slot,gi,j):
                await conn.execute('INSERT INTO vat_pham_option_mac_dinh(temp_id,id_chi_so,gia_tri) VALUES(?,?,?)',(eqid,oid,val))
            bvkey=f'ban_ve_{key}'; bvname=f'Bản Vẽ · {name}'
            await conn.execute('''INSERT INTO vat_pham_dinh_nghia(id_vp,key,ten,type,do_tinh_khiet,canh_gioi_yeu_cau,tao_boi_admin,drop_rate,admin_only,hidden,cho_phep_stack,mo_ta,pham_cap_id,do_tinh_khiet_id)
                                  VALUES(?,?,?,17,100,?,0,0,0,0,1,?,?,1)''',
                               (bvid,bvkey,bvname,GRADE_REQUIRE[gi-1],f'Bản vẽ bắt buộc để luyện {name}. Bản vẽ không bị tiêu hao khi luyện.',gi))
            # 3 exact ores, quantities increase by grade and item variant.
            a=mins[(j*3)%len(mins)]; b=mins[(j*5+1)%len(mins)]; c=mins[(j*7+2)%len(mins)]
            q1=2+(j%2); q2=1+((j//3)%2); q3=1+(1 if gi>=7 and j%5==0 else 0)
            min_purity=1 if gi<=4 else (2 if gi<=7 else 3)
            mats=[
                {'vat_pham_id':a,'so_luong':q1,'pham_cap_toi_thieu':gi,'do_tinh_khiet_toi_thieu':min_purity},
                {'vat_pham_id':b,'so_luong':q2,'pham_cap_toi_thieu':gi,'do_tinh_khiet_toi_thieu':min_purity},
                {'vat_pham_id':c,'so_luong':q3,'pham_cap_toi_thieu':gi,'do_tinh_khiet_toi_thieu':min_purity},
            ]
            recipe_rows.append((f'lk_{key}',f'Luyện {name}',gi,json.dumps(mats,ensure_ascii=False,separators=(',',':')),eqid,bvid,FORGE_RATES[gi-1],1,1,
                                f'Công thức {GRADE_NAMES[gi-1]} cấp. Cần đúng Bản Vẽ; thứ tự khoáng vật không ảnh hưởng.'))
            eqid+=1; bvid+=1; global_e+=1
    await conn.executemany('''INSERT INTO luyen_khi_cong_thuc(key,ten_cong_thuc,pham_cap_id,nguyen_lieu,thanh_pham_id,ban_ve_id,ti_le_thanh_cong,so_luong_min,so_luong_max,mo_ta,trang_thai)
                              VALUES(?,?,?,?,?,?,?,?,?,?,1)''',recipe_rows)
    # Link definitions back to their recipe IDs for admin inspection.
    await conn.execute('''UPDATE vat_pham_dinh_nghia SET cong_thuc_id=(SELECT id FROM luyen_khi_cong_thuc l WHERE l.thanh_pham_id=vat_pham_dinh_nghia.id_vp)
                          WHERE id_vp BETWEEN 10001 AND 11600''')

    # 300 herbs beginning at 30001. Existing combat/alchemy sample herbs are preserved; these are the new V32 herb ecosystem.
    herbs_by_grade=[]; hid=30001; global_h=0
    for gi,count in enumerate(HERB_DISTRIBUTION,1):
        arr=[]
        for j in range(count):
            name=_herb_name(global_h,gi-1); key=f'td_{GRADE_KEYS[gi-1]}_{j+1:03d}'
            purity=max(1,min(4,1+(gi>=4)+(gi>=8)+(1 if gi>=11 and j%5==0 else 0)))
            await conn.execute('''INSERT INTO vat_pham_dinh_nghia(id_vp,key,ten,type,do_tinh_khiet,canh_gioi_yeu_cau,tao_boi_admin,drop_rate,admin_only,hidden,cho_phep_stack,mo_ta,pham_cap_id,do_tinh_khiet_id)
                                  VALUES(?,?,?,9,100,?,0,1,0,0,1,?,?,?)''',
                               (hid,key,name,GRADE_REQUIRE[gi-1],f'Thảo dược {GRADE_NAMES[gi-1]} cấp dùng trong các đan phương V32.',gi,purity))
            arr.append(hid);hid+=1;global_h+=1
        herbs_by_grade.append(arr)

    # 200 new pills + 200 recipes. One unique core herb per pill prevents recipe ambiguity.
    pid=40001; global_p=0; all_herbs=[x for group in herbs_by_grade for x in group]
    pill_recipes=[]
    core_cursor=0
    for gi,count in enumerate(PILL_DISTRIBUTION,1):
        group=herbs_by_grade[gi-1]
        for j in range(count):
            name=_pill_name(global_p,gi-1); key=f'dan_{GRADE_KEYS[gi-1]}_{j+1:03d}'
            await conn.execute('''INSERT INTO vat_pham_dinh_nghia(id_vp,key,ten,type,do_tinh_khiet,canh_gioi_yeu_cau,tao_boi_admin,drop_rate,admin_only,hidden,cho_phep_stack,mo_ta,pham_cap_id,do_tinh_khiet_id)
                                  VALUES(?,?,?,10,100,?,0,0,0,0,1,?,?,1)''',
                               (pid,key,name,GRADE_REQUIRE[gi-1],f'Đan dược {GRADE_NAMES[gi-1]} cấp thuộc bộ 200 đan V32. Hiệu lực cụ thể có thể mở rộng qua bảng cấu hình vật phẩm.',gi))
            core=all_herbs[core_cursor]; core_cursor+=1
            b=group[(j*3+1)%len(group)]; c=group[(j*7+2)%len(group)]
            # Avoid duplicate IDs inside one recipe while preserving exact order.
            if b==core:b=group[(j*3+3)%len(group)]
            if c in (core,b):c=group[(j*7+5)%len(group)]
            min_purity=1 if gi<=4 else (2 if gi<=7 else 3)
            mats=[
                {'thu_tu':1,'thao_duoc_id':core,'so_luong':1+(j%2),'pham_cap_toi_thieu':gi,'do_tinh_khiet_toi_thieu':min_purity},
                {'thu_tu':2,'thao_duoc_id':b,'so_luong':1,'pham_cap_toi_thieu':gi,'do_tinh_khiet_toi_thieu':min_purity},
                {'thu_tu':3,'thao_duoc_id':c,'so_luong':1+((j//2)%2),'pham_cap_toi_thieu':gi,'do_tinh_khiet_toi_thieu':min_purity},
            ]
            rate=ALCHEMY_RATES[gi-1]; no_lo=max(4,round((100-rate)*0.72,2))
            pill_recipes.append((f'ct_{key}',name,gi,json.dumps(mats,ensure_ascii=False,separators=(',',':')),pid,rate,no_lo,1,1+(1 if gi<=4 else 0),
                                 f'Đan phương {GRADE_NAMES[gi-1]} cấp. Luyện theo đúng thứ tự ba loại thảo dược.'))
            pid+=1;global_p+=1
    # Do not delete legacy recipes/pills because Hồi Máu/Hồi Nguyên are wired to combat; add exactly 200 new V32 recipes.
    await conn.executemany('''INSERT INTO dan_duoc_cong_thuc(key,ten_cong_thuc,pham_cap_id,nguyen_lieu,dan_id,ti_le_thanh_cong,ti_le_no_lo,so_dan_min,so_dan_max,mo_ta,trang_thai)
                              VALUES(?,?,?,?,?,?,?,?,?,?,1)''',pill_recipes)
    await conn.execute('''UPDATE vat_pham_dinh_nghia SET cong_thuc_id=(SELECT id FROM dan_duoc_cong_thuc d WHERE d.dan_id=vat_pham_dinh_nghia.id_vp)
                          WHERE id_vp BETWEEN 40001 AND 40200''')

    # Marker only after everything succeeded.
    await conn.execute('INSERT INTO cau_hinh(key,value) VALUES(?,\'1\') ON CONFLICT(key) DO UPDATE SET value=excluded.value',(CATALOG_FLAG,))
    await conn.commit()
