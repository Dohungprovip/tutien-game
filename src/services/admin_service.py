import json, time
import logging

_SETTINGS_CACHE = {'expires': 0.0, 'value': None}
SETTINGS_CACHE_SECONDS = 2.0

LOGGER = logging.getLogger("tutien.admin")

async def init_admin_system(db):
    c=db._conn
    await c.executescript('''
    CREATE TABLE IF NOT EXISTS server_admin_config(
      id INTEGER PRIMARY KEY CHECK(id=1),
      exp_percent INTEGER NOT NULL DEFAULT 100,
      maintenance_mode INTEGER NOT NULL DEFAULT 0,
      maintenance_message TEXT NOT NULL DEFAULT 'Máy chủ đang bảo trì.',
      updated_at INTEGER NOT NULL DEFAULT 0
    );
    INSERT OR IGNORE INTO server_admin_config(id,exp_percent,maintenance_mode,maintenance_message,updated_at)
    VALUES(1,100,0,'Máy chủ đang bảo trì.',0);
    ''')
    # Player VIP duration.
    pcols={r['name'] for r in await (await c.execute("PRAGMA table_info(nguoi_choi)")).fetchall()}
    if 'isvip' not in pcols:
        await c.execute("ALTER TABLE nguoi_choi ADD COLUMN isvip INTEGER NOT NULL DEFAULT 0")
    if 'vip_until' not in pcols:
        await c.execute("ALTER TABLE nguoi_choi ADD COLUMN vip_until INTEGER NOT NULL DEFAULT 0")
    # Account admin / ban flags.
    acols={r['name'] for r in await (await c.execute("PRAGMA table_info(web_tai_khoan)")).fetchall()}
    if 'is_admin' not in acols:
        await c.execute("ALTER TABLE web_tai_khoan ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0")
    if 'is_banned' not in acols:
        await c.execute("ALTER TABLE web_tai_khoan ADD COLUMN is_banned INTEGER NOT NULL DEFAULT 0")
    if 'ban_reason' not in acols:
        await c.execute("ALTER TABLE web_tai_khoan ADD COLUMN ban_reason TEXT NOT NULL DEFAULT ''")
    await c.commit()

async def refresh_vip(db,user_id:int):
    now=int(time.time())
    row=await (await db._conn.execute("SELECT isvip,vip_until FROM nguoi_choi WHERE user_id=?",(int(user_id),))).fetchone()
    if not row:
        return {'isvip':False,'vip_until':0,'vip_seconds_left':0}
    isvip=int(row['isvip'] or 0)==1
    until=int(row['vip_until'] or 0)
    # vip_until=0 means no timed VIP; only keep active when isvip is manually 1.
    if isvip and until>0 and until<=now:
        await db._conn.execute("UPDATE nguoi_choi SET isvip=0,vip_until=0 WHERE user_id=?",(int(user_id),))
        await db._conn.commit()
        isvip=False; until=0
    left=max(0,until-now) if isvip and until>0 else 0
    return {'isvip':isvip,'vip_until':until,'vip_seconds_left':left}

async def get_settings(db, force=False):
    now=time.monotonic()
    if not force and _SETTINGS_CACHE['value'] is not None and float(_SETTINGS_CACHE['expires'])>now:
        return dict(_SETTINGS_CACHE['value'])
    r=await (await db._conn.execute("SELECT * FROM server_admin_config WHERE id=1")).fetchone()
    value=dict(r) if r else {'id':1,'exp_percent':100,'maintenance_mode':0,'maintenance_message':'Máy chủ đang bảo trì.','updated_at':0}
    _SETTINGS_CACHE['value']=dict(value)
    _SETTINGS_CACHE['expires']=now+SETTINGS_CACHE_SECONDS
    return value

async def set_settings(db,exp_percent=None,maintenance_mode=None,maintenance_message=None):
    cur=await get_settings(db)
    exp=cur['exp_percent'] if exp_percent is None else max(0,min(10000,int(exp_percent)))
    maint=cur['maintenance_mode'] if maintenance_mode is None else (1 if int(maintenance_mode) else 0)
    msg=cur['maintenance_message'] if maintenance_message is None else str(maintenance_message)[:500]
    await db._conn.execute("UPDATE server_admin_config SET exp_percent=?,maintenance_mode=?,maintenance_message=?,updated_at=? WHERE id=1",
                           (exp,maint,msg,int(time.time())))
    await db._conn.commit()
    _SETTINGS_CACHE['value']=None; _SETTINGS_CACHE['expires']=0.0
    return await get_settings(db,force=True)

async def exp_multiplier(db):
    settings=await get_settings(db)
    pct=int(settings.get('exp_percent',100) or 100)
    return max(0,pct)/100.0

async def apply_server_exp(db,amount:int):
    return max(0,int(round(max(0,int(amount))*await exp_multiplier(db))))

async def list_players(db,q:str='',limit:int=100):
    q=str(q or '').strip()
    limit=max(1,min(300,int(limit)))
    params=[]
    where='WHERE COALESCE(w.is_admin,0)=1'
    if q:
        like=f'%{q}%'
        if q.isdigit():
            where='WHERE n.user_id=? OR n.ten LIKE ? COLLATE NOCASE OR w.username LIKE ? COLLATE NOCASE'
            params=[int(q),like,like]
        else:
            where='WHERE n.ten LIKE ? COLLATE NOCASE OR w.username LIKE ? COLLATE NOCASE'
            params=[like,like]
    rows=await (await db._conn.execute(f'''SELECT n.user_id,n.ten,n.isvip,n.vip_until,n.cultivation_realm_id,n.cultivation_stage,n.cultivation_exp,
      w.username,COALESCE(w.is_admin,0) is_admin,COALESCE(w.is_banned,0) is_banned,COALESCE(w.ban_reason,'') ban_reason,COALESCE(w.last_ip,'') last_ip
      FROM nguoi_choi n LEFT JOIN web_tai_khoan w ON w.user_id=n.user_id {where}
      ORDER BY n.user_id DESC LIMIT ?''',(*params,limit))).fetchall()
    out=[]
    for r in rows:
        await refresh_vip(db,int(r['user_id']))
        rr=await (await db._conn.execute('''SELECT n.user_id,n.ten,n.isvip,n.vip_until,n.cultivation_realm_id,n.cultivation_stage,n.cultivation_exp,
          w.username,COALESCE(w.is_admin,0) is_admin,COALESCE(w.is_banned,0) is_banned,COALESCE(w.ban_reason,'') ban_reason,COALESCE(w.last_ip,'') last_ip
          FROM nguoi_choi n LEFT JOIN web_tai_khoan w ON w.user_id=n.user_id WHERE n.user_id=?''',(int(r['user_id']),))).fetchone()
        d=dict(rr); d['vip_seconds_left']=max(0,int(d['vip_until'] or 0)-int(time.time())) if int(d['isvip'] or 0) and int(d['vip_until'] or 0)>0 else 0
        out.append(d)
    return out

async def player_detail(db,user_id:int):
    await refresh_vip(db,user_id)
    r=await (await db._conn.execute('''SELECT n.*,w.username,COALESCE(w.is_admin,0) is_admin,COALESCE(w.is_banned,0) is_banned,COALESCE(w.ban_reason,'') ban_reason,COALESCE(w.last_ip,'') last_ip
      FROM nguoi_choi n LEFT JOIN web_tai_khoan w ON w.user_id=n.user_id WHERE n.user_id=?''',(int(user_id),))).fetchone()
    if not r: raise ValueError('Không tìm thấy player.')
    d=dict(r)
    d['vip_seconds_left']=max(0,int(d.get('vip_until') or 0)-int(time.time())) if int(d.get('isvip') or 0) and int(d.get('vip_until') or 0)>0 else 0
    try:d['nhan_khong_gian']=json.loads(d.get('nhan_khong_gian') or '[]')
    except Exception:d['nhan_khong_gian']=[]
    return d

async def set_vip_days(db,user_id:int,days:int):
    days=int(days)
    now=int(time.time())
    if days<=0:
        until=0; isvip=0
    else:
        until=now+days*86400; isvip=1
    cur=await db._conn.execute("UPDATE nguoi_choi SET isvip=?,vip_until=? WHERE user_id=?",(isvip,until,int(user_id)))
    await db._conn.commit()
    if cur.rowcount!=1: raise ValueError('Không tìm thấy player.')
    return await player_detail(db,user_id)

async def add_item(db,user_id:int,item,quantity:int,purity_id:int|None=None,purity_percent:int|None=None):
    qty=max(1,min(999999999,int(quantity)))
    dn=await db.get_dinh_nghia_vat_pham(item)
    if not dn: raise ValueError('Vật phẩm không tồn tại.')
    if int(dn['id_vp'])==900001:
        await db._conn.execute("UPDATE nguoi_choi SET linh_thach=linh_thach+? WHERE user_id=?",(qty,int(user_id)))
        await db._conn.commit()
        try: await db.dong_bo_linh_thach_inventory(user_id)
        except Exception:
            LOGGER.exception("Admin cộng Linh Thạch nhưng mirror inventory chưa đồng bộ user_id=%s", int(user_id))
    else:
        await db.them_vat_pham(user_id,item,qty,do_tinh_khiet_id=purity_id,do_tinh_khiet=purity_percent)
    return {'item_id':int(dn['id_vp']),'ten':str(dn['ten']),'quantity':qty,'purity_id':purity_id,'purity_percent':purity_percent}

async def set_ban(db,user_id:int,banned:int,reason:str=''):
    banned=1 if int(banned) else 0
    reason=str(reason or '')[:500] if banned else ''
    cur=await db._conn.execute("UPDATE web_tai_khoan SET is_banned=?,ban_reason=? WHERE user_id=?",(banned,reason,int(user_id)))
    await db._conn.commit()
    if cur.rowcount!=1: raise ValueError('Không tìm thấy tài khoản web của player.')
    return {'user_id':int(user_id),'is_banned':bool(banned),'ban_reason':reason}

async def is_account_banned(db,user_id:int):
    r=await (await db._conn.execute("SELECT is_banned,ban_reason FROM web_tai_khoan WHERE user_id=?",(int(user_id),))).fetchone()
    return (bool(int(r['is_banned'] or 0)),str(r['ban_reason'] or '')) if r else (False,'')


async def set_ip_ban(db,user_id:int,banned:int,reason:str=''):
    row=await (await db._conn.execute("SELECT username,COALESCE(last_ip,'') last_ip FROM web_tai_khoan WHERE user_id=?",(int(user_id),))).fetchone()
    if not row: raise ValueError('Không tìm thấy tài khoản web của player.')
    ip=str(row['last_ip'] or '').strip()
    if not ip: raise ValueError('Tài khoản này chưa ghi nhận IP đăng nhập.')
    if int(banned):
        await db._conn.execute("INSERT INTO admin_ip_ban(ip,reason,banned_at) VALUES(?,?,?) ON CONFLICT(ip) DO UPDATE SET reason=excluded.reason,banned_at=excluded.banned_at",(ip,str(reason or '')[:500],int(time.time())))
    else:
        await db._conn.execute('DELETE FROM admin_ip_ban WHERE ip=?',(ip,))
    await db._conn.commit()
    return {'user_id':int(user_id),'ip':ip,'ip_banned':bool(int(banned))}

async def is_ip_banned(db,ip:str):
    r=await (await db._conn.execute('SELECT reason FROM admin_ip_ban WHERE ip=?',(str(ip or '').strip(),))).fetchone()
    return (bool(r),str(r['reason'] or '') if r else '')

async def delete_account(db,user_id:int):
    uid=int(user_id)
    acc=await (await db._conn.execute('SELECT username FROM web_tai_khoan WHERE user_id=?',(uid,))).fetchone()
    p=await (await db._conn.execute('SELECT ten,mon_phai_id FROM nguoi_choi WHERE user_id=?',(uid,))).fetchone()
    if not acc and not p: raise ValueError('Tài khoản không tồn tại.')
    # Dọn các bảng sở hữu trực tiếp để giảm dữ liệu mồ côi; hai bảng bắt buộc được xóa cuối cùng.
    tables={r['name'] for r in await (await db._conn.execute("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()}
    for table in tables:
        if table in {'nguoi_choi','web_tai_khoan','sqlite_sequence','mon_phai'}: continue
        try:
            cols={r['name'] for r in await (await db._conn.execute(f'PRAGMA table_info({table})')).fetchall()}
            for col in ('player_id','user_id'):
                if col in cols: await db._conn.execute(f'DELETE FROM {table} WHERE {col}=?',(uid,))
        except Exception:
            LOGGER.exception('Không thể dọn dữ liệu phụ table=%s user_id=%s', table, uid)
    # Nếu là tông chủ thì không xóa tông môn âm thầm; giải tán tông môn để không còn owner mồ côi.
    owned=await (await db._conn.execute('SELECT id FROM mon_phai WHERE chu_nhan_id=?',(uid,))).fetchall()
    for r in owned:
        sid=int(r['id']); await db._conn.execute('UPDATE nguoi_choi SET mon_phai_id=NULL,dong_gop=0 WHERE mon_phai_id=?',(sid,)); await db._conn.execute('DELETE FROM mon_phai WHERE id=?',(sid,))
    await db._conn.execute("DELETE FROM ten_dinh_danh WHERE owner_id=?",(uid,))
    await db._conn.execute('DELETE FROM nguoi_choi WHERE user_id=?',(uid,))
    await db._conn.execute('DELETE FROM web_tai_khoan WHERE user_id=?',(uid,))
    await db._conn.commit()
    return {'ok':True,'user_id':uid,'username':str(acc['username']) if acc else '','name':str(p['ten']) if p else ''}
