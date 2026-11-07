import asyncio, json, math, time, random
from .cultivation_service import _global_progress_points, _set_global_progress
from .newbie_service import is_protected
from .tu_vong_service import ly_do_cam_chien_dau

_RAID_LOCK = asyncio.Lock()

def _pair(a,b):
    return (a,b) if a < b else (b,a)

async def init_raid(db):
    c=db._conn
    await c.executescript('''
    CREATE TABLE IF NOT EXISTS lich_su_dot_kich_dong_phu(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      nguoi_dot_kich INTEGER NOT NULL,
      nguoi_bi_dot_kich INTEGER NOT NULL,
      ket_qua TEXT NOT NULL,
      exp_chuyen INTEGER NOT NULL DEFAULT 0,
      tien_chuyen_json TEXT NOT NULL DEFAULT '[]',
      canh_gioi_nguoi_dot_kich INTEGER NOT NULL DEFAULT 0,
      canh_gioi_nguoi_bi_dot_kich INTEGER NOT NULL DEFAULT 0,
      created_at INTEGER NOT NULL,
      target_seen INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX IF NOT EXISTS idx_dot_kich_attacker ON lich_su_dot_kich_dong_phu(nguoi_dot_kich,created_at DESC);
    CREATE INDEX IF NOT EXISTS idx_dot_kich_target ON lich_su_dot_kich_dong_phu(nguoi_bi_dot_kich,created_at DESC);
    ''')
    cfg={
      'dot_kich_exp_thang_percent':'0.10',
      'dot_kich_tien_thang_percent':'0.03',
      'dot_kich_chenh_lech_dai_canh_gioi':'2',
      'dot_kich_that_bai_exp_percent':'0.10',
      'dot_kich_rate_that_bai_ngang_hoac_cao_hon':'0.20'
    }
    await c.executemany('INSERT OR IGNORE INTO cau_hinh(key,value) VALUES(?,?)',list(cfg.items()))
    mig=await (await c.execute("SELECT value FROM cau_hinh WHERE key='raid_v71_rate80_limit10'")).fetchone()
    if not mig:
        await c.execute("INSERT OR REPLACE INTO cau_hinh(key,value) VALUES('dot_kich_rate_that_bai_ngang_hoac_cao_hon','0.20')")
        await c.execute("INSERT OR REPLACE INTO cau_hinh(key,value) VALUES('dot_kich_so_lan_moi_ngay','10')")
        await c.execute("INSERT OR REPLACE INTO cau_hinh(key,value) VALUES('raid_v71_rate80_limit10','1')")
    # V103: khiên bảo hộ sau mỗi N lần bị đột kích.
    await c.execute('''CREATE TABLE IF NOT EXISTS dot_kich_khien(
      user_id INTEGER PRIMARY KEY,
      het_han INTEGER NOT NULL DEFAULT 0,
      tinh_tu INTEGER NOT NULL DEFAULT 0
    )''')
    await c.executemany('INSERT OR IGNORE INTO cau_hinh(key,value) VALUES(?,?)',[
      ('dot_kich_khien_moi_n_lan','5'),
      ('dot_kich_khien_thoi_gian_giay','7200'),
    ])
    cols=[x['name'] for x in await (await c.execute('PRAGMA table_info(lich_su_dot_kich_dong_phu)')).fetchall()]
    if 'target_seen' not in cols:
        await c.execute('ALTER TABLE lich_su_dot_kich_dong_phu ADD COLUMN target_seen INTEGER NOT NULL DEFAULT 0')
    await c.commit()

async def _realm_display(db,row):
    r=await db.def_fetchone('SELECT name,realm_order FROM cultivation_realm WHERE id=?',(int(row['cultivation_realm_id'] or 1),))
    so={1:'Nhất',2:'Nhị',3:'Tam',4:'Tứ',5:'Ngũ',6:'Lục',7:'Thất',8:'Bát',9:'Cửu'}
    name=(r['name'] if r else 'Không rõ')
    if 'Cảnh' not in name: name += ' Cảnh'
    return f"{name} {so.get(int(row['cultivation_stage'] or 1),str(row['cultivation_stage']))} tầng"

async def _retreat_is_actively_raidable(db,row,now=None):
    now=int(time.time()) if now is None else int(now)
    if not int(row['is_retreating'] or 0): return False
    start=int(row['retreat_start_time'] or 0); end=int(row['retreat_end_time'] or 0)
    minm=int(await db.get_cau_hinh_float('retreat_min_minutes',240))
    maxm=int(await db.get_cau_hinh_float('retreat_max_minutes_v11',480))
    duration=end-start
    # Chỉ coi là đang Bế Quan để đột kích khi phiên có thời gian hợp lệ và hiện tại thực sự nằm trong phiên.
    # Điều này loại bỏ bản ghi stale/legacy kéo dài bất thường khỏi danh sách đột kích.
    return start>0 and start<=now<end and minm*60<=duration<=maxm*60

# Nguyên Tinh là tiền nạp: không bị cướp khi đột kích (V103).
RAID_PROTECTED_CURRENCIES={900004}

async def raid_shield_status(db,user_id:int,now=None):
    now=int(time.time()) if now is None else int(now)
    row=await (await db._conn.execute('SELECT het_han,tinh_tu FROM dot_kich_khien WHERE user_id=?',(int(user_id),))).fetchone()
    het_han=int(row['het_han'] or 0) if row else 0
    tinh_tu=int(row['tinh_tu'] or 0) if row else 0
    every=max(1,int(await db.get_cau_hinh_float('dot_kich_khien_moi_n_lan',5)))
    n=await (await db._conn.execute('SELECT COUNT(*) n FROM lich_su_dot_kich_dong_phu WHERE nguoi_bi_dot_kich=? AND created_at>=?',(int(user_id),tinh_tu))).fetchone()
    count=int(n['n'] or 0) if n else 0
    return {'active':het_han>now,'het_han':het_han,'remaining':max(0,het_han-now),'count':count,'every':every}

async def _after_raided_maybe_shield(db,target_id:int,now:int):
    """Gọi trong transaction, sau khi đã ghi lịch sử lần đột kích hiện tại."""
    st=await raid_shield_status(db,target_id,now)
    if st['count']<st['every']:
        return 0
    dur=max(60,int(await db.get_cau_hinh_float('dot_kich_khien_thoi_gian_giay',7200)))
    until=now+dur
    # Đếm lại từ khi khiên hết hạn.
    await db._conn.execute('''INSERT INTO dot_kich_khien(user_id,het_han,tinh_tu) VALUES(?,?,?)
      ON CONFLICT(user_id) DO UPDATE SET het_han=excluded.het_han,tinh_tu=excluded.tinh_tu''',(int(target_id),until,until))
    return until

async def random_retreaters(db,viewer_id,limit=10):
    now=int(time.time())
    rows=await (await db._conn.execute('''SELECT user_id,ten,gioi_tinh,cultivation_realm_id,cultivation_stage,cultivation_exp,is_retreating,retreat_start_time,retreat_end_time
      FROM nguoi_choi WHERE user_id<>? AND is_retreating=1 AND retreat_start_time<=? AND retreat_end_time>? ORDER BY RANDOM() LIMIT 50''',(viewer_id,now,now))).fetchall()
    out=[]
    for p in rows:
        if not await _retreat_is_actively_raidable(db,p,now):
            continue
        if (await raid_shield_status(db,int(p['user_id']),now))['active']:
            continue
        if await is_protected(db,int(p['user_id'])):
            continue
        rr=await db.def_fetchone('SELECT realm_order FROM cultivation_realm WHERE id=?',(int(p['cultivation_realm_id'] or 1),))
        out.append({'user_id':int(p['user_id']),'ten':p['ten'],'gioi_tinh':int(p['gioi_tinh'] or 0),
                    'tu_vi':await _realm_display(db,p),'realm_order':int(rr['realm_order'] if rr else 1),
                    'retreat_remaining':max(0,int(p['retreat_end_time'] or 0)-now)})
        if len(out)>=max(1,min(10,int(limit))): break
    return out


def _currency_qty(inv,vp_id):
    return sum(max(0,int(x.get('so_luong',0))) for x in inv if isinstance(x,dict) and int(x.get('id_vp',-1))==int(vp_id))

def _vn_day_start(now:int)->int:
    return ((int(now)+7*3600)//86400)*86400-7*3600

async def raid_daily_status(db,user_id:int,now=None):
    now=int(time.time()) if now is None else int(now); start=_vn_day_start(now)
    limit=max(1,int(await db.get_cau_hinh_float('dot_kich_so_lan_moi_ngay',10)))
    row=await (await db._conn.execute('SELECT COUNT(*) n FROM lich_su_dot_kich_dong_phu WHERE nguoi_dot_kich=? AND created_at>=?',(int(user_id),start))).fetchone()
    used=int(row['n'] or 0) if row else 0
    return {'used':used,'limit':limit,'remaining':max(0,limit-used),'day_start':start}

async def raid_retreat(db,attacker_id,target_id):
    if int(attacker_id)==int(target_id): return {'ok':False,'message':'Không thể đột kích động phủ của chính mình.'}
    async with _RAID_LOCK:
        c=db._conn
        await c.execute('BEGIN IMMEDIATE')
        try:
            a=await (await c.execute('SELECT * FROM nguoi_choi WHERE user_id=?',(attacker_id,))).fetchone()
            t=await (await c.execute('SELECT * FROM nguoi_choi WHERE user_id=?',(target_id,))).fetchone()
            if not a or not t: raise ValueError('Không tìm thấy người chơi.')
            now=int(time.time())
            daily=await raid_daily_status(db,attacker_id,now)
            if int(daily['remaining'])<=0: raise ValueError(f"Hôm nay bạn đã dùng hết {daily['limit']} lượt Đột Kích Động Phủ.")
            if int(a['is_retreating'] or 0): raise ValueError('Đang Bế Quan, không thể đi đột kích.')
            cam=await ly_do_cam_chien_dau(db,int(attacker_id))
            if cam: raise ValueError(cam)
            battle=await (await c.execute('SELECT 1 FROM chien_dau_state WHERE user_id=?',(attacker_id,))).fetchone()
            if battle: raise ValueError('Đang chiến đấu, không thể đi đột kích.')
            if not await _retreat_is_actively_raidable(db,t,now):
                raise ValueError('Đối phương hiện không còn trong một phiên Bế Quan hợp lệ để đột kích.')
            shield=await raid_shield_status(db,int(target_id),now)
            if shield['active']:
                raise ValueError(f"Động phủ đối phương đang có khiên bảo hộ, còn {max(1,shield['remaining']//60)} phút.")
            if await is_protected(db,t):
                raise ValueError('Đối phương đang được Bảo hộ tân thủ, Động Phủ không thể bị đột kích.')

            ar=await (await c.execute('SELECT realm_order FROM cultivation_realm WHERE id=?',(int(a['cultivation_realm_id'] or 1),))).fetchone()
            tr=await (await c.execute('SELECT realm_order FROM cultivation_realm WHERE id=?',(int(t['cultivation_realm_id'] or 1),))).fetchone()
            ao=int(ar['realm_order'] if ar else 1); to=int(tr['realm_order'] if tr else 1)
            max_diff=int(await db.get_cau_hinh_float('dot_kich_chenh_lech_dai_canh_gioi',2))
            # Cao hơn quá 2 đại cảnh giới: thất bại chắc chắn.
            # Cùng hoặc cao hơn (nhưng vẫn trong giới hạn): 20% thất bại, 80% thành công.
            fail_rate=float(await db.get_cau_hinh_float('dot_kich_rate_that_bai_ngang_hoac_cao_hon',0.20))
            if to > ao + max_diff:
                win=False; fail_reason='vuot_gioi_han'
            elif to >= ao:
                luck=await db.get_may_man_hieu_luc(attacker_id); win_rate=min(1.0,max(0.0,1.0-fail_rate)+luck*0.00001); win=random.random()<win_rate; fail_reason='rate_roll' if not win else ''
            else:
                win=True; fail_reason=''
            money=[]
            if win:
                pct=float(await db.get_cau_hinh_float('dot_kich_exp_thang_percent',0.10))

                # Khi đột kích thắng chỉ cướp % EXP của tầng hiện tại,
                # không còn lấy % tổng tiến độ tu vi toàn nhân vật.
                target_current_exp=max(0,int(t['cultivation_exp'] or 0))
                raw_amount=max(0,int(math.floor(target_current_exp*pct)))

                # Giới hạn EXP người đột kích ở required_exp của tầng hiện tại.
                attacker_stage=await (await c.execute(
                    '''SELECT required_exp
                       FROM cultivation_stage
                       WHERE realm_id=? AND stage=?''',
                    (int(a['cultivation_realm_id'] or 1),int(a['cultivation_stage'] or 1))
                )).fetchone()

                attacker_current_exp=max(0,int(a['cultivation_exp'] or 0))
                attacker_cap=max(
                    attacker_current_exp,
                    int(attacker_stage['required_exp'] or attacker_current_exp)
                ) if attacker_stage else attacker_current_exp+raw_amount

                can_receive=max(0,attacker_cap-attacker_current_exp)
                actual=min(raw_amount,target_current_exp,can_receive)

                if actual>0:
                    await c.execute(
                        'UPDATE nguoi_choi SET cultivation_exp=MAX(0,cultivation_exp-?) WHERE user_id=?',
                        (actual,target_id)
                    )
                    await c.execute(
                        'UPDATE nguoi_choi SET cultivation_exp=MIN(?,cultivation_exp+?) WHERE user_id=?',
                        (attacker_cap,actual,attacker_id)
                    )

                amount=actual

                currows=await (await c.execute("SELECT v.id_vp,v.ten,v.key FROM vat_pham_dinh_nghia v JOIN type_vp tp ON tp.id_type=v.type WHERE tp.ten_type='tien_te' ORDER BY v.id_vp")).fetchall()
                ainv=db._json_list(a['nhan_khong_gian']); tinv=db._json_list(t['nhan_khong_gian'])
                # V102: cột linh_thach là nguồn chuẩn. Đồng bộ bản sao trong túi trước khi tính,
                # tránh lấy số Linh Thạch cũ trong túi rồi ghi đè ngược vào cột (nhân bản tiền).
                ainv=db._set_currency_quantity(ainv,900001,max(0,int(a['linh_thach'] or 0)))
                tinv=db._set_currency_quantity(tinv,900001,max(0,int(t['linh_thach'] or 0)))
                mpct=float(await db.get_cau_hinh_float('dot_kich_tien_thang_percent',0.03))
                for cr in currows:
                    vid=int(cr['id_vp'])
                    if vid in RAID_PROTECTED_CURRENCIES: continue
                    tq=_currency_qty(tinv,vid); take=max(0,min(tq,int(math.floor(tq*mpct))))
                    if take<=0: continue
                    aq=_currency_qty(ainv,vid)
                    tinv=db._set_currency_quantity(tinv,vid,tq-take)
                    ainv=db._set_currency_quantity(ainv,vid,aq+take)
                    money.append({'vp_id':vid,'ten':cr['ten'],'so_luong':take})
                await c.execute('UPDATE nguoi_choi SET nhan_khong_gian=?,inventory_version=COALESCE(inventory_version,0)+1 WHERE user_id=?',(json.dumps(ainv,ensure_ascii=False,separators=(',',':')),attacker_id))
                await c.execute('UPDATE nguoi_choi SET nhan_khong_gian=?,inventory_version=COALESCE(inventory_version,0)+1 WHERE user_id=?',(json.dumps(tinv,ensure_ascii=False,separators=(',',':')),target_id))
                # Mirror cũ của Linh Thạch nếu còn tồn tại.
                if any(int(x['vp_id'])==900001 for x in money):
                    await c.execute('UPDATE nguoi_choi SET linh_thach=? WHERE user_id=?',(_currency_qty(ainv,900001),attacker_id))
                    await c.execute('UPDATE nguoi_choi SET linh_thach=? WHERE user_id=?',(_currency_qty(tinv,900001),target_id))
                result='thang'
                msg=f'Đột kích thành công! Nhận {amount:,} EXP tu tiên'
                if money: msg+=' và '+', '.join(f"{x['so_luong']:,} {x['ten']}" for x in money)
                msg+='.'
            else:
                pct=float(await db.get_cau_hinh_float('dot_kich_that_bai_exp_percent',0.10))
                current_stage_exp=max(0,int(a['cultivation_exp'] or 0))
                actual=max(0,int(math.floor(current_stage_exp*pct)))

                if actual>0:
                    await c.execute(
                        'UPDATE nguoi_choi SET cultivation_exp=MAX(0,cultivation_exp-?) WHERE user_id=?',
                        (actual,attacker_id)
                    )
                    target_total=await _global_progress_points(db,t)
                    await _set_global_progress(db,target_id,target_total+actual)

                amount=actual; result='thua'
                msg=(f'Đột kích thất bại. Bạn mất {actual:,} EXP Tu Vi của tầng cảnh giới hiện tại, đối phương nhận lượng tương ứng.' if fail_reason=='rate_roll' else f'Đột kích thất bại vì đối phương vượt quá giới hạn {max_diff} đại cảnh giới. Bạn mất {actual:,} EXP Tu Vi của tầng cảnh giới hiện tại, đối phương nhận lượng tương ứng.')

            # Mọi lần đột kích hợp lệ vào người đang Bế Quan đều trở thành Kẻ Thù của nhau.
            x,y=_pair(int(attacker_id),int(target_id))
            await c.execute('INSERT OR REPLACE INTO quan_he_nguoi_choi(user_id_1,user_id_2,loai_quan_he,created_at) VALUES(?,?,2,?)',(x,y,now))
            await c.execute('UPDATE nguoi_choi SET quan_he=2 WHERE user_id IN (?,?)',(attacker_id,target_id))
            await c.execute('''INSERT INTO lich_su_dot_kich_dong_phu(nguoi_dot_kich,nguoi_bi_dot_kich,ket_qua,exp_chuyen,tien_chuyen_json,canh_gioi_nguoi_dot_kich,canh_gioi_nguoi_bi_dot_kich,created_at)
                VALUES(?,?,?,?,?,?,?,?)''',(attacker_id,target_id,result,amount,json.dumps(money,ensure_ascii=False),ao,to,now))
            shield_until=await _after_raided_maybe_shield(db,int(target_id),now)
            if shield_until:
                msg+=' Động phủ đối phương đã kích hoạt khiên bảo hộ.'
            await c.commit()
            after_daily=await raid_daily_status(db,attacker_id,now)
            return {'ok':True,'ket_qua':result,'exp_chuyen':amount,'tien_chuyen':money,'message':msg,'enemy_added':True,'daily':after_daily}
        except Exception as e:
            await c.rollback()
            return {'ok':False,'message':str(e)}


async def raid_history(db,user_id,limit=80):
    rows=await (await db._conn.execute("""SELECT h.*,a.ten AS ten_dot_kich,t.ten AS ten_bi_dot_kich
      FROM lich_su_dot_kich_dong_phu h
      JOIN nguoi_choi a ON a.user_id=h.nguoi_dot_kich
      JOIN nguoi_choi t ON t.user_id=h.nguoi_bi_dot_kich
      WHERE h.nguoi_dot_kich=? OR h.nguoi_bi_dot_kich=? ORDER BY h.id DESC LIMIT ?""",(user_id,user_id,limit))).fetchall()
    out=[]
    for r in rows:
        d=dict(r); d['vai_tro']='dot_kich' if int(r['nguoi_dot_kich'])==int(user_id) else 'bi_dot_kich'
        try:d['tien_chuyen']=json.loads(r['tien_chuyen_json'] or '[]')
        except:d['tien_chuyen']=[]
        out.append(d)
    return out

async def raid_notifications(db,user_id):
    rows=await (await db._conn.execute("""SELECT h.*,a.ten AS ten_dot_kich FROM lich_su_dot_kich_dong_phu h
      JOIN nguoi_choi a ON a.user_id=h.nguoi_dot_kich
      WHERE h.nguoi_bi_dot_kich=? AND COALESCE(h.target_seen,0)=0 ORDER BY h.id""",(user_id,))).fetchall()
    out=[]
    ids=[]
    for r in rows:
        ids.append(int(r['id']))
        try:money=json.loads(r['tien_chuyen_json'] or '[]')
        except:money=[]
        if r['ket_qua']=='thang':
            loss=[]
            if int(r['exp_chuyen'] or 0)>0: loss.append(f"{int(r['exp_chuyen']):,} EXP tu tiên")
            loss += [f"{int(x.get('so_luong',0)):,} {x.get('ten','tiền tệ')}" for x in money if int(x.get('so_luong',0))>0]
            msg=f"Động phủ của bạn đã bị {r['ten_dot_kich']} đột kích" + (" và mất "+', '.join(loss) if loss else '.')
        else:
            msg=f"{r['ten_dot_kich']} đã đột kích động phủ của bạn nhưng thất bại. Bạn nhận {int(r['exp_chuyen'] or 0):,} EXP tu tiên."
        out.append({'id':int(r['id']),'message':msg,'created_at':int(r['created_at'])})
    if out:
        st=await raid_shield_status(db,user_id)
        if st['active']:
            out[-1]['message']+=f" Động phủ đã kích hoạt khiên bảo hộ, không thể bị đột kích thêm trong {max(1,st['remaining']//60)} phút."
    if ids:
        q=','.join('?'*len(ids)); await db._conn.execute(f'UPDATE lich_su_dot_kich_dong_phu SET target_seen=1 WHERE id IN ({q})',ids); await db._conn.commit()
    return out
