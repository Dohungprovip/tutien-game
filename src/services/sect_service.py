import asyncio
import datetime
import json
import time
import uuid


_SECT_SUBSCRIBERS = {}


def publish_sect_update(sect_id:int,event:str='update',payload=None):
    data={'event':event,'sect_id':int(sect_id),'at':int(time.time())}
    if payload:data.update(payload)
    for q in list(_SECT_SUBSCRIBERS.get(int(sect_id),set())):
        try:q.put_nowait(data)
        except asyncio.QueueFull:
            try:q.get_nowait();q.put_nowait(data)
            except Exception:pass

async def sect_ranking(db,limit=100,q=''):
    limit=max(1,min(200,int(limit))); q=str(q or '').strip(); where=''; params=[]
    if q:
        where='WHERE m.ten LIKE ? COLLATE NOCASE OR o.ten LIKE ? COLLATE NOCASE'
        like=f'%{q}%'; params=[like,like]
    rows=await (await db._conn.execute(f"""SELECT m.id,m.ten,m.cap_tong_mon,m.exp_tong_mon,m.linh_thach_tong_mon,m.chu_nhan_id,m.yeu_cau_duyet,
      COUNT(n.user_id) thanh_vien,
      COALESCE(SUM((cr.realm_order-1)*1000000000 + (n.cultivation_stage-1)*1000000 + n.cultivation_exp),0) tong_tu_vi,
      o.ten tong_chu,pc.ten pham_cap_ten,pc.ma_mau
      FROM mon_phai m LEFT JOIN nguoi_choi n ON n.mon_phai_id=m.id
      LEFT JOIN cultivation_realm cr ON cr.id=n.cultivation_realm_id
      LEFT JOIN nguoi_choi o ON o.user_id=m.chu_nhan_id
      LEFT JOIN tong_mon_cap_cau_hinh cfg ON cfg.cap=m.cap_tong_mon
      LEFT JOIN pham_cap_vat_pham pc ON pc.id=cfg.pham_cap_id
      {where}
      GROUP BY m.id ORDER BY m.cap_tong_mon DESC,m.exp_tong_mon DESC,tong_tu_vi DESC,m.id ASC LIMIT ?""",(*params,limit))).fetchall()
    return [{'id':int(r['id']),'name':r['ten'],'level':int(r['cap_tong_mon'] or 1),'exp':int(r['exp_tong_mon'] or 0),
      'treasury':int(r['linh_thach_tong_mon'] or 0),'members':int(r['thanh_vien'] or 0),'total_cultivation':int(r['tong_tu_vi'] or 0),
      'owner':r['tong_chu'] or str(r['chu_nhan_id']),'grade_name':r['pham_cap_ten'] or 'Phàm cấp','grade_color':r['ma_mau'] or '#b8b8b8','require_approval':bool(int(r['yeu_cau_duyet'] or 0))} for r in rows]

DONATION_AMOUNTS = (100, 1000, 10000)

ROLE_MEMBER = 0
ROLE_ELDER = 1
ROLE_VICE = 2
ROLE_OWNER = 3
ROLE_NAMES = {0: 'Thành viên', 1: 'Trưởng lão', 2: 'Phó tông chủ', 3: 'Tông chủ'}

async def get_sect_role(db, user_id, sect_id=None):
    if sect_id is None:
        p = await db.get_player(user_id)
        if not p or not p['mon_phai_id']:
            return None
        sect_id = int(p['mon_phai_id'])
    mp = await db.get_mon_phai_by_id(int(sect_id))
    if not mp:
        return None
    if int(mp['chu_nhan_id']) == int(user_id):
        return ROLE_OWNER
    row = await (await db._conn.execute('SELECT chuc_vu FROM tong_mon_thanh_vien WHERE mon_phai_id=? AND user_id=?',(int(sect_id),int(user_id)))).fetchone()
    return int(row['chuc_vu'] or 0) if row else ROLE_MEMBER

async def require_sect_role(db, user_id, minimum, message='Bạn không có quyền thực hiện thao tác này.'):
    p = await db.get_player(user_id)
    if not p or not p['mon_phai_id']:
        raise ValueError('Bạn chưa có Tông Môn.')
    role = await get_sect_role(db, user_id, int(p['mon_phai_id']))
    if role is None or int(role) < int(minimum):
        raise ValueError(message)
    return p, int(p['mon_phai_id']), int(role)

async def set_member_role(db, actor_id, target_id, new_role):
    p, sect_id, actor_role = await require_sect_role(db, actor_id, ROLE_VICE, 'Chỉ Tông chủ hoặc Phó tông chủ mới được phong/hạ chức.')
    new_role = int(new_role)
    if new_role not in (ROLE_MEMBER, ROLE_ELDER, ROLE_VICE):
        raise ValueError('Chức vụ không hợp lệ.')
    target = await db.get_player(int(target_id))
    if not target or int(target['mon_phai_id'] or 0) != sect_id:
        raise ValueError('Người này không thuộc Tông Môn.')
    mp = await db.get_mon_phai_by_id(sect_id)
    if int(target_id) == int(mp['chu_nhan_id']):
        raise ValueError('Không thể thay đổi chức vụ của Tông chủ bằng chức năng này.')
    if int(target_id) == int(actor_id):
        raise ValueError('Không thể tự thay đổi chức vụ của chính mình.')
    await db._conn.execute('INSERT OR IGNORE INTO tong_mon_thanh_vien(mon_phai_id,user_id) VALUES(?,?)',(sect_id,int(target_id)))
    await db._conn.execute('UPDATE tong_mon_thanh_vien SET chuc_vu=? WHERE mon_phai_id=? AND user_id=?',(new_role,sect_id,int(target_id)))
    await db._conn.commit()
    return ROLE_NAMES[new_role]

async def transfer_sect_owner(db, actor_id, target_id):
    p = await db.get_player(actor_id)
    if not p or not p['mon_phai_id']:
        raise ValueError('Bạn chưa có Tông Môn.')
    sect_id = int(p['mon_phai_id'])
    mp = await db.get_mon_phai_by_id(sect_id)
    if not mp or int(mp['chu_nhan_id']) != int(actor_id):
        raise ValueError('Chỉ Tông chủ hiện tại mới được truyền ngôi.')
    target = await db.get_player(int(target_id))
    if not target or int(target['mon_phai_id'] or 0) != sect_id:
        raise ValueError('Người nhận ngôi không thuộc Tông Môn.')
    if int(target_id) == int(actor_id):
        raise ValueError('Bạn đang là Tông chủ.')
    await db._conn.execute('BEGIN IMMEDIATE')
    try:
        await db._conn.execute('INSERT OR IGNORE INTO tong_mon_thanh_vien(mon_phai_id,user_id) VALUES(?,?)',(sect_id,int(actor_id)))
        await db._conn.execute('INSERT OR IGNORE INTO tong_mon_thanh_vien(mon_phai_id,user_id) VALUES(?,?)',(sect_id,int(target_id)))
        await db._conn.execute('UPDATE tong_mon_thanh_vien SET chuc_vu=CASE WHEN user_id=? THEN ? WHEN chuc_vu=? THEN ? ELSE chuc_vu END WHERE mon_phai_id=?',(int(target_id),ROLE_OWNER,ROLE_OWNER,ROLE_VICE,sect_id))
        await db._conn.execute('UPDATE mon_phai SET chu_nhan_id=? WHERE id=?',(int(target_id),sect_id))
        await db._conn.commit()
    except Exception:
        await db._conn.rollback(); raise
    return target['ten']

async def expel_sect_member(db, actor_id, target_id):
    p, sect_id, actor_role = await require_sect_role(db, actor_id, ROLE_VICE, 'Chỉ Tông chủ hoặc Phó tông chủ mới được trục xuất thành viên.')
    mp = await db.get_mon_phai_by_id(sect_id)
    if int(target_id) == int(actor_id):
        raise ValueError('Không thể tự trục xuất chính mình.')
    if int(target_id) == int(mp['chu_nhan_id']):
        raise ValueError('Không thể trục xuất Tông chủ.')
    target = await db.get_player(int(target_id))
    if not target or int(target['mon_phai_id'] or 0) != sect_id:
        raise ValueError('Người này không còn thuộc Tông Môn.')
    now = int(time.time())
    await db._conn.execute('BEGIN IMMEDIATE')
    try:
        await db._conn.execute('UPDATE nguoi_choi SET mon_phai_id=NULL,dong_gop=0,roi_tong_mon_luc=? WHERE user_id=?',(now,int(target_id)))
        await db._conn.execute('DELETE FROM tong_mon_thanh_vien WHERE mon_phai_id=? AND user_id=?',(sect_id,int(target_id)))
        await db._conn.execute('DELETE FROM mon_phai_don_xin WHERE user_id=?',(int(target_id),))
        await db._conn.commit()
    except Exception:
        await db._conn.rollback(); raise
    return target['ten']


def _loads(value, default):
    try:
        data = json.loads(value or '')
        return data if isinstance(data, type(default)) else default
    except Exception:
        return default


async def init_sect_v18(db):
    # Mở rộng đúng bảng môn phái hiện có; không tạo hệ tông môn song song.
    cols = {r['name'] for r in await (await db._conn.execute('PRAGMA table_info(mon_phai)')).fetchall()}
    additions = {
        'exp_tong_mon': "INTEGER NOT NULL DEFAULT 0",
        'cap_tong_mon': "INTEGER NOT NULL DEFAULT 1",
        'linh_thach_tong_mon': "INTEGER NOT NULL DEFAULT 0",
        'kho_vat_pham': "TEXT NOT NULL DEFAULT '[]'",
        'tran_phap_het_han': "INTEGER NOT NULL DEFAULT 0",
    }
    for col, decl in additions.items():
        if col not in cols:
            await db._conn.execute(f'ALTER TABLE mon_phai ADD COLUMN {col} {decl}')
    player_cols={r['name'] for r in await (await db._conn.execute('PRAGMA table_info(nguoi_choi)')).fetchall()}
    if 'roi_tong_mon_luc' not in player_cols:
        await db._conn.execute('ALTER TABLE nguoi_choi ADD COLUMN roi_tong_mon_luc INTEGER NOT NULL DEFAULT 0')
    if 'yeu_cau_duyet' not in cols:
        await db._conn.execute('ALTER TABLE mon_phai ADD COLUMN yeu_cau_duyet INTEGER NOT NULL DEFAULT 0')
    await db._conn.execute("INSERT OR IGNORE INTO cau_hinh(key,value) VALUES('tong_mon_roi_cooldown_seconds','86400')")

    await db._conn.executescript('''
    CREATE TABLE IF NOT EXISTS tong_mon_cap_cau_hinh(
      cap INTEGER PRIMARY KEY,
      pham_cap_id INTEGER NOT NULL,
      exp_toi_thieu INTEGER NOT NULL,
      so_thanh_vien_toi_da INTEGER NOT NULL,
      mo_ta TEXT NOT NULL DEFAULT '',
      FOREIGN KEY(pham_cap_id) REFERENCES pham_cap_vat_pham(id)
    );
    CREATE TABLE IF NOT EXISTS tong_mon_tien_te_dong_gop(
      vp_id INTEGER PRIMARY KEY,
      bac INTEGER NOT NULL UNIQUE,
      he_so_phan_thuong INTEGER NOT NULL,
      is_active INTEGER NOT NULL DEFAULT 1,
      FOREIGN KEY(vp_id) REFERENCES vat_pham_dinh_nghia(id_vp)
    );
    CREATE TABLE IF NOT EXISTS tong_mon_thanh_vien(
      mon_phai_id INTEGER NOT NULL,
      user_id INTEGER NOT NULL,
      xu_tong_mon INTEGER NOT NULL DEFAULT 0,
      ngay_dong_gop_cuoi TEXT NOT NULL DEFAULT '',
      tong_exp_dong_gop INTEGER NOT NULL DEFAULT 0,
      tong_linh_thach_tong_mon_dong_gop INTEGER NOT NULL DEFAULT 0,
      tong_xu_nhan INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY(mon_phai_id,user_id),
      FOREIGN KEY(mon_phai_id) REFERENCES mon_phai(id),
      FOREIGN KEY(user_id) REFERENCES nguoi_choi(user_id)
    );
    CREATE TABLE IF NOT EXISTS tong_mon_lich_su_dong_gop(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      mon_phai_id INTEGER NOT NULL,
      user_id INTEGER NOT NULL,
      vp_id INTEGER NOT NULL,
      so_luong INTEGER NOT NULL,
      exp_tong_mon INTEGER NOT NULL,
      linh_thach_tong_mon INTEGER NOT NULL,
      xu_tong_mon INTEGER NOT NULL,
      created_at INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_tm_dong_gop_user_time ON tong_mon_lich_su_dong_gop(user_id,created_at DESC);

    CREATE TABLE IF NOT EXISTS tong_mon_tran_phap_cau_hinh(
      cap_tong_mon INTEGER PRIMARY KEY,
      bonus_exp_percent REAL NOT NULL,
      chi_phi_linh_thach_tong_mon INTEGER NOT NULL DEFAULT 10000,
      thoi_luong_giay INTEGER NOT NULL DEFAULT 1800
    );
    CREATE TABLE IF NOT EXISTS tong_mon_lich_su_tran_phap(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      mon_phai_id INTEGER NOT NULL,
      user_id INTEGER NOT NULL,
      chi_phi INTEGER NOT NULL,
      bonus_percent REAL NOT NULL,
      bat_dau_luc INTEGER NOT NULL,
      het_han_luc INTEGER NOT NULL,
      created_at INTEGER NOT NULL
    );

    CREATE TABLE IF NOT EXISTS tong_mon_bao_cac(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      mon_phai_id INTEGER NOT NULL,
      kho_uid TEXT NOT NULL,
      item_json TEXT NOT NULL,
      so_luong INTEGER NOT NULL,
      gia_xu_tong_mon INTEGER NOT NULL,
      nguoi_dang_id INTEGER NOT NULL,
      is_active INTEGER NOT NULL DEFAULT 1,
      created_at INTEGER NOT NULL,
      FOREIGN KEY(mon_phai_id) REFERENCES mon_phai(id)
    );
    CREATE INDEX IF NOT EXISTS idx_tm_bao_cac_mon ON tong_mon_bao_cac(mon_phai_id,is_active,id DESC);
    ''')

    member_cols={r['name'] for r in await (await db._conn.execute('PRAGMA table_info(tong_mon_thanh_vien)')).fetchall()}
    if 'chuc_vu' not in member_cols:
        await db._conn.execute('ALTER TABLE tong_mon_thanh_vien ADD COLUMN chuc_vu INTEGER NOT NULL DEFAULT 0')

    # 11 cấp tông môn dùng chung phẩm cấp vật phẩm/đan dược làm tên bậc và màu hiển thị.
    member_caps = [5, 10, 15, 20, 25, 30, 36, 42, 50, 60, 80]
    exp_thresholds = [0, 100, 300, 700, 1500, 3000, 6000, 12000, 24000, 48000, 96000]
    formation_bonus = [5, 7, 9, 12, 15, 18, 22, 26, 30, 35, 40]
    for cap in range(1, 12):
        await db._conn.execute('''INSERT OR IGNORE INTO tong_mon_cap_cau_hinh
          (cap,pham_cap_id,exp_toi_thieu,so_thanh_vien_toi_da,mo_ta) VALUES(?,?,?,?,?)''',
          (cap, cap, exp_thresholds[cap-1], member_caps[cap-1], f'Cấp tông môn {cap}; dùng phẩm cấp vật phẩm ID {cap}.'))
        await db._conn.execute('''INSERT OR IGNORE INTO tong_mon_tran_phap_cau_hinh
          (cap_tong_mon,bonus_exp_percent,chi_phi_linh_thach_tong_mon,thoi_luong_giay) VALUES(?,?,10000,1800)''',
          (cap, formation_bonus[cap-1]))

    # Đọc đúng 4 tiền tệ hiện có từ DB, quyết định bậc theo thứ tự của cấu hình hiện tại.
    currencies = await (await db._conn.execute('''SELECT t.vp_id,t.key,t.ten FROM tien_te_cau_hinh t
      JOIN vat_pham_dinh_nghia v ON v.id_vp=t.vp_id
      JOIN type_vp ty ON ty.id_type=v.type AND ty.ten_type='tien_te'
      ORDER BY t.vp_id''')).fetchall()
    for idx, r in enumerate(currencies[:4], start=1):
        await db._conn.execute('''INSERT OR IGNORE INTO tong_mon_tien_te_dong_gop(vp_id,bac,he_so_phan_thuong,is_active)
          VALUES(?,?,?,1)''', (int(r['vp_id']), idx, 10 ** (idx-1)))

    # Dữ liệu cũ kho_linh_thach chính là kho tông môn cũ -> migrate một lần nếu cột mới còn 0.
    await db._conn.execute('''UPDATE mon_phai SET linh_thach_tong_mon=kho_linh_thach
      WHERE linh_thach_tong_mon=0 AND kho_linh_thach>0''')
    # Thành viên cũ được tạo state, không mất dữ liệu cống hiến.
    await db._conn.execute('''INSERT OR IGNORE INTO tong_mon_thanh_vien(mon_phai_id,user_id)
      SELECT mon_phai_id,user_id FROM nguoi_choi WHERE mon_phai_id IS NOT NULL''')
    await db._conn.execute('''UPDATE tong_mon_thanh_vien SET chuc_vu=? WHERE EXISTS(SELECT 1 FROM mon_phai mp WHERE mp.id=tong_mon_thanh_vien.mon_phai_id AND mp.chu_nhan_id=tong_mon_thanh_vien.user_id)''',(ROLE_OWNER,))
    await db._conn.commit()
    await refresh_all_sect_levels(db)


async def refresh_all_sect_levels(db):
    rows = await (await db._conn.execute('SELECT id,exp_tong_mon FROM mon_phai')).fetchall()
    for r in rows:
        await _refresh_level(db, int(r['id']), int(r['exp_tong_mon'] or 0), commit=False)
    await db._conn.commit()


async def _refresh_level(db, sect_id, exp_value=None, commit=True):
    if exp_value is None:
        r = await (await db._conn.execute('SELECT exp_tong_mon FROM mon_phai WHERE id=?',(sect_id,))).fetchone()
        exp_value = int(r['exp_tong_mon'] or 0) if r else 0
    cfg = await (await db._conn.execute('''SELECT * FROM tong_mon_cap_cau_hinh
      WHERE exp_toi_thieu<=? ORDER BY cap DESC LIMIT 1''',(exp_value,))).fetchone()
    cap = int(cfg['cap']) if cfg else 1
    await db._conn.execute('UPDATE mon_phai SET cap_tong_mon=? WHERE id=?',(cap,sect_id))
    if commit: await db._conn.commit()
    return cap


async def _currency_amount(db, user_id, vp_id):
    if int(vp_id) == 900001:
        row = await (await db._conn.execute('SELECT linh_thach FROM nguoi_choi WHERE user_id=?',(user_id,))).fetchone()
        return int(row['linh_thach'] or 0) if row else 0
    inv = await db._get_player_items(user_id, 'nhan_khong_gian')
    return sum(int(x.get('so_luong',1)) for x in inv if int(x.get('id_vp',-1)) == int(vp_id))


async def _debit_currency_no_commit(db, user_id, vp_id, amount):
    amount = int(amount)
    if amount <= 0: return True
    inv = await db._get_player_items(user_id, 'nhan_khong_gian')
    if int(vp_id) == 900001:
        row = await (await db._conn.execute('SELECT linh_thach FROM nguoi_choi WHERE user_id=?',(user_id,))).fetchone()
        have = int(row['linh_thach'] or 0) if row else 0
        if have < amount: return False
        new_amount = have - amount
        inv = db._set_currency_quantity(inv, 900001, new_amount)
        await db._save_json_items(user_id,'nhan_khong_gian',inv,commit=False)
        await db._conn.execute('UPDATE nguoi_choi SET linh_thach=? WHERE user_id=?',(new_amount,user_id))
        return True
    need = amount
    for item in list(inv):
        if int(item.get('id_vp',-1)) != int(vp_id): continue
        q = int(item.get('so_luong',1))
        take = min(q, need); q -= take; need -= take
        if q <= 0: inv.remove(item)
        else: item['so_luong'] = q
        if need <= 0: break
    if need > 0: return False
    await db._save_json_items(user_id,'nhan_khong_gian',inv,commit=False)
    return True


async def donate_currency(db, user_id, vp_id, amount):
    amount = int(amount); vp_id = int(vp_id)
    if amount not in DONATION_AMOUNTS:
        raise ValueError('Mỗi lần chỉ được đóng góp 100, 1.000 hoặc 10.000.')
    p = await db.get_player(user_id)
    if not p or not p['mon_phai_id']: raise ValueError('Bạn chưa có Tông Môn.')
    sect_id = int(p['mon_phai_id'])
    cfg = await (await db._conn.execute('''SELECT d.*,t.ten FROM tong_mon_tien_te_dong_gop d
      JOIN tien_te_cau_hinh t ON t.vp_id=d.vp_id WHERE d.vp_id=? AND d.is_active=1''',(vp_id,))).fetchone()
    if not cfg: raise ValueError('Loại tiền tệ này không được phép đóng góp.')
    today = datetime.date.today().isoformat()
    st = await (await db._conn.execute('SELECT * FROM tong_mon_thanh_vien WHERE mon_phai_id=? AND user_id=?',(sect_id,user_id))).fetchone()
    if st and str(st['ngay_dong_gop_cuoi'] or '') == today:
        raise ValueError('Hôm nay bạn đã đóng góp Tông Môn. Mỗi ngày chỉ được đóng góp 1 lần.')
    if await _currency_amount(db,user_id,vp_id) < amount: raise ValueError(f"Không đủ {cfg['ten']}.")

    mult = int(cfg['he_so_phan_thuong'])
    base = amount // 100
    exp_gain = base * mult
    treasury_gain = amount * mult
    coin_gain = base * mult
    now = int(time.time())
    await db._conn.execute('BEGIN IMMEDIATE')
    try:
        ok = await _debit_currency_no_commit(db,user_id,vp_id,amount)
        if not ok: raise ValueError(f"Không đủ {cfg['ten']}.")
        await db._conn.execute('''UPDATE mon_phai SET exp_tong_mon=exp_tong_mon+?,
          linh_thach_tong_mon=linh_thach_tong_mon+?, kho_linh_thach=kho_linh_thach+? WHERE id=?''',
          (exp_gain,treasury_gain,treasury_gain,sect_id))
        await db._conn.execute('''INSERT INTO tong_mon_thanh_vien(mon_phai_id,user_id,xu_tong_mon,ngay_dong_gop_cuoi,tong_exp_dong_gop,tong_linh_thach_tong_mon_dong_gop,tong_xu_nhan)
          VALUES(?,?,?,?,?,?,?) ON CONFLICT(mon_phai_id,user_id) DO UPDATE SET
          xu_tong_mon=xu_tong_mon+excluded.xu_tong_mon, ngay_dong_gop_cuoi=excluded.ngay_dong_gop_cuoi,
          tong_exp_dong_gop=tong_exp_dong_gop+excluded.tong_exp_dong_gop,
          tong_linh_thach_tong_mon_dong_gop=tong_linh_thach_tong_mon_dong_gop+excluded.tong_linh_thach_tong_mon_dong_gop,
          tong_xu_nhan=tong_xu_nhan+excluded.tong_xu_nhan''',
          (sect_id,user_id,coin_gain,today,exp_gain,treasury_gain,coin_gain))
        await db._conn.execute('UPDATE nguoi_choi SET dong_gop=dong_gop+? WHERE user_id=?',(treasury_gain,user_id))
        await db._conn.execute('''INSERT INTO tong_mon_lich_su_dong_gop(mon_phai_id,user_id,vp_id,so_luong,exp_tong_mon,linh_thach_tong_mon,xu_tong_mon,created_at)
          VALUES(?,?,?,?,?,?,?,?)''',(sect_id,user_id,vp_id,amount,exp_gain,treasury_gain,coin_gain,now))
        await _refresh_level(db,sect_id,commit=False)
        await db._conn.commit()
    except Exception:
        await db._conn.rollback(); raise
    return {'currency':cfg['ten'],'amount':amount,'exp_gain':exp_gain,'treasury_gain':treasury_gain,'coin_gain':coin_gain}


async def ensure_member_capacity(db, sect_id):
    mp = await (await db._conn.execute('SELECT * FROM mon_phai WHERE id=?',(sect_id,))).fetchone()
    if not mp: return False, 0, 0
    cfg = await (await db._conn.execute('SELECT so_thanh_vien_toi_da FROM tong_mon_cap_cau_hinh WHERE cap=?',(int(mp['cap_tong_mon'] or 1),))).fetchone()
    limit = int(cfg['so_thanh_vien_toi_da'] if cfg else 5)
    count = int((await (await db._conn.execute('SELECT COUNT(*) c FROM nguoi_choi WHERE mon_phai_id=?',(sect_id,))).fetchone())['c'])
    return count < limit, count, limit


async def formation_bonus(db, user_id):
    row = await (await db._conn.execute('''SELECT mp.cap_tong_mon,mp.tran_phap_het_han,c.bonus_exp_percent
      FROM nguoi_choi n JOIN mon_phai mp ON mp.id=n.mon_phai_id
      JOIN tong_mon_tran_phap_cau_hinh c ON c.cap_tong_mon=mp.cap_tong_mon
      WHERE n.user_id=?''',(user_id,))).fetchone()
    if not row or int(row['tran_phap_het_han'] or 0) <= int(time.time()): return 0.0
    return max(0.0,float(row['bonus_exp_percent'] or 0))


async def activate_or_extend_formation(db, user_id):
    p, sect_id, role = await require_sect_role(db,user_id,ROLE_VICE,'Chỉ Tông chủ hoặc Phó tông chủ mới được kích hoạt hoặc gia hạn Trận Pháp Tông Môn.')
    now=int(time.time())
    mp=await (await db._conn.execute('SELECT * FROM mon_phai WHERE id=?',(sect_id,))).fetchone()
    cfg=await (await db._conn.execute('SELECT * FROM tong_mon_tran_phap_cau_hinh WHERE cap_tong_mon=?',(int(mp['cap_tong_mon']),))).fetchone()
    if not cfg: raise ValueError('Chưa có cấu hình trận pháp cho cấp Tông Môn này.')
    cost=int(cfg['chi_phi_linh_thach_tong_mon']); duration=int(cfg['thoi_luong_giay']); have=int(mp['linh_thach_tong_mon'] or 0)
    if have < cost: raise ValueError(f'Cần {cost:,} Linh Thạch Tông Môn.')
    base=max(now,int(mp['tran_phap_het_han'] or 0)); end=base+duration
    await db._conn.execute('BEGIN IMMEDIATE')
    try:
        await db._conn.execute('''UPDATE mon_phai SET linh_thach_tong_mon=linh_thach_tong_mon-?,
          kho_linh_thach=MAX(0,kho_linh_thach-?),tran_phap_het_han=? WHERE id=?''',(cost,cost,end,sect_id))
        await db._conn.execute('''INSERT INTO tong_mon_lich_su_tran_phap(mon_phai_id,user_id,chi_phi,bonus_percent,bat_dau_luc,het_han_luc,created_at)
          VALUES(?,?,?,?,?,?,?)''',(sect_id,user_id,cost,float(cfg['bonus_exp_percent']),base,end,now))
        await db._conn.commit()
    except Exception:
        await db._conn.rollback(); raise
    return {'cost':cost,'end':end,'duration':duration,'bonus_percent':float(cfg['bonus_exp_percent'])}


async def contribute_item(db,user_id,vp_key,quantity=1):
    p=await db.get_player(user_id)
    if not p or not p['mon_phai_id']: raise ValueError('Bạn chưa có Tông Môn.')
    quantity=max(1,int(quantity)); sect_id=int(p['mon_phai_id'])
    inv=await db._get_player_items(user_id,'nhan_khong_gian')
    idx=next((i for i,x in enumerate(inv) if str(x.get('vp_key'))==str(vp_key)),None)
    if idx is None: raise ValueError('Vật phẩm không còn trong Nhẫn Không Gian.')
    item=dict(inv[idx]); item_id=int(item.get('id_vp',-1))
    # Không cho nộp tiền tệ vào Bảo Các; tiền tệ dùng cơ chế đóng góp riêng.
    dn=await (await db._conn.execute('''SELECT v.*,ty.ten_type type_key FROM vat_pham_dinh_nghia v JOIN type_vp ty ON ty.id_type=v.type WHERE v.id_vp=?''',(item_id,))).fetchone()
    if not dn: raise ValueError('Không tìm thấy định nghĩa vật phẩm.')
    if dn['type_key']=='tien_te': raise ValueError('Tiền tệ phải đóng góp tại mục Đóng góp Tông Môn.')
    have=int(item.get('so_luong',1)); take=min(quantity,have)
    if take<=0: raise ValueError('Số lượng không hợp lệ.')
    if have==take: inv.pop(idx)
    else: inv[idx]['so_luong']=have-take
    contributed=dict(item); contributed['so_luong']=take; contributed['vp_key']='tm_'+uuid.uuid4().hex
    mp=await (await db._conn.execute('SELECT kho_vat_pham FROM mon_phai WHERE id=?',(sect_id,))).fetchone()
    kho=_loads(mp['kho_vat_pham'],[]); kho_uid='kho_'+uuid.uuid4().hex
    kho.append({'kho_uid':kho_uid,'item':contributed,'nguoi_gop_id':user_id,'created_at':int(time.time())})
    await db._conn.execute('BEGIN IMMEDIATE')
    try:
        await db._save_json_items(user_id,'nhan_khong_gian',inv,commit=False)
        await db._conn.execute('UPDATE mon_phai SET kho_vat_pham=? WHERE id=?',(json.dumps(kho,ensure_ascii=False,separators=(',',':')),sect_id))
        await db._conn.commit()
    except Exception:
        await db._conn.rollback(); raise
    return take, dn['ten']


async def list_treasure_item(db,user_id,kho_uid,quantity,price):
    p=await db.get_player(user_id)
    if not p or not p['mon_phai_id']: raise ValueError('Bạn chưa có Tông Môn.')
    sect_id=int(p['mon_phai_id']); mp=await db.get_mon_phai_by_id(sect_id)
    role=await get_sect_role(db,user_id,sect_id)
    if role is None or int(role)<ROLE_ELDER: raise ValueError('Chỉ Tông chủ, Phó tông chủ hoặc Trưởng lão mới được quản lý vật phẩm trong Tông Môn Bảo Các.')
    quantity=max(1,int(quantity)); price=max(1,int(price))
    kho=_loads(mp['kho_vat_pham'],[]); pos=next((i for i,x in enumerate(kho) if str(x.get('kho_uid'))==str(kho_uid)),None)
    if pos is None: raise ValueError('Vật phẩm không còn trong kho Tông Môn.')
    entry=kho[pos]; item=dict(entry['item']); have=int(item.get('so_luong',1)); take=min(quantity,have)
    listed=dict(item); listed['so_luong']=take
    if take==have:kho.pop(pos)
    else:kho[pos]['item']['so_luong']=have-take
    await db._conn.execute('BEGIN IMMEDIATE')
    try:
        await db._conn.execute('UPDATE mon_phai SET kho_vat_pham=? WHERE id=?',(json.dumps(kho,ensure_ascii=False,separators=(',',':')),sect_id))
        await db._conn.execute('''INSERT INTO tong_mon_bao_cac(mon_phai_id,kho_uid,item_json,so_luong,gia_xu_tong_mon,nguoi_dang_id,is_active,created_at)
          VALUES(?,?,?,?,?,?,1,?)''',(sect_id,str(kho_uid),json.dumps(listed,ensure_ascii=False,separators=(',',':')),take,price,user_id,int(time.time())))
        await db._conn.commit()
    except Exception:
        await db._conn.rollback(); raise
    return take,price


async def buy_treasure(db,user_id,listing_id,quantity=1):
    p=await db.get_player(user_id)
    if not p or not p['mon_phai_id']: raise ValueError('Bạn chưa có Tông Môn.')
    sect_id=int(p['mon_phai_id']); quantity=max(1,int(quantity))
    row=await (await db._conn.execute('SELECT * FROM tong_mon_bao_cac WHERE id=? AND mon_phai_id=? AND is_active=1',(int(listing_id),sect_id))).fetchone()
    if not row: raise ValueError('Vật phẩm không còn bán trong Tông Môn Bảo Các.')
    have=int(row['so_luong']); take=min(quantity,have); unit=int(row['gia_xu_tong_mon']); cost=unit*take
    st=await (await db._conn.execute('SELECT xu_tong_mon FROM tong_mon_thanh_vien WHERE mon_phai_id=? AND user_id=?',(sect_id,user_id))).fetchone()
    coins=int(st['xu_tong_mon'] or 0) if st else 0
    if coins<cost: raise ValueError(f'Cần {cost:,} Xu Tông Môn.')
    item=_loads(row['item_json'],{}); inv=await db._get_player_items(user_id,'nhan_khong_gian')
    add=dict(item); add['vp_key']='vp_'+uuid.uuid4().hex; add['so_luong']=take
    # Stack nếu cùng template/options/phẩm cấp/tinh khiết.
    stacked=False
    sig=lambda x:(int(x.get('id_vp',-1)),json.dumps(x.get('opts',[]),sort_keys=True),int(x.get('pham_cap_id',1)),int(x.get('do_tinh_khiet_id',1)))
    dn=await db.get_dinh_nghia_vat_pham(int(add.get('id_vp',-1)))
    if dn and int(dn['cho_phep_stack'] or 0):
        for x in inv:
            if sig(x)==sig(add): x['so_luong']=int(x.get('so_luong',1))+take; stacked=True; break
    if not stacked: inv.append(add)
    remain=have-take
    await db._conn.execute('BEGIN IMMEDIATE')
    try:
        await db._conn.execute('UPDATE tong_mon_thanh_vien SET xu_tong_mon=xu_tong_mon-? WHERE mon_phai_id=? AND user_id=?',(cost,sect_id,user_id))
        await db._save_json_items(user_id,'nhan_khong_gian',inv,commit=False)
        if remain<=0: await db._conn.execute('UPDATE tong_mon_bao_cac SET so_luong=0,is_active=0 WHERE id=?',(int(listing_id),))
        else: await db._conn.execute('UPDATE tong_mon_bao_cac SET so_luong=? WHERE id=?',(remain,int(listing_id)))
        await db._conn.commit()
    except Exception:
        await db._conn.rollback(); raise
    return take,cost


async def _decorate_item(db,item):
    if not item:return {}
    iid=int(item.get('id_vp',-1))
    dn=await (await db._conn.execute('''SELECT v.id_vp,v.ten,v.key,ty.ten_type,pc.ten pham_cap_ten,pc.ma_mau,
      dtk.ten do_tinh_khiet_ten,dtk.ma_mau do_tinh_khiet_mau FROM vat_pham_dinh_nghia v LEFT JOIN type_vp ty ON ty.id_type=v.type
      LEFT JOIN pham_cap_vat_pham pc ON pc.id=COALESCE(?,v.pham_cap_id)
      LEFT JOIN do_tinh_khiet_vat_pham dtk ON dtk.id=COALESCE(?,v.do_tinh_khiet_id)
      WHERE v.id_vp=?''',(item.get('pham_cap_id'),item.get('do_tinh_khiet_id'),iid))).fetchone()
    out=dict(item)
    if dn: out.update({'ten':dn['ten'],'type_ten':dn['ten_type'],'pham_cap_ten':dn['pham_cap_ten'],'pham_cap_mau':'#d7d7d7','do_tinh_khiet_ten':dn['do_tinh_khiet_ten'],'do_tinh_khiet_mau':dn['do_tinh_khiet_mau']})
    return out


async def sect_payload(db,user_id):
    p=await db.get_player(user_id)
    current=None; members=[]; warehouse=[]; shop=[]; currencies=[]; my_items=[]
    if p and p['mon_phai_id']:
        sect_id=int(p['mon_phai_id']); mp=await db.get_mon_phai_by_id(sect_id); await _refresh_level(db,sect_id)
        mp=await db.get_mon_phai_by_id(sect_id)
        owner=await db.get_player(mp['chu_nhan_id']); rows=await db.top_thanh_vien_mon_phai(sect_id,200)
        lvl=await (await db._conn.execute('''SELECT c.*,pc.ten pham_cap_ten,pc.ma_mau FROM tong_mon_cap_cau_hinh c
          LEFT JOIN pham_cap_vat_pham pc ON pc.id=c.pham_cap_id WHERE c.cap=?''',(int(mp['cap_tong_mon']),))).fetchone()
        nextlvl=await (await db._conn.execute('SELECT * FROM tong_mon_cap_cau_hinh WHERE cap=?',(int(mp['cap_tong_mon'])+1,))).fetchone()
        st=await (await db._conn.execute('SELECT * FROM tong_mon_thanh_vien WHERE mon_phai_id=? AND user_id=?',(sect_id,user_id))).fetchone()
        form=await (await db._conn.execute('SELECT * FROM tong_mon_tran_phap_cau_hinh WHERE cap_tong_mon=?',(int(mp['cap_tong_mon']),))).fetchone()
        count=len(rows)
        my_role=await get_sect_role(db,user_id,sect_id)
        current={'id':sect_id,'name':mp['ten'],'owner_id':int(mp['chu_nhan_id']),'owner':owner['ten'] if owner else str(mp['chu_nhan_id']),
          'is_owner':int(mp['chu_nhan_id'])==int(user_id),'my_user_id':int(user_id),'my_role':int(my_role or 0),'my_role_name':ROLE_NAMES.get(int(my_role or 0),'Thành viên'),
          'can_manage':bool(int(my_role or 0)>=ROLE_VICE),'can_approve':bool(int(my_role or 0)>=ROLE_ELDER),'can_manage_treasure':bool(int(my_role or 0)>=ROLE_ELDER),'can_formation':bool(int(my_role or 0)>=ROLE_VICE),
          'level':int(mp['cap_tong_mon']),'exp':int(mp['exp_tong_mon'] or 0),
          'next_exp':int(nextlvl['exp_toi_thieu']) if nextlvl else None,'member_count':count,'member_limit':int(lvl['so_thanh_vien_toi_da'] if lvl else 5),
          'grade_name':lvl['pham_cap_ten'] if lvl else 'Phàm cấp','grade_color':lvl['ma_mau'] if lvl else '#b8b8b8',
          'treasury':int(mp['linh_thach_tong_mon'] or 0),'my_contribution':int(p['dong_gop'] or 0),'my_coins':int(st['xu_tong_mon'] or 0) if st else 0,
          'donated_today':bool(st and str(st['ngay_dong_gop_cuoi'] or '')==datetime.date.today().isoformat()),
          'require_approval':bool(int(mp['yeu_cau_duyet'] or 0)),
          'formation':{'active':int(mp['tran_phap_het_han'] or 0)>int(time.time()),'end':int(mp['tran_phap_het_han'] or 0),
                       'remaining':max(0,int(mp['tran_phap_het_han'] or 0)-int(time.time())),'bonus_percent':float(form['bonus_exp_percent'] if form else 0),
                       'cost':int(form['chi_phi_linh_thach_tong_mon'] if form else 10000),'duration':int(form['thoi_luong_giay'] if form else 1800)}}
        members=[]
        for r in rows:
            rr=await get_sect_role(db,int(r['user_id']),sect_id)
            _realm=await db.def_fetchone('SELECT name,max_stage FROM cultivation_realm WHERE id=?',(int(r['cultivation_realm_id']),))
            _realm_name=str(_realm['name'] if _realm else 'Không rõ')
            _realm_display=_realm_name if _realm and int(_realm['max_stage'])==1 else f"{_realm_name} Tầng {int(r['cultivation_stage'])}"
            members.append({'user_id':int(r['user_id']),'name':r['ten'],'contribution':int(r['dong_gop'] or 0),'realm':_realm_display,'exp':int(r['cultivation_exp'] or 0),'role':int(rr or 0),'role_name':ROLE_NAMES.get(int(rr or 0),'Thành viên')})
        members.sort(key=lambda x:(-x['role'],-x['contribution'],x['name']))
        for x in _loads(mp['kho_vat_pham'],[]):
            decorated=await _decorate_item(db,x.get('item',{})); warehouse.append({'kho_uid':x.get('kho_uid'),'item':decorated,'created_at':x.get('created_at',0)})
        ls=await (await db._conn.execute('SELECT * FROM tong_mon_bao_cac WHERE mon_phai_id=? AND is_active=1 AND so_luong>0 ORDER BY id DESC',(sect_id,))).fetchall()
        for x in ls:
            item=await _decorate_item(db,_loads(x['item_json'],{})); shop.append({'id':int(x['id']),'item':item,'so_luong':int(x['so_luong']),'price':int(x['gia_xu_tong_mon'])})
        cr=await (await db._conn.execute('''SELECT d.vp_id,d.bac,d.he_so_phan_thuong,t.ten,t.key
          FROM tong_mon_tien_te_dong_gop d JOIN tien_te_cau_hinh t ON t.vp_id=d.vp_id WHERE d.is_active=1 ORDER BY d.bac''')).fetchall()
        for c in cr:
            currencies.append({'vp_id':int(c['vp_id']),'bac':int(c['bac']),'multiplier':int(c['he_so_phan_thuong']),'name':c['ten'],'key':c['key'],'amount':await _currency_amount(db,user_id,int(c['vp_id']))})
        inv=await db._get_player_items(user_id,'nhan_khong_gian')
        for it in inv:
            dn=await (await db._conn.execute('''SELECT ty.ten_type type_key FROM vat_pham_dinh_nghia v JOIN type_vp ty ON ty.id_type=v.type WHERE v.id_vp=?''',(int(it.get('id_vp',-1)),))).fetchone()
            if dn and dn['type_key']!='tien_te': my_items.append(await _decorate_item(db,dict(it)))
    applications=[]
    if current and current.get('can_approve'):
        apps=await (await db._conn.execute('''SELECT d.id,d.user_id,d.created_at,n.ten FROM mon_phai_don_xin d JOIN nguoi_choi n ON n.user_id=d.user_id WHERE d.mon_phai_id=? ORDER BY d.created_at''',(current['id'],))).fetchall()
        applications=[{'id':int(x['id']),'user_id':int(x['user_id']),'name':x['ten'],'created_at':int(x['created_at'])} for x in apps]
    cooldown=max(0,int(await db.get_cau_hinh_float('tong_mon_roi_cooldown_seconds',86400)))
    left=max(0,int(p['roi_tong_mon_luc'] or 0)+cooldown-int(time.time())) if p and not p['mon_phai_id'] else 0
    pending=None
    if p and not p['mon_phai_id']:
        pr=await (await db._conn.execute('''SELECT d.mon_phai_id,d.created_at,m.ten FROM mon_phai_don_xin d JOIN mon_phai m ON m.id=d.mon_phai_id WHERE d.user_id=? ORDER BY d.created_at DESC LIMIT 1''',(user_id,))).fetchone()
        if pr: pending={'sect_id':int(pr['mon_phai_id']),'name':pr['ten'],'created_at':int(pr['created_at'])}
    # V28: bỏ danh sách Tông Môn dài trong trang chính; khám phá/gia nhập qua BXH Tông Môn.
    return {'current':current,'members':members,'warehouse':warehouse,'treasure_shop':shop,'currencies':currencies,
      'my_items':my_items,'applications':applications,'pending_application':pending,'join_cooldown_remaining':left}
