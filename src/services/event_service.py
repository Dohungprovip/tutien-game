import json, time, uuid, math

EVENT_KEYS = ('tu_luyen_chi_giang','dau_gia_chi_hoi','thien_dao_chi_cuong','thien_kiep')
ELEMENTS = {'kim':'Kim','moc':'Mộc','thuy':'Thủy','hoa':'Hỏa','tho':'Thổ'}

async def init_event_system(db):
    await db._conn.executescript('''
    CREATE TABLE IF NOT EXISTS su_kien_server(
      key TEXT PRIMARY KEY,
      ten TEXT NOT NULL,
      mo_ta TEXT NOT NULL DEFAULT '',
      is_active INTEGER NOT NULL DEFAULT 0,
      bat_dau INTEGER NOT NULL DEFAULT 0,
      ket_thuc INTEGER NOT NULL DEFAULT 0,
      exp_bonus_percent REAL NOT NULL DEFAULT 0,
      atk_bonus_percent REAL NOT NULL DEFAULT 0,
      hp_bonus_percent REAL NOT NULL DEFAULT 0,
      def_bonus_percent REAL NOT NULL DEFAULT 0,
      linh_can_yeu_cau TEXT NOT NULL DEFAULT '[]',
      updated_at INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS dau_gia_cau_hinh_gia(
      id_chi_so INTEGER PRIMARY KEY,
      gia_moi_diem REAL NOT NULL DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS dau_gia_tien_te(
      vp_id INTEGER PRIMARY KEY,
      he_so_quy_doi INTEGER NOT NULL DEFAULT 1,
      is_active INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS dau_gia_phien(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      nguoi_ban INTEGER NOT NULL,
      item_json TEXT NOT NULL,
      id_vp INTEGER NOT NULL,
      ten_vat_pham TEXT NOT NULL,
      danh_muc TEXT NOT NULL DEFAULT 'Khác',
      gia_khoi_diem_base INTEGER NOT NULL,
      gia_hien_tai_base INTEGER NOT NULL,
      nguoi_tra_cao_nhat INTEGER,
      tien_te_tra_cao_nhat INTEGER,
      so_tien_tra_cao_nhat INTEGER NOT NULL DEFAULT 0,
      bat_dau INTEGER NOT NULL,
      ket_thuc INTEGER NOT NULL,
      trang_thai TEXT NOT NULL DEFAULT 'dang_dau_gia',
      created_at INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS dau_gia_lich_su_tra_gia(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      phien_id INTEGER NOT NULL,
      user_id INTEGER NOT NULL,
      vp_tien_te INTEGER NOT NULL,
      so_tien INTEGER NOT NULL,
      gia_base INTEGER NOT NULL,
      created_at INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_dg_status_end ON dau_gia_phien(trang_thai,ket_thuc);
    CREATE INDEX IF NOT EXISTS idx_dg_seller_active ON dau_gia_phien(nguoi_ban,trang_thai);
    ''')
    # V77: mở rộng cấu hình sự kiện nhưng vẫn tương thích DB cũ.
    event_cols={str(r['name']) for r in await (await db._conn.execute('PRAGMA table_info(su_kien_server)')).fetchall()}
    for col,ddl in (
        ('cultivation_penalty_percent','REAL NOT NULL DEFAULT 0'),
        ('kill_target','INTEGER NOT NULL DEFAULT 0'),
        ('kill_count','INTEGER NOT NULL DEFAULT 0'),
    ):
        if col not in event_cols:
            await db._conn.execute(f'ALTER TABLE su_kien_server ADD COLUMN {col} {ddl}')

    seeds=[
      ('tu_luyen_chi_giang','Tu Luyện Chi Giảng','Thiên địa linh khí hội tụ, EXP Tu luyện và Bế Quan được tăng theo mức Admin thiết lập.',20,0,0,0),
      ('dau_gia_chi_hoi','Đấu Giá Chi Hội','Đấu Giá Chi Hội đã mở. Vật phẩm Thượng phẩm trở lên có thể đưa ra đấu giá trong 30 phút.',0,0,0,0),
      ('thien_dao_chi_cuong','Thiên Đạo Chi Cường','Thiên Đạo gia trì Chiến lực, Khí huyết và Phòng ngự cho võ giả có Linh Căn phù hợp.',0,20,20,20),
      ('thien_kiep','Thiên Kiếp','Thiên Kiếp giáng xuống toàn server. Tu luyện bị suy giảm cho tới khi cộng đồng hạ đủ số yêu thú yêu cầu.',0,0,0,0),
    ]
    now=int(time.time())
    for k,n,d,e,a,h,df in seeds:
        await db._conn.execute('''INSERT OR IGNORE INTO su_kien_server(key,ten,mo_ta,exp_bonus_percent,atk_bonus_percent,hp_bonus_percent,def_bonus_percent,updated_at)
          VALUES(?,?,?,?,?,?,?,?)''',(k,n,d,e,a,h,df,now))
    weights={1:1,2:1000,3:1200,4:50000,5:60000,6:80000,7:300,8:12000,9:25000,10:18000,11:5000,12:1000,13:1000,14:20000,15:50000,16:25000,17:25000,18:30000,19:30000,20:100000,21:50000,22:10000,23:2000,24:5000,25:8000,26:5000,27:8000,28:10000,29:20000}
    for oid,w in weights.items():
        await db._conn.execute('INSERT OR IGNORE INTO dau_gia_cau_hinh_gia(id_chi_so,gia_moi_diem) VALUES(?,?)',(oid,w))
    # Quy đổi về Linh Thạch cơ sở. Có thể sửa trực tiếp trong DB.
    curr=[(900001,1),(900002,10),(900003,100),(900004,1000)]
    for vp,m in curr:
        await db._conn.execute('INSERT OR IGNORE INTO dau_gia_tien_te(vp_id,he_so_quy_doi,is_active) VALUES(?,?,1)',(vp,m))
    cols={str(r['name']) for r in await (await db._conn.execute('PRAGMA table_info(dau_gia_phien)')).fetchall()}
    if 'bat_buoc_tien_te' not in cols:
        await db._conn.execute('ALTER TABLE dau_gia_phien ADD COLUMN bat_buoc_tien_te INTEGER')
    await db._conn.commit()

async def _is_admin(db,user_id):
    r=await (await db._conn.execute('SELECT COALESCE(is_admin,0) is_admin FROM web_tai_khoan WHERE user_id=?',(int(user_id),))).fetchone()
    return bool(r and int(r['is_admin'] or 0)==1)

async def active_event(db):
    now=int(time.time())
    row=await (await db._conn.execute('''SELECT * FROM su_kien_server WHERE is_active=1 AND bat_dau<=? AND ket_thuc>? ORDER BY bat_dau DESC LIMIT 1''',(now,now))).fetchone()
    return row

async def event_payload(db,user_id=None):
    await settle_expired_auctions(db)
    now=int(time.time()); row=await active_event(db)
    if not row:
        return {'active':False,'title':'Khoảng thời gian yên bình','message':'Hiện tại không có sự kiện nào đang diễn ra.','remaining':0,'key':None}
    d=dict(row); req=[]
    try:req=json.loads(d.get('linh_can_yeu_cau') or '[]')
    except:req=[]
    out={'active':True,'key':d['key'],'title':d['ten'],'message':d['mo_ta'],'remaining':max(0,int(d['ket_thuc'])-now),'start_at':int(d['bat_dau']),'end_at':int(d['ket_thuc']),
         'exp_bonus_percent':float(d['exp_bonus_percent'] or 0),'atk_bonus_percent':float(d['atk_bonus_percent'] or 0),'hp_bonus_percent':float(d['hp_bonus_percent'] or 0),'def_bonus_percent':float(d['def_bonus_percent'] or 0),
         'cultivation_penalty_percent':float(d.get('cultivation_penalty_percent') or 0),
         'kill_target':int(d.get('kill_target') or 0),'kill_count':int(d.get('kill_count') or 0),
         'linh_can_yeu_cau':req,'linh_can_yeu_cau_ten':[ELEMENTS.get(x,x) for x in req]}
    if user_id is not None and d['key']=='thien_dao_chi_cuong':
        out['eligible']=await heavenly_eligible(db,user_id,req)
    return out

async def admin_events_payload(db):
    now=int(time.time()); rows=await (await db._conn.execute('SELECT * FROM su_kien_server ORDER BY rowid')).fetchall(); out=[]
    for r in rows:
        d=dict(r)
        try:d['linh_can_yeu_cau']=json.loads(d.get('linh_can_yeu_cau') or '[]')
        except:d['linh_can_yeu_cau']=[]
        d['running']=bool(int(d['is_active'] or 0) and int(d['bat_dau'] or 0)<=now<int(d['ket_thuc'] or 0))
        d['remaining']=max(0,int(d['ket_thuc'] or 0)-now) if d['running'] else 0
        out.append(d)
    return out

async def admin_start_event(db,key,hours,roots=None,atk=None,hp=None,df=None,exp_bonus=None,cultivation_penalty=None,kill_target=None):
    if key not in EVENT_KEYS: raise ValueError('Sự kiện không hợp lệ.')
    hours=float(hours)
    if hours<=0 or hours>720: raise ValueError('Thời gian sự kiện phải lớn hơn 0 và tối đa 720 giờ.')
    roots=[str(x).lower() for x in (roots or []) if str(x).lower() in ELEMENTS]
    roots=list(dict.fromkeys(roots))
    if len(roots)>2: raise ValueError('Thiên Đạo Chi Cường chỉ được chọn tối đa 2 hệ Linh Căn.')
    now=int(time.time()); end=now+int(hours*3600)
    await db._conn.execute('UPDATE su_kien_server SET is_active=0 WHERE is_active=1')
    if key=='thien_dao_chi_cuong':
        a=max(0,min(1000,float(20 if atk is None else atk))); h=max(0,min(1000,float(20 if hp is None else hp))); d=max(0,min(1000,float(20 if df is None else df)))
        await db._conn.execute('''UPDATE su_kien_server SET is_active=1,bat_dau=?,ket_thuc=?,linh_can_yeu_cau=?,atk_bonus_percent=?,hp_bonus_percent=?,def_bonus_percent=?,kill_count=0,updated_at=? WHERE key=?''',(now,end,json.dumps(roots,ensure_ascii=False),a,h,d,now,key))
    elif key=='tu_luyen_chi_giang':
        bonus=max(0,min(10000,float(20 if exp_bonus is None else exp_bonus)))
        await db._conn.execute('''UPDATE su_kien_server SET is_active=1,bat_dau=?,ket_thuc=?,exp_bonus_percent=?,cultivation_penalty_percent=0,kill_target=0,kill_count=0,updated_at=? WHERE key=?''',(now,end,bonus,now,key))
    elif key=='thien_kiep':
        penalty=max(0,min(100,float(30 if cultivation_penalty is None else cultivation_penalty)))
        target=max(1000,int(10000 if kill_target is None else kill_target))
        await db._conn.execute('''UPDATE su_kien_server SET is_active=1,bat_dau=?,ket_thuc=?,exp_bonus_percent=0,cultivation_penalty_percent=?,kill_target=?,kill_count=0,updated_at=? WHERE key=?''',(now,end,penalty,target,now,key))
    else:
        await db._conn.execute('UPDATE su_kien_server SET is_active=1,bat_dau=?,ket_thuc=?,kill_count=0,updated_at=? WHERE key=?',(now,end,now,key))
    await db._conn.commit(); return await event_payload(db)

async def admin_stop_event(db,key=None):
    if key and key not in EVENT_KEYS: raise ValueError('Sự kiện không hợp lệ.')
    if key: await db._conn.execute('UPDATE su_kien_server SET is_active=0,ket_thuc=? WHERE key=?',(int(time.time()),key))
    else: await db._conn.execute('UPDATE su_kien_server SET is_active=0,ket_thuc=? WHERE is_active=1',(int(time.time()),))
    await db._conn.commit(); return await event_payload(db)

async def cultivation_exp_multiplier(db):
    r=await active_event(db)
    if not r:return 1.0
    if r['key']=='tu_luyen_chi_giang':
        return max(0.0,1.0+float(r['exp_bonus_percent'] or 0)/100.0)
    if r['key']=='thien_kiep':
        return max(0.0,1.0-float(r['cultivation_penalty_percent'] or 0)/100.0)
    return 1.0

async def record_thien_kiep_kill(db, amount=1):
    amount=max(0,int(amount or 0))
    if amount<=0:return None
    now=int(time.time())
    r=await (await db._conn.execute("SELECT key,kill_target,kill_count FROM su_kien_server WHERE key='thien_kiep' AND is_active=1 AND bat_dau<=? AND ket_thuc>? LIMIT 1",(now,now))).fetchone()
    if not r:return None
    target=max(1,int(r['kill_target'] or 1))
    new_count=min(target,max(0,int(r['kill_count'] or 0))+amount)
    finished=new_count>=target
    await db._conn.execute("UPDATE su_kien_server SET kill_count=?,is_active=?,ket_thuc=CASE WHEN ?=1 THEN ? ELSE ket_thuc END,updated_at=? WHERE key='thien_kiep'",(new_count,0 if finished else 1,1 if finished else 0,now,now))
    await db._conn.commit()
    return {'count':new_count,'target':target,'finished':finished}

async def heavenly_eligible(db,user_id,roots=None):
    if roots is None:
        r=await active_event(db)
        if not r or r['key']!='thien_dao_chi_cuong': return False
        try: roots=json.loads(r['linh_can_yeu_cau'] or '[]')
        except: roots=[]
    # Không chọn hệ => ai cũng hưởng, kể cả chưa thức tỉnh, đúng yêu cầu "mặc định ai cũng được hưởng".
    if not roots:return True
    rows=await db.get_linh_can_player(user_id)
    owned={str(x['he']).lower() for x in rows}
    return bool(owned.intersection(set(roots)))

async def heavenly_stat_multipliers(db,user_id):
    r=await active_event(db)
    if not r or r['key']!='thien_dao_chi_cuong': return {'atk':1.0,'hp':1.0,'def':1.0}
    try:req=json.loads(r['linh_can_yeu_cau'] or '[]')
    except:req=[]
    if not await heavenly_eligible(db,user_id,req):return {'atk':1.0,'hp':1.0,'def':1.0}
    return {'atk':1+float(r['atk_bonus_percent'] or 0)/100,'hp':1+float(r['hp_bonus_percent'] or 0)/100,'def':1+float(r['def_bonus_percent'] or 0)/100}

async def _currency_rows(db,user_id):
    cfg=await (await db._conn.execute('''SELECT t.vp_id,t.ten,d.he_so_quy_doi FROM tien_te_cau_hinh t JOIN dau_gia_tien_te d ON d.vp_id=t.vp_id WHERE d.is_active=1 ORDER BY d.he_so_quy_doi,t.vp_id''')).fetchall()
    inv=await db._get_player_items(user_id,'nhan_khong_gian'); p=await db.get_player(user_id)
    out=[]
    for r in cfg:
        vp=int(r['vp_id'])
        if vp==900001:amt=int(p['linh_thach'] or 0)
        else:amt=sum(int(x.get('so_luong',1)) for x in inv if int(x.get('id_vp',-1))==vp)
        out.append({'vp_id':vp,'name':r['ten'],'amount':amt,'rate':int(r['he_so_quy_doi'])})
    return out

async def _debit_currency(db,user_id,vp_id,amount,commit=False):
    amount=int(amount); vp_id=int(vp_id)
    if amount<=0:return True
    inv=await db._get_player_items(user_id,'nhan_khong_gian')
    if vp_id==900001:
        p=await db.get_player(user_id); have=int(p['linh_thach'] or 0)
        if have<amount:return False
        new=have-amount; inv=db._set_currency_quantity(inv,900001,new)
        await db._save_json_items(user_id,'nhan_khong_gian',inv,commit=False); await db._conn.execute('UPDATE nguoi_choi SET linh_thach=? WHERE user_id=?',(new,user_id))
    else:
        need=amount
        for x in list(inv):
            if int(x.get('id_vp',-1))!=vp_id:continue
            q=int(x.get('so_luong',1)); take=min(q,need); q-=take; need-=take
            if q<=0:inv.remove(x)
            else:x['so_luong']=q
            if need<=0:break
        if need>0:return False
        await db._save_json_items(user_id,'nhan_khong_gian',inv,commit=False)
    if commit:await db._conn.commit()
    return True

async def _credit_currency(db,user_id,vp_id,amount,commit=False):
    amount=max(0,int(amount)); vp_id=int(vp_id)
    if amount<=0:return
    inv=await db._get_player_items(user_id,'nhan_khong_gian')
    found=next((x for x in inv if int(x.get('id_vp',-1))==vp_id),None)
    if found:found['so_luong']=int(found.get('so_luong',1))+amount
    else:inv.append({'vp_key':'cur_'+uuid.uuid4().hex,'id_vp':vp_id,'so_luong':amount,'da_trang_bi':False})
    await db._save_json_items(user_id,'nhan_khong_gian',inv,commit=False)
    if vp_id==900001:
        await db._conn.execute('UPDATE nguoi_choi SET linh_thach=linh_thach+? WHERE user_id=?',(amount,user_id))
    if commit:await db._conn.commit()

async def _currency_rate(db,vp_id):
    r=await (await db._conn.execute('SELECT he_so_quy_doi FROM dau_gia_tien_te WHERE vp_id=? AND is_active=1',(int(vp_id),))).fetchone()
    return int(r['he_so_quy_doi']) if r else 0

async def _item_definition(db,item):
    return await db.get_dinh_nghia_vat_pham(int(item.get('id_vp',-1)))

async def _category(db,dn):
    t=await (await db._conn.execute('SELECT ten_type FROM type_vp WHERE id_type=?',(int(dn['type']),))).fetchone()
    key=str(t['ten_type'] if t else dn['loai'] or 'Khác')
    return key.replace('_',' ').title()

async def auction_start_price(db,item,dn):
    opts=item.get('opts',[]) or []
    weights={int(r['id_chi_so']):float(r['gia_moi_diem']) for r in await (await db._conn.execute('SELECT * FROM dau_gia_cau_hinh_gia')).fetchall()}
    stat_value=0.0
    for o in opts:
        try:stat_value+=abs(float(o.get('value',0)))*weights.get(int(o.get('id')),0)
        except:pass
    gr=await db.def_fetchone('SELECT thu_tu,he_so_suc_manh FROM pham_cap_vat_pham WHERE id=?',(int(item.get('pham_cap_id') or dn['pham_cap_id'] or 1),))
    grade=max(1,int(gr['thu_tu'] if gr else 1)); power=float(gr['he_so_suc_manh'] if gr else 1)
    purity=max(1,int(item.get('do_tinh_khiet') or dn['do_tinh_khiet'] or 20)); realm=max(0,int(dn['canh_gioi_yeu_cau'] or 0))
    # Nếu có option: định giá chủ yếu theo chỉ số. Không có option: rarity + tinh khiết + cảnh giới yêu cầu.
    if stat_value>0:base=stat_value*power*(1+purity/100)
    else:base=1000*(grade**2)*power*(1+purity/50)*(1+realm*0.35)
    return max(100,int(math.ceil(base/100.0)*100))

async def auction_inventory(db,user_id):
    inv=await db._get_player_items(user_id,'nhan_khong_gian'); out=[]
    for item in inv:
        if item.get('da_trang_bi'):continue
        dn=await _item_definition(db,item)
        if not dn:continue
        tr=await (await db._conn.execute('SELECT ten_type FROM type_vp WHERE id_type=?',(int(dn['type']),))).fetchone()
        if tr and str(tr['ten_type'])=='tien_te':continue
        purity_id=int(item.get('do_tinh_khiet_id') or dn['do_tinh_khiet_id'] or 1)
        if purity_id<3:continue
        price=await auction_start_price(db,item,dn)
        out.append({'vp_key':item.get('vp_key'),'id_vp':int(item.get('id_vp')),'ten':dn['ten'],'qty':int(item.get('so_luong',1)),'pham_cap_id':int(item.get('pham_cap_id') or dn['pham_cap_id'] or 1),'do_tinh_khiet_id':purity_id,'do_tinh_khiet':int(item.get('do_tinh_khiet') or dn['do_tinh_khiet'] or 20),'start_price_base':price,'category':await _category(db,dn)})
    return out

async def _require_auction_event(db):
    r=await active_event(db)
    if not r or r['key']!='dau_gia_chi_hoi':raise ValueError('Đấu Giá Chi Hội hiện chưa mở.')

async def create_auction(db,user_id,vp_key,quantity=1):
    await _require_auction_event(db); await settle_expired_auctions(db)
    count=int((await (await db._conn.execute("SELECT COUNT(*) c FROM dau_gia_phien WHERE nguoi_ban=? AND trang_thai='dang_dau_gia'",(user_id,))).fetchone())['c'])
    if count>=3:raise ValueError('Mỗi người chỉ được đăng tối đa 3 món đang đấu giá.')
    inv=await db._get_player_items(user_id,'nhan_khong_gian'); idx=next((i for i,x in enumerate(inv) if str(x.get('vp_key'))==str(vp_key)),None)
    if idx is None:raise ValueError('Vật phẩm không còn trong Giới Chỉ.')
    item=dict(inv[idx]); dn=await _item_definition(db,item)
    if not dn:raise ValueError('Không tìm thấy định nghĩa vật phẩm.')
    tr=await (await db._conn.execute('SELECT ten_type FROM type_vp WHERE id_type=?',(int(dn['type']),))).fetchone()
    if tr and str(tr['ten_type'])=='tien_te':raise ValueError('Không thể đấu giá tiền tệ.')
    purity_id=int(item.get('do_tinh_khiet_id') or dn['do_tinh_khiet_id'] or 1)
    if purity_id<3:raise ValueError('Chỉ vật phẩm Thượng phẩm trở lên mới được đấu giá.')
    q=max(1,int(quantity)); have=int(item.get('so_luong',1)); q=min(q,have)
    listed=dict(item);listed['so_luong']=q
    if q==have:inv.pop(idx)
    else:inv[idx]['so_luong']=have-q
    price=await auction_start_price(db,listed,dn); now=int(time.time()); end=now+1800
    forced_currency=900004 if await _is_admin(db,user_id) else None
    await db._conn.execute('BEGIN IMMEDIATE')
    try:
        await db._save_json_items(user_id,'nhan_khong_gian',inv,commit=False)
        await db._conn.execute('''INSERT INTO dau_gia_phien(nguoi_ban,item_json,id_vp,ten_vat_pham,danh_muc,gia_khoi_diem_base,gia_hien_tai_base,bat_buoc_tien_te,bat_dau,ket_thuc,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)''',(user_id,json.dumps(listed,ensure_ascii=False,separators=(',',':')),int(item['id_vp']),dn['ten'],await _category(db,dn),price,price,forced_currency,now,end,now))
        await db._conn.commit()
    except Exception:await db._conn.rollback();raise
    return {'id':int((await (await db._conn.execute('SELECT last_insert_rowid() id')).fetchone())['id']),'start_price_base':price,'end_at':end,'required_currency_vp_id':forced_currency}

async def bid_auction(db,user_id,auction_id,currency_vp_id,amount):
    await _require_auction_event(db); await settle_expired_auctions(db); amount=int(amount)
    if amount<=0:raise ValueError('Số tiền trả giá phải lớn hơn 0.')
    row=await (await db._conn.execute("SELECT * FROM dau_gia_phien WHERE id=? AND trang_thai='dang_dau_gia'",(int(auction_id),))).fetchone()
    if not row:raise ValueError('Phiên đấu giá không còn hoạt động.')
    if int(row['nguoi_ban'])==int(user_id):raise ValueError('Bạn không thể tự trả giá vật phẩm của mình.')
    if int(row['ket_thuc'])<=int(time.time()):await settle_expired_auctions(db);raise ValueError('Phiên đấu giá đã kết thúc.')
    forced=int(row['bat_buoc_tien_te'] or 0) if 'bat_buoc_tien_te' in row.keys() else 0
    if forced and int(currency_vp_id)!=forced:
        name=await (await db._conn.execute('SELECT ten FROM tien_te_cau_hinh WHERE vp_id=?',(forced,))).fetchone()
        raise ValueError(f'Vật phẩm do Admin đăng bắt buộc trả giá bằng {str(name["ten"] if name else "Nguyên Tinh")}.')
    rate=await _currency_rate(db,currency_vp_id)
    if rate<=0:raise ValueError('Loại tiền tệ này không được dùng đấu giá.')
    base=amount*rate; minimum=max(int(row['gia_khoi_diem_base']),int(row['gia_hien_tai_base'])+1)
    if base<minimum:raise ValueError(f'Giá quy đổi phải cao hơn giá hiện tại ({int(row["gia_hien_tai_base"]):,} Linh Thạch cơ sở).')
    await db._conn.execute('BEGIN IMMEDIATE')
    try:
        ok=await _debit_currency(db,user_id,currency_vp_id,amount,commit=False)
        if not ok:raise ValueError('Số tiền trả giá vượt quá số tiền tệ bạn đang có.')
        if row['nguoi_tra_cao_nhat']:
            await _credit_currency(db,int(row['nguoi_tra_cao_nhat']),int(row['tien_te_tra_cao_nhat']),int(row['so_tien_tra_cao_nhat']),commit=False)
        now=int(time.time())
        await db._conn.execute('''UPDATE dau_gia_phien SET gia_hien_tai_base=?,nguoi_tra_cao_nhat=?,tien_te_tra_cao_nhat=?,so_tien_tra_cao_nhat=? WHERE id=?''',(base,user_id,int(currency_vp_id),amount,int(auction_id)))
        await db._conn.execute('INSERT INTO dau_gia_lich_su_tra_gia(phien_id,user_id,vp_tien_te,so_tien,gia_base,created_at) VALUES(?,?,?,?,?,?)',(int(auction_id),user_id,int(currency_vp_id),amount,base,now))
        await db._conn.commit()
    except Exception:await db._conn.rollback();raise
    return {'current_base':base}

async def _return_item(db,user_id,item,commit=False):
    inv=await db._get_player_items(user_id,'nhan_khong_gian'); item=dict(item); item['vp_key']='auc_'+uuid.uuid4().hex
    inv.append(item); await db._save_json_items(user_id,'nhan_khong_gian',inv,commit=False)
    if commit:await db._conn.commit()

async def settle_expired_auctions(db):
    now=int(time.time()); rows=await (await db._conn.execute("SELECT * FROM dau_gia_phien WHERE trang_thai='dang_dau_gia' AND ket_thuc<=? ORDER BY id",(now,))).fetchall()
    for row in rows:
        await db._conn.execute('BEGIN IMMEDIATE')
        try:
            item=json.loads(row['item_json'])
            if row['nguoi_tra_cao_nhat']:
                await _return_item(db,int(row['nguoi_tra_cao_nhat']),item,commit=False)
                gross=int(row['so_tien_tra_cao_nhat']); seller_get=(gross*90)//100
                await _credit_currency(db,int(row['nguoi_ban']),int(row['tien_te_tra_cao_nhat']),seller_get,commit=False)
                await db._conn.execute("UPDATE dau_gia_phien SET trang_thai='thanh_cong' WHERE id=?",(int(row['id']),))
            else:
                await _return_item(db,int(row['nguoi_ban']),item,commit=False)
                await db._conn.execute("UPDATE dau_gia_phien SET trang_thai='khong_co_nguoi_tra' WHERE id=?",(int(row['id']),))
            await db._conn.commit()
        except Exception:
            await db._conn.rollback(); raise
    return len(rows)

async def auction_payload(db,user_id,category=None):
    await settle_expired_auctions(db); await _require_auction_event(db); now=int(time.time())
    params=[]; sql="""SELECT d.*,nb.ten nguoi_ban_ten,nt.ten nguoi_tra_ten,tt.ten tien_te_ten FROM dau_gia_phien d JOIN nguoi_choi nb ON nb.user_id=d.nguoi_ban LEFT JOIN nguoi_choi nt ON nt.user_id=d.nguoi_tra_cao_nhat LEFT JOIN tien_te_cau_hinh tt ON tt.vp_id=d.tien_te_tra_cao_nhat WHERE d.trang_thai='dang_dau_gia'"""
    if category:sql+=' AND d.danh_muc=?';params.append(category)
    sql+=' ORDER BY d.ket_thuc ASC,d.id DESC'
    rows=await (await db._conn.execute(sql,tuple(params))).fetchall(); listings=[]
    for r in rows:
        d=dict(r);d['remaining']=max(0,int(d['ket_thuc'])-now);d['item']=json.loads(d['item_json'])
        forced=int(d.get('bat_buoc_tien_te') or 0)
        d['required_currency_vp_id']=forced or None
        if forced:
            cr=await (await db._conn.execute('SELECT ten FROM tien_te_cau_hinh WHERE vp_id=?',(forced,))).fetchone()
            d['required_currency_name']=str(cr['ten'] if cr else 'Nguyên Tinh')
        listings.append(d)
    cats=[r['danh_muc'] for r in await (await db._conn.execute("SELECT DISTINCT danh_muc FROM dau_gia_phien WHERE trang_thai='dang_dau_gia' ORDER BY danh_muc")).fetchall()]
    return {'listings':listings,'categories':cats,'currencies':await _currency_rows(db,user_id),'my_items':await auction_inventory(db,user_id),'is_admin':await _is_admin(db,user_id)}
