"""V41 - Linh Thu, co duyen Bi Canh va trung Linh Thu.

- 60 Linh Thu: 12 moi he Kim/Moc/Thuy/Hoa/Tho.
- Pham chat: 25 Ha / 20 Trung / 10 Thuong / 5 Cuc.
- Tang truong canh gioi dung cung duong cong cua player V40, nhan he so 30/50/80/110%.
- Do no 100 -> 0 sau 6 gio: 1 diem / 216 giay.
"""
from __future__ import annotations
import json, random, time
from .progression_balance_service import _position_self_stats

HUNGER_STEP_SECONDS = 216
PET_LIMIT = 10
EGG_LIMIT = 10

GRADE = {
    1: {"key":"ha","name":"Hạ phẩm","ratio":0.30,"active":1,"passive":1,"hatch":1800},
    2: {"key":"trung","name":"Trung phẩm","ratio":0.50,"active":2,"passive":2,"hatch":5400},
    3: {"key":"thuong","name":"Thượng phẩm","ratio":0.80,"active":3,"passive":3,"hatch":9000},
    4: {"key":"cuc","name":"Cực phẩm","ratio":1.10,"active":5,"passive":5,"hatch":12600},
}
ELEMENT_NAMES = {"kim":"Kim","moc":"Mộc","thuy":"Thủy","hoa":"Hỏa","tho":"Thổ"}

# Mỗi hệ đúng 5 Hạ + 4 Trung + 2 Thượng + 1 Cực = 12.
PETS = {
"kim": {
  1:["Kim Nha Lang","Thiết Giáp Trư","Bạch Vũ Ưng","Đồng Giác Lộc","Ngân Văn Xà"],
  2:["Huyền Kim Báo","Xích Đồng Hạc","Bạch Cốt Hổ","Kim Lân Tê"],
  3:["Thái Bạch Kiếm Sư","Cửu Thiên Kim Bằng"],
  4:["Vạn Kiếm Thánh Long"],
},
"moc": {
  1:["Thanh Mộc Lộc","Dã Mộc Hồ","Bích Diệp Thố","Thanh Đằng Xà","Mộc Giáp Quy"],
  2:["Linh Chi Hạc","Thanh La Điệp","Cổ Mộc Viên","Bích Ngọc Linh Miêu"],
  3:["Thương Ngô Thần Lộc","Vạn Diệp Thanh Loan"],
  4:["Kiến Mộc Tổ Linh"],
},
"thuy": {
  1:["Hàn Khê Ngư","Bạch Thủy Xà","Thủy Văn Quy","Lam Vĩ Hồ","Bích Ba Ngư"],
  2:["Hàn Nguyệt Lang","U Hải Sa","Linh Tuyền Hạc","Băng Tinh Lộc"],
  3:["Cửu U Huyền Quy","Thái Âm Băng Loan"],
  4:["Vô Tận Hải Long"],
},
"hoa": {
  1:["Xích Vĩ Hồ","Hỏa Vũ Kê","Viêm Nha Lang","Xích Lân Xà","Hỏa Giáp Hạt"],
  2:["Liệt Diễm Sư","Xích Viêm Điểu","Hỏa Linh Báo","Dung Nham Tê"],
  3:["Phần Thiên Hỏa Phượng","Cửu Dương Viêm Sư"],
  4:["Thái Sơ Chân Hoàng"],
},
"tho": {
  1:["Hoàng Thổ Khuyển","Nham Giáp Trư","Sa Văn Xà","Thạch Bối Quy","Hoàng Giác Ngưu"],
  2:["Huyền Nham Hổ","Địa Mạch Tê","Kim Sa Hạt","Thạch Linh Viên"],
  3:["Bất Động Sơn Quân","Hỗn Nguyên Địa Long"],
  4:["Thái Nhạc Kỳ Lân"],
}}

ACTIVE_NAMES = {
"kim":["Kim Nhận Trảm","Phá Giáp Kim Quang","Vạn Kiếm Tề Minh","Thái Bạch Kiếm Khí","Kim Lân Xuyên Tâm"],
"moc":["Thanh Đằng Tiên","Vạn Diệp Phi Hoa","Mộc Linh Chấn","Thương Ngô Sinh Tức","Kiến Mộc Thần Mang"],
"thuy":["Hàn Tuyền Kích","Băng Tinh Tiễn","U Hải Triều Sinh","Thái Âm Hàn Quang","Vô Tận Hải Khiếu"],
"hoa":["Xích Viêm Kích","Liệt Diễm Bạo","Phần Thiên Hỏa Vũ","Cửu Dương Chân Hỏa","Thái Sơ Niết Bàn Viêm"],
"tho":["Nham Thạch Kích","Địa Mạch Chấn","Sơn Nhạc Áp Đỉnh","Hỗn Nguyên Địa Sát","Thái Nhạc Trấn Thiên"],
}
PASSIVE_NAMES = {
"kim":["Kim Cốt","Kiếm Ý","Thiết Bích","Bạch Kim Chi Tâm","Vạn Kiếm Đồng Tâm"],
"moc":["Mộc Tâm","Sinh Cơ","Thanh Đằng Hộ Thể","Vạn Diệp Linh Tức","Kiến Mộc Huyết Mạch"],
"thuy":["Thủy Tức","Hàn Tâm","Băng Cốt","U Hải Linh Mạch","Thái Âm Huyết Mạch"],
"hoa":["Hỏa Tâm","Viêm Cốt","Liệt Dương","Phần Thiên Huyết Mạch","Niết Bàn Chân Ý"],
"tho":["Thạch Cốt","Địa Mạch","Sơn Nhạc Chi Thể","Hỗn Nguyên Hậu Thổ","Thái Nhạc Chân Thân"],
}

async def _ensure_column(db, table, col, ddl):
    rows=await (await db._conn.execute(f"PRAGMA table_info({table})")).fetchall()
    if col not in {str(r['name']) for r in rows}:
        await db._conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")

async def init_pet_system(db):
    c=db._conn
    await c.executescript('''
    CREATE TABLE IF NOT EXISTS linh_thu_dinh_nghia(
      id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, ten TEXT NOT NULL,
      he TEXT NOT NULL, pham_cap_id INTEGER NOT NULL, he_so_chi_so REAL NOT NULL,
      mo_ta TEXT NOT NULL DEFAULT '', enabled INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS linh_thu_ky_nang(
      id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL UNIQUE, ten TEXT NOT NULL,
      he TEXT NOT NULL, loai INTEGER NOT NULL, mo_ta TEXT NOT NULL DEFAULT '', hieu_ung_json TEXT NOT NULL DEFAULT '{}'
    );
    CREATE TABLE IF NOT EXISTS linh_thu_ky_nang_map(
      linh_thu_id INTEGER NOT NULL, ky_nang_id INTEGER NOT NULL, loai INTEGER NOT NULL, thu_tu INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY(linh_thu_id,ky_nang_id)
    );
    CREATE TABLE IF NOT EXISTS linh_thu_so_huu(
      id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, linh_thu_id INTEGER NOT NULL,
      cultivation_realm_id INTEGER NOT NULL DEFAULT 1, cultivation_stage INTEGER NOT NULL DEFAULT 1, exp INTEGER NOT NULL DEFAULT 0,
      do_no INTEGER NOT NULL DEFAULT 50, no_cap_nhat_at INTEGER NOT NULL DEFAULT 0,
      dang_chien_dau INTEGER NOT NULL DEFAULT 0, dang_san_vat INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX IF NOT EXISTS idx_linh_thu_owner ON linh_thu_so_huu(user_id);
    CREATE TABLE IF NOT EXISTS kho_trung_linh_thu(
      id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, trung_id INTEGER NOT NULL,
      status INTEGER NOT NULL DEFAULT 0, bat_dau_at INTEGER NOT NULL DEFAULT 0, no_at INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX IF NOT EXISTS idx_trung_owner ON kho_trung_linh_thu(user_id);
    CREATE TABLE IF NOT EXISTS cau_hinh_roi_trung_linh_thu(
      pham_cap_id INTEGER PRIMARY KEY, ty_le REAL NOT NULL DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 1, mo_ta TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS linh_thu_thuc_an(
      linh_thu_id INTEGER NOT NULL, item_id INTEGER NOT NULL, yeu_thich INTEGER NOT NULL DEFAULT 1,
      PRIMARY KEY(linh_thu_id,item_id)
    );
    ''')
    await _ensure_column(db,'san_vat_state','linh_thu_id','INTEGER')
    # Cấu hình Bí Cảnh/Cơ Duyên, có thể sửa trực tiếp trong cau_hinh.
    cfg={
      'bicanh_co_duyen_moi_5_quai':'5',
      'bicanh_co_duyen_boss_ty_le':'20',
      'bicanh_co_duyen_boss_so_luong':'50',
      'linh_thu_exp_quai_percent':'20',
      'linh_thu_gioi_han':'10','linh_thu_gioi_han_trung':'10','linh_thu_no_step_seconds':str(HUNGER_STEP_SECONDS)
    }
    for k,v in cfg.items(): await c.execute('INSERT OR IGNORE INTO cau_hinh(key,value) VALUES(?,?)',(k,v))
    for gid,pct in [(1,15.0),(2,1.0),(3,0.0),(4,0.0)]:
        await c.execute('INSERT OR IGNORE INTO cau_hinh_roi_trung_linh_thu(pham_cap_id,ty_le,enabled,mo_ta) VALUES(?,?,1,?)',(gid,pct,'Tỷ lệ nhận trứng sau khi hạ Boss tầng 10 Bí Cảnh.'))
    # Seed 60 linh thú và kỹ năng.
    pet_id=1
    for he in ('kim','moc','thuy','hoa','tho'):
        for grade in (1,2,3,4):
            for name in PETS[he][grade]:
                key=f"linh_thu_{he}_{grade}_{pet_id}"
                desc=f"{GRADE[grade]['name']} Linh Thú hệ {ELEMENT_NAMES[he]}, hệ số chỉ số {GRADE[grade]['ratio']*100:.0f}% so với tu sĩ cùng cảnh giới."
                await c.execute('''INSERT INTO linh_thu_dinh_nghia(id,key,ten,he,pham_cap_id,he_so_chi_so,mo_ta,enabled) VALUES(?,?,?,?,?,?,?,1)
                  ON CONFLICT(id) DO UPDATE SET key=excluded.key,ten=excluded.ten,he=excluded.he,pham_cap_id=excluded.pham_cap_id,he_so_chi_so=excluded.he_so_chi_so,mo_ta=excluded.mo_ta,enabled=1''',
                  (pet_id,key,name,he,grade,GRADE[grade]['ratio'],desc))
                # Tạo đúng N chủ động + N bị động theo phẩm.
                for loai,count,names in [(0,GRADE[grade]['active'],ACTIVE_NAMES[he]),(1,GRADE[grade]['passive'],PASSIVE_NAMES[he])]:
                    for idx in range(count):
                        skey=f"pet_{pet_id}_{'a' if loai==0 else 'p'}_{idx+1}"
                        sname=names[idx]
                        if loai==0:
                            mult=round(1.00 + grade*.10 + idx*.12,2)
                            pierce=min(0.45,0.04*grade+0.03*idx)
                            effect={'kind':'damage','multiplier':mult,'pierce':pierce}
                            sdesc=f"Tự động thi triển khi đồng hành: gây {mult*100:.0f}% Chiến lực Linh Thú, xuyên {pierce*100:.0f}% phòng ngự mục tiêu."
                        else:
                            effect={'atk_percent':2.0+grade*1.5+idx*0.8,'crit_percent':1.0+grade*.8+idx*.4,'damage_percent':1.5+grade+idx*.5,'skill_chance_percent':1.0+grade*.8+idx*.5}
                            sdesc=f"Nội tại: +{effect['atk_percent']:.1f}% Chiến lực, +{effect['crit_percent']:.1f}% bạo kích và +{effect['damage_percent']:.1f}% sát thương Linh Thú."
                        await c.execute('''INSERT INTO linh_thu_ky_nang(key,ten,he,loai,mo_ta,hieu_ung_json) VALUES(?,?,?,?,?,?)
                          ON CONFLICT(key) DO UPDATE SET ten=excluded.ten,he=excluded.he,loai=excluded.loai,mo_ta=excluded.mo_ta,hieu_ung_json=excluded.hieu_ung_json''',
                          (skey,sname,he,loai,sdesc,json.dumps(effect,ensure_ascii=False)))
                        sr=await (await c.execute('SELECT id FROM linh_thu_ky_nang WHERE key=?',(skey,))).fetchone()
                        await c.execute('INSERT OR REPLACE INTO linh_thu_ky_nang_map(linh_thu_id,ky_nang_id,loai,thu_tu) VALUES(?,?,?,?)',(pet_id,int(sr['id']),loai,idx+1))
                pet_id+=1
    # Thức ăn ưa thích lấy từ chính catalog thảo dược/khoáng vật. Hạ/Trung 5-10 loại, Thượng/Cực đúng 1.
    foods=[int(r['id_vp']) for r in await (await c.execute('''SELECT v.id_vp FROM vat_pham_dinh_nghia v JOIN type_vp t ON t.id_type=v.type
      WHERE t.ten_type IN ('thao_duoc','khoang_vat') AND COALESCE(v.hidden,0)=0 AND COALESCE(v.admin_only,0)=0 ORDER BY v.id_vp''')).fetchall()]
    if foods:
        await c.execute('DELETE FROM linh_thu_thuc_an')
        for pid in range(1,61):
            r=await (await c.execute('SELECT pham_cap_id FROM linh_thu_dinh_nghia WHERE id=?',(pid,))).fetchone(); grade=int(r['pham_cap_id'])
            count=1 if grade>=3 else 5+((pid*3)%6) # 5..10
            start=(pid*7)%len(foods)
            chosen=[]
            for j in range(min(count,len(foods))):
                iid=foods[(start+j*5)%len(foods)]
                if iid not in chosen: chosen.append(iid)
            for iid in chosen: await c.execute('INSERT OR IGNORE INTO linh_thu_thuc_an(linh_thu_id,item_id,yeu_thich) VALUES(?,?,1)',(pid,iid))
    await c.commit()

async def _realm_order(db, realm_id:int)->int:
    r=await db.def_fetchone('SELECT realm_order FROM cultivation_realm WHERE id=?',(int(realm_id),))
    return int(r['realm_order'] if r else 1)

async def _pet_stats_row(db,row):
    order=await _realm_order(db,int(row['cultivation_realm_id']))
    hp,nn,atk,de=await _position_self_stats(db,order,int(row['cultivation_stage']))
    ratio=float(row['he_so_chi_so'])
    return {'hp':max(1,round(hp*ratio)),'noi_nang':max(1,round(nn*ratio)),'atk':max(1,round(atk*ratio)),'def':max(0,round(de*ratio))}

async def _sync_hunger(db,user_id:int):
    now=int(time.time()); departed=[]
    rows=await (await db._conn.execute('''SELECT o.*,d.ten FROM linh_thu_so_huu o JOIN linh_thu_dinh_nghia d ON d.id=o.linh_thu_id WHERE o.user_id=?''',(user_id,))).fetchall()
    for r in rows:
        last=int(r['no_cap_nhat_at'] or r['created_at'] or now)
        elapsed=max(0,now-last); loss=elapsed//HUNGER_STEP_SECONDS
        hunger=max(0,int(r['do_no'])-int(loss))
        new_last=last+int(loss)*HUNGER_STEP_SECONDS if loss else last
        if hunger<=0:
            departed.append(str(r['ten']))
            await db._conn.execute('DELETE FROM linh_thu_so_huu WHERE id=?',(int(r['id']),))
        elif hunger!=int(r['do_no']) or new_last!=last:
            await db._conn.execute('UPDATE linh_thu_so_huu SET do_no=?,no_cap_nhat_at=? WHERE id=?',(hunger,new_last,int(r['id'])))
    if rows: await db._conn.commit()
    return departed

async def _skills_for_pet(db,def_id:int):
    rows=await (await db._conn.execute('''SELECT k.*,m.loai,m.thu_tu FROM linh_thu_ky_nang_map m JOIN linh_thu_ky_nang k ON k.id=m.ky_nang_id
      WHERE m.linh_thu_id=? ORDER BY m.loai,m.thu_tu''',(def_id,))).fetchall()
    out=[]
    for r in rows:
        try: eff=json.loads(r['hieu_ung_json'] or '{}')
        except Exception: eff={}
        out.append({'id':int(r['id']),'ten':r['ten'],'loai':int(r['loai']),'mo_ta':r['mo_ta'],'effect':eff})
    return out

async def _exp_need(db,realm_id:int,stage:int)->int:
    r=await db.def_fetchone('SELECT required_exp FROM cultivation_stage WHERE realm_id=? AND stage=?',(realm_id,stage))
    return max(1,int(r['required_exp'] if r else 1))

async def pet_payload(db,user_id:int):
    departed=await _sync_hunger(db,user_id)
    pets=[]
    rows=await (await db._conn.execute('''SELECT o.*,d.ten,d.he,d.pham_cap_id,d.he_so_chi_so,d.mo_ta,r.name realm_name,r.realm_order
      FROM linh_thu_so_huu o JOIN linh_thu_dinh_nghia d ON d.id=o.linh_thu_id JOIN cultivation_realm r ON r.id=o.cultivation_realm_id
      WHERE o.user_id=? ORDER BY o.dang_chien_dau DESC,d.pham_cap_id DESC,o.id''',(user_id,))).fetchall()
    for r in rows:
        stats=await _pet_stats_row(db,r); skills=await _skills_for_pet(db,int(r['linh_thu_id']))
        fav=await (await db._conn.execute('''SELECT v.id_vp,v.ten FROM linh_thu_thuc_an f JOIN vat_pham_dinh_nghia v ON v.id_vp=f.item_id WHERE f.linh_thu_id=? ORDER BY v.id_vp''',(int(r['linh_thu_id']),))).fetchall()
        pets.append({'id':int(r['id']),'def_id':int(r['linh_thu_id']),'ten':r['ten'],'he':r['he'],'he_ten':ELEMENT_NAMES.get(str(r['he']),r['he']),
          'pham_cap_id':int(r['pham_cap_id']),'pham_cap':GRADE[int(r['pham_cap_id'])]['name'],'ratio':round(float(r['he_so_chi_so'])*100),
          'realm':r['realm_name'],'realm_order':int(r['realm_order']),'stage':int(r['cultivation_stage']),'exp':int(r['exp']),'exp_need':await _exp_need(db,int(r['cultivation_realm_id']),int(r['cultivation_stage'])),
          'do_no':int(r['do_no']),'dang_chien_dau':bool(r['dang_chien_dau']),'dang_san_vat':bool(r['dang_san_vat']),'stats':stats,
          'skills':skills,'favorite_foods':[{'id':int(x['id_vp']),'ten':x['ten']} for x in fav]})
    eggs=[]
    erows=await (await db._conn.execute('''SELECT k.*,d.ten,d.pham_cap_id,d.thoi_gian_ap FROM kho_trung_linh_thu k JOIN vat_pham_dinh_nghia d ON d.id_vp=k.trung_id
      WHERE k.user_id=? ORDER BY k.status DESC,k.id''',(user_id,))).fetchall()
    now=int(time.time())
    for e in erows:
        eggs.append({'id':int(e['id']),'ten':e['ten'],'pham_cap_id':int(e['pham_cap_id']),'pham_cap':GRADE[int(e['pham_cap_id'])]['name'],
                     'status':int(e['status']),'duration':int(e['thoi_gian_ap']),'remaining':max(0,int(e['no_at'])-now) if int(e['status'])==1 else 0,'ready':bool(int(e['status'])==1 and now>=int(e['no_at']))})
    # Thức ăn người chơi đang có.
    inv=await db._get_player_items(user_id,'nhan_khong_gian'); amounts={}
    for it in inv:
        try: amounts[int(it.get('id_vp'))]=amounts.get(int(it.get('id_vp')),0)+int(it.get('so_luong',0))
        except Exception: pass
    food_rows=await (await db._conn.execute('''SELECT v.id_vp,v.ten FROM vat_pham_dinh_nghia v JOIN type_vp t ON t.id_type=v.type WHERE t.ten_type IN ('thao_duoc','khoang_vat') ORDER BY v.id_vp''')).fetchall()
    foods=[{'id':int(x['id_vp']),'ten':x['ten'],'qty':int(amounts.get(int(x['id_vp']),0))} for x in food_rows if amounts.get(int(x['id_vp']),0)>0]
    return {'pets':pets,'eggs':eggs,'foods':foods,'departed':departed,'pet_limit':PET_LIMIT,'egg_limit':EGG_LIMIT,'chien_dau_slots':await _pet_slots(db,user_id),'hunger_step_seconds':HUNGER_STEP_SECONDS}


async def roll_floor10_egg(db,user_id:int):
    rows=await (await db._conn.execute('SELECT pham_cap_id,ty_le FROM cau_hinh_roi_trung_linh_thu WHERE enabled=1 AND ty_le>0 ORDER BY pham_cap_id DESC')).fetchall()
    roll=random.random()*100; cur=0.0; egg_items={1:940001,2:940002,3:940003,4:940004}
    for r in rows:
        cur+=float(r['ty_le'])
        if roll<cur:
            iid=egg_items.get(int(r['pham_cap_id'])); dn=await db.get_dinh_nghia_vat_pham(iid) if iid else None
            if not dn:return False,None,''
            vp_key=await db.them_vat_pham(user_id,iid,1)
            return True,{'id_vp':iid,'vp_key':vp_key,'ten':str(dn['ten'])},f"Nhận {dn['ten']} vào Nhẫn Không Gian. Hãy bấm Sử dụng để đưa vào Kho Ấp."
    return False,None,''

async def start_hatch(db,user_id:int,egg_id:int):
    e=await (await db._conn.execute('''SELECT k.*,d.thoi_gian_ap,d.ten FROM kho_trung_linh_thu k JOIN vat_pham_dinh_nghia d ON d.id_vp=k.trung_id WHERE k.id=? AND k.user_id=?''',(egg_id,user_id))).fetchone()
    if not e:return False,'Không tìm thấy trứng.'
    if int(e['status'])==1:return False,'Trứng này đang được ấp.'
    active=await (await db._conn.execute('SELECT COUNT(*) c FROM kho_trung_linh_thu WHERE user_id=? AND status=1',(user_id,))).fetchone()
    if int(active['c'])>0:return False,'Mỗi lần chỉ có thể ấp 1 trứng.'
    now=int(time.time());await db._conn.execute('UPDATE kho_trung_linh_thu SET status=1,bat_dau_at=?,no_at=? WHERE id=?',(now,now+int(e['thoi_gian_ap']),egg_id));await db._conn.commit()
    return True,f"Bắt đầu ấp {e['ten']}."

async def claim_hatch(db,user_id:int,egg_id:int):
    await _sync_hunger(db,user_id)
    e=await (await db._conn.execute('''SELECT k.*,d.pham_cap_id,d.ten FROM kho_trung_linh_thu k JOIN vat_pham_dinh_nghia d ON d.id_vp=k.trung_id WHERE k.id=? AND k.user_id=?''',(egg_id,user_id))).fetchone()
    if not e:return False,'Không tìm thấy trứng.',None
    if int(e['status'])!=1:return False,'Trứng chưa bắt đầu ấp.',None
    if int(time.time())<int(e['no_at']):return False,'Trứng chưa nở.',None
    cnt=await (await db._conn.execute('SELECT COUNT(*) c FROM linh_thu_so_huu WHERE user_id=?',(user_id,))).fetchone()
    if int(cnt['c'])>=PET_LIMIT:return False,'Chuồng Linh Thú đã đầy 10/10.',None
    pool=await (await db._conn.execute('SELECT * FROM linh_thu_dinh_nghia WHERE pham_cap_id=? AND enabled=1',(int(e['pham_cap_id']),))).fetchall()
    if not pool:return False,'Chưa có Linh Thú ở phẩm cấp này.',None
    d=random.choice(list(pool));now=int(time.time())
    await db._conn.execute('INSERT INTO linh_thu_so_huu(user_id,linh_thu_id,cultivation_realm_id,cultivation_stage,exp,do_no,no_cap_nhat_at,created_at) VALUES(?,?,1,1,0,50,?,?)',(user_id,int(d['id']),now,now))
    await db._conn.execute('DELETE FROM kho_trung_linh_thu WHERE id=?',(egg_id,));await db._conn.commit()
    return True,f"Trứng nở thành {GRADE[int(e['pham_cap_id'])]['name']} · {d['ten']}! Độ no ban đầu 50/100.",{'ten':d['ten']}

async def _pet_slots(db,user_id:int)->int:
    """Số Linh Thú được đeo cùng lúc: 1, hoặc 2 nếu có kỹ năng Song Thú (Thú Đạo)."""
    from src.features.thien_phu.service import get_thien_phu_skills
    from src.features.thien_phu.skills import allowed_pets
    return allowed_pets(await get_thien_phu_skills(db,user_id))

async def equip_pet(db,user_id:int,pet_id:int):
    await _sync_hunger(db,user_id)
    p=await (await db._conn.execute('SELECT * FROM linh_thu_so_huu WHERE id=? AND user_id=?',(pet_id,user_id))).fetchone()
    if not p:return False,'Không tìm thấy Linh Thú.'
    if int(p['dang_san_vat']):return False,'Linh Thú đang đi thu thập Sản vật.'
    if int(p['dang_chien_dau']):return True,'Linh Thú này đang đồng hành chiến đấu.'
    slots=await _pet_slots(db,user_id)
    equipped=[int(r['id']) for r in await (await db._conn.execute('SELECT id FROM linh_thu_so_huu WHERE user_id=? AND dang_chien_dau=1 ORDER BY id',(user_id,))).fetchall()]
    # Chỗ đầy thì con đeo lâu nhất nghỉ chiến để nhường chỗ.
    for old_id in equipped[:max(0,len(equipped)-slots+1)]:
        await db._conn.execute('UPDATE linh_thu_so_huu SET dang_chien_dau=0 WHERE id=?',(old_id,))
    await db._conn.execute('UPDATE linh_thu_so_huu SET dang_chien_dau=1 WHERE id=?',(pet_id,));await db._conn.commit()
    return True,'Đã chọn Linh Thú đồng hành chiến đấu.'

async def unequip_pet(db,user_id:int):
    await db._conn.execute('UPDATE linh_thu_so_huu SET dang_chien_dau=0 WHERE user_id=?',(user_id,));await db._conn.commit();return True,'Đã cho Linh Thú nghỉ chiến.'

async def feed_pet(db,user_id:int,pet_id:int,item_id:int):
    await _sync_hunger(db,user_id)
    p=await (await db._conn.execute('SELECT * FROM linh_thu_so_huu WHERE id=? AND user_id=?',(pet_id,user_id))).fetchone()
    if not p:return False,'Linh Thú không còn tồn tại.',None
    d=await (await db._conn.execute('''SELECT v.key,v.ten,t.ten_type FROM vat_pham_dinh_nghia v JOIN type_vp t ON t.id_type=v.type WHERE v.id_vp=?''',(item_id,))).fetchone()
    if not d or d['ten_type'] not in ('thao_duoc','khoang_vat'):return False,'Chỉ có thể cho ăn thảo dược hoặc khoáng vật.',None
    if not await db.tieu_hao_vat_pham(user_id,str(d['key']),1):return False,'Bạn không có thức ăn này.',None
    fav=await (await db._conn.execute('SELECT 1 x FROM linh_thu_thuc_an WHERE linh_thu_id=? AND item_id=?',(int(p['linh_thu_id']),item_id))).fetchone()
    gain=20 if fav else 5; new=min(100,int(p['do_no'])+gain)
    await db._conn.execute('UPDATE linh_thu_so_huu SET do_no=?,no_cap_nhat_at=? WHERE id=?',(new,int(time.time()),pet_id));await db._conn.commit()
    return True,f"{d['ten']} {'là thức ăn yêu thích' if fav else 'không phải thức ăn yêu thích'}: +{gain} độ no.",new

async def _auto_pet_progress(db,pet_id:int,gain:int):
    p=await (await db._conn.execute('SELECT * FROM linh_thu_so_huu WHERE id=?',(pet_id,))).fetchone()
    if not p:return None
    rid=int(p['cultivation_realm_id']); stage=int(p['cultivation_stage']); exp=max(0,int(p['exp'])+max(0,int(gain)));up=[]
    while True:
        rr=await db.def_fetchone('SELECT realm_order,max_stage,name FROM cultivation_realm WHERE id=?',(rid,))
        need=await _exp_need(db,rid,stage)
        if exp<need:break
        if int(rr['realm_order'])>=15 and stage>=int(rr['max_stage']): exp=min(exp,need);break
        exp-=need
        if stage<int(rr['max_stage']): stage+=1
        else:
            nr=await db.def_fetchone('SELECT id,name FROM cultivation_realm WHERE realm_order=?',(int(rr['realm_order'])+1,))
            if not nr:break
            rid=int(nr['id']);stage=1
        up.append(1)
    await db._conn.execute('UPDATE linh_thu_so_huu SET cultivation_realm_id=?,cultivation_stage=?,exp=? WHERE id=?',(rid,stage,exp,pet_id));await db._conn.commit()
    return {'gain':int(gain),'up':len(up)}

async def _active_pet_rows(db,user_id:int):
    """Linh Thú đang đồng hành (tối đa số chỗ đeo hiện có)."""
    await _sync_hunger(db,user_id)
    slots=await _pet_slots(db,user_id)
    return await (await db._conn.execute('''SELECT o.*,d.ten,d.he,d.pham_cap_id,d.he_so_chi_so FROM linh_thu_so_huu o JOIN linh_thu_dinh_nghia d ON d.id=o.linh_thu_id
      WHERE o.user_id=? AND o.dang_chien_dau=1 ORDER BY o.id LIMIT ?''',(user_id,slots))).fetchall()

async def has_active_pet(db,user_id:int)->bool:
    return bool(await _active_pet_rows(db,user_id))

async def grant_pet_exp(db,user_id:int,monster_exp:int):
    pets=await _active_pet_rows(db,user_id)
    if not pets:return None
    pct=float(await db.get_cau_hinh_float('linh_thu_exp_quai_percent',20.0))/100.0
    gain=max(1,round(max(0,int(monster_exp))*pct)) if monster_exp>0 else 0
    if gain<=0:return None
    up=0
    for p in pets:
        res=await _auto_pet_progress(db,int(p['id']),gain); up+=int(res['up'] if res else 0)
    return {'pet_id':int(pets[0]['id']),'gain':gain,'up':up}

async def _one_pet_attack(db,p,monster_hp:int,monster_def:int,bonus:dict,sk:dict):
    from src.features.thien_phu.skills import LINH_TINH_DMG
    stats=await _pet_stats_row(db,p); skills=await _skills_for_pet(db,int(p['linh_thu_id']))
    passives=[x for x in skills if x['loai']==1]; actives=[x for x in skills if x['loai']==0]
    atk_pct=float(bonus.get('pet_atk_percent',0)); crit_pct=float(bonus.get('pet_crit_percent',0)); dmg_pct=LINH_TINH_DMG*sk.get('linh_tinh',0.0); skill_bonus=0.0
    for s in passives:
        e=s['effect'];atk_pct+=float(e.get('atk_percent',0));crit_pct+=float(e.get('crit_percent',0));dmg_pct+=float(e.get('damage_percent',0));skill_bonus+=float(e.get('skill_chance_percent',0))
    atk=max(1,round(stats['atk']*(1+atk_pct/100)))
    grade=int(p['pham_cap_id']);skill_chance=min(.80,{1:.35,2:.45,3:.55,4:.65}[grade]+skill_bonus/100)
    use_skill=bool(actives and random.random()<skill_chance); mult=1.0;pierce=0.0;skill_name=None
    if use_skill:
        s=random.choice(actives);skill_name=s['ten'];e=s['effect'];mult=float(e.get('multiplier',1));pierce=float(e.get('pierce',0))
    effective_def=max(0,float(monster_def)*(1-pierce));mitigation=min(.70,effective_def/(effective_def+atk*8+1))
    crit=random.random()<min(.50,.05+crit_pct/100)
    dmg=max(1,round(atk*mult*(1-mitigation)*(1+dmg_pct/100)*(1.5 if crit else 1)))
    text=f"🐾 {p['ten']} " + (f"thi triển {skill_name}" if skill_name else "tấn công") + f", gây {dmg:,} sát thương" + (" — BẠO KÍCH!" if crit else ".")
    return dmg,text,skill_name

async def pet_combat_attack(db,user_id:int,monster_hp:int,monster_def:int):
    """Mọi Linh Thú đang đồng hành ra đòn lần lượt; trả (HP đối thủ sau cùng, mô tả) hoặc (HP cũ, None)."""
    from src.features.thien_phu.service import get_thien_phu_bonuses, get_thien_phu_skills
    pets=await _active_pet_rows(db,user_id)
    if not pets:return monster_hp,None
    bonus=await get_thien_phu_bonuses(db,user_id); sk=await get_thien_phu_skills(db,user_id)
    hp=int(monster_hp); total=0; texts=[]; names=[]; used=[]
    for p in pets:
        dmg,text,skill_name=await _one_pet_attack(db,p,hp,monster_def,bonus,sk)
        hp=max(0,hp-dmg); total+=dmg; texts.append(text); names.append(str(p['ten']))
        if skill_name: used.append(skill_name)
    return hp,{'damage':total,'text':' '.join(texts),'pet':' & '.join(names),'skill':', '.join(used) or None}

async def grant_bicanh_fate(db,user_id:int,enemy_no:int):
    total=0;messages=[]
    if enemy_no%5==0:
        val=max(0,int(await db.get_cau_hinh_float('bicanh_co_duyen_moi_5_quai',5)));total+=val
        if val:messages.append(f"🌠 Chuỗi 5 Huyễn Thú: +{val} Cơ Duyên.")
    if enemy_no==10:
        chance=max(0,min(100,float(await db.get_cau_hinh_float('bicanh_co_duyen_boss_ty_le',20))))
        if random.random()*100<chance:
            val=max(0,int(await db.get_cau_hinh_float('bicanh_co_duyen_boss_so_luong',50)));total+=val
            if val:messages.append(f"👑 Thủ Hộ Giả ban cơ duyên: +{val} Cơ Duyên.")
    if total:
        await db._conn.execute('UPDATE nguoi_choi SET cultivation_fate=MAX(0,cultivation_fate+?) WHERE user_id=?',(total,user_id));await db._conn.commit()
    return total,messages

async def available_resource_pets(db,user_id:int):
    await _sync_hunger(db,user_id)
    rows=await (await db._conn.execute('''SELECT o.id,d.ten,d.pham_cap_id,o.do_no FROM linh_thu_so_huu o JOIN linh_thu_dinh_nghia d ON d.id=o.linh_thu_id
      WHERE o.user_id=? AND o.dang_chien_dau=0 AND o.dang_san_vat=0 ORDER BY d.pham_cap_id DESC,o.id''',(user_id,))).fetchall()
    return [{'id':int(r['id']),'ten':r['ten'],'pham_cap':GRADE[int(r['pham_cap_id'])]['name'],'do_no':int(r['do_no'])} for r in rows]
