import json, time, uuid
from src.core.player_locks import inventory_lock
from src.services import quest_service

TUTORIAL_BOOK_ID = 60902
TUTORIAL_BOOK_SKILL_KEY = 'vo_tuong_kiem_quyet_nhap_mon'
TUTORIAL_BOOK_SELL_PRICE = 70

async def _cols(db, table):
    c=await db._conn.execute(f'PRAGMA table_info({table})')
    return {r['name'] for r in await c.fetchall()}

async def init_adventure_system(db):
    c=db._conn
    # Core v7 tables.
    await c.executescript('''
    CREATE TABLE IF NOT EXISTS lich_su_lich_luyen(
      id INTEGER PRIMARY KEY AUTOINCREMENT, player_id INTEGER NOT NULL, battle_key TEXT NOT NULL UNIQUE,
      map_id INTEGER, khu_vuc_id INTEGER, quai_id INTEGER, hp_bat_dau INTEGER NOT NULL DEFAULT 0,
      hp_ket_thuc INTEGER NOT NULL DEFAULT 0, bat_dau_luc INTEGER NOT NULL, ket_thuc_luc INTEGER NOT NULL,
      ket_qua TEXT NOT NULL, so_luot INTEGER NOT NULL DEFAULT 0, tong_sat_thuong_gay_ra INTEGER NOT NULL DEFAULT 0,
      tong_sat_thuong_nhan INTEGER NOT NULL DEFAULT 0, exp_nhan INTEGER NOT NULL DEFAULT 0,
      phan_thuong_json TEXT NOT NULL DEFAULT '[]', created_at INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS lich_su_giao_tranh(
      id INTEGER PRIMARY KEY AUTOINCREMENT, battle_key TEXT NOT NULL UNIQUE, player_id INTEGER NOT NULL,
      quai_id INTEGER, map_id INTEGER, khu_vuc_id INTEGER, bat_dau_luc INTEGER NOT NULL, ket_thuc_luc INTEGER NOT NULL,
      ket_qua TEXT NOT NULL, log_json TEXT NOT NULL DEFAULT '[]', created_at INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS thanh_tri(
      id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL UNIQUE, ten TEXT NOT NULL, map_id INTEGER NOT NULL UNIQUE,
      khu_vuc_id INTEGER, mo_ta TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS map_thanh_gan_nhat(
      map_id INTEGER PRIMARY KEY, khu_vuc_id INTEGER, thanh_id INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS dia_diem_thanh(
      id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT NOT NULL UNIQUE, ten TEXT NOT NULL, npc_id INTEGER NOT NULL,
      thu_tu INTEGER NOT NULL DEFAULT 0, mo_ta TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS tien_te_cau_hinh(
      vp_id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, ten TEXT NOT NULL, mat_khi_chet INTEGER NOT NULL DEFAULT 0,
      so_chia_khi_chet INTEGER NOT NULL DEFAULT 3, la_linh_thach_chinh INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS cau_hinh_cuong_hoa(
      cap INTEGER NOT NULL, pham_cap_id INTEGER NOT NULL, ti_le_thanh_cong INTEGER NOT NULL,
      vp_chi_phi_id INTEGER NOT NULL, so_luong_chi_phi INTEGER NOT NULL, he_so_tang_chi_so REAL NOT NULL DEFAULT 1,
      co_the_tut_cap INTEGER NOT NULL DEFAULT 0, mo_ta TEXT NOT NULL DEFAULT '', PRIMARY KEY(cap, pham_cap_id)
    );
    ''')
    # Columns / migration.
    bc=await _cols(db,'ban_do')
    if 'is_safe_zone' not in bc: await c.execute('ALTER TABLE ban_do ADD COLUMN is_safe_zone INTEGER NOT NULL DEFAULT 0')
    await c.execute('UPDATE ban_do SET is_safe_zone=CASE WHEN loai_map=0 THEN 1 ELSE 0 END')
    # V9: buff bạo kích tạm thời trong combat.
    ccols=await _cols(db,'chien_dau_state')
    if 'buff_crit_rate' not in ccols: await c.execute('ALTER TABLE chien_dau_state ADD COLUMN buff_crit_rate REAL NOT NULL DEFAULT 0')
    if 'buff_crit_damage' not in ccols: await c.execute('ALTER TABLE chien_dau_state ADD COLUMN buff_crit_damage REAL NOT NULL DEFAULT 0')
    nc=await _cols(db,'npc_template')
    for col,ddl in [('key',"TEXT NOT NULL DEFAULT ''"),('avatar',"TEXT NOT NULL DEFAULT ''"),('loai_npc',"TEXT NOT NULL DEFAULT ''"),('loi_chao',"TEXT NOT NULL DEFAULT ''"),('mo_ta',"TEXT NOT NULL DEFAULT ''")]:
        if col not in nc: await c.execute(f'ALTER TABLE npc_template ADD COLUMN {col} {ddl}')
    dc=await _cols(db,'dia_diem_thanh')
    if 'menu_json' not in dc: await c.execute("ALTER TABLE dia_diem_thanh ADD COLUMN menu_json TEXT NOT NULL DEFAULT '[]'")
    tc=await _cols(db,'tab_shop')
    for col,ddl in [('key',"TEXT NOT NULL DEFAULT ''"),('dia_diem_id','INTEGER'),('type_vp_id','INTEGER'),('menu_key',"TEXT NOT NULL DEFAULT ''"),('thu_tu','INTEGER NOT NULL DEFAULT 0'),('is_active','INTEGER NOT NULL DEFAULT 1')]:
        if col not in tc: await c.execute(f'ALTER TABLE tab_shop ADD COLUMN {col} {ddl}')
    ic=await _cols(db,'itemshop')
    for col,ddl in [('pham_cap_toi_thieu','INTEGER'),('is_active','INTEGER NOT NULL DEFAULT 1')]:
        if col not in ic: await c.execute(f'ALTER TABLE itemshop ADD COLUMN {col} {ddl}')
    pc=await _cols(db,'pham_cap_vat_pham')
    for col,ddl in [('ti_le_xuat_hien','INTEGER NOT NULL DEFAULT 0'),('he_so_suc_manh','REAL NOT NULL DEFAULT 1'),('ma_mau',"TEXT NOT NULL DEFAULT '#d6d6d6'")]:
        if col not in pc: await c.execute(f'ALTER TABLE pham_cap_vat_pham ADD COLUMN {col} {ddl}')
    vc=await _cols(db,'vat_pham_dinh_nghia')
    for col,ddl in [('ky_nang_key','TEXT'),('cong_thuc_id','INTEGER')]:
        if col not in vc: await c.execute(f'ALTER TABLE vat_pham_dinh_nghia ADD COLUMN {col} {ddl}')
    cc=await _cols(db,'chien_dau_state')
    for col,ddl in [('battle_key',"TEXT NOT NULL DEFAULT ''"),('map_id','INTEGER'),('khu_vuc_id','INTEGER'),('quai_id','INTEGER'),('map_slot_no','INTEGER'),('hp_bat_dau','INTEGER NOT NULL DEFAULT 0'),('tong_sat_thuong_gay_ra','INTEGER NOT NULL DEFAULT 0'),('tong_sat_thuong_nhan','INTEGER NOT NULL DEFAULT 0')]:
        if col not in cc: await c.execute(f'ALTER TABLE chien_dau_state ADD COLUMN {col} {ddl}')

    # Pham cap now is source of truth for rarity metadata. Keep legacy table only if old code/database still has it;
    # all new v7 UI/services read pham_cap_vat_pham.
    colors=['#b8b8b8','#8fd36b','#73b7ff','#a88cff','#58dfca','#ffd166','#ff9f43','#ff6b81','#e056fd','#f368e0','#ff4757']
    rates=[500000,220000,120000,70000,40000,22000,14000,8000,4000,1800,200]
    powers=[1,1.12,1.25,1.4,1.6,1.85,2.15,2.5,2.9,3.4,4.0]
    for i in range(1,12):
        await c.execute('UPDATE pham_cap_vat_pham SET ti_le_xuat_hien=?,he_so_suc_manh=?,ma_mau=? WHERE id=?',(rates[i-1],powers[i-1],colors[i-1],i))

    # Add missing item types without changing existing ids.
    cur=await c.execute('SELECT COALESCE(MAX(id_type),0) m FROM type_vp'); next_id=int((await cur.fetchone())['m'])+1
    cur=await c.execute('SELECT ten_type,id_type FROM type_vp'); typemap={r['ten_type']:int(r['id_type']) for r in await cur.fetchall()}
    for name,desc in [('khoang_vat','Khoáng vật'),('dan_phuong','Đan phương'),('sach_ky_nang','Sách kỹ năng')]:
        if name not in typemap:
            await c.execute('INSERT INTO type_vp(id_type,ten_type,mo_ta) VALUES(?,?,?)',(next_id,name,desc)); typemap[name]=next_id; next_id+=1

    # NPC + locations.
    npc_defs=[
      ('npc_tang_kinh','Tàng Kinh Các Các Chủ','📚','tang_kinh','Đây là Tàng Kinh Các, nơi lưu giữ công pháp và bí thuật của thiên hạ. Đạo hữu muốn tìm kiếm điều gì?'),
      ('npc_dan_cac','Đan Các Trưởng Lão','🧪','dan_cac','Đan hỏa trong các ngày đêm không tắt. Đạo hữu cần đan phương, đan dược hay muốn bán lại linh đan?'),
      ('npc_luyen_khi','Luyện Khí Đại Sư','⚒️','luyen_khi','Linh hỏa tôi luyện vạn vật. Đạo hữu muốn mua pháp bảo, bán pháp bảo hay cường hóa binh khí?'),
      ('npc_tran_bao','Trân Bảo Các Chưởng Quầy','💎','tran_bao','Trân Bảo Các hội tụ kỳ trân dị bảo khắp bốn phương. Đạo hữu muốn xem loại bảo vật nào?')]
    for key,ten,av,loai,chao in npc_defs:
        r=await (await c.execute('SELECT id_npc FROM npc_template WHERE key=? OR ten_npc=?',(key,ten))).fetchone()
        if r: await c.execute('UPDATE npc_template SET key=?,avatar=?,loai_npc=?,loi_chao=? WHERE id_npc=?',(key,av,loai,chao,r['id_npc']))
        else: await c.execute('INSERT INTO npc_template(key,ten_npc,avatar,loai_npc,loi_chao) VALUES(?,?,?,?,?)',(key,ten,av,loai,chao))
    npcmap={r['key']:int(r['id_npc']) for r in await (await c.execute("SELECT * FROM npc_template WHERE key<>''")).fetchall()}
    menu_defs={
      'tang_kinh_cac':[{'key':'mua_cong_phap','ten':'Mua công pháp','icon':'📚','kieu':'shop'},{'key':'ban_cong_phap','ten':'Bán công pháp','icon':'📜','kieu':'sell'}],
      'dan_cac':[{'key':'mua_dan_phuong','ten':'Mua đan phương','icon':'🧾','kieu':'shop'},{'key':'mua_dan_duoc','ten':'Mua đan dược','icon':'💊','kieu':'shop'},{'key':'ban_dan_duoc','ten':'Bán đan dược','icon':'⚗️','kieu':'sell'}],
      'luyen_khi_cac':[{'key':'mua_phap_bao','ten':'Mua pháp bảo','icon':'🔮','kieu':'shop'},{'key':'mua_ban_ve','ten':'Mua bản vẽ','icon':'📜','kieu':'shop'},{'key':'ban_phap_bao','ten':'Bán pháp bảo','icon':'⚒️','kieu':'sell'},{'key':'cuong_hoa_phap_bao','ten':'Cường hóa pháp bảo','icon':'🔥','kieu':'enhance'}],
      'tran_bao_cac':[{'key':'mua_dau_khoi','ten':'Đầu khôi','icon':'👑','kieu':'shop'},{'key':'mua_giap','ten':'Giáp','icon':'🥋','kieu':'shop'},{'key':'mua_ho_uyen','ten':'Hộ uyển','icon':'🛡️','kieu':'shop'},{'key':'mua_hai','ten':'Hài','icon':'🥾','kieu':'shop'},{'key':'mua_vu_khi','ten':'Vũ khí','icon':'⚔️','kieu':'shop'},{'key':'mua_lo_dan','ten':'Lò đan','icon':'🔥','kieu':'shop'},{'key':'mua_tran_phap','ten':'Trận pháp','icon':'🧿','kieu':'shop'},{'key':'mua_thao_duoc','ten':'Thảo dược','icon':'🌿','kieu':'shop'},{'key':'mua_khoang_vat','ten':'Khoáng vật','icon':'⛏️','kieu':'shop'}]
    }
    locs=[('tang_kinh_cac','Tàng Kinh Các','npc_tang_kinh',1,'Công pháp và bí thuật'),('dan_cac','Đan Các','npc_dan_cac',2,'Đan phương và đan dược'),('luyen_khi_cac','Luyện Khí Các','npc_luyen_khi',3,'Pháp bảo và cường hóa'),('tran_bao_cac','Trân Bảo Các','npc_tran_bao',4,'Kỳ trân dị bảo')]
    for key,ten,nk,ordr,desc in locs:
        mj=json.dumps(menu_defs[key],ensure_ascii=False)
        await c.execute('INSERT OR IGNORE INTO dia_diem_thanh(key,ten,npc_id,thu_tu,mo_ta,menu_json) VALUES(?,?,?,?,?,?)',(key,ten,npcmap[nk],ordr,desc,mj))
        await c.execute('UPDATE dia_diem_thanh SET npc_id=?,thu_tu=?,mo_ta=?,menu_json=? WHERE key=?',(npcmap[nk],ordr,desc,mj,key))
    locmap={r['key']:int(r['id']) for r in await (await c.execute('SELECT id,key FROM dia_diem_thanh')).fetchall()}

    # Create city for every safe map and map every map to nearest safe map in same region/world.
    safe=[dict(r) for r in await (await c.execute('SELECT id,ten,khu_vuc_id,the_gioi_id FROM ban_do WHERE is_safe_zone=1 ORDER BY id')).fetchall()]
    for m in safe:
        key=f"thanh_{m['id']}"
        await c.execute('INSERT OR IGNORE INTO thanh_tri(key,ten,map_id,khu_vuc_id,mo_ta) VALUES(?,?,?,?,?)',(key,m['ten'],m['id'],m['khu_vuc_id'],f"Thành trì tại {m['ten']}"))
    cities=[dict(r) for r in await (await c.execute('SELECT t.*,b.the_gioi_id FROM thanh_tri t JOIN ban_do b ON b.id=t.map_id')).fetchall()]
    maps=[dict(r) for r in await (await c.execute('SELECT id,khu_vuc_id,the_gioi_id FROM ban_do')).fetchall()]
    for m in maps:
        candidates=[x for x in cities if x['khu_vuc_id']==m['khu_vuc_id']] or [x for x in cities if x['the_gioi_id']==m['the_gioi_id']] or cities
        if candidates:
            city=min(candidates,key=lambda x:abs(int(x['map_id'])-int(m['id'])))
            await c.execute('INSERT OR REPLACE INTO map_thanh_gan_nhat(map_id,khu_vuc_id,thanh_id) VALUES(?,?,?)',(m['id'],m['khu_vuc_id'],city['id']))

    # Currency configs from actual currency items.
    rows=await (await c.execute("SELECT id_vp,key,ten FROM vat_pham_dinh_nghia WHERE type=(SELECT id_type FROM type_vp WHERE ten_type='tien_te' LIMIT 1)")).fetchall()
    for r in rows:
        await c.execute('INSERT OR IGNORE INTO tien_te_cau_hinh(vp_id,key,ten,mat_khi_chet,so_chia_khi_chet,la_linh_thach_chinh) VALUES(?,?,?,?,?,?)',(r['id_vp'],r['key'],r['ten'],1,3,1 if int(r['id_vp'])==900001 else 0))

    # Shop theo ĐỊA ĐIỂM + MENU NPC. Không hiển thị shop ngay khi vừa vào thành.
    mapping={'Trang bị':'tran_bao_cac','Nguyên liệu':'tran_bao_cac','Bí tịch':'tang_kinh_cac','Đan dược':'dan_cac','Luyện đan':'dan_cac'}
    for name,key in mapping.items():
        await c.execute("UPDATE tab_shop SET dia_diem_id=?,key=CASE WHEN key='' THEN lower(replace(ten_tab_shop,' ','_')) ELSE key END,is_active=1 WHERE ten_tab_shop=?",(locmap[key],name))
    # menu_key xác định tab nào chỉ mở sau khi player chọn đúng chức năng NPC.
    await c.execute("UPDATE tab_shop SET menu_key='mua_cong_phap' WHERE dia_diem_id=? AND (type_vp_id=? OR ten_tab_shop IN ('Bí tịch','Công pháp'))",(locmap['tang_kinh_cac'],typemap.get('sach_ky_nang',-1)))
    await c.execute("UPDATE tab_shop SET menu_key='mua_dan_duoc' WHERE dia_diem_id=? AND ten_tab_shop IN ('Đan dược','Luyện đan')",(locmap['dan_cac'],))
    await c.execute("UPDATE tab_shop SET menu_key='mua_dan_phuong' WHERE dia_diem_id=? AND type_vp_id=?",(locmap['dan_cac'],typemap.get('dan_phuong',-1)))
    await c.execute("UPDATE tab_shop SET menu_key='mua_phap_bao' WHERE dia_diem_id=?",(locmap['luyen_khi_cac'],))
    extra=[('cong_phap','Công pháp','tang_kinh_cac','sach_ky_nang','mua_cong_phap'),('dan_phuong','Đan phương','dan_cac','dan_phuong','mua_dan_phuong'),('phap_bao','Pháp bảo','luyen_khi_cac','phap_bao','mua_phap_bao'),
           ('dau_khoi','Đầu khôi','tran_bao_cac','dau_khoi','mua_dau_khoi'),('giap','Giáp','tran_bao_cac','giap','mua_giap'),('ho_uyen','Hộ uyển','tran_bao_cac','ho_uyen','mua_ho_uyen'),('hai','Hài','tran_bao_cac','hai','mua_hai'),('vu_khi','Vũ khí','tran_bao_cac','vu_khi','mua_vu_khi'),
           ('lo_dan','Lò đan','tran_bao_cac','lo_luyen_dan','mua_lo_dan'),('tran_phap','Trận pháp','tran_bao_cac','tran_phap','mua_tran_phap'),('thao_duoc','Thảo dược','tran_bao_cac','thao_duoc','mua_thao_duoc'),('khoang_vat','Khoáng vật','tran_bao_cac','khoang_vat','mua_khoang_vat')]
    for key,name,lk,tn,mkey in extra:
        row=await (await c.execute('SELECT id_tab_shop FROM tab_shop WHERE key=?',(key,))).fetchone()
        if row: await c.execute('UPDATE tab_shop SET ten_tab_shop=?,dia_diem_id=?,type_vp_id=?,menu_key=?,is_active=1 WHERE id_tab_shop=?',(name,locmap[lk],typemap.get(tn),mkey,row['id_tab_shop']))
        else: await c.execute('INSERT INTO tab_shop(key,ten_tab_shop,dia_diem_id,type_vp_id,menu_key,thu_tu,is_active) VALUES(?,?,?,?,?,10,1)',(key,name,locmap[lk],typemap.get(tn),mkey))
    # Sao chép cấu hình bán hiện có vào đúng quầy theo type để 9 mục Trân Bảo Các hoạt động độc lập.
    for key,name,lk,tn,mkey in extra:
        tid=typemap.get(tn)
        if tid is None: continue
        tabrow=await (await c.execute('SELECT id_tab_shop FROM tab_shop WHERE key=?',(key,))).fetchone()
        if not tabrow: continue
        target=int(tabrow['id_tab_shop'])
        source_rows=await (await c.execute('''SELECT i.temp_id,i.cost,i.vp_mua,i.trang_thai FROM itemshop i JOIN vat_pham_dinh_nghia v ON v.id_vp=i.temp_id WHERE v.type=?''',(tid,))).fetchall()
        for sr in source_rows:
            await c.execute('INSERT OR IGNORE INTO itemshop(tab_id,temp_id,cost,vp_mua,trang_thai,is_active) VALUES(?,?,?,?,?,1)',(target,sr['temp_id'],sr['cost'],sr['vp_mua'],sr['trang_thai']))
    # Enhancement config.
    for pcid in range(1,12):
        for lvl in range(1,16):
            rate=max(10,100-lvl*5-pcid*2); cost=max(1,lvl*pcid)
            await c.execute('INSERT OR IGNORE INTO cau_hinh_cuong_hoa(cap,pham_cap_id,ti_le_thanh_cong,vp_chi_phi_id,so_luong_chi_phi,he_so_tang_chi_so,co_the_tut_cap,mo_ta) VALUES(?,?,?,?,?,?,?,?)',(lvl,pcid,rate,110,cost,1+lvl*.05,1 if lvl>=8 else 0,'Cấu hình cường hóa'))
    # Đan phương mẫu cho công thức hiện tại.
    f=await (await c.execute("SELECT id,ten_cong_thuc FROM dan_duoc_cong_thuc WHERE key='hoi_nguyen_dan_ct'")).fetchone()
    if f:
        tid=typemap.get('dan_phuong')
        if tid:
            await c.execute("INSERT OR IGNORE INTO vat_pham_dinh_nghia(key,ten,type,do_tinh_khiet,canh_gioi_yeu_cau,cho_phep_stack,mo_ta,pham_cap_id,do_tinh_khiet_id,cong_thuc_id) VALUES('dan_phuong_hoi_nguyen','Đan Phương Hồi Nguyên Đan',?,100,0,1,'Dùng để học công thức Hồi Nguyên Đan',1,3,?)",(tid,f['id']))
            vp=await (await c.execute("SELECT id_vp FROM vat_pham_dinh_nghia WHERE key='dan_phuong_hoi_nguyen'")).fetchone(); tab=await (await c.execute("SELECT id_tab_shop FROM tab_shop WHERE key='dan_phuong'")).fetchone()
            if vp and tab: await c.execute('INSERT OR IGNORE INTO itemshop(tab_id,temp_id,cost,vp_mua,trang_thai,is_active) VALUES(?,?,?,?,1,1)',(tab['id_tab_shop'],vp['id_vp'],100,900001))
    await c.commit()

async def current_city_payload(db,user_id):
    p=await db.get_player(user_id)
    if not p or not p['ban_do_hien_tai_id']: return {'is_safe_zone':False,'thanh':None,'dia_diem':[]}
    m=await (await db._conn.execute('SELECT * FROM ban_do WHERE id=?',(p['ban_do_hien_tai_id'],))).fetchone()
    if not m or not int(m['is_safe_zone'] or 0): return {'is_safe_zone':False,'thanh':None,'dia_diem':[]}
    t=await (await db._conn.execute('SELECT * FROM thanh_tri WHERE map_id=?',(m['id'],))).fetchone()
    locs=await (await db._conn.execute('''SELECT d.*,n.ten_npc,n.avatar,n.loai_npc,n.loi_chao FROM dia_diem_thanh d JOIN npc_template n ON n.id_npc=d.npc_id ORDER BY d.thu_tu''')).fetchall()
    return {'is_safe_zone':True,'thanh':dict(t) if t else {'ten':m['ten'],'map_id':m['id']},'dia_diem':[dict(x) for x in locs]}

async def location_payload(db,user_id,location_id):
    city=await current_city_payload(db,user_id)
    if not city['is_safe_zone']: raise ValueError('Chỉ có thể Vào thành khi đang ở khu vực an toàn.')
    loc=await (await db._conn.execute('''SELECT d.*,n.ten_npc,n.avatar,n.loai_npc,n.loi_chao FROM dia_diem_thanh d JOIN npc_template n ON n.id_npc=d.npc_id WHERE d.id=?''',(location_id,))).fetchone()
    if not loc: raise ValueError('Địa điểm không tồn tại.')
    tabs=await (await db._conn.execute('SELECT * FROM tab_shop WHERE dia_diem_id=? AND is_active=1 ORDER BY thu_tu,id_tab_shop',(location_id,))).fetchall()
    d=dict(loc)
    try: menu=json.loads(d.get('menu_json') or '[]')
    except Exception: menu=[]
    return {'location':d,'menu':menu,'tabs':[dict(x) for x in tabs]}

async def prepare_battle(db,user_id,quai_id,map_slot_no=None):
    p=await db.get_player(user_id); m=None
    if p and p['ban_do_hien_tai_id']:
        m=await (await db._conn.execute('SELECT * FROM ban_do WHERE id=?',(p['ban_do_hien_tai_id'],))).fetchone()
    key='battle_'+uuid.uuid4().hex
    await db._conn.execute('UPDATE chien_dau_state SET battle_key=?,map_id=?,khu_vuc_id=?,quai_id=?,map_slot_no=?,hp_bat_dau=player_hp,tong_sat_thuong_gay_ra=0,tong_sat_thuong_nhan=0 WHERE user_id=?',(key,int(m['id']) if m else None,int(m['khu_vuc_id']) if m and m['khu_vuc_id'] is not None else None,quai_id,int(map_slot_no) if map_slot_no is not None else None,user_id))
    await db._conn.commit(); return key

async def add_damage(db,user_id,gay=0,nhan=0):
    await db._conn.execute('UPDATE chien_dau_state SET tong_sat_thuong_gay_ra=tong_sat_thuong_gay_ra+?,tong_sat_thuong_nhan=tong_sat_thuong_nhan+? WHERE user_id=?',(int(gay),int(nhan),user_id)); await db._conn.commit()

async def finish_battle_history(db,user_id,st,ket_qua,exp_nhan=0,reward=None,extra_log=None):
    if not st:return
    now=int(time.time()); key=str(st['battle_key'] or ('battle_'+uuid.uuid4().hex))
    try: logs=json.loads(st['log_json'] or '[]')
    except: logs=[]
    if extra_log: logs.extend(extra_log)
    structured=[{'luot':i+1,'nguon':'he_thong','hanh_dong':'log','noi_dung':x} for i,x in enumerate(logs)]
    await db._conn.execute('''INSERT OR REPLACE INTO lich_su_lich_luyen(player_id,battle_key,map_id,khu_vuc_id,quai_id,hp_bat_dau,hp_ket_thuc,bat_dau_luc,ket_thuc_luc,ket_qua,so_luot,tong_sat_thuong_gay_ra,tong_sat_thuong_nhan,exp_nhan,phan_thuong_json,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(user_id,key,st['map_id'],st['khu_vuc_id'],st['quai_id'],int(st['hp_bat_dau'] or 0),int(st['player_hp'] or 0),int(st['started_at'] or now),now,ket_qua,int(st['turn_no'] or 0),int(st['tong_sat_thuong_gay_ra'] or 0),int(st['tong_sat_thuong_nhan'] or 0),int(exp_nhan),json.dumps(reward or [],ensure_ascii=False),now))
    await db._conn.execute('''INSERT OR REPLACE INTO lich_su_giao_tranh(battle_key,player_id,quai_id,map_id,khu_vuc_id,bat_dau_luc,ket_thuc_luc,ket_qua,log_json,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)''',(key,user_id,st['quai_id'],st['map_id'],st['khu_vuc_id'],int(st['started_at'] or now),now,ket_qua,json.dumps(structured,ensure_ascii=False),now))
    await db._conn.commit()

async def death_and_respawn(db,user_id,hp_max):
    # Giường/Linh Sàng tăng lượng HP hồi khi thất bại. Đọc bonus trước transaction
    # vì cleanup Động Phủ có commit riêng.
    try:
        from .dong_phu_service import get_dong_phu_bonuses
        home=await get_dong_phu_bonuses(db,user_id)
        respawn_bonus=max(0.0,float(home.get('respawn_hp_bonus_percent',0) or 0))
    except Exception:
        respawn_bonus=0.0
    # Atomic player penalty + move + respawn. Return display payload.
    c=db._conn
    await c.execute('BEGIN IMMEDIATE')
    try:
        p=await (await c.execute('SELECT * FROM nguoi_choi WHERE user_id=?',(user_id,))).fetchone()
        if not p: raise ValueError('Không tìm thấy nhân vật')
        map_id=p['ban_do_hien_tai_id']; link=await (await c.execute('SELECT * FROM map_thanh_gan_nhat WHERE map_id=?',(map_id,))).fetchone()
        city=await (await c.execute('SELECT * FROM thanh_tri WHERE id=?',(link['thanh_id'],))).fetchone() if link else None
        losses=[]; inv=json.loads(p['nhan_khong_gian'] or '[]')
        cfg=await (await c.execute('SELECT * FROM tien_te_cau_hinh WHERE mat_khi_chet=1')).fetchall()
        for x in cfg:
            div=max(1,int(x['so_chia_khi_chet'] or 3)); vp=int(x['vp_id'])
            if int(x['la_linh_thach_chinh'] or 0):
                have=int(p['linh_thach'] or 0); lost=have//div
                if lost>0:
                    await c.execute('UPDATE nguoi_choi SET linh_thach=linh_thach-? WHERE user_id=?',(lost,user_id)); losses.append({'vp_id':vp,'ten':x['ten'],'so_luong':lost})
                    for item in inv:
                        if int(item.get('id_vp',-1))==vp: item['so_luong']=max(0,int(item.get('so_luong',0))-lost)
            else:
                have=sum(int(it.get('so_luong',0)) for it in inv if int(it.get('id_vp',-1))==vp); lost=have//div; remain=lost
                if lost:
                    for item in inv:
                        if remain<=0:break
                        if int(item.get('id_vp',-1))==vp:
                            take=min(remain,int(item.get('so_luong',0))); item['so_luong']=int(item.get('so_luong',0))-take; remain-=take
                    inv=[it for it in inv if int(it.get('so_luong',0))>0]; losses.append({'vp_id':vp,'ten':x['ten'],'so_luong':lost})
        respawn_pct=min(0.90,0.10+respawn_bonus/100.0)
        hp=max(1,int(round(int(hp_max)*respawn_pct))); dest=int(city['map_id']) if city else int(map_id or 1)
        await c.execute('UPDATE nguoi_choi SET nhan_khong_gian=?,inventory_version=COALESCE(inventory_version,0)+1,ban_do_hien_tai_id=?,hp=? WHERE user_id=?',(json.dumps(inv,ensure_ascii=False),dest,hp,user_id))
        await c.commit()
        return {'thanh_id':int(city['id']) if city else None,'thanh_ten':city['ten'] if city else 'Thành an toàn','map_id':dest,'hp':hp,'hoi_hp_percent':round(respawn_pct*100,2),'mat_tien':losses}
    except Exception:
        await c.rollback(); raise

async def get_battle_history(db,user_id,limit=30):
    rows=await (await db._conn.execute('''SELECT l.*,q.ten AS quai_ten,b.ten AS map_ten FROM lich_su_lich_luyen l LEFT JOIN quai q ON q.id=l.quai_id LEFT JOIN ban_do b ON b.id=l.map_id WHERE l.player_id=? ORDER BY l.id DESC LIMIT ?''',(user_id,limit))).fetchall()
    return [dict(x) for x in rows]

async def get_battle_detail(db,user_id,battle_key):
    r=await (await db._conn.execute('SELECT * FROM lich_su_giao_tranh WHERE player_id=? AND battle_key=?',(user_id,battle_key))).fetchone()
    if not r:return None
    d=dict(r)
    try:d['log']=json.loads(d.pop('log_json') or '[]')
    except:d['log']=[]
    return d

async def _use_special_item_unlocked(db,user_id,vp_key):
    c=db._conn; p=await db.get_player(user_id); inv=json.loads(p['nhan_khong_gian'] or '[]'); item=next((x for x in inv if str(x.get('vp_key'))==str(vp_key)),None)
    if not item: raise ValueError('Vật phẩm không tồn tại trong Nhẫn Không Gian.')
    dn=await (await c.execute('SELECT v.*,t.ten_type FROM vat_pham_dinh_nghia v LEFT JOIN type_vp t ON t.id_type=v.type WHERE v.id_vp=?',(int(item['id_vp']),))).fetchone()
    if not dn: raise ValueError('Không tìm thấy định nghĩa vật phẩm.')
    if dn['ten_type']=='dan_duoc' or str(dn['key'])=='hoi_mau_dan':
        from .pill_service import use_pill
        result=await use_pill(db,user_id,vp_key,'normal')
        return result['message']
    if dn['ten_type']=='dan_phuong' and dn['cong_thuc_id']:
        # Dùng Đan Phương phải lưu cả danh sách key đã học và dữ liệu chi tiết
        # dùng cho mục "Công thức đan đã biết" trong giao diện Luyện Đan.
        f=await (await c.execute('''
            SELECT d.id,d.key,d.ten_cong_thuc,d.mo_ta,d.nguyen_lieu,d.dan_id,
                   v.ten AS dan_ten
            FROM dan_duoc_cong_thuc d
            LEFT JOIN vat_pham_dinh_nghia v ON v.id_vp=d.dan_id
            WHERE d.id=?
        ''',(int(dn['cong_thuc_id']),))).fetchone()
        if not f:
            raise ValueError('Đan phương này không liên kết với công thức hợp lệ.')

        try:
            learned_keys=json.loads(p['cong_thuc_da_hoc'] or '[]')
        except Exception:
            learned_keys=[]
        if not isinstance(learned_keys,list):
            learned_keys=[]

        try:
            known_formulas=json.loads(p['cong_thuc_dan_da_biet'] or '[]')
        except Exception:
            known_formulas=[]
        if not isinstance(known_formulas,list):
            known_formulas=[]

        try:
            ingredients=json.loads(f['nguyen_lieu'] or '[]')
        except Exception:
            ingredients=[]
        if not isinstance(ingredients,list):
            ingredients=[]

        steps=[]
        for idx,req in enumerate(ingredients,1):
            if not isinstance(req,dict):
                continue
            herb_id=int(req.get('thao_duoc_id') or 0)
            herb=await (await c.execute(
                'SELECT ten FROM vat_pham_dinh_nghia WHERE id_vp=?',
                (herb_id,)
            )).fetchone()
            steps.append({
                'thu_tu':int(req.get('thu_tu') or idx),
                'thao_duoc_id':herb_id,
                'ten_thao_duoc':str(herb['ten'] if herb else f'Thảo dược {herb_id}'),
                'so_luong':max(1,int(req.get('so_luong') or 1)),
            })
        steps.sort(key=lambda x:int(x.get('thu_tu',0)))

        entry={
            'cong_thuc_id':int(f['id']),
            'dan_id':int(f['dan_id']),
            'ten_dan_duoc':str(f['dan_ten'] or f['ten_cong_thuc'] or 'Đan dược'),
            'thu_tu_thao_duoc':steps,
            'dung_cong_thuc':1,
            'cap_nhat_luc':int(time.time()),
        }

        replaced=False
        for i,old_formula in enumerate(known_formulas):
            if isinstance(old_formula,dict) and int(old_formula.get('dan_id',-1))==int(entry['dan_id']):
                known_formulas[i]=entry
                replaced=True
                break
        if not replaced:
            known_formulas.append(entry)

        already_learned=str(f['key']) in {str(x) for x in learned_keys}
        if not already_learned:
            learned_keys.append(str(f['key']))

        await c.execute('''
            UPDATE nguoi_choi
            SET cong_thuc_da_hoc=?,cong_thuc_dan_da_biet=?
            WHERE user_id=?
        ''',(
            json.dumps(learned_keys,ensure_ascii=False,separators=(',',':')),
            json.dumps(known_formulas,ensure_ascii=False,separators=(',',':')),
            int(user_id)
        ))

        detail=str(f['mo_ta'] or '').strip()
        if already_learned:
            msg='Bạn đã biết đan phương này; dữ liệu Công thức đan đã biết đã được đồng bộ.'+(f"\n{detail}" if detail else '')
        else:
            msg=f"Đã học {f['ten_cong_thuc']} và lưu vào Công thức đan đã biết."+(f"\n{detail}" if detail else '')
    elif dn['ten_type']=='sach_ky_nang' and dn['ky_nang_key']:
        from src.features.skill_system.service import process_skill_book
        skill_key=str(dn['ky_nang_key'])
        result=await process_skill_book(db,user_id,skill_key,str(dn['ten']))
        if not result.get('ok'): raise ValueError(str(result.get('message') or 'Không thể lĩnh ngộ Bí Tịch.'))
        msg=str(result.get('message') or f"Đã lĩnh ngộ từ {dn['ten']}.")

        # Chỉ ghi nhiệm vụ khi quyển sách thực sự giúp người chơi học một kỹ năng mới.
        # Bản cũ gọi quest_service.trigger_quest(), nhưng hàm đó không tồn tại; request
        # bị văng lỗi sau khi kỹ năng đã được ghi DB nên nhiệm vụ không thể hoàn thành.
        if bool(result.get('learned')):
            await quest_service.progress_event(
                db,user_id,'hoc_ky_nang',1,
                {'ky_nang_key':skill_key,'item_id':int(dn['id_vp'])}
            )

    elif dn['ten_type']=='trung_linh_thu' and dn['trung_linh_thu_id']:
        cnt=await (await c.execute('SELECT COUNT(*) c FROM kho_trung_linh_thu WHERE user_id=?',(user_id,))).fetchone()
        if int(cnt['c'] or 0)>=10: raise ValueError('Kho trứng Linh Thú đã đầy (10/10).')
        await c.execute('INSERT INTO kho_trung_linh_thu(user_id,trung_id,status,created_at) VALUES(?,?,0,?)',(user_id,int(dn['id_vp']),int(time.time())))
        msg=f"Đã đưa {dn['ten']} vào Kho Ấp Linh Thú."
    else: raise ValueError('Vật phẩm này không thể sử dụng theo cách này.')
    # Công pháp nhiệm vụ V59 được giữ lại sau khi lĩnh ngộ để người chơi có thể
    # dùng chính quyển sách đó cho bài học bán vật phẩm về sau (giá thu mua 100.000 Linh Thạch).
    if int(dn['id_vp'])!=TUTORIAL_BOOK_ID:
        item['so_luong']=int(item.get('so_luong',1))-1
        if item['so_luong']<=0: inv.remove(item)
    await c.execute('UPDATE nguoi_choi SET nhan_khong_gian=?,inventory_version=COALESCE(inventory_version,0)+1 WHERE user_id=?',(json.dumps(inv,ensure_ascii=False),user_id)); await c.commit(); return msg

async def _sell_item_unlocked(db,user_id,vp_key,location_key,quantity=1):
    allowed={'tang_kinh_cac':{'sach_ky_nang'},'dan_cac':{'dan_duoc','dan_phuong'},'luyen_khi_cac':{'vu_khi','dau_khoi','giap','ho_uyen','hai','phap_bao','ban_ve'},'tran_bao_cac':{'vu_khi','dau_khoi','giap','ho_uyen','hai','phap_bao','lo_luyen_dan','lo_luyen_khi','tran_phap','thao_duoc','khoang_vat','ban_ve'}}
    c=db._conn;p=await db.get_player(user_id);inv=json.loads(p['nhan_khong_gian'] or '[]');item=next((x for x in inv if str(x.get('vp_key'))==str(vp_key)),None)
    if not item: raise ValueError('Vật phẩm không tồn tại.')
    dn=await (await c.execute('SELECT v.*,t.ten_type FROM vat_pham_dinh_nghia v LEFT JOIN type_vp t ON t.id_type=v.type WHERE v.id_vp=?',(item['id_vp'],))).fetchone()
    if not dn or dn['ten_type'] not in allowed.get(location_key,set()): raise ValueError('NPC tại đây không thu mua vật phẩm này.')
    quantity=max(1,int(quantity or 1)); owned=max(1,int(item.get('so_luong',1)))
    if quantity>owned: raise ValueError(f'Bạn chỉ có {owned} {dn["ten"]}.')
    if not int(dn['cho_phep_stack'] or 0) and quantity>1: raise ValueError('Vật phẩm này không cộng dồn, mỗi lần chỉ có thể bán 1 món.')
    from .city_service import quote_instance_price
    if int(dn['id_vp'])==TUTORIAL_BOOK_ID:
        learned,_=await db._get_kn_state(user_id)
        if TUTORIAL_BOOK_SKILL_KEY not in {str(x[0]) for x in learned if x}:
            raise ValueError('Hãy lĩnh ngộ Công Pháp hệ Vô trong quyển sách này trước khi bán lại cho Tàng Kinh Các.')
        full_unit=TUTORIAL_BOOK_SELL_PRICE
        full_price=full_unit*quantity
        payout=full_price
    else:
        full_unit=max(1,int(await quote_instance_price(db,dict(item))))
        full_price=full_unit*quantity; payout=max(1,int(round(full_price*.70)))
    sold_item=dict(item);sold_item['so_luong']=1
    try:
        await c.execute('BEGIN IMMEDIATE')
        item['so_luong']=owned-quantity
        if item['so_luong']<=0:inv.remove(item)
        await c.execute('UPDATE nguoi_choi SET nhan_khong_gian=?,inventory_version=COALESCE(inventory_version,0)+1,linh_thach=linh_thach+? WHERE user_id=?',(json.dumps(inv,ensure_ascii=False,separators=(',',':')),payout,user_id))
        await c.execute('INSERT INTO shop_nguoi_choi_ban(seller_user_id,temp_id,item_json,cost,so_luong_con,created_at) VALUES(?,?,?,?,?,?)',(user_id,int(dn['id_vp']),json.dumps(sold_item,ensure_ascii=False,separators=(',',':')),full_unit,quantity,int(time.time())))
        await c.commit()
    except Exception:
        await c.rollback();raise
    return payout,dn['ten'],full_price,quantity

# V72.2: serialize các thao tác tiêu/bán vật phẩm với mọi hệ thống dùng chung inventory JSON.
async def use_special_item(db,user_id,vp_key):
    async with inventory_lock(int(user_id)):
        return await _use_special_item_unlocked(db,user_id,vp_key)

async def sell_item(db,user_id,vp_key,location_key,quantity=1):
    async with inventory_lock(int(user_id)):
        return await _sell_item_unlocked(db,user_id,vp_key,location_key,quantity)