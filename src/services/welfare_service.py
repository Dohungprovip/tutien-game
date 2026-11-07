import json, random, time
import logging

LOGGER = logging.getLogger("tutien.welfare")
from datetime import date

from src.core.player_locks import player_lock

def _today(): return date.today().isoformat()
def _json(v, default):
    try:return json.loads(v or '')
    except Exception:return default


_REWARD_RESERVED_KEYS={'items','linh_thach','exp','co_duyen','pet_egg_grade'}

def _items_from_any(value):
    out=[]
    if isinstance(value,list): out.extend(dict(x) for x in value if isinstance(x,dict))
    elif isinstance(value,dict):
        for k,v in value.items():
            if str(k).isdigit(): out.append({'id_vp':int(k),'so_luong':max(1,int(v or 1))})
    return out

def _reward_items(reward):
    reward=reward if isinstance(reward,dict) else {}
    out=_items_from_any(reward.get('items',[]))
    for k,v in reward.items():
        if str(k) in _REWARD_RESERVED_KEYS: continue
        if str(k).isdigit(): out.append({'id_vp':int(k),'so_luong':max(1,int(v or 1))})
    return out

async def _reward_for_display(db,reward):
    reward=dict(reward or {})
    out={k:reward[k] for k in ('linh_thach','exp','co_duyen','pet_egg_grade') if k in reward}
    out['items']=await _validate_items(db,_reward_items(reward))
    return out

async def init_welfare_system(db):
    c=db._conn
    await c.executescript("""
    CREATE TABLE IF NOT EXISTS nhiem_vu_hang_ngay_cau_hinh(
      id INTEGER PRIMARY KEY AUTOINCREMENT,key TEXT NOT NULL UNIQUE,ten TEXT NOT NULL,loai TEXT NOT NULL,
      muc_tieu_min INTEGER NOT NULL DEFAULT 1,muc_tieu_max INTEGER NOT NULL DEFAULT 1,thuong_json TEXT NOT NULL DEFAULT '{}',thu_tu INTEGER NOT NULL DEFAULT 0,is_active INTEGER NOT NULL DEFAULT 1);
    CREATE TABLE IF NOT EXISTS giftcode(id INTEGER PRIMARY KEY,ten_gift TEXT NOT NULL UNIQUE COLLATE NOCASE,items_json TEXT NOT NULL DEFAULT '[]',isvip INTEGER NOT NULL DEFAULT 0,max_uses INTEGER NOT NULL DEFAULT 0,used_count INTEGER NOT NULL DEFAULT 0,active INTEGER NOT NULL DEFAULT 1,created_at INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS giftcode_da_nhan(player_id INTEGER NOT NULL,gift_id INTEGER NOT NULL,claimed_at INTEGER NOT NULL,PRIMARY KEY(player_id,gift_id));
    CREATE TABLE IF NOT EXISTS diem_danh_phan_thuong(ngay_thu INTEGER PRIMARY KEY CHECK(ngay_thu BETWEEN 1 AND 30),items_json TEXT NOT NULL DEFAULT '[]',thuong_json TEXT NOT NULL DEFAULT '{}',active INTEGER NOT NULL DEFAULT 1);
    CREATE TABLE IF NOT EXISTS lich_su_diem_danh(player_id INTEGER NOT NULL,ngay_calendar TEXT NOT NULL,ngay_thu INTEGER NOT NULL,vip_x2 INTEGER NOT NULL DEFAULT 0,items_json TEXT NOT NULL DEFAULT '[]',thuong_json TEXT NOT NULL DEFAULT '{}',claimed_at INTEGER NOT NULL,PRIMARY KEY(player_id,ngay_calendar));
    """)
    cols={r['name'] for r in await (await c.execute('PRAGMA table_info(nguoi_choi)')).fetchall()}
    player_cols={
        'isvip':'INTEGER NOT NULL DEFAULT 0',
        'nhiem_vu_hang_ngay_json':"TEXT NOT NULL DEFAULT '{}'",
        'diem_danh_ngay_hien_tai':'INTEGER NOT NULL DEFAULT 1',
        'diem_danh_lan_cuoi_ngay':"TEXT NOT NULL DEFAULT ''",
        'diem_danh_tong_lan':'INTEGER NOT NULL DEFAULT 0',
        'diem_danh_updated_at':'INTEGER NOT NULL DEFAULT 0',
    }
    if hasattr(db,'ensure_nguoi_choi_columns'):
        cols=await db.ensure_nguoi_choi_columns(player_cols)
    else:
        for name,definition in player_cols.items():
            if name not in cols:
                await c.execute(f'ALTER TABLE nguoi_choi ADD COLUMN {name} {definition}')
                cols.add(name)
    if 'isvip' not in cols: await c.execute('ALTER TABLE nguoi_choi ADD COLUMN isvip INTEGER NOT NULL DEFAULT 0')
    if 'nhiem_vu_hang_ngay_json' not in cols: await c.execute("ALTER TABLE nguoi_choi ADD COLUMN nhiem_vu_hang_ngay_json TEXT NOT NULL DEFAULT '{}'")
    ddcols={r['name'] for r in await (await c.execute('PRAGMA table_info(diem_danh_phan_thuong)')).fetchall()}
    if 'thuong_json' not in ddcols: await c.execute("ALTER TABLE diem_danh_phan_thuong ADD COLUMN thuong_json TEXT NOT NULL DEFAULT '{}'")
    if 'do_tinh_khiet_id' not in ddcols: await c.execute("ALTER TABLE diem_danh_phan_thuong ADD COLUMN do_tinh_khiet_id INTEGER NOT NULL DEFAULT 1")
    if 'do_tinh_khiet' not in ddcols: await c.execute("ALTER TABLE diem_danh_phan_thuong ADD COLUMN do_tinh_khiet INTEGER NOT NULL DEFAULT 20")
    lscols={r['name'] for r in await (await c.execute('PRAGMA table_info(lich_su_diem_danh)')).fetchall()}
    if 'thuong_json' not in lscols: await c.execute("ALTER TABLE lich_su_diem_danh ADD COLUMN thuong_json TEXT NOT NULL DEFAULT '{}'")
    defaults=[('diet_quai','Đánh yêu thú','diet_quai',20,30,{'linh_thach':100},1),('che_tao','Luyện Đan hoặc Luyện Khí','che_tao',3,5,{'linh_thach':150},2),('bi_canh','Tham gia Bí Cảnh','vao_bi_canh',1,1,{'linh_thach':200},3),('tong_mon','Đóng góp Tông Môn','dong_gop_tong',1,1,{'linh_thach':100},4),('tu_luyen','Tu luyện','tu_luyen',100,500,{'linh_thach':250},5)]
    for key,ten,loai,mn,mx,rw,ordr in defaults:
        await c.execute("INSERT OR IGNORE INTO nhiem_vu_hang_ngay_cau_hinh(key,ten,loai,muc_tieu_min,muc_tieu_max,thuong_json,thu_tu,is_active) VALUES(?,?,?,?,?,?,?,1)",(key,ten,loai,mn,mx,json.dumps(rw,ensure_ascii=False),ordr))
    for d in range(1,31):
        qty=100 if d<7 else (200 if d<15 else (300 if d<30 else 1000))
        rw={'linh_thach':qty}
        await c.execute('INSERT OR IGNORE INTO diem_danh_phan_thuong(ngay_thu,items_json,thuong_json,active) VALUES(?,?,?,1)',(d,'[]',json.dumps(rw,ensure_ascii=False)))
    await c.commit()

async def _daily_state(db,user_id):
    r=await (await db._conn.execute('SELECT nhiem_vu_hang_ngay_json FROM nguoi_choi WHERE user_id=?',(user_id,))).fetchone(); return _json(r['nhiem_vu_hang_ngay_json'] if r else '{}',{})
async def _save_daily(db,user_id,state,commit=True):
    await db._conn.execute('UPDATE nguoi_choi SET nhiem_vu_hang_ngay_json=? WHERE user_id=?',(json.dumps(state,ensure_ascii=False,separators=(',',':')),user_id))
    if commit: await db._conn.commit()

async def _ensure_daily_rows(db,user_id):
    today=_today(); st=await _daily_state(db,user_id)
    if st.get('ngay')!=today: st={'ngay':today,'rows':{}}
    cfgs=await (await db._conn.execute('SELECT * FROM nhiem_vu_hang_ngay_cau_hinh WHERE is_active=1 ORDER BY thu_tu,id')).fetchall(); changed=False
    rows=st.setdefault('rows',{})
    for cfg in cfgs:
        k=str(int(cfg['id']))
        if k not in rows:
            mn=int(cfg['muc_tieu_min']); mx=max(mn,int(cfg['muc_tieu_max'])); rows[k]={'config_id':int(cfg['id']),'muc_tieu':random.randint(mn,mx),'tien_do':0,'trang_thai':1,'claimed_at':0}; changed=True
    if changed or st.get('ngay')==today: await _save_daily(db,user_id,st)
    return today

async def daily_progress_event(db,user_id,event,amount=1,data=None):
    await _ensure_daily_rows(db,user_id); st=await _daily_state(db,user_id); mapped='che_tao' if event in ('luyen_dan','luyen_khi') else event; changed=[]
    cfgs={int(r['id']):r for r in await (await db._conn.execute('SELECT * FROM nhiem_vu_hang_ngay_cau_hinh WHERE is_active=1')).fetchall()}
    for k,row in st.get('rows',{}).items():
        cfg=cfgs.get(int(row.get('config_id',k)))
        if not cfg or str(cfg['loai'])!=mapped or int(row.get('trang_thai',1)) not in (1,2): continue
        old=int(row.get('tien_do',0)); goal=int(row.get('muc_tieu',1)); new=min(goal,old+max(0,int(amount))); state=2 if new>=goal else 1
        if new!=old or state!=int(row.get('trang_thai',1)): row['tien_do']=new; row['trang_thai']=state; changed.append(int(cfg['id']))
    if changed: await _save_daily(db,user_id,st)
    return changed

async def _validate_items(db,items):
    normalized=[]
    for x in _items_from_any(items):
        ref=x.get('id_vp',x.get('item',x.get('vp_key'))); qty=max(1,int(x.get('so_luong',x.get('sl',1)) or 1)); dn=await db.get_dinh_nghia_vat_pham(ref)
        if not dn: raise ValueError(f'Vật phẩm {ref} không tồn tại trong vat_pham_dinh_nghia.')
        iid=int(dn['id_vp'])
        if iid==900004: iid=900003; qty*=10; dn=await db.get_dinh_nghia_vat_pham(iid)
        pid=x.get('do_tinh_khiet_id',x.get('purity_id'))
        pp=x.get('do_tinh_khiet',x.get('tinh_khiet'))
        normalized.append({'id_vp':iid,'item':iid,'sl':qty,'so_luong':qty,'ten':str(dn['ten']),
                           'do_tinh_khiet_id':int(pid) if pid is not None else None,
                           'do_tinh_khiet':int(pp) if pp is not None else None})
    return normalized

async def apply_reward(db,user_id,reward,multiplier=1,default_purity_id=None,default_purity_percent=None,commit=True):
    reward=dict(reward or {}); mul=max(1,int(multiplier)); items=await _validate_items(db,_reward_items(reward)); lt=max(0,int(reward.get('linh_thach',0) or 0))*mul; exp=max(0,int(reward.get('exp',0) or 0))*mul; exp=await db.ap_dung_exp_toan_server(exp); fate=max(0,int(reward.get('co_duyen',0) or 0))*mul
    if lt or exp or fate:
        await db._conn.execute('UPDATE nguoi_choi SET linh_thach=linh_thach+?,cultivation_exp=cultivation_exp+?,cultivation_fate=MIN(100,cultivation_fate+?) WHERE user_id=?',(lt,exp,fate,user_id))
    desc=[]
    if lt:desc.append(f'{lt:,} Linh Thạch')
    if exp:desc.append(f'{exp:,} EXP')
    if fate:desc.append(f'{fate} Cơ Duyên')
    egg_grade=max(0,int(reward.get('pet_egg_grade',0) or 0))
    if egg_grade:
        egg_id={1:940001,2:940002,3:940003,4:940004}.get(egg_grade)
        if egg_id:
            dn=await db.get_dinh_nghia_vat_pham(egg_id)
            if dn:
                for _ in range(mul): await db.them_vat_pham(user_id,egg_id,1,commit=False)
                desc.append(f"{dn['ten']} x{mul}")
    for x in items:
        qty=int(x['sl'])*mul; iid=int(x['id_vp'])
        if iid==900001: await db._conn.execute('UPDATE nguoi_choi SET linh_thach=linh_thach+? WHERE user_id=?',(qty,user_id))
        else:
            pid=x.get('do_tinh_khiet_id') if x.get('do_tinh_khiet_id') is not None else default_purity_id
            pp=x.get('do_tinh_khiet') if x.get('do_tinh_khiet') is not None else default_purity_percent
            await db.them_vat_pham(user_id,iid,qty,do_tinh_khiet_id=pid,do_tinh_khiet=pp,commit=False)
        desc.append(f"{x['ten']} x{qty}")
    try: await db.dong_bo_linh_thach_inventory(user_id,commit=False)
    except Exception:
        LOGGER.exception("Đồng bộ Linh Thạch thất bại khi phát thưởng user_id=%s", int(user_id))
    if commit: await db._conn.commit()
    return desc

async def daily_payload(db,user_id):
    today=await _ensure_daily_rows(db,user_id); st=await _daily_state(db,user_id); cfgs={int(r['id']):dict(r) for r in await (await db._conn.execute('SELECT * FROM nhiem_vu_hang_ngay_cau_hinh WHERE is_active=1 ORDER BY thu_tu,id')).fetchall()}; out=[]
    for k,row in st.get('rows',{}).items():
        cfg=cfgs.get(int(row.get('config_id',k)))
        if not cfg:continue
        out.append({**row,'key':cfg['key'],'ten':cfg['ten'],'loai':cfg['loai'],'thu_tu':cfg['thu_tu'],'thuong':await _reward_for_display(db,_json(cfg['thuong_json'],{}))})
    out.sort(key=lambda x:(int(x.get('thu_tu',0)),int(x.get('config_id',0))))
    return {'ngay':today,'rows':out,'completed':sum(1 for x in out if int(x['trang_thai'])>=2),'total':len(out)}

async def _claim_daily_quest_unlocked(db,user_id,config_id):
    await _ensure_daily_rows(db,user_id)
    st=await _daily_state(db,user_id)
    row=st.get('rows',{}).get(str(int(config_id)))
    cfg=await (await db._conn.execute('SELECT * FROM nhiem_vu_hang_ngay_cau_hinh WHERE id=?',(int(config_id),))).fetchone()
    if not row or not cfg: raise ValueError('Nhiệm vụ hằng ngày không tồn tại.')
    if int(row.get('trang_thai',1))<2: raise ValueError('Nhiệm vụ chưa hoàn thành.')
    if int(row.get('trang_thai',1))>=3: raise ValueError('Đã nhận thưởng nhiệm vụ này.')
    reward=_json(cfg['thuong_json'],{})
    await _validate_items(db,_reward_items(reward))
    row['trang_thai']=3; row['claimed_at']=int(time.time())
    try:
        await _save_daily(db,user_id,st,commit=False)
        desc=await apply_reward(db,user_id,reward,commit=False)
        await db._conn.commit()
    except Exception:
        await db._conn.rollback()
        raise
    return {'message':f"Đã nhận thưởng: {cfg['ten']}",'reward':desc}

async def claim_daily_quest(db,user_id,config_id):
    async with player_lock(int(user_id)):
        return await _claim_daily_quest_unlocked(db,user_id,config_id)

async def redeem_gift(db,user_id,code):
    async with player_lock(int(user_id)):
        code=str(code or '').strip()
        if not code: raise ValueError('Hãy nhập giftcode.')
        gift=await (await db._conn.execute("SELECT * FROM giftcode WHERE ten_gift=? COLLATE NOCASE",(code,))).fetchone()
        if not gift or not int(gift['active']): raise ValueError('Giftcode không tồn tại hoặc đã bị tắt.')
        p=await db.get_player(user_id)
        if int(gift['isvip'])==1 and int(p['isvip'] or 0)!=1:
            raise ValueError('Giftcode này chỉ dành cho VIP.')
        if await (await db._conn.execute("SELECT 1 FROM giftcode_da_nhan WHERE player_id=? AND gift_id=?",(user_id,gift['id']))).fetchone():
            raise ValueError('Bạn đã sử dụng giftcode này.')
        normalized=await _validate_items(db,_json(gift['items_json'],[]))
        now=int(time.time())
        try:
            # Giữ lượt toàn server bằng UPDATE có điều kiện để hai player không vượt max_uses.
            cur=await db._conn.execute(
                "UPDATE giftcode SET used_count=used_count+1 WHERE id=? AND active=1 AND (max_uses=0 OR used_count<max_uses)",
                (int(gift['id']),)
            )
            if getattr(cur,'rowcount',1)==0:
                raise ValueError('Giftcode đã hết lượt sử dụng.')
            await db._conn.execute("INSERT INTO giftcode_da_nhan(player_id,gift_id,claimed_at) VALUES(?,?,?)",(user_id,gift['id'],now))
            desc=await apply_reward(db,user_id,{'items':normalized},commit=False)
            await db._conn.commit()
        except ValueError:
            await db._conn.rollback(); raise
        except Exception:
            await db._conn.rollback(); raise ValueError('Không thể nhận Gift lúc này, vui lòng thử lại.')
        return {'message':f"Nhận Gift {gift['ten_gift']} thành công.",'reward':desc}

async def create_gift(db,gift_id,ten_gift,items,isvip=0,max_uses=0,active=1):
    gift_id=int(gift_id); name=str(ten_gift or '').strip()
    if gift_id<=0 or not name: raise ValueError('ID và tên gift không hợp lệ.')
    normalized=await _validate_items(db,items or [])
    payload=[{'item':x['item'],'sl':x['sl']} for x in normalized]
    await db._conn.execute("""INSERT INTO giftcode(id,ten_gift,items_json,isvip,max_uses,used_count,active,created_at)
      VALUES(?,?,?,?,?,0,?,?)
      ON CONFLICT(id) DO UPDATE SET ten_gift=excluded.ten_gift,items_json=excluded.items_json,
      isvip=excluded.isvip,max_uses=excluded.max_uses,active=excluded.active""",
      (gift_id,name,json.dumps(payload,ensure_ascii=False),1 if int(isvip) else 0,max(0,int(max_uses)),1 if int(active) else 0,int(time.time())))
    await db._conn.commit()
    return {'id':gift_id,'ten_gift':name,'items':payload,'isvip':bool(isvip),'max_uses':max_uses}

async def _checkin_reward(row):
    if not row:
        return {}
    try:
        if 'thuong_json' in row.keys():
            rw=_json(row['thuong_json'],{})
            if isinstance(rw,dict) and rw:
                return rw
    except Exception:
        pass
    # Tương thích dữ liệu điểm danh cũ chỉ có items_json.
    return {'items':_items_from_any(_json(row['items_json'],[]))}

async def _checkin_without_skills(db,reward):
    """Điểm danh tuyệt đối không phát sách kỹ năng/công pháp (type 15), kể cả cấu hình legacy."""
    reward=dict(reward or {})
    safe=[]
    for x in _reward_items(reward):
        ref=x.get('id_vp',x.get('item',x.get('vp_key')))
        dn=await db.get_dinh_nghia_vat_pham(ref)
        if not dn or int(dn['type'] or 0)==15:
            continue
        it={'item':int(dn['id_vp']),'sl':max(1,int(x.get('so_luong',x.get('sl',1)) or 1))}
        if x.get('do_tinh_khiet_id',x.get('purity_id')) is not None: it['do_tinh_khiet_id']=int(x.get('do_tinh_khiet_id',x.get('purity_id')))
        if x.get('do_tinh_khiet',x.get('tinh_khiet')) is not None: it['do_tinh_khiet']=int(x.get('do_tinh_khiet',x.get('tinh_khiet')))
        safe.append(it)
    # Xóa các khóa số legacy để tránh _reward_items() đọc lại chúng lần hai.
    reward={k:v for k,v in reward.items() if not str(k).isdigit()}
    reward['items']=safe
    return reward

async def checkin_payload(db,user_id):
    today=_today()
    st=await db.get_player(user_id)
    if not st:
        raise ValueError('Người chơi không tồn tại.')
    day=max(1,min(30,int(st['diem_danh_ngay_hien_tai'] or 1)))
    rows=await (await db._conn.execute('SELECT * FROM diem_danh_phan_thuong WHERE active=1 ORDER BY ngay_thu')).fetchall()
    reward_rows=[]
    for r in rows:
        rw=await _checkin_without_skills(db,await _checkin_reward(r))
        shown=await _reward_for_display(db,rw)
        reward_rows.append({'ngay_thu':int(r['ngay_thu']),'thuong':shown,'items':shown.get('items',[]),
                            'do_tinh_khiet_id':int(r['do_tinh_khiet_id'] or 1) if 'do_tinh_khiet_id' in r.keys() else 1,
                            'do_tinh_khiet':int(r['do_tinh_khiet'] or 20) if 'do_tinh_khiet' in r.keys() else 20})
    is_vip=bool('isvip' in st.keys() and int(st['isvip'] or 0)==1)
    last=str(st['diem_danh_lan_cuoi_ngay'] or '')
    return {'day':day,'can_claim':last!=today,'last_claim':last,'isvip':is_vip,'vip_multiplier':2 if is_vip else 1,'rewards':reward_rows}

async def claim_checkin(db,user_id):
    async with player_lock(int(user_id)):
        today=_today(); data=await checkin_payload(db,user_id)
        if not data['can_claim']: raise ValueError('Hôm nay bạn đã điểm danh.')
        day=int(data['day'])
        row=await (await db._conn.execute('SELECT * FROM diem_danh_phan_thuong WHERE ngay_thu=? AND active=1',(day,))).fetchone()
        if not row: raise ValueError('Ngày này chưa cấu hình phần thưởng.')
        reward=await _checkin_without_skills(db,await _checkin_reward(row)); await _validate_items(db,_reward_items(reward))
        p=await db.get_player(user_id); mul=2 if int(p['isvip'] or 0)==1 else 1; now=int(time.time())
        payload=json.dumps(reward,ensure_ascii=False,separators=(',',':'))
        old_items=row['items_json'] if 'items_json' in row.keys() else '[]'
        next_day=1 if day>=30 else day+1
        try:
            await db._conn.execute('''INSERT INTO lich_su_diem_danh(player_id,ngay_calendar,ngay_thu,vip_x2,items_json,thuong_json,claimed_at)
              VALUES(?,?,?,?,?,?,?)''',(user_id,today,day,1 if mul==2 else 0,old_items,payload,now))
            cur=await db._conn.execute(
                'UPDATE nguoi_choi SET diem_danh_ngay_hien_tai=?,diem_danh_lan_cuoi_ngay=?,diem_danh_tong_lan=diem_danh_tong_lan+1,diem_danh_updated_at=? WHERE user_id=? AND diem_danh_lan_cuoi_ngay<>?',
                (next_day,today,now,user_id,today)
            )
            if getattr(cur,'rowcount',1)==0:
                raise ValueError('Hôm nay bạn đã điểm danh.')
            desc=await apply_reward(db,user_id,reward,mul,int(row['do_tinh_khiet_id'] or 1) if 'do_tinh_khiet_id' in row.keys() else 1,int(row['do_tinh_khiet'] or 20) if 'do_tinh_khiet' in row.keys() else 20,commit=False)
            await db._conn.commit()
        except ValueError:
            await db._conn.rollback(); raise
        except Exception:
            await db._conn.rollback(); raise ValueError('Điểm danh thất bại, dữ liệu chưa bị thay đổi.')
        return {'message':f'Điểm danh ngày {day} thành công.'+(' VIP nhận x2 phần thưởng.' if mul==2 else ''),'reward':desc,'next_day':next_day}

async def welfare_payload(db,user_id):
    p=await db.get_player(user_id)
    return {'isvip':bool(int(p['isvip'] or 0)),
            'vip_benefits':{'dungeon_extra':1,'checkin_multiplier':2,'cultivation_exp_percent':30},
            'daily':await daily_payload(db,user_id),'checkin':await checkin_payload(db,user_id)}
