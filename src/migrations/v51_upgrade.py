import json

EGG_ITEMS={1:940001,2:940002,3:940003,4:940004}

def _loads(v,default):
    try:return json.loads(v or '')
    except Exception:return default

def _replace_currency_obj(obj):
    """900004 Nguyên Tinh -> 900003 Thánh Tinh Nguyên x10, giữ nguyên các cấu trúc JSON phổ biến."""
    if isinstance(obj,list):
        # dạng [id, qty]
        if len(obj)>=2 and str(obj[0])=='900004':
            try: obj[0]=900003; obj[1]=int(obj[1])*10
            except Exception: pass
            return obj
        return [_replace_currency_obj(x) for x in obj]
    if isinstance(obj,dict):
        for key in ('id','item','id_vp','vp_id','currency_vp_id','vp_mua'):
            if str(obj.get(key,''))=='900004':
                obj[key]=900003
                for qk in ('so_luong','sl','qty','quantity','amount'):
                    if qk in obj:
                        try:obj[qk]=int(obj[qk])*10
                        except Exception:pass
        return {k:_replace_currency_obj(v) for k,v in obj.items()}
    return obj

async def init_v51(db):
    c=db._conn
    # V51 có thể chạy trên DB mới trước adventure_service; tự tạo dependency tối thiểu.
    await c.execute("""CREATE TABLE IF NOT EXISTS tien_te_cau_hinh(
      vp_id INTEGER PRIMARY KEY,key TEXT NOT NULL UNIQUE,ten TEXT NOT NULL,
      mat_khi_chet INTEGER NOT NULL DEFAULT 0,so_chia_khi_chet INTEGER NOT NULL DEFAULT 3,
      la_linh_thach_chinh INTEGER NOT NULL DEFAULT 0
    )""")
    # 1) Cột nhiệm vụ trên người chơi + IP gần nhất.
    pcols={r['name'] for r in await (await c.execute('PRAGMA table_info(nguoi_choi)')).fetchall()}
    if 'nhiem_vu_cot_truyen_json' not in pcols: await c.execute("ALTER TABLE nguoi_choi ADD COLUMN nhiem_vu_cot_truyen_json TEXT NOT NULL DEFAULT '{}'")
    if 'nhiem_vu_hang_ngay_json' not in pcols: await c.execute("ALTER TABLE nguoi_choi ADD COLUMN nhiem_vu_hang_ngay_json TEXT NOT NULL DEFAULT '{}'")
    acols={r['name'] for r in await (await c.execute('PRAGMA table_info(web_tai_khoan)')).fetchall()}
    if 'last_ip' not in acols: await c.execute("ALTER TABLE web_tai_khoan ADD COLUMN last_ip TEXT NOT NULL DEFAULT ''")
    await c.execute('''CREATE TABLE IF NOT EXISTS admin_ip_ban(ip TEXT PRIMARY KEY,reason TEXT NOT NULL DEFAULT '',banned_at INTEGER NOT NULL DEFAULT 0)''')

    # 2) Migrate player_nhiem_vu_* sang JSON trước khi drop.
    tables={r['name'] for r in await (await c.execute("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()}
    if 'player_nhiem_vu_cot_truyen' in tables:
        rows=await (await c.execute('SELECT * FROM player_nhiem_vu_cot_truyen ORDER BY player_id,nhiem_vu_id')).fetchall(); by={}
        for r in rows:
            by.setdefault(int(r['player_id']),{})[str(int(r['nhiem_vu_id']))]={k:int(r[k] or 0) for k in ('tien_do','trang_thai','started_at','completed_at','claimed_at')}
        for uid,state in by.items():
            old=await (await c.execute('SELECT nhiem_vu_cot_truyen_json FROM nguoi_choi WHERE user_id=?',(uid,))).fetchone()
            cur=_loads(old['nhiem_vu_cot_truyen_json'] if old else '{}',{})
            if not cur: await c.execute('UPDATE nguoi_choi SET nhiem_vu_cot_truyen_json=? WHERE user_id=?',(json.dumps(state,ensure_ascii=False,separators=(',',':')),uid))
        await c.execute('DROP TABLE player_nhiem_vu_cot_truyen')
    if 'player_nhiem_vu_hang_ngay' in tables:
        rows=await (await c.execute('SELECT * FROM player_nhiem_vu_hang_ngay ORDER BY player_id,ngay,config_id')).fetchall(); by={}
        for r in rows:
            uid=int(r['player_id']); day=str(r['ngay']); pack=by.setdefault(uid,{'ngay':day,'rows':{}})
            if day>=pack['ngay']:
                if day>pack['ngay']: pack={'ngay':day,'rows':{}}; by[uid]=pack
                pack['rows'][str(int(r['config_id']))]={'config_id':int(r['config_id']),'muc_tieu':int(r['muc_tieu']),'tien_do':int(r['tien_do'] or 0),'trang_thai':int(r['trang_thai'] or 1),'claimed_at':int(r['claimed_at'] or 0)}
        for uid,state in by.items():
            old=await (await c.execute('SELECT nhiem_vu_hang_ngay_json FROM nguoi_choi WHERE user_id=?',(uid,))).fetchone(); cur=_loads(old['nhiem_vu_hang_ngay_json'] if old else '{}',{})
            if not cur: await c.execute('UPDATE nguoi_choi SET nhiem_vu_hang_ngay_json=? WHERE user_id=?',(json.dumps(state,ensure_ascii=False,separators=(',',':')),uid))
        await c.execute('DROP TABLE player_nhiem_vu_hang_ngay')

    # 3) Chuẩn hóa các định nghĩa có thể tồn tại như vật phẩm.
    await c.execute("INSERT OR IGNORE INTO type_vp(id_type,ten_type,mo_ta) VALUES(18,'trung_linh_thu','Trứng Linh Thú có thể tồn tại trong Nhẫn Không Gian')")
    vcols={r['name'] for r in await (await c.execute('PRAGMA table_info(vat_pham_dinh_nghia)')).fetchall()}
    if 'trung_linh_thu_id' not in vcols: await c.execute('ALTER TABLE vat_pham_dinh_nghia ADD COLUMN trung_linh_thu_id INTEGER')
    if 'thoi_gian_ap' not in vcols: await c.execute('ALTER TABLE vat_pham_dinh_nghia ADD COLUMN thoi_gian_ap INTEGER NOT NULL DEFAULT 0')
    tables_now={r['name'] for r in await (await c.execute("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()}
    if 'trung_linh_thu_dinh_nghia' in tables_now:
        eggs=await (await c.execute('SELECT * FROM trung_linh_thu_dinh_nghia ORDER BY id')).fetchall()
    else:
        eggs=[{'id':1,'key':'trung_linh_thu_ha','ten':'Dã Linh Thú Noãn','pham_cap_id':1,'thoi_gian_ap':1800,'mo_ta':'Ấp 30 phút, nở ngẫu nhiên một Hạ phẩm Linh Thú.'},{'id':2,'key':'trung_linh_thu_trung','ten':'Huyền Linh Thú Noãn','pham_cap_id':2,'thoi_gian_ap':5400,'mo_ta':'Ấp 1 giờ 30 phút, nở ngẫu nhiên một Trung phẩm Linh Thú.'},{'id':3,'key':'trung_linh_thu_thuong','ten':'Thiên Linh Thú Noãn','pham_cap_id':3,'thoi_gian_ap':9000,'mo_ta':'Ấp 2 giờ 30 phút, nở ngẫu nhiên một Thượng phẩm Linh Thú.'},{'id':4,'key':'trung_linh_thu_cuc','ten':'Thái Sơ Linh Thú Noãn','pham_cap_id':4,'thoi_gian_ap':12600,'mo_ta':'Ấp 3 giờ 30 phút, nở ngẫu nhiên một Cực phẩm Linh Thú.'}]
    for e in eggs:
        iid=EGG_ITEMS.get(int(e['id']),940000+int(e['id']))
        await c.execute('''INSERT INTO vat_pham_dinh_nghia(id_vp,key,ten,type,do_tinh_khiet,canh_gioi_yeu_cau,tao_boi_admin,drop_rate,admin_only,hidden,cho_phep_stack,mo_ta,pham_cap_id,do_tinh_khiet_id,trung_linh_thu_id,thoi_gian_ap)
          VALUES(?,?,?,?,100,0,0,1,0,0,1,?,?,3,?,?)
          ON CONFLICT(id_vp) DO UPDATE SET key=excluded.key,ten=excluded.ten,type=18,mo_ta=excluded.mo_ta,pham_cap_id=excluded.pham_cap_id,trung_linh_thu_id=excluded.trung_linh_thu_id,thoi_gian_ap=excluded.thoi_gian_ap,hidden=0,admin_only=0''',
          (iid,str(e['key']),str(e['ten']),18,str(e['mo_ta'] or ''),int(e['pham_cap_id']),int(e['id']),int(e['thoi_gian_ap'])))

    # Kho ấp lưu trực tiếp id_vp 940001..940004, sau đó bỏ bảng định nghĩa trứng cũ.
    try:
        await c.execute("UPDATE kho_trung_linh_thu SET trung_id=940000+trung_id WHERE trung_id BETWEEN 1 AND 4")
    except Exception: pass
    try: await c.execute('DROP TABLE IF EXISTS trung_linh_thu_dinh_nghia')
    except Exception: pass
    # Bản vẽ đã là item type 17 nhưng cột liên kết công thức đang rỗng -> điền lại.
    await c.execute('''UPDATE vat_pham_dinh_nghia SET cong_thuc_luyen_khi_id=(SELECT lk.id FROM luyen_khi_cong_thuc lk WHERE lk.ban_ve_id=vat_pham_dinh_nghia.id_vp LIMIT 1) WHERE type=17 AND cong_thuc_luyen_khi_id IS NULL''')
    # Sách kỹ năng thiếu mapping thì tự tạo trong dải 60xxxx.
    missing=await (await c.execute('''SELECT k.* FROM ky_nang_dinh_nghia k LEFT JOIN vat_pham_dinh_nghia v ON v.ky_nang_key=k.key WHERE k.enabled=1 AND v.id_vp IS NULL''')).fetchall()
    next_id=max(60900,int((await (await c.execute('SELECT COALESCE(MAX(id_vp),60800) m FROM vat_pham_dinh_nghia WHERE type=15')).fetchone())['m']))+1
    for k in missing:
        while await (await c.execute('SELECT 1 FROM vat_pham_dinh_nghia WHERE id_vp=?',(next_id,))).fetchone(): next_id+=1
        await c.execute('''INSERT INTO vat_pham_dinh_nghia(id_vp,key,ten,type,do_tinh_khiet,canh_gioi_yeu_cau,tao_boi_admin,drop_rate,admin_only,hidden,cho_phep_stack,mo_ta,pham_cap_id,do_tinh_khiet_id,ky_nang_key) VALUES(?,?,?,15,100,?,0,1,0,0,1,?,1,3,?)''',(next_id,'sach_'+str(k['key']),'Võ Kinh · '+str(k['ten']),int(k['canh_gioi_yeu_cau'] or 0),str(k['mo_ta'] or ''),str(k['key']))); next_id+=1

    # 4) Tăng x100 option mặc định của TRANG BỊ type 1..6, chỉ làm đúng một lần.
    flag=await (await c.execute("SELECT value FROM cau_hinh WHERE key='v51_option_x100_done'")).fetchone()
    if not flag:
        await c.execute('''UPDATE vat_pham_option_mac_dinh SET gia_tri=gia_tri*100 WHERE temp_id IN (SELECT id_vp FROM vat_pham_dinh_nghia WHERE type BETWEEN 1 AND 6)''')
        await c.execute("INSERT OR REPLACE INTO cau_hinh(key,value) VALUES('v51_option_x100_done','1')")

    # Đồng bộ luôn trang bị đã tồn tại: nâng base option x100 nhưng giữ nguyên random option/cấp cường hóa.
    rebased=await (await c.execute("SELECT value FROM cau_hinh WHERE key='v51_existing_item_rebase_done'")).fetchone()
    if not rebased:
        defs={int(r['id_vp']):int(r['type']) for r in await (await c.execute('SELECT id_vp,type FROM vat_pham_dinh_nghia WHERE type BETWEEN 1 AND 6')).fetchall()}
        defaults={}
        for r in await (await c.execute('SELECT temp_id,id_chi_so,gia_tri FROM vat_pham_option_mac_dinh WHERE temp_id IN (SELECT id_vp FROM vat_pham_dinh_nghia WHERE type BETWEEN 1 AND 6)')).fetchall():
            defaults.setdefault(int(r['temp_id']),[]).append({'id':int(r['id_chi_so']),'value':float(r['gia_tri'])})
        players=await (await c.execute('SELECT user_id,nhan_khong_gian,da_trang_bi FROM nguoi_choi')).fetchall()
        for pr in players:
            changed=False; vals={}
            for col in ('nhan_khong_gian','da_trang_bi'):
                arr=_loads(pr[col],[])
                for it in arr:
                    iid=int(it.get('id_vp',0) or 0)
                    if iid not in defs: continue
                    new_base=[dict(x) for x in defaults.get(iid,[])]
                    old_base=it.get('base_opts') if isinstance(it.get('base_opts'),list) else [{'id':x['id'],'value':float(x['value'])/100.0} for x in new_base]
                    oldmap={int(x.get('id')):float(x.get('value',0)) for x in old_base if isinstance(x,dict) and 'id' in x}
                    random_opts=it.get('random_opts') if isinstance(it.get('random_opts'),list) else []
                    if not random_opts:
                        random_opts=[]
                        for x in (it.get('opts') or []):
                            try:
                                oid=int(x.get('id')); val=float(x.get('value',0)); extra=val-oldmap.get(oid,0.0)
                                if abs(extra)>1e-9: random_opts.append({'id':oid,'value':extra})
                            except Exception: pass
                    total={int(x['id']):float(x['value']) for x in new_base}
                    for x in random_opts:
                        try: total[int(x['id'])]=total.get(int(x['id']),0.0)+float(x.get('value',0))
                        except Exception: pass
                    it['base_opts']=new_base; it['random_opts']=random_opts; it['opts']=[{'id':oid,'value':val} for oid,val in total.items()]; changed=True
                vals[col]=arr
            if changed:
                await c.execute('UPDATE nguoi_choi SET nhan_khong_gian=?,da_trang_bi=? WHERE user_id=?',(json.dumps(vals['nhan_khong_gian'],ensure_ascii=False,separators=(',',':')),json.dumps(vals['da_trang_bi'],ensure_ascii=False,separators=(',',':')),int(pr['user_id'])))
        await c.execute("INSERT OR REPLACE INTO cau_hinh(key,value) VALUES('v51_existing_item_rebase_done','1')")

    # 5) Nguyên Tinh: vẫn là tiền tệ hiển thị cho mọi người nhưng chỉ Admin được phép cấp.
    # Không đưa nó trở lại drop/nhiệm vụ/giftcode; các nguồn thưởng legacy 900004 vẫn đổi sang 900003.
    await c.execute('UPDATE vat_pham_dinh_nghia SET hidden=1,admin_only=1 WHERE id_vp=900004')
    await c.execute("""INSERT OR REPLACE INTO tien_te_cau_hinh(vp_id,key,ten,mat_khi_chet,so_chia_khi_chet,la_linh_thach_chinh)
                     VALUES(900004,'nguyen_tinh_tien_te','Nguyên Tinh',1,3,0)""")
    try: await c.execute('DELETE FROM dau_gia_tien_te WHERE vp_id=900004')
    except Exception: pass
    for table,col in [('quai','item_roi'),('giftcode','items_json'),('diem_danh_phan_thuong','items_json'),('nhiem_vu_cot_truyen','thuong_json'),('nhiem_vu_hang_ngay_cau_hinh','thuong_json')]:
        try:
            rs=await (await c.execute(f"SELECT rowid AS _rid,{col} FROM {table} WHERE CAST({col} AS TEXT) LIKE '%900004%' " )).fetchall()
            for r in rs:
                obj=_loads(r[col],None)
                if obj is not None: await c.execute(f'UPDATE {table} SET {col}=? WHERE rowid=?',(json.dumps(_replace_currency_obj(obj),ensure_ascii=False,separators=(',',':')),int(r['_rid'])))
        except Exception: pass
    # Không chuyển Nguyên Tinh người chơi đang sở hữu: số lượng do Admin cấp phải được giữ nguyên.
    await c.commit()
