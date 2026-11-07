import datetime
import json
import math
import random
import re
import time
import uuid
from collections import defaultdict

from src.core.player_locks import inventory_lock

VN_TZ = datetime.timezone(datetime.timedelta(hours=7))
SHOP_RESET_HOUR = 22
SPECIAL_MINERAL_ID = 910001
SPECIAL_HERB_ID = 910002
MAX_SHOP_GRADE = 11  # Shop có thể bán tới Đế cấp; cảnh giới người chơi vẫn khóa quyền mua.
MAX_BLUEPRINT_DROP_GRADE = 8  # Quái vẫn chỉ rơi bản vẽ tối đa Phản Hư.
SHOP_ITEM_COUNT = 10
ENHANCE_STONE_ID = 110
ENHANCE_STONE_SHOP_PRICE = 1000
ENHANCE_STONE_SHOP_STOCK = 1_000_000
DONG_PHU_TAB_IDS = {117,118,119,120}
# V59: công pháp hệ Vô dành riêng cho chuỗi nhiệm vụ Tàng Kinh Các.
TUTORIAL_BOOK_ID = 60902
TUTORIAL_BOOK_SKILL_KEY = 'vo_tuong_kiem_quyet_nhap_mon'
TUTORIAL_BOOK_TAB_ID = 101
TUTORIAL_BOOK_SHOP_ID = 99060902
CURRENCY_VALUES = {900001: 1, 900002: 10, 900003: 100}
REALM_MAX_GRADE = {1:1, 2:2, 3:3, 4:4, 5:4, 6:4, 7:6, 8:6, 9:7, 10:8, 11:9, 12:10, 13:11, 14:11, 15:11}

# 100 cấp nghề nội bộ được gom thành 11 phẩm cấp hiển thị.
PROFESSION_TIERS = [
    (1, 9, 'Phàm cấp'), (10, 18, 'Địa cấp'), (19, 27, 'Thiên cấp'),
    (28, 36, 'Huyền cấp'), (37, 45, 'Linh cấp'), (46, 54, 'Thánh cấp'),
    (55, 63, 'Thánh Vương cấp'), (64, 72, 'Phản Hư cấp'), (73, 81, 'Hư Vương cấp'),
    (82, 90, 'Đạo Nguyên cấp'), (91, 100, 'Đế cấp'),
]
SHOP_STOCK_TEN_TYPES = {9, 13, 14, 15, 17}  # thảo dược, khoáng vật, đan phương, công pháp, bản vẽ

PURITY = {
    1: {"key": "ha", "name": "Hạ phẩm", "color": "#f4f4f4", "min": 1, "max": 39},
    2: {"key": "trung", "name": "Trung phẩm", "color": "#4da3ff", "min": 40, "max": 69},
    3: {"key": "thuong", "name": "Thượng phẩm", "color": "#b56cff", "min": 70, "max": 100},
    4: {"key": "cuc", "name": "Cực phẩm", "color": "#ff9f43", "min": 101, "max": 120},
}
# Giữ đúng trọng số người dùng đưa ra. random.choices tự chuẩn hóa khi tổng != 100.
SHOP_PURITY_WEIGHTS = [90.0, 5.0, 0.999, 0.001]
RESOURCE_PURITY_WEIGHTS = [60.0, 30.0, 9.0, 1.0]

RESOURCE_MAPS = {
    1: ("Hắc Phong Sơn · Linh Thảo Cốc", "Hắc Phong Sơn · Huyền Thiết Khoáng Động"),
    2: ("Dược Vương Cốc · Bách Thảo Viên", "Trung Đô · Địa Mạch Khoáng Trường"),
    3: ("Thiên Tiêu Tông · Thiên Dược Viên", "Phù Vân Thành · Tinh Thiết Mạch"),
    4: ("Cửu Thiên Thánh Địa · Huyền Linh Dược Cốc", "Toái Tinh Thành · Huyền Tinh Khoáng Mạch"),
    5: ("Vạn Thú Sơn Mạch · Vạn Linh Dược Lâm", "Ma Khí Hoang Nguyên · Linh Khoáng Địa Mạch"),
    6: ("Thông Huyền Đại Lục · Thánh Dược Bí Viên", "Hằng La Tinh Vực · Thánh Tinh Khoáng Vực"),
    7: ("Lăng Tiêu Tông · Dược Linh Phong", "Tinh Đế Sơn · Vương Tinh Địa Mạch"),
    8: ("U Ám Tinh · Hư Linh Dược Uyên", "Tử Tinh Thành · Phản Hư Khoáng Vực"),
    9: ("Tinh Giới · Hư Vương Dược Thiên", "Hư Không Hành Lang · Hư Vương Tinh Mạch"),
    10: ("Nam Vực · Đạo Nguyên Dược Sơn", "Toái Tinh Hải · Đạo Nguyên Khoáng Vực"),
    11: ("Lăng Tiêu Cung · Đế Linh Dược Viên", "Vô Tận Tinh Không · Đế Tinh Khoáng Hải"),
}


def _j(v, default=None):
    if default is None:
        default = []
    if isinstance(v, (list, dict)):
        return v
    try:
        return json.loads(v or json.dumps(default))
    except Exception:
        return default


async def _cols(db, table):
    rows = await (await db._conn.execute(f"PRAGMA table_info({table})")).fetchall()
    return {str(r["name"]) for r in rows}


def purity_id_from_percent(value: int) -> int:
    v = max(1, min(120, int(value)))
    if v <= 39:
        return 1
    if v <= 69:
        return 2
    if v <= 100:
        return 3
    return 4


def representative_purity(purity_id: int) -> int:
    return {1: 20, 2: 55, 3: 85, 4: 110}.get(int(purity_id), 20)


def roll_purity(weights=None):
    weights = weights or SHOP_PURITY_WEIGHTS
    pid = int(random.choices([1, 2, 3, 4], weights=weights, k=1)[0])
    cfg = PURITY[pid]
    return pid, random.randint(cfg["min"], cfg["max"])


def shop_cycle_info(now=None):
    now = now or datetime.datetime.now(VN_TZ)
    reset_today = now.replace(hour=SHOP_RESET_HOUR, minute=0, second=0, microsecond=0)
    if now >= reset_today:
        cycle_start = reset_today
        next_reset = reset_today + datetime.timedelta(days=1)
    else:
        cycle_start = reset_today - datetime.timedelta(days=1)
        next_reset = reset_today
    return cycle_start.strftime("%Y-%m-%d"), int(next_reset.timestamp())


def max_grade_for_realm_order(realm_order: int) -> int:
    r=max(1,int(realm_order or 1))
    return int(REALM_MAX_GRADE.get(r, 11 if r>13 else 1))


def required_realm_order_for_grade(grade: int) -> int:
    g=max(1,min(11,int(grade or 1)))
    for realm_order in range(1,16):
        if max_grade_for_realm_order(realm_order) >= g:
            return realm_order
    return 14

def profession_rank_name(cap: int, kind: str) -> str:
    cap=max(1,min(100,int(cap or 1)))
    tier='Đế cấp'
    for lo,hi,name in PROFESSION_TIERS:
        if lo <= cap <= hi:
            tier=name
            break
    role='Đan Sư' if str(kind)=='luyen_dan' else 'Luyện Khí Sư'
    return f'{tier} {role}'


def _strip_serial_suffix(name: str) -> str:
    return re.sub(r"\s+\d{1,4}$", "", str(name or "")).strip()


def _currency_total(inv, linh_thach: int=0):
    # Linh Thạch tồn tại cả ở cột legacy và item mirror: dùng giá trị lớn hơn để không cộng đôi.
    lt_item=0; total_other=0
    for x in inv:
        try:
            iid=int(x.get('id_vp',-1)); qty=max(0,int(x.get('so_luong',1)))
            if iid==900001: lt_item += qty
            elif iid in CURRENCY_VALUES: total_other += qty * CURRENCY_VALUES[iid]
        except Exception:
            pass
    return max(max(0,int(linh_thach or 0)),lt_item) + total_other


def _spend_currency_without_auto_upgrade(inv, linh_thach: int, cost: int):
    """Trừ tiền nhưng không tự gom Linh Thạch thành các mệnh giá cao hơn.

    - 900001 (Linh Thạch thường) được ưu tiên sử dụng trước.
    - 900002/900003/900004 giữ nguyên số lượng nếu chưa cần dùng.
    - Nếu phải dùng một đồng mệnh giá cao hơn, phần tiền thừa được trả về 900001.
    - Cột legacy nguoi_choi.linh_thach luôn đồng bộ với số 900001 sau giao dịch.
    """
    cost=max(0,int(cost or 0))
    legacy_lt=max(0,int(linh_thach or 0))

    # Gom số lượng từng loại tiền hiện có nhưng không quy đổi chúng sang mệnh giá khác.
    qty_by_id={iid:0 for iid in CURRENCY_VALUES}
    non_currency=[]
    for raw in inv:
        try:
            iid=int(raw.get('id_vp',-1))
        except Exception:
            non_currency.append(raw)
            continue
        if iid in CURRENCY_VALUES:
            try:
                qty_by_id[iid]+=max(0,int(raw.get('so_luong',1)))
            except Exception:
                pass
        else:
            non_currency.append(raw)

    # 900001 tồn tại cả ở cột legacy và item mirror; lấy số lớn hơn để tránh mất dữ liệu.
    qty_by_id[900001]=max(qty_by_id.get(900001,0),legacy_lt)

    total=sum(int(qty_by_id[iid])*int(CURRENCY_VALUES[iid]) for iid in CURRENCY_VALUES)
    if total<cost:
        raise ValueError('Không đủ tiền.')

    remain=cost

    # Ưu tiên tiêu Linh Thạch thường trước.
    use=min(qty_by_id[900001],remain)
    qty_by_id[900001]-=use
    remain-=use

    # Chỉ khi còn thiếu mới đụng tới các mệnh giá cao hơn.
    # Dùng từ mệnh giá thấp lên cao để hạn chế phá tiền lớn không cần thiết.
    for iid in (900002,900003):
        if remain<=0:
            break
        value=int(CURRENCY_VALUES[iid])
        qty=qty_by_id[iid]
        if qty<=0:
            continue

        # Số đồng cần dùng để phủ phần còn thiếu.
        need=(remain + value - 1)//value
        used=min(qty,need)
        if used<=0:
            continue

        qty_by_id[iid]-=used
        paid=used*value
        remain-=paid

        # Nếu trả dư thì hoàn phần dư thành Linh Thạch thường, tuyệt đối không tự nâng cấp.
        if remain<0:
            qty_by_id[900001]+=-remain
            remain=0

    if remain>0:
        raise ValueError('Không đủ tiền.')

    work=list(non_currency)
    for iid in (900001,900002,900003):
        qty=int(qty_by_id.get(iid,0))
        if qty>0:
            work.append({'vp_key':'vp_'+uuid.uuid4().hex,'id_vp':iid,'so_luong':qty,'opts':[]})

    new_lt=int(qty_by_id.get(900001,0))
    return work,new_lt,dict(qty_by_id)


async def init_city_system(db):
    c = db._conn
    await c.executescript('''
    CREATE TABLE IF NOT EXISTS shop_thanh_stock(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      cycle_key TEXT NOT NULL,
      thanh_id INTEGER NOT NULL,
      tab_id INTEGER NOT NULL,
      temp_id INTEGER NOT NULL,
      pham_cap_id INTEGER NOT NULL,
      do_tinh_khiet_id INTEGER NOT NULL,
      do_tinh_khiet INTEGER NOT NULL,
      cost INTEGER NOT NULL,
      vp_mua INTEGER NOT NULL DEFAULT 900001,
      so_luong_con INTEGER NOT NULL DEFAULT 1,
      created_at INTEGER NOT NULL,
      random_opts_json TEXT NOT NULL DEFAULT '[]'
    );
    CREATE INDEX IF NOT EXISTS idx_shop_thanh_stock_cycle ON shop_thanh_stock(cycle_key,thanh_id,tab_id);

    CREATE TABLE IF NOT EXISTS nghe_nghiep_tu_vi(
      user_id INTEGER NOT NULL,
      loai TEXT NOT NULL,
      cap INTEGER NOT NULL DEFAULT 1,
      exp INTEGER NOT NULL DEFAULT 0,
      busy_until INTEGER NOT NULL DEFAULT 0,
      tong_lan INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY(user_id,loai)
    );
    CREATE TABLE IF NOT EXISTS cau_hinh_nghe_nghiep(
      cap INTEGER NOT NULL,
      loai TEXT NOT NULL,
      exp_can INTEGER NOT NULL,
      exp_min INTEGER NOT NULL,
      exp_max INTEGER NOT NULL,
      PRIMARY KEY(cap,loai)
    );
    CREATE TABLE IF NOT EXISTS cau_hinh_tien_cap(
      moc_tu INTEGER PRIMARY KEY,
      moc_den INTEGER NOT NULL,
      he_so_nguyen_lieu REAL NOT NULL,
      ti_le_thanh_cong REAL NOT NULL DEFAULT 100,
      mo_ta TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS ban_do_san_vat(
      id INTEGER PRIMARY KEY,
      key TEXT NOT NULL UNIQUE,
      ten TEXT NOT NULL,
      loai TEXT NOT NULL,
      pham_cap_id INTEGER NOT NULL,
      thoi_gian_tim_kiem INTEGER NOT NULL DEFAULT 1800,
      trang_thai INTEGER NOT NULL DEFAULT 1,
      mo_ta TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX IF NOT EXISTS idx_ban_do_san_vat_cap ON ban_do_san_vat(pham_cap_id,loai,trang_thai);
    CREATE TABLE IF NOT EXISTS san_vat_state(
      user_id INTEGER PRIMARY KEY,
      loai TEXT NOT NULL,
      map_ten TEXT NOT NULL,
      pham_cap_id INTEGER NOT NULL,
      started_at INTEGER NOT NULL,
      finish_at INTEGER NOT NULL,
      reward_json TEXT NOT NULL DEFAULT '{}'
    );
    CREATE TABLE IF NOT EXISTS cau_hinh_gia_shop_chi_so(
      id_chi_so INTEGER PRIMARY KEY,
      gia_linh_thach_moi_don_vi REAL NOT NULL,
      mo_ta TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS cau_hinh_gia_shop_loai(
      type_vp_id INTEGER PRIMARY KEY,
      gia_co_ban INTEGER NOT NULL,
      he_so_pham_cap REAL NOT NULL DEFAULT 1.2,
      mo_ta TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS cau_hinh_quy_doi_tien_te(
      vp_id INTEGER PRIMARY KEY,
      gia_tri_linh_thach INTEGER NOT NULL,
      thu_tu INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS shop_nguoi_choi_ban(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      seller_user_id INTEGER NOT NULL,
      temp_id INTEGER NOT NULL,
      item_json TEXT NOT NULL,
      cost INTEGER NOT NULL,
      so_luong_con INTEGER NOT NULL DEFAULT 1,
      created_at INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_shop_nguoi_choi_ban_active ON shop_nguoi_choi_ban(temp_id,so_luong_con,created_at);
    CREATE TABLE IF NOT EXISTS lich_su_san_vat(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      player_id INTEGER NOT NULL,
      map_ten TEXT NOT NULL,
      loai TEXT NOT NULL,
      item_id INTEGER NOT NULL,
      so_luong INTEGER NOT NULL DEFAULT 1,
      do_tinh_khiet_id INTEGER NOT NULL DEFAULT 1,
      do_tinh_khiet INTEGER NOT NULL DEFAULT 20,
      created_at INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_lich_su_san_vat_player ON lich_su_san_vat(player_id,created_at DESC);
    CREATE TABLE IF NOT EXISTS san_vat_tu_vi(
      user_id INTEGER PRIMARY KEY,
      cap INTEGER NOT NULL DEFAULT 1,
      exp INTEGER NOT NULL DEFAULT 0,
      tong_lan INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS cau_hinh_san_vat_cap(
      cap INTEGER PRIMARY KEY,
      required_exp INTEGER NOT NULL,
      exp_min INTEGER NOT NULL,
      exp_max INTEGER NOT NULL,
      qty_min INTEGER NOT NULL DEFAULT 1,
      qty_max INTEGER NOT NULL DEFAULT 3,
      realm_name TEXT NOT NULL DEFAULT '',
      stage INTEGER NOT NULL DEFAULT 1
    );
    ''')

    sc = await _cols(db, 'shop_thanh_stock')
    if 'random_opts_json' not in sc:
        await c.execute("ALTER TABLE shop_thanh_stock ADD COLUMN random_opts_json TEXT NOT NULL DEFAULT '[]'")
        await c.execute('DELETE FROM shop_thanh_stock')

    # Purity is now the sole display color.
    qc = await _cols(db, 'do_tinh_khiet_vat_pham')
    for col, ddl in [
        ('ma_mau', "TEXT NOT NULL DEFAULT '#f4f4f4'"),
        ('min_percent', 'INTEGER NOT NULL DEFAULT 1'),
        ('max_percent', 'INTEGER NOT NULL DEFAULT 120'),
    ]:
        if col not in qc:
            await c.execute(f'ALTER TABLE do_tinh_khiet_vat_pham ADD COLUMN {col} {ddl}')
    for pid, cfg in PURITY.items():
        await c.execute('UPDATE do_tinh_khiet_vat_pham SET ma_mau=?,min_percent=?,max_percent=? WHERE id=?',
                        (cfg['color'], cfg['min'], cfg['max'], pid))
    # Phẩm cấp không còn mang màu UI.
    await c.execute("UPDATE pham_cap_vat_pham SET ma_mau='#d7d7d7'")

    tc = await _cols(db, 'thanh_tri')
    if 'cap_thanh' not in tc:
        await c.execute('ALTER TABLE thanh_tri ADD COLUMN cap_thanh INTEGER NOT NULL DEFAULT 1')
    if 'pham_cap_toi_da_shop' not in tc:
        await c.execute('ALTER TABLE thanh_tri ADD COLUMN pham_cap_toi_da_shop INTEGER NOT NULL DEFAULT 1')
    cities = await (await c.execute('SELECT id,map_id FROM thanh_tri')).fetchall()
    for city in cities:
        m = await (await c.execute('SELECT canh_gioi_cao_nhat,canh_gioi_thap_nhat FROM ban_do WHERE id=?',(city['map_id'],))).fetchone()
        raw = int((m['canh_gioi_cao_nhat'] if m and m['canh_gioi_cao_nhat'] is not None else (m['canh_gioi_thap_nhat'] if m else 1)) or 1)
        grade = max(1, min(MAX_SHOP_GRADE, max_grade_for_realm_order(raw)))
        await c.execute('UPDATE thanh_tri SET cap_thanh=?,pham_cap_toi_da_shop=? WHERE id=?',(grade,grade,city['id']))

    # Fixed new option ids. Time options are immutable because only formations own them.
    new_opts = [
        (24,'giam_phut_luyen_dan','Giảm cố định số phút của một lần Luyện Đan; chỉ có trên Trận Pháp.'),
        (25,'giam_pct_luyen_dan','Giảm % thời gian Luyện Đan sau khi trừ phút; chỉ có trên Trận Pháp.'),
        (26,'giam_phut_luyen_khi','Giảm cố định số phút của một lần Luyện Khí; chỉ có trên Trận Pháp.'),
        (27,'giam_pct_luyen_khi','Giảm % thời gian Luyện Khí sau khi trừ phút; chỉ có trên Trận Pháp.'),
        (28,'ti_le_luyen_khi','Tăng tỷ lệ thành công Luyện Khí.'),
        (29,'tang_pham_chat_luyen_khi','Tăng điểm phẩm chất đầu ra Luyện Khí.'),
    ]
    for row in new_opts:
        await c.execute('INSERT OR IGNORE INTO vat_pham_chi_so(id_chi_so,tac_dung,mo_ta) VALUES(?,?,?)', row)

    trc = await _cols(db, 'tran_phap')
    if 'linh_vuc' not in trc:
        await c.execute("ALTER TABLE tran_phap ADD COLUMN linh_vuc TEXT NOT NULL DEFAULT 'luyen_dan'")
    vc = await _cols(db, 'vat_pham_dinh_nghia')
    if 'cong_thuc_luyen_khi_id' not in vc:
        await c.execute('ALTER TABLE vat_pham_dinh_nghia ADD COLUMN cong_thuc_luyen_khi_id INTEGER')

    # 22 map Sản vật: 11 phẩm cấp x 2 loại, cấu hình trong DB để có thể chỉnh sửa về sau.
    await _seed_resource_maps(db)
    await _seed_resource_progression(db)
    await c.execute('INSERT OR IGNORE INTO san_vat_tu_vi(user_id) SELECT user_id FROM nguoi_choi')

    # Special substitutes: admin-created only, never shop/drop/resource.
    await _upsert_item(c, SPECIAL_MINERAL_ID, 'thien_dao_thach', 'Thiên Đạo Thạch', 13, 8, 4,
                       'Kỳ thạch mang đạo vận thiên địa, có thể thay thế 1 đơn vị khoáng vật bất kỳ trong Luyện Khí.',
                       admin=1, hidden=1, stack=1, purity=120)
    await _upsert_item(c, SPECIAL_HERB_ID, 'tien_dao_thao', 'Tiên Đạo Thảo', 9, 8, 4,
                       'Tiên thảo vượt ngoài thường lý, có thể thay thế 1 đơn vị thảo dược bất kỳ trong Luyện Đan.',
                       admin=1, hidden=1, stack=1, purity=120)

    # 100 Đan Lô + 100 Khí Lô + 100 trận mỗi nghề.
    await _seed_furnaces_and_formations(db)

    # V70: 60902 chỉ là sách nhiệm vụ, không được tồn tại trong stock/listing shop thường.
    await c.execute('DELETE FROM shop_thanh_stock WHERE temp_id=?', (TUTORIAL_BOOK_ID,))
    await c.execute('DELETE FROM shop_nguoi_choi_ban WHERE temp_id=?', (TUTORIAL_BOOK_ID,))

    await _seed_shop_pricing(db)
    await _refresh_item_names_and_requirements(db)
    await _seed_tutorial_healing_recipe(db)
    await _refresh_alchemy_descriptions(db)
    await _seed_alchemy_recipe_items(db)
    await _seed_shop_tabs_and_city_menu(db)
    await _seed_profession_configs(db)
    await _rebalance_skill_mana(db)
    await _seed_evolution_configs(db)
    await _rebalance_enhancement(db)
    await _seed_blueprint_drops(db)
    await _cleanup_equipment_descriptions(db)
    await c.commit()


async def _cleanup_equipment_descriptions(db):
    rows=await (await db._conn.execute("SELECT id_vp,mo_ta FROM vat_pham_dinh_nghia WHERE type BETWEEN 1 AND 6")).fetchall()
    for r in rows:
        text=str(r['mo_ta'] or '').strip()
        pos=text.find(' Thuộc ')
        if pos>0:text=text[:pos].rstrip()
        text=re.sub(r'\s*chỉ số phẳng được cộng sau phần tăng trưởng do tu vi[^.]*\.','',text,flags=re.I)
        text=re.sub(r'\s*Trang bị luyện thành Thượng phẩm[^.]*\.','',text,flags=re.I)
        text=re.sub(r'\s*Cực phẩm có đúng 2 dòng khác nhau\.','',text,flags=re.I)
        await db._conn.execute('UPDATE vat_pham_dinh_nghia SET mo_ta=? WHERE id_vp=?',(text.strip(),int(r['id_vp'])))


async def _seed_resource_progression(db):
    rows=await (await db._conn.execute('SELECT r.name AS realm_name,s.stage,s.required_exp,s.exp_min,s.exp_max FROM cultivation_stage s JOIN cultivation_realm r ON r.id=s.realm_id ORDER BY r.realm_order,s.stage')).fetchall()
    for idx,r in enumerate(rows,1):
        bonus=(idx-1)//5
        await db._conn.execute('INSERT INTO cau_hinh_san_vat_cap(cap,required_exp,exp_min,exp_max,qty_min,qty_max,realm_name,stage) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(cap) DO UPDATE SET required_exp=excluded.required_exp,exp_min=excluded.exp_min,exp_max=excluded.exp_max,qty_min=excluded.qty_min,qty_max=excluded.qty_max,realm_name=excluded.realm_name,stage=excluded.stage',
          (idx,int(r['required_exp']),int(r['exp_min']),int(r['exp_max']),1+bonus,3+bonus,str(r['realm_name']),int(r['stage'])))


async def _resource_profession_info(db,user_id):
    r=await (await db._conn.execute('SELECT * FROM san_vat_tu_vi WHERE user_id=?',(user_id,))).fetchone()
    if not r:
        await db._conn.execute('INSERT INTO san_vat_tu_vi(user_id) VALUES(?)',(user_id,))
        await db._conn.commit()
        r=await (await db._conn.execute('SELECT * FROM san_vat_tu_vi WHERE user_id=?',(user_id,))).fetchone()
    cfg=await (await db._conn.execute('SELECT * FROM cau_hinh_san_vat_cap WHERE cap=?',(int(r['cap']),))).fetchone()
    if not cfg:cfg=await (await db._conn.execute('SELECT * FROM cau_hinh_san_vat_cap ORDER BY cap DESC LIMIT 1')).fetchone()
    return {'cap':int(r['cap']),'exp':int(r['exp']),'exp_can':int(cfg['required_exp'] if cfg else 1),
            'qty_min':int(cfg['qty_min'] if cfg else 1),'qty_max':int(cfg['qty_max'] if cfg else 3),
            'rank_name':f"Sản Vật cấp {int(r['cap'])}",'mapped_realm':str(cfg['realm_name'] if cfg else ''),'mapped_stage':int(cfg['stage'] if cfg else 1)}


async def _grant_resource_exp(db,user_id):
    info=await _resource_profession_info(db,user_id); cap=int(info['cap'])
    cfg=await (await db._conn.execute('SELECT * FROM cau_hinh_san_vat_cap WHERE cap=?',(cap,))).fetchone()
    if not cfg:return 0,info
    lo,hi=int(cfg['exp_min']),int(cfg['exp_max']); gain=random.randint(min(lo,hi),max(lo,hi)) if max(lo,hi)>0 else 0
    if gain>0:
        gain=await db.ap_dung_exp_linh_can(user_id,gain)
        gain=await db.ap_dung_bonus_tuvi_trang_bi(user_id,gain)
    exp=int(info['exp'])+max(0,int(gain)); maxrow=await (await db._conn.execute('SELECT MAX(cap) m FROM cau_hinh_san_vat_cap')).fetchone(); maxcap=int(maxrow['m'] or cap)
    while cap<maxcap:
        cc=await (await db._conn.execute('SELECT required_exp FROM cau_hinh_san_vat_cap WHERE cap=?',(cap,))).fetchone(); need=int(cc['required_exp'] if cc else 1)
        if exp<need:break
        exp-=need; cap+=1
    if cap>=maxcap:
        cc=await (await db._conn.execute('SELECT required_exp FROM cau_hinh_san_vat_cap WHERE cap=?',(cap,))).fetchone(); exp=min(exp,int(cc['required_exp'] if cc else exp))
    await db._conn.execute('UPDATE san_vat_tu_vi SET cap=?,exp=?,tong_lan=tong_lan+1 WHERE user_id=?',(cap,exp,user_id))
    return max(0,int(gain)),await _resource_profession_info(db,user_id)


async def _seed_resource_maps(db):
    c=db._conn
    for grade,names in RESOURCE_MAPS.items():
        rows=[
            (grade*10+1,f'san_vat_thao_duoc_{grade}',names[0],'thao_duoc',grade,'Khu tìm kiếm thảo dược theo phẩm cấp. Thời gian cố định, không nhận giảm thời gian.'),
            (grade*10+2,f'san_vat_khoang_vat_{grade}',names[1],'khoang_vat',grade,'Khu tìm kiếm khoáng vật theo phẩm cấp. Thời gian cố định, không nhận giảm thời gian.'),
        ]
        for rid,key,name,kind,g,desc in rows:
            sql="""INSERT INTO ban_do_san_vat(id,key,ten,loai,pham_cap_id,thoi_gian_tim_kiem,trang_thai,mo_ta)
                VALUES(?,?,?,?,?,1800,1,?) ON CONFLICT(id) DO UPDATE SET key=excluded.key,ten=excluded.ten,loai=excluded.loai,pham_cap_id=excluded.pham_cap_id,thoi_gian_tim_kiem=1800,trang_thai=1,mo_ta=excluded.mo_ta"""
            await c.execute(sql,(rid,key,name,kind,g,desc))


async def _resource_map(db,grade,kind):
    sql="""SELECT * FROM ban_do_san_vat WHERE pham_cap_id=? AND loai=? AND trang_thai=1 ORDER BY id LIMIT 1"""
    row=await (await db._conn.execute(sql,(int(grade),str(kind)))).fetchone()
    if row:
        return dict(row)
    names=RESOURCE_MAPS[int(grade)]
    return {'id':0,'key':f'fallback_{kind}_{grade}','ten':names[0 if kind=='thao_duoc' else 1],'loai':kind,'pham_cap_id':grade,'thoi_gian_tim_kiem':1800}


async def _upsert_item(c, item_id, key, name, type_id, grade, purity_id, desc, admin=0, hidden=0, stack=1, purity=20, tran=None, formula=None, forge_formula=None):
    await c.execute('''INSERT INTO vat_pham_dinh_nghia(id_vp,key,ten,type,do_tinh_khiet,canh_gioi_yeu_cau,tao_boi_admin,drop_rate,admin_only,hidden,cho_phep_stack,mo_ta,pham_cap_id,do_tinh_khiet_id,tran_phap_id,cong_thuc_id,cong_thuc_luyen_khi_id)
      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
      ON CONFLICT(id_vp) DO UPDATE SET key=excluded.key,ten=excluded.ten,type=excluded.type,do_tinh_khiet=excluded.do_tinh_khiet,tao_boi_admin=excluded.tao_boi_admin,drop_rate=excluded.drop_rate,admin_only=excluded.admin_only,hidden=excluded.hidden,cho_phep_stack=excluded.cho_phep_stack,mo_ta=excluded.mo_ta,pham_cap_id=excluded.pham_cap_id,do_tinh_khiet_id=excluded.do_tinh_khiet_id,tran_phap_id=excluded.tran_phap_id,cong_thuc_id=excluded.cong_thuc_id,cong_thuc_luyen_khi_id=excluded.cong_thuc_luyen_khi_id''',
      (item_id,key,name,type_id,purity,max(0,grade-1),admin,0 if admin else 1,admin,hidden,stack,desc,grade,purity_id,tran,formula,forge_formula))


async def _seed_furnaces_and_formations(db):
    c = db._conn
    prefixes = ['Cửu Thiên','Thái Hư','Huyền Minh','Tử Điện','Tinh Thần','Vạn Hỏa','Lăng Tiêu','Chân Long','Phượng Viêm','Đế Tôn']
    furnace_nouns_dan = ['Đan Lô','Dược Đỉnh','Ly Hỏa Lô','Thiên Đỉnh','Huyền Lô']
    furnace_nouns_khi = ['Khí Lô','Luyện Khí Đỉnh','Thiên Công Lô','Hỏa Luyện Đài','Tinh Luyện Đỉnh']
    suffixes = ['Sơ Vân','Tụ Linh','Phần Thiên','Trấn Hư','Ngưng Đạo','Phá Không','Vấn Đỉnh','Hoàn Chân','Thái Sơ','Vô Cực']

    # Need default option table schema.
    for i in range(1,101):
        grade = min(11, 1 + ((i-1)*11)//100)
        pfx = prefixes[(i-1)%len(prefixes)]; sfx=suffixes[((i-1)//10)%len(suffixes)]
        dan_id=920000+i; khi_id=921000+i
        dan_name=f'{pfx} {furnace_nouns_dan[(i-1)%len(furnace_nouns_dan)]} · {sfx}'
        khi_name=f'{pfx} {furnace_nouns_khi[(i-1)%len(furnace_nouns_khi)]} · {sfx}'
        await _upsert_item(c,dan_id,f'v34_dan_lo_{i:03d}',dan_name,11,grade,1,'Đan lô chuyên dụng. Buff xác suất, nổ lò và phẩm chất; không rút ngắn thời gian.',stack=0,purity=20)
        await _upsert_item(c,khi_id,f'v34_khi_lo_{i:03d}',khi_name,16,grade,1,'Khí lô chuyên dụng. Buff tỷ lệ và phẩm chất Luyện Khí; không rút ngắn thời gian.',stack=0,purity=20)
        await _set_default_opts(c,dan_id,[{'id':12,'value':round(1.2+grade*.65+i*.015,2)},{'id':13,'value':round(.4+grade*.28,2)},{'id':15,'value':round(.7+grade*.42,2)}])
        await _set_default_opts(c,khi_id,[{'id':28,'value':round(1.0+grade*.7+i*.012,2)},{'id':29,'value':round(.8+grade*.45,2)}])

    # formations; IDs separated by domain.
    for domain, base_tr, base_item in [('luyen_dan',1000,922000),('luyen_khi',2000,923000)]:
        for i in range(1,101):
            grade=min(11,1+((i-1)*11)//100)
            tid=base_tr+i; iid=base_item+i
            pfx=prefixes[(i+2)%len(prefixes)]; sfx=suffixes[(i+5)%len(suffixes)]
            domain_name='Đan Đạo' if domain=='luyen_dan' else 'Khí Đạo'
            name=f'{pfx} {domain_name} Trận · {sfx}'
            # Time stats fixed: strongest formations still leave meaningful time.
            mins=min(10, 1 + grade//2 + i//35)
            pct=min(35, 3 + grade*3 + i//20)
            if domain=='luyen_dan':
                opts=[{'id':12,'value':round(1.0+grade*.7,2)},{'id':13,'value':round(.5+grade*.3,2)},{'id':24,'value':mins},{'id':25,'value':pct}]
            else:
                opts=[{'id':28,'value':round(1.0+grade*.75,2)},{'id':29,'value':round(.8+grade*.45,2)},{'id':26,'value':mins},{'id':27,'value':pct}]
            req={'pham_cap_lo_toi_thieu':max(1,grade-1)}
            if domain=='luyen_dan': req['pham_cap_dan_toi_da']=min(11,grade+2)
            await c.execute('''INSERT INTO tran_phap(id_tran_phap,key,ten_tran_phap,pham_cap_id,yeu_cau,opts,mo_ta,trang_thai,linh_vuc)
                VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(id_tran_phap) DO UPDATE SET ten_tran_phap=excluded.ten_tran_phap,pham_cap_id=excluded.pham_cap_id,yeu_cau=excluded.yeu_cau,opts=excluded.opts,mo_ta=excluded.mo_ta,trang_thai=1,linh_vuc=excluded.linh_vuc''',
                (tid,f'v34_{domain}_tran_{i:03d}',name,grade,json.dumps(req,separators=(',',':')),json.dumps(opts,separators=(',',':')),f'Trận pháp {domain_name}; giảm thời gian theo phút rồi theo %, các chỉ số thời gian là cố định.',1,domain))
            await _upsert_item(c,iid,f'v34_{domain}_tran_item_{i:03d}',name,12,grade,1,f'Pháp bàn kích hoạt {name}.',stack=0,purity=20,tran=tid)


async def _set_default_opts(c, item_id, opts):
    await c.execute('DELETE FROM vat_pham_option_mac_dinh WHERE temp_id=?',(item_id,))
    for x in opts:
        await c.execute('INSERT OR REPLACE INTO vat_pham_option_mac_dinh(temp_id,id_chi_so,gia_tri) VALUES(?,?,?)',(item_id,int(x['id']),float(x['value'])))


async def _seed_shop_pricing(db):
    c=db._conn
    await c.execute("UPDATE vat_pham_dinh_nghia SET ten='Nguyên Tinh' WHERE id_vp=900004")
    for order,(iid,value) in enumerate(CURRENCY_VALUES.items(),1):
        await c.execute('INSERT OR REPLACE INTO cau_hinh_quy_doi_tien_te(vp_id,gia_tri_linh_thach,thu_tu) VALUES(?,?,?)',(iid,value,order))
    stat_prices={
      1:(0.08,'1 Khí huyết = 0,08 Linh Thạch'),2:(50,'1% Khí huyết = 50 Linh Thạch'),3:(1.0,'1 Chiến lực = 1 Linh Thạch'),4:(75,'1% Chiến lực = 75 Linh Thạch'),
      5:(1.25,'1 Phòng ngự = 1,25 Linh Thạch'),6:(60,'1% Phòng ngự = 60 Linh Thạch'),7:(20,'1 Thân pháp = 20 Linh Thạch'),8:(90,'1% Thân pháp = 90 Linh Thạch'),
      9:(120,'1% Bạo kích = 120 Linh Thạch'),10:(80,'1% Sát thương bạo kích = 80 Linh Thạch'),11:(0,'Cấp cường hóa không tính vào giá template shop'),
      12:(40,'1% Thành Đan = 40 Linh Thạch'),13:(35,'1% giảm nổ lò = 35 Linh Thạch'),14:(220,'+1 đan thành phẩm = 220 Linh Thạch'),15:(12,'1 điểm phẩm chất đan = 12 Linh Thạch'),
      16:(110,'1% hút Nội năng = 110 Linh Thạch'),17:(140,'1% hút máu = 140 Linh Thạch'),18:(125,'1% liên kích = 125 Linh Thạch'),19:(100,'1% phản đòn = 100 Linh Thạch'),
      20:(180,'1% bất tử = 180 Linh Thạch'),21:(100,'1% EXP tu luyện = 100 Linh Thạch'),22:(5,'1 điểm Khí vận = 5 Linh Thạch'),23:(2,'1 sát thương chuẩn = 2 Linh Thạch'),
      24:(100,'Giảm 1 phút Luyện Đan = 100 Linh Thạch'),25:(70,'Giảm 1% thời gian Luyện Đan = 70 Linh Thạch'),26:(100,'Giảm 1 phút Luyện Khí = 100 Linh Thạch'),27:(70,'Giảm 1% thời gian Luyện Khí = 70 Linh Thạch'),
      28:(40,'1% tỷ lệ Luyện Khí = 40 Linh Thạch'),29:(12,'1 điểm phẩm chất Luyện Khí = 12 Linh Thạch')
    }
    for oid,(price,desc) in stat_prices.items():
        await c.execute('INSERT OR REPLACE INTO cau_hinh_gia_shop_chi_so(id_chi_so,gia_linh_thach_moi_don_vi,mo_ta) VALUES(?,?,?)',(oid,price,desc))
    type_cfg={
      1:(35,1.12),2:(30,1.12),3:(45,1.12),4:(30,1.12),5:(30,1.12),6:(55,1.12),7:(20,1.28),8:(1,1),
      # V60: nâng mạnh giá các vật phẩm kinh tế/chế tạo. Giá thành phẩm còn được chặn sàn theo tổng giá nguyên liệu ở _price_for.
      9:(750,1.48),      # Thảo dược
      10:(6000,1.58),    # Đan dược
      11:(20000,1.48),   # Lò luyện đan
      12:(18000,1.48),   # Trận pháp Đan Đạo / Khí Đạo
      13:(900,1.48),     # Khoáng vật
      14:(10000,1.52),   # Đan phương
      15:(18000,1.55),   # Công pháp / sách kỹ năng
      16:(22000,1.48),   # Lò luyện khí
      17:(10000,1.52),   # Bản vẽ Luyện Khí
    }
    for tid,(base,mul) in type_cfg.items():
        await c.execute('INSERT OR REPLACE INTO cau_hinh_gia_shop_loai(type_vp_id,gia_co_ban,he_so_pham_cap,mo_ta) VALUES(?,?,?,?)',(tid,base,mul,'Giá nền và hệ số phẩm cấp; option thật được cộng riêng.'))


async def _refresh_item_names_and_requirements(db):
    c=db._conn
    rows=await (await c.execute('SELECT id_vp,ten,type,pham_cap_id FROM vat_pham_dinh_nghia')).fetchall()
    for r in rows:
        name=_strip_serial_suffix(r['ten'])
        if int(r['type'] or 0) in (1,2,3,4,5,6):
            req=max(0,required_realm_order_for_grade(int(r['pham_cap_id'] or 1))-1)
            await c.execute('UPDATE vat_pham_dinh_nghia SET ten=?,canh_gioi_yeu_cau=? WHERE id_vp=?',(name,req,int(r['id_vp'])))
        elif name!=str(r['ten']):
            await c.execute('UPDATE vat_pham_dinh_nghia SET ten=? WHERE id_vp=?',(name,int(r['id_vp'])))


def _pill_usage_text(name):
    n=str(name or '')
    rules=[
      (('Hồi Máu',),'hồi phục Khí huyết; Hồi Máu Đan cơ bản hồi 20% Khí huyết tối đa và tăng theo phẩm chất/tinh khiết'),
      (('Hồi Nguyên',),'hồi phục Nội năng; riêng Hồi Nguyên Đan cơ bản đang dùng trực tiếp trong chiến đấu/Bí Cảnh để hồi 20% Nội năng tối đa'),
      (('Hồi Huyết',),'thiên về hồi phục khí huyết'),
      (('Tụ Linh','Tụ Khí','Thăng Linh','Vạn Linh'),'tụ linh khí, hỗ trợ tích lũy tu vi và tốc độ hấp thu linh lực'),
      (('Cường Thể','Huyết Khí','Long Huyết','Phượng Tủy'),'bồi bổ thể phách và khí huyết, thiên về Khí huyết/khả năng chịu đòn'),
      (('Dưỡng Mạch','Hộ Mạch','Tẩy Tủy'),'dưỡng kinh mạch, củng cố căn cơ và hỗ trợ quá trình tu luyện/đột phá'),
      (('Ngưng Thần','Dưỡng Hồn','Tinh Thần','Thanh Tâm'),'ổn định thần thức, tâm cảnh và Nội năng'),
      (('Phá Chướng','Thông Huyền','Ngưng Nguyên','Đạo Nguyên'),'hỗ trợ ngưng luyện chân nguyên, vượt bình cảnh và chuẩn bị phá cảnh'),
      (('Bạo Nguyên','Thánh Tức','Đế Tức','Thiên Lôi','Băng Tâm','Hỏa Linh'),'thiên về tăng cường linh lực chiến đấu và khả năng bộc phát'),
      (('Hư Linh','Hư Không','Càn Khôn'),'thiên về cảm ngộ không gian, hư không và ổn định đạo lực'),
    ]
    for keys,text in rules:
        if any(k in n for k in keys): return text
    return 'đan dược hỗ trợ tu luyện, hồi phục hoặc chiến đấu theo dòng đan'


async def _seed_tutorial_healing_recipe(db):
    # Đan phương Hồi Máu Đan Phàm cấp dùng cho tuyến nhiệm vụ Tầm Dược.
    # Không hard-code FK thành phẩm: DB legacy có thể đã có lịch sử AUTOINCREMENT khác.
    c=db._conn
    pill=await (await c.execute("SELECT id_vp FROM vat_pham_dinh_nghia WHERE key='hoi_mau_dan'")).fetchone()
    if not pill:
        raise RuntimeError('Thiếu vật phẩm Hồi Máu Đan (key=hoi_mau_dan) khi seed công thức nhập môn.')
    ingredients=[
        {"thu_tu":1,"thao_duoc_id":900005,"so_luong":2,"pham_cap_toi_thieu":1,"do_tinh_khiet_toi_thieu":1},
        {"thu_tu":2,"thao_duoc_id":900006,"so_luong":1,"pham_cap_toi_thieu":1,"do_tinh_khiet_toi_thieu":1},
        {"thu_tu":3,"thao_duoc_id":900007,"so_luong":1,"pham_cap_toi_thieu":1,"do_tinh_khiet_toi_thieu":1},
    ]
    sql = """INSERT INTO dan_duoc_cong_thuc
        (id,key,ten_cong_thuc,pham_cap_id,nguyen_lieu,dan_id,ti_le_thanh_cong,ti_le_no_lo,so_dan_min,so_dan_max,mo_ta,trang_thai)
        VALUES(1001,'hoi_mau_dan_nhap_mon','Hồi Máu Đan',1,?,?,90,7.2,1,2,'Đan phương nhập môn hồi Khí huyết.',1)
        ON CONFLICT(id) DO UPDATE SET key=excluded.key,ten_cong_thuc=excluded.ten_cong_thuc,pham_cap_id=excluded.pham_cap_id,
          nguyen_lieu=excluded.nguyen_lieu,dan_id=excluded.dan_id,ti_le_thanh_cong=excluded.ti_le_thanh_cong,
          ti_le_no_lo=excluded.ti_le_no_lo,so_dan_min=excluded.so_dan_min,so_dan_max=excluded.so_dan_max,trang_thai=1"""
    await c.execute(sql,(json.dumps(ingredients,ensure_ascii=False,separators=(',',':')),int(pill['id_vp'])))


async def _refresh_alchemy_descriptions(db):
    c=db._conn
    rows=await (await c.execute('SELECT * FROM dan_duoc_cong_thuc WHERE trang_thai=1 ORDER BY id')).fetchall()
    for r in rows:
        pill=await (await c.execute('SELECT ten FROM vat_pham_dinh_nghia WHERE id_vp=?',(int(r['dan_id']),))).fetchone()
        pill_name=_strip_serial_suffix(pill['ten'] if pill else r['ten_cong_thuc'])
        grade=await (await c.execute('SELECT ten FROM pham_cap_vat_pham WHERE id=?',(int(r['pham_cap_id']),))).fetchone()
        mats=[]
        for req in _j(r['nguyen_lieu'],[]):
            herb=await (await c.execute('SELECT ten FROM vat_pham_dinh_nghia WHERE id_vp=?',(int(req.get('thao_duoc_id',0)),))).fetchone()
            q=await (await c.execute('SELECT ten FROM do_tinh_khiet_vat_pham WHERE id=?',(int(req.get('do_tinh_khiet_toi_thieu') or 1),))).fetchone()
            rg=await (await c.execute('SELECT ten FROM pham_cap_vat_pham WHERE id=?',(int(req.get('pham_cap_toi_thieu') or 1),))).fetchone()
            mats.append(f"{_strip_serial_suffix(herb['ten'] if herb else 'Thảo dược')} x{int(req.get('so_luong',1))} (tối thiểu {rg['ten'] if rg else 'Phàm cấp'}, {q['ten'] if q else 'Hạ phẩm'})")
        usage=_pill_usage_text(pill_name)
        desc=(f"Luyện ra: {pill_name} · {grade['ten'] if grade else 'chưa rõ phẩm cấp'}. Công dụng: {usage}. "
              f"Sản lượng: {int(r['so_dan_min'])}-{int(r['so_dan_max'])} viên. Tỷ lệ cơ bản: {float(r['ti_le_thanh_cong']):g}% thành đan, {float(r['ti_le_no_lo']):g}% nổ lò. "
              f"Nguyên liệu: {'; '.join(mats)}. Tiên Đạo Thảo có thể thay thế từng đơn vị thảo dược còn thiếu khi luyện.")
        await c.execute('UPDATE dan_duoc_cong_thuc SET ten_cong_thuc=?,mo_ta=? WHERE id=?',(pill_name,desc,int(r['id'])))
        if pill:
            await c.execute('UPDATE vat_pham_dinh_nghia SET ten=?,mo_ta=? WHERE id_vp=?',(pill_name,f"{pill_name}: {usage}.",int(r['dan_id'])))


async def _seed_alchemy_recipe_items(db):
    c=db._conn
    rows=await (await c.execute('SELECT id,key,ten_cong_thuc,pham_cap_id,mo_ta FROM dan_duoc_cong_thuc WHERE trang_thai=1 ORDER BY id')).fetchall()
    for r in rows:
        iid=71000+int(r['id'])
        await _upsert_item(c,iid,f"dan_phuong_item_{r['key']}",f"Đan Phương · {_strip_serial_suffix(r['ten_cong_thuc'])}",14,int(r['pham_cap_id']),1,
                           str(r['mo_ta'] or 'Đan phương luyện đan.'),stack=0,purity=20,formula=int(r['id']))


async def _seed_shop_tabs_and_city_menu(db):
    c=db._conn
    # V34 thay thế toàn bộ stock shop cũ để tránh NPC mở nhầm tab legacy.
    await c.execute('UPDATE tab_shop SET is_active=0 WHERE id_tab_shop<101')
    # One dedicated tab for every requested category.
    tabs=[
      (101,'Thành Trì · Công pháp','cong_phap',1,15,'mua_cong_phap'),
      (102,'Thành Trì · Vũ khí','vu_khi',4,1,'mua_vu_khi'),
      (103,'Thành Trì · Đầu khôi','dau_khoi',4,2,'mua_dau_khoi'),
      (104,'Thành Trì · Giáp','giap',4,3,'mua_giap'),
      (105,'Thành Trì · Hộ uyển','ho_uyen',4,4,'mua_ho_uyen'),
      (106,'Thành Trì · Hài','hai',4,5,'mua_hai'),
      (107,'Thành Trì · Pháp bảo','phap_bao',3,6,'mua_phap_bao'),
      (108,'Thành Trì · Công thức Luyện Khí','ban_ve',3,17,'mua_ban_ve'),
      (109,'Thành Trì · Công thức Luyện Đan','dan_phuong',2,14,'mua_dan_phuong'),
      (110,'Thành Trì · Đan dược','dan_duoc',2,10,'mua_dan_duoc'),
      (111,'Thành Trì · Thảo dược','thao_duoc',4,9,'mua_thao_duoc'),
      (112,'Thành Trì · Khoáng vật','khoang_vat',4,13,'mua_khoang_vat'),
      (113,'Thành Trì · Lò Đan','lo_dan',4,11,'mua_lo_dan'),
      (114,'Thành Trì · Lò Luyện Khí','lo_khi',3,16,'mua_lo_khi'),
      (115,'Thành Trì · Trận Pháp Đan Đạo','tran_dan',2,12,'mua_tran_dan'),
      (116,'Thành Trì · Trận Pháp Khí Đạo','tran_khi',3,12,'mua_tran_khi'),
    ]
    for tid,name,key,loc,tvid,mkey in tabs:
        await c.execute('''INSERT INTO tab_shop(id_tab_shop,ten_tab_shop,key,dia_diem_id,type_vp_id,thu_tu,is_active,menu_key)
          VALUES(?,?,?,?,?,?,1,?) ON CONFLICT(id_tab_shop) DO UPDATE SET ten_tab_shop=excluded.ten_tab_shop,key=excluded.key,dia_diem_id=excluded.dia_diem_id,type_vp_id=excluded.type_vp_id,thu_tu=excluded.thu_tu,is_active=1,menu_key=excluded.menu_key''',(tid,name,key,loc,tvid,tid,mkey))
    # Replace city menus with expanded useful actions but preserve custom skill creation/sells.
    menu_by_id={
      1:[('mua_cong_phap','Mua công pháp','📚','shop'),('ban_cong_phap','Bán công pháp','📜','sell'),('sang_tao_cong_phap','Sáng tạo công pháp','✨','skill_create')],
      2:[('mua_dan_phuong','Mua đan phương','🧾','shop'),('mua_dan_duoc','Mua đan dược','💊','shop'),('mua_tran_dan','Trận Pháp Đan Đạo','🧿','shop'),('ban_dan_duoc','Bán đan dược','⚗️','sell')],
      3:[('mua_phap_bao','Mua pháp bảo','🔮','shop'),('mua_ban_ve','Công thức Luyện Khí','📜','shop'),('mua_lo_khi','Lò Luyện Khí','🔥','shop'),('mua_tran_khi','Trận Pháp Khí Đạo','🧿','shop'),('ban_phap_bao','Bán pháp bảo','⚒️','sell'),('cuong_hoa_phap_bao','Cường hóa','🔥','enhance'),('tien_hoa_trang_bi','Tiến hóa trang bị','🌟','evolution')],
      4:[('mua_vu_khi','Vũ khí','⚔️','shop'),('mua_dau_khoi','Đầu khôi','👑','shop'),('mua_giap','Giáp','🥋','shop'),('mua_ho_uyen','Hộ uyển','🛡️','shop'),('mua_hai','Hài','🥾','shop'),('mua_lo_dan','Lò Đan','🔥','shop'),('mua_thao_duoc','Thảo dược','🌿','shop'),('mua_khoang_vat','Khoáng vật','⛏️','shop'),('ban_vat_pham','Bán vật phẩm','💰','sell')]
    }
    for did,menu in menu_by_id.items():
        data=[{'key':a,'ten':b,'icon':ic,'kieu':k} for a,b,ic,k in menu]
        await c.execute('UPDATE dia_diem_thanh SET menu_json=? WHERE id=?',(json.dumps(data,ensure_ascii=False),did))


async def _seed_profession_configs(db):
    c=db._conn
    for kind in ('luyen_dan','luyen_khi'):
        for lvl in range(1,101):
            exp_need=int(round(1200*(1.42**(lvl-1))))
            exp_min=int(round(180*(1.20**(lvl-1))))
            exp_max=int(round(320*(1.20**(lvl-1))))
            await c.execute('INSERT OR REPLACE INTO cau_hinh_nghe_nghiep(cap,loai,exp_can,exp_min,exp_max) VALUES(?,?,?,?,?)',(lvl,kind,exp_need,exp_min,exp_max))


async def _rebalance_skill_mana(db):
    # V39: cân theo trần Nội năng mới 500.000 ở Đại Đế.
    caps=[500,750,1_100,1_600,2_400,3_600,5_400,8_000,11_500,16_000,22_000,29_000,36_000,43_000,50_000]
    rows=await (await db._conn.execute("SELECT key,thong_so,canh_gioi_yeu_cau,noinang,loai_kn,mo_ta FROM ky_nang_dinh_nghia WHERE enabled=1 AND loai_kn=0 AND key NOT LIKE 'custom_%' ")).fetchall()
    for r in rows:
        realm=max(0,min(14,int(r['canh_gioi_yeu_cau'] or 0)))
        power=max(.5,min(5.0,float(r['thong_so'] or 1)))
        pct=.008+.0115*power
        target=max(5,int(round(caps[realm]*pct)))
        desc=str(r['mo_ta'] or '')
        desc=re.sub(r'Nội năng [0-9.,]+',f'Nội năng {target:,}',desc)
        await db._conn.execute('UPDATE ky_nang_dinh_nghia SET noinang=?,mo_ta=? WHERE key=?',(target,desc,r['key']))


async def _seed_evolution_configs(db):
    c=db._conn
    # V60: Tiến Cấp tại thành cần x2 nguyên liệu so với V59.
    rows=[(1,39,1.00),(40,69,1.40),(70,100,2.00),(101,110,2.50),(111,119,3.00)]
    for lo,hi,mul in rows:
        await c.execute('INSERT OR REPLACE INTO cau_hinh_tien_cap(moc_tu,moc_den,he_so_nguyen_lieu,ti_le_thanh_cong,mo_ta) VALUES(?,?,?,?,?)',
                        (lo,hi,mul,100.0,'V60: Mỗi lần +10% tinh khiết; chi phí nguyên liệu tại thành x2 so với V59, dựa trên công thức Luyện Khí của chính trang bị.'))


async def _rebalance_enhancement(db):
    c=db._conn
    # V62: loại bỏ hoàn toàn cấu hình +16..+20 của các bản cũ.
    await c.execute('DELETE FROM cau_hinh_cuong_hoa WHERE cap>15')
    # Smooth growth: base options use configured cumulative multiplier; random options are hard-fixed +1%/level in stat calculation.
    for grade in range(1,12):
        for lvl in range(1,16):
            old_rate=max(18, 98 - lvl*4 - max(0,grade-1)*2)
            rate=max(1, old_rate - 20)  # V62: giảm thẳng 20 điểm %, sàn 1%.
            # V60: Cường Hóa tại thành cần x2 số lượng vật liệu so với V59.
            cost=max(2, int(math.ceil((lvl**1.35) * (1 + grade*.35))) * 2)
            # V39: +3% mỗi cấp, +0.5% phụ cho các cấp trên +10; +15 ~1.475x.
            mult=round(1.0 + lvl*0.03 + max(0,lvl-10)*0.005,4)
            await c.execute('''INSERT INTO cau_hinh_cuong_hoa(cap,pham_cap_id,ti_le_thanh_cong,vp_chi_phi_id,so_luong_chi_phi,he_so_tang_chi_so,co_the_tut_cap,mo_ta)
                VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(cap,pham_cap_id) DO UPDATE SET ti_le_thanh_cong=excluded.ti_le_thanh_cong,so_luong_chi_phi=excluded.so_luong_chi_phi,he_so_tang_chi_so=excluded.he_so_tang_chi_so,co_the_tut_cap=excluded.co_the_tut_cap,mo_ta=excluded.mo_ta''',
                (lvl,grade,rate,110,cost,mult,0,'V62: max +15; tỷ lệ giảm 20 điểm % (sàn 1%); bonus Cường Hóa tính trên chỉ số gốc.'))


async def _seed_blueprint_drops(db):
    c=db._conn
    monsters=await (await c.execute('SELECT id,canh_gioi,type,item_roi FROM quai WHERE trang_thai=1')).fetchall()
    bp_by_grade={}
    for g in range(1,MAX_BLUEPRINT_DROP_GRADE+1):
        rows=await (await c.execute('SELECT id_vp FROM vat_pham_dinh_nghia WHERE type=17 AND pham_cap_id=? AND hidden=0 AND admin_only=0',(g,))).fetchall()
        bp_by_grade[g]=[int(x['id_vp']) for x in rows]
    for q in monsters:
        grade=max(1,min(MAX_BLUEPRINT_DROP_GRADE,int(q['canh_gioi'] or 1)))
        if int(q['canh_gioi'] or 1)>MAX_BLUEPRINT_DROP_GRADE or not bp_by_grade.get(grade):
            continue
        drops=_j(q['item_roi'],[])
        # Remove previously auto-seeded V34 blueprint drop to keep idempotent.
        clean=[]
        for e in drops:
            if isinstance(e,dict) and e.get('nguon')=='v34_ban_ve':
                continue
            clean.append(e)
        chance={0:.04,1:.10,2:.18}.get(int(q['type'] or 0),.04)
        choice=bp_by_grade[grade][int(q['id']) % len(bp_by_grade[grade])]
        clean.append({'id':choice,'so_luong':1,'ty_le':chance,'nguon':'v34_ban_ve'})
        await c.execute('UPDATE quai SET item_roi=? WHERE id=?',(json.dumps(clean,ensure_ascii=False,separators=(',',':')),q['id']))


async def _current_city(db,user_id):
    p=await db.get_player(user_id)
    if not p or not p['ban_do_hien_tai_id']:
        return None
    return await (await db._conn.execute('SELECT * FROM thanh_tri WHERE map_id=? LIMIT 1',(int(p['ban_do_hien_tai_id']),))).fetchone()


async def _candidate_items(db, tab, max_grade):
    t=int(tab['type_vp_id'] or 0)
    args=[t,max_grade,MAX_SHOP_GRADE]
    sql='''SELECT v.* FROM vat_pham_dinh_nghia v WHERE v.type=? AND v.pham_cap_id<=? AND v.pham_cap_id<=?
           AND v.hidden=0 AND v.admin_only=0 AND v.tao_boi_admin=0 AND v.id_vp NOT IN (?,?,?)
           AND NOT (v.type=10 AND v.key LIKE 'canh_gioi_dan_%')'''
    args += [SPECIAL_MINERAL_ID,SPECIAL_HERB_ID,TUTORIAL_BOOK_ID]
    # Separate formation domains.
    if t==12:
        domain='luyen_dan' if str(tab['menu_key'])=='mua_tran_dan' else 'luyen_khi'
        sql += ' AND EXISTS(SELECT 1 FROM tran_phap tr WHERE tr.id_tran_phap=v.tran_phap_id AND tr.linh_vuc=? AND tr.trang_thai=1)'
        args.append(domain)
    # For blueprint/formula, grade is already linked to output formula.
    sql += ' ORDER BY v.pham_cap_id,v.id_vp'
    return [dict(x) for x in await (await db._conn.execute(sql,args)).fetchall()]


async def _price_for(db,item,purity_id,extra_opts=None):
    tid=int(item.get('type') or 7); g=max(1,int(item.get('pham_cap_id') or 1))
    cfg=await db.def_fetchone('SELECT gia_co_ban,he_so_pham_cap FROM cau_hinh_gia_shop_loai WHERE type_vp_id=?',(tid,))
    base=float(cfg['gia_co_ban'] if cfg else 80); grade_mul=float(cfg['he_so_pham_cap'] if cfg else 1.25) ** max(0,g-1)
    stat_value=0.0
    sql="SELECT o.id_chi_so,o.gia_tri,COALESCE(p.gia_linh_thach_moi_don_vi,0) gia FROM vat_pham_option_mac_dinh o LEFT JOIN cau_hinh_gia_shop_chi_so p ON p.id_chi_so=o.id_chi_so WHERE o.temp_id=?"
    rows=await (await db._conn.execute(sql,(int(item['id_vp']),))).fetchall()
    for r in rows:
        stat_value += abs(float(r['gia_tri'] or 0))*float(r['gia'] or 0)
    if extra_opts:
        for x in extra_opts:
            oid=int(x.get('id',x.get('id_chi_so',0)) or 0); val=float(x.get('value',x.get('gia_tri',0)) or 0)
            pr=await (await db._conn.execute('SELECT gia_linh_thach_moi_don_vi FROM cau_hinh_gia_shop_chi_so WHERE id_chi_so=?',(oid,))).fetchone()
            stat_value += abs(val)*float(pr['gia_linh_thach_moi_don_vi'] if pr else 0)
    linked=0.0
    if tid==14 and item.get('cong_thuc_id'):
        rr=await (await db._conn.execute('SELECT dan_id FROM dan_duoc_cong_thuc WHERE id=?',(int(item['cong_thuc_id']),))).fetchone()
        if rr:
            dd=await db.def_fetchone('SELECT * FROM vat_pham_dinh_nghia WHERE id_vp=?',(int(rr['dan_id']),))
            if dd: linked=float((await _price_for(db,dict(dd),1))*.55)
    elif tid==17 and item.get('cong_thuc_luyen_khi_id'):
        rr=await (await db._conn.execute('SELECT thanh_pham_id FROM luyen_khi_cong_thuc WHERE id=?',(int(item['cong_thuc_luyen_khi_id']),))).fetchone()
        if rr:
            dd=await db.def_fetchone('SELECT * FROM vat_pham_dinh_nghia WHERE id_vp=?',(int(rr['thanh_pham_id']),))
            if dd: linked=float((await _price_for(db,dict(dd),1))*.45)
    raw=max(base,base+stat_value,linked) * grade_mul
    purity_mul={1:1.0,2:1.25,3:1.65,4:2.20}.get(int(purity_id),1.0)
    if tid in (14,15,17): purity_mul=1.0
    price=max(1,int(math.ceil(raw*purity_mul)))

    # V61: giá thành phẩm chế tạo có sàn 155% tổng giá mua nguyên liệu.
    # NPC thu mua lại 70%, nên 1.55 x 0.70 = 1.085: thành công vẫn bù nguyên liệu và có biên khoảng 8.5% trước rủi ro thất bại.
    material_total=0
    if tid==10:
        recipe=await (await db._conn.execute(
            'SELECT nguyen_lieu FROM dan_duoc_cong_thuc WHERE dan_id=? AND trang_thai=1 ORDER BY id LIMIT 1',
            (int(item['id_vp']),)
        )).fetchone()
        if recipe:
            for req in _j(recipe['nguyen_lieu'],[]):
                mid=int(req.get('thao_duoc_id') or 0); qty=max(1,int(req.get('so_luong',1) or 1))
                md=await db.def_fetchone('SELECT * FROM vat_pham_dinh_nghia WHERE id_vp=?',(mid,))
                if md:
                    mpid=max(1,int(req.get('do_tinh_khiet_toi_thieu') or 1))
                    material_total += (await _price_for(db,dict(md),mpid))*qty
    elif tid in (1,2,3,4,5,6):
        recipe=await (await db._conn.execute(
            'SELECT nguyen_lieu FROM luyen_khi_cong_thuc WHERE thanh_pham_id=? AND trang_thai=1 ORDER BY id LIMIT 1',
            (int(item['id_vp']),)
        )).fetchone()
        if recipe:
            for req in _j(recipe['nguyen_lieu'],[]):
                mid=int(req.get('vat_pham_id') or 0); qty=max(1,int(req.get('so_luong',1) or 1))
                md=await db.def_fetchone('SELECT * FROM vat_pham_dinh_nghia WHERE id_vp=?',(mid,))
                if md:
                    mpid=max(1,int(req.get('do_tinh_khiet_toi_thieu') or 1))
                    material_total += (await _price_for(db,dict(md),mpid))*qty
    if material_total>0:
        price=max(price,int(math.ceil(material_total*1.55)))
    return price


async def ensure_city_stock(db,user_id,tab_id=None):
    # V70: tự dọn mọi bản 60902 legacy để shop không hiện bản 100k/giá ký bán.
    await db._conn.execute('DELETE FROM shop_thanh_stock WHERE temp_id=?', (TUTORIAL_BOOK_ID,))
    await db._conn.execute('DELETE FROM shop_nguoi_choi_ban WHERE temp_id=?', (TUTORIAL_BOOK_ID,))
    city=await _current_city(db,user_id)
    if not city:
        return None
    cycle,next_reset=shop_cycle_info()
    max_grade=max(1,min(MAX_SHOP_GRADE,int(city['pham_cap_toi_da_shop'] or city['cap_thanh'] or 1)))
    tabs_sql='SELECT * FROM tab_shop WHERE is_active=1 AND id_tab_shop>=101'
    args=[]
    if tab_id is not None:
        tabs_sql+=' AND id_tab_shop=?'; args.append(int(tab_id))
    tabs=[dict(x) for x in await (await db._conn.execute(tabs_sql,args)).fetchall()]
    now=int(time.time())
    for tab in tabs:
        tab_no=int(tab['id_tab_shop'])
        is_mineral_tab=(str(tab.get('key') or '')=='khoang_vat' and str(tab.get('menu_key') or '')=='mua_khoang_vat')
        target_count=2 if tab_no in DONG_PHU_TAB_IDS else (SHOP_ITEM_COUNT+1 if is_mineral_tab else SHOP_ITEM_COUNT)
        cnt=await (await db._conn.execute('SELECT COUNT(*) n FROM shop_thanh_stock WHERE cycle_key=? AND thanh_id=? AND tab_id=?',(cycle,int(city['id']),tab_no))).fetchone()
        if int(cnt['n'] or 0)==target_count:
            continue
        await db._conn.execute('DELETE FROM shop_thanh_stock WHERE cycle_key=? AND thanh_id=? AND tab_id=?',(cycle,int(city['id']),tab_no))
        candidates=await _candidate_items(db,tab,max_grade)
        if not candidates:
            continue

        # Động Phủ Các: đúng 2 vật phẩm mỗi loại/ngày. Phẩm chất của template là cố định,
        # giá và loại tiền lấy từ bảng cấu hình Động Phủ thay vì công thức shop trang bị.
        if tab_no in DONG_PHU_TAB_IDS:
            random.shuffle(candidates)
            for item in candidates[:target_count]:
                cfg=await (await db._conn.execute('SELECT * FROM dong_phu_vat_pham_cau_hinh WHERE temp_id=? AND active=1',(int(item['id_vp']),))).fetchone()
                if not cfg:
                    continue
                pid=int(cfg['do_tinh_khiet_id']); pct=representative_purity(pid)
                await db._conn.execute('''INSERT INTO shop_thanh_stock(cycle_key,thanh_id,tab_id,temp_id,pham_cap_id,do_tinh_khiet_id,do_tinh_khiet,cost,vp_mua,so_luong_con,created_at,random_opts_json)
                  VALUES(?,?,?,?,?,?,?,?,?,1,?,'[]')''',(cycle,int(city['id']),tab_no,int(item['id_vp']),int(item['pham_cap_id'] or 1),pid,pct,int(cfg['gia']),int(cfg['vp_mua']),now))
            continue

        # Shop thường giữ 10 slot như cơ chế cũ.
        grade_groups=defaultdict(list)
        for x in candidates: grade_groups[int(x['pham_cap_id'])].append(x)
        unique_mode=len(candidates)>=SHOP_ITEM_COUNT
        for _ in range(SHOP_ITEM_COUNT):
            grades=sorted(g for g,rows in grade_groups.items() if rows)
            if not grades:
                for x in candidates: grade_groups[int(x['pham_cap_id'])].append(x)
                grades=sorted(grade_groups)
            grade_weights=[max(1, 11-(max_grade-g)*2) for g in grades]
            g=int(random.choices(grades,weights=grade_weights,k=1)[0])
            item=random.choice(grade_groups[g])
            if unique_mode:
                grade_groups[g].remove(item)
            pid,pct=roll_purity(SHOP_PURITY_WEIGHTS)
            if int(item['type']) in (14,15,17):
                pid,pct=1,20
            random_opts=[]
            if int(item['type']) in (1,2,3,4,5,6) and pid>=3:
                from .forging_service import _roll_forge_affixes
                random_opts=await _roll_forge_affixes(db,g,pid)
            cost=await _price_for(db,item,pid,random_opts)
            await db._conn.execute('''INSERT INTO shop_thanh_stock(cycle_key,thanh_id,tab_id,temp_id,pham_cap_id,do_tinh_khiet_id,do_tinh_khiet,cost,vp_mua,so_luong_con,created_at,random_opts_json)
              VALUES(?,?,?,?,?,?,?,?,900001,?,?,?)''',(cycle,int(city['id']),tab_no,int(item['id_vp']),g,pid,pct,cost,(10000 if int(item['type'])==10 else (10 if int(item['type']) in SHOP_STOCK_TEN_TYPES else 1)),now,json.dumps(random_opts,ensure_ascii=False,separators=(',',':'))))

        # V64: quầy Khoáng vật luôn có thêm Đá Cường Hóa cố định.
        # Đây là slot riêng ngoài 10 khoáng vật ngẫu nhiên, trữ lượng 1.000.000 mỗi chu kỳ shop.
        if is_mineral_tab:
            stone=await db.get_dinh_nghia_vat_pham(ENHANCE_STONE_ID)
            if stone:
                await db._conn.execute('''INSERT INTO shop_thanh_stock(cycle_key,thanh_id,tab_id,temp_id,pham_cap_id,do_tinh_khiet_id,do_tinh_khiet,cost,vp_mua,so_luong_con,created_at,random_opts_json)
                  VALUES(?,?,?,?,?,?,?,?,900001,?,?,?)''',
                  (cycle,int(city['id']),tab_no,ENHANCE_STONE_ID,1,1,20,ENHANCE_STONE_SHOP_PRICE,ENHANCE_STONE_SHOP_STOCK,now,'[]'))
    await db._conn.commit()
    return {'city':dict(city),'cycle_key':cycle,'next_reset':next_reset,'max_grade':max_grade}


async def quote_instance_price(db, item: dict) -> int:
    # Giá mua đầy đủ của một instance, dùng chung khi người chơi bán lại cho thành trì.
    dn=await db.get_dinh_nghia_vat_pham(int(item.get('id_vp',-1)))
    if not dn:return 0
    pid=int(item.get('do_tinh_khiet_id') or dn['do_tinh_khiet_id'] or 1)
    base=item.get('base_opts') if isinstance(item.get('base_opts'),list) else await db.get_option_mac_dinh(int(dn['id_vp']))
    rnd=item.get('random_opts') if isinstance(item.get('random_opts'),list) else []
    # Legacy instance: tách phần vượt default thành random option.
    if not rnd and item.get('opts'):
        bm={int(x.get('id',0)):float(x.get('value',0) or 0) for x in base}
        for x in item.get('opts') or []:
            oid=int(x.get('id',0)); val=float(x.get('value',0) or 0); extra=val-bm.get(oid,0.0)
            if oid!=11 and abs(extra)>1e-9:rnd.append({'id':oid,'value':extra})
    cap=0
    for x in item.get('opts') or []:
        if int(x.get('id',0))==11:cap=max(cap,int(float(x.get('value',0) or 0)))
    grade=int(item.get('pham_cap_id') or dn['pham_cap_id'] or 1)
    # Cường hóa làm giá tăng đúng theo chỉ số thật: base dùng hệ số cấu hình, random Thượng/Cực +1%/cấp.
    extra=[]
    if cap>0 and int(dn['type']) in (1,2,3,4,5,6):
        ecfg=await (await db._conn.execute('SELECT he_so_tang_chi_so FROM cau_hinh_cuong_hoa WHERE cap=? AND pham_cap_id=?',(cap,grade))).fetchone()
        bmul=float(ecfg['he_so_tang_chi_so']) if ecfg else round(1.0+cap*0.03+max(0,cap-10)*0.005,4)
        for x in base:
            oid=int(x.get('id',0)); val=float(x.get('value',0) or 0)
            if oid!=11 and bmul>1:extra.append({'id':oid,'value':val*(bmul-1)})
        rmul=(1.0+cap*.01) if pid>=3 else 1.0
        for x in rnd:
            oid=int(x.get('id',0)); val=float(x.get('value',0) or 0)
            if oid!=11:extra.append({'id':oid,'value':val*rmul})
    else:
        extra=[dict(x) for x in rnd if int(x.get('id',0))!=11]
    return await _price_for(db,dict(dn),pid,extra)


def _item_stat_map(base_opts, random_opts):
    om=defaultdict(float)
    for x in list(base_opts or [])+list(random_opts or []):
        try:om[int(x.get('id',x.get('id_chi_so',0)) or 0)] += float(x.get('value',x.get('gia_tri',0)) or 0)
        except Exception:pass
    return om


async def _player_shop_rows(db, user_id, tabs, tab_id, player_order, realm_names):
    if tab_id is not None:
        tabs=[x for x in tabs if int(x['id_tab_shop'])==int(tab_id)]
    if not tabs:return []
    type_to_tabs=defaultdict(list)
    for t in tabs:type_to_tabs[int(t.get('type_vp_id') or 0)].append(t)
    rows=await (await db._conn.execute('''SELECT l.*,v.ten,v.key,v.type,v.mo_ta,v.cho_phep_stack,t.mo_ta AS loai_hien_thi,t.ten_type AS loai,
      pc.ten AS pham_cap_ten,q.ten AS do_tinh_khiet_ten,q.ma_mau AS do_tinh_khiet_mau,tr.linh_vuc AS tran_phap_linh_vuc
      FROM shop_nguoi_choi_ban l JOIN vat_pham_dinh_nghia v ON v.id_vp=l.temp_id
      LEFT JOIN type_vp t ON t.id_type=v.type LEFT JOIN pham_cap_vat_pham pc ON pc.id=v.pham_cap_id
      LEFT JOIN do_tinh_khiet_vat_pham q ON q.id=v.do_tinh_khiet_id
      LEFT JOIN tran_phap tr ON tr.id_tran_phap=v.tran_phap_id
      WHERE l.so_luong_con>0 ORDER BY l.created_at DESC,l.id DESC LIMIT 300''')).fetchall()
    out=[]
    for rr in rows:
        d=dict(rr)
        # Sách tutorial không bao giờ được phép đi qua shop ký bán.
        if int(d.get('temp_id') or 0) == TUTORIAL_BOOK_ID:
            continue
        compatible=type_to_tabs.get(int(d['type']),[])
        if int(d.get('type') or 0)==12:
            domain=str(d.get('tran_phap_linh_vuc') or '')
            compatible=[t for t in compatible if (str(t.get('menu_key'))=='mua_tran_dan' and domain=='luyen_dan') or (str(t.get('menu_key'))=='mua_tran_khi' and domain=='luyen_khi')]
        if not compatible:continue
        item=_j(d.get('item_json'),{})
        grade=int(item.get('pham_cap_id') or d.get('pham_cap_id') or 1)
        pid=int(item.get('do_tinh_khiet_id') or d.get('do_tinh_khiet_id') or 1)
        pct=int(item.get('do_tinh_khiet') or representative_purity(pid))
        q=PURITY.get(pid,PURITY[1]);base=item.get('base_opts') or await db.get_option_mac_dinh(int(d['temp_id']));rnd=item.get('random_opts') or []
        om=_item_stat_map(base,rnd)
        for t in compatible:
            out.append({'shop_id':-int(d['id']),'tab_id':int(t['id_tab_shop']),'temp_id':int(d['temp_id']),'type':int(d['type']),'key':d['key'],'ten':d['ten'],
              'slot':d['loai_hien_thi'] or d['loai'],'pham_cap_id':grade,'pham_cap_ten':await _grade_name_inline(db,grade),
              'do_tinh_khiet_id':pid,'do_tinh_khiet':pct,'do_tinh_khiet_ten':q['name'],'do_tinh_khiet_mau':q['color'],'pham_cap_mau':'#d7d7d7',
              'atk':om.get(3,0),'atk_percent':om.get(4,0),'def':om.get(5,0),'def_percent':om.get(6,0),'hp':om.get(1,0),'hp_percent':om.get(2,0),
              'speed':om.get(7,0),'speed_percent':om.get(8,0),'crit':om.get(9,0),'crit_damage':om.get(10,0),'random_opts':rnd,
              'price':int(d['cost']),'currency':'Linh Thạch','vp_mua':900001,'mo_ta':str(d.get('mo_ta') or ''),'stock':int(d['so_luong_con']),
              'required_realm_order':required_realm_order_for_grade(grade),'required_realm_name':realm_names.get(required_realm_order_for_grade(grade),'Cảnh giới cao hơn'),
              'can_buy':player_order>=required_realm_order_for_grade(grade),'player_sold':True,'stackable':bool(int(d.get('cho_phep_stack') or 0))})
    return out


async def _grade_name_inline(db, grade):
    r=await db.def_fetchone('SELECT ten FROM pham_cap_vat_pham WHERE id=?',(int(grade),))
    return str(r['ten']) if r else f'Phẩm cấp {grade}'


async def _tutorial_book_offer_active(db,user_id:int) -> bool:
    p=await db.get_player(user_id)
    if not p:return False
    try: state=json.loads(p['nhiem_vu_cot_truyen_json'] or '{}')
    except Exception: state={}
    qr=await (await db._conn.execute("SELECT id FROM nhiem_vu_cot_truyen WHERE key='nv_mua_sach' LIMIT 1")).fetchone()
    if not qr:return False
    qs=state.get(str(int(qr['id'])),{})
    if int(qs.get('trang_thai',0) or 0)!=1:return False
    learned,_=await db._get_kn_state(user_id)
    if TUTORIAL_BOOK_SKILL_KEY in {str(x[0]) for x in learned if x}:return False
    try: inv=json.loads(p['nhan_khong_gian'] or '[]')
    except Exception: inv=[]
    if any(int(x.get('id_vp',-1))==TUTORIAL_BOOK_ID for x in inv):return False
    return True

async def _tutorial_book_payload(db,user_id:int):
    if not await _tutorial_book_offer_active(db,user_id):return None
    dn=await db.get_dinh_nghia_vat_pham(TUTORIAL_BOOK_ID)
    if not dn:return None
    return {
      'shop_id':TUTORIAL_BOOK_SHOP_ID,'tab_id':TUTORIAL_BOOK_TAB_ID,'temp_id':TUTORIAL_BOOK_ID,'type':15,
      'key':str(dn['key']),'ten':str(dn['ten']),'slot':'Sách kỹ năng','pham_cap_id':1,'pham_cap_ten':'Phàm cấp',
      'do_tinh_khiet_id':1,'do_tinh_khiet':20,'do_tinh_khiet_ten':'Hạ phẩm','do_tinh_khiet_mau':'#f4f4f4','pham_cap_mau':'#d7d7d7',
      'atk':0,'atk_percent':0,'def':0,'def_percent':0,'hp':0,'hp_percent':0,'speed':0,'speed_percent':0,'crit':0,'crit_damage':0,
      'random_opts':[],'price':100,'currency':'Linh Thạch','vp_mua':900001,'mo_ta':str(dn['mo_ta'] or ''),'stock':1,
      'required_realm_order':1,'required_realm_name':'Thối Thể','can_buy':True,'stackable':False,'tutorial_offer':True
    }

async def city_shop_payload(db,user_id,tab_id=None):
    meta=await ensure_city_stock(db,user_id,tab_id)
    if not meta:
        return {'tabs':[],'items':[],'next_reset':None}
    tabs=[dict(x) for x in await (await db._conn.execute('SELECT * FROM tab_shop WHERE is_active=1 AND id_tab_shop>=101 ORDER BY thu_tu,id_tab_shop')).fetchall()]
    sql='''SELECT s.*,v.ten,v.key,v.type,v.mo_ta,v.cho_phep_stack,t.mo_ta AS loai_hien_thi,t.ten_type AS loai,pc.ten AS pham_cap_ten,q.ten AS do_tinh_khiet_ten,q.ma_mau AS do_tinh_khiet_mau,c.ten AS tien_te
           FROM shop_thanh_stock s JOIN vat_pham_dinh_nghia v ON v.id_vp=s.temp_id
           LEFT JOIN type_vp t ON t.id_type=v.type LEFT JOIN pham_cap_vat_pham pc ON pc.id=s.pham_cap_id
           LEFT JOIN do_tinh_khiet_vat_pham q ON q.id=s.do_tinh_khiet_id JOIN vat_pham_dinh_nghia c ON c.id_vp=s.vp_mua
           WHERE s.cycle_key=? AND s.thanh_id=? AND s.so_luong_con>0'''
    args=[meta['cycle_key'],int(meta['city']['id'])]
    if tab_id is not None:
        sql+=' AND s.tab_id=?';args.append(int(tab_id))
    sql+=' ORDER BY s.tab_id,s.id'
    p=await db.get_player(user_id)
    rr=await db.def_fetchone('SELECT realm_order,name FROM cultivation_realm WHERE id=?',(int(p['cultivation_realm_id']),)) if p else None
    player_order=int(rr['realm_order'] if rr else 1); player_max_grade=max_grade_for_realm_order(player_order)
    realm_names={int(x['realm_order']):str(x['name']) for x in await (await db._conn.execute('SELECT realm_order,name FROM cultivation_realm')).fetchall()}
    out=[]
    for r in await (await db._conn.execute(sql,args)).fetchall():
        d=dict(r); opts=await db.get_option_mac_dinh(int(d['temp_id'])); random_opts=_j(d.get('random_opts_json'),[])
        om=defaultdict(float)
        for x in list(opts)+list(random_opts):
            om[int(x.get('id',x.get('id_chi_so',0)) or 0)] += float(x.get('value',x.get('gia_tri',0)) or 0)
        out.append({'shop_id':int(d['id']),'tab_id':int(d['tab_id']),'temp_id':int(d['temp_id']),'type':int(d['type']),'key':d['key'],'ten':d['ten'],
                    'slot':d['loai_hien_thi'] or d['loai'],'pham_cap_id':int(d['pham_cap_id']),'pham_cap_ten':d['pham_cap_ten'],
                    'do_tinh_khiet_id':int(d['do_tinh_khiet_id']),'do_tinh_khiet':int(d['do_tinh_khiet']),
                    'do_tinh_khiet_ten':d['do_tinh_khiet_ten'],'do_tinh_khiet_mau':d['do_tinh_khiet_mau'],
                    'pham_cap_mau':'#d7d7d7','atk':om.get(3,0),'atk_percent':om.get(4,0),'def':om.get(5,0),'def_percent':om.get(6,0),'hp':om.get(1,0),'hp_percent':om.get(2,0),'speed':om.get(7,0),'speed_percent':om.get(8,0),'crit':om.get(9,0),'crit_damage':om.get(10,0),
                    'cultivate_cd_reduction':om.get(30,0),'retreat_exp_bonus':om.get(31,0),'regen_amount_bonus':om.get(32,0),'regen_speed_bonus':om.get(33,0),'respawn_hp_bonus':om.get(34,0),'home_luck_bonus':om.get(35,0),'random_opts':random_opts,
                    'price':int(d['cost']),'currency':str(d.get('tien_te') or 'Linh Thạch'),'vp_mua':int(d['vp_mua']),'mo_ta':str(d.get('mo_ta') or ''),
                    'stock':int(d['so_luong_con']),'required_realm_order':required_realm_order_for_grade(int(d['pham_cap_id'])),
                    'required_realm_name':realm_names.get(required_realm_order_for_grade(int(d['pham_cap_id'])),'Cảnh giới cao hơn'),
                    'can_buy':player_order>=required_realm_order_for_grade(int(d['pham_cap_id'])),'stackable':bool(int(d.get('cho_phep_stack') or 0))})
    out.extend(await _player_shop_rows(db,user_id,tabs,tab_id,player_order,realm_names))
    if tab_id is None or int(tab_id)==TUTORIAL_BOOK_TAB_ID:
        tutorial_offer=await _tutorial_book_payload(db,user_id)
        if tutorial_offer: out.insert(0,tutorial_offer)
    return {'tabs':tabs,'items':out,'next_reset':meta['next_reset'],'city':meta['city'],'pham_cap_toi_da_shop':meta['max_grade'],'pham_cap_toi_da_nguoi_choi':player_max_grade,'player_realm_order':player_order}


async def _grant_bought_item(db, user_id, item, dn, quantity=1):
    inv=await db._get_player_items(user_id,'nhan_khong_gian')
    quantity=max(1,int(quantity or 1)); item=dict(item); item['vp_key']='vp_'+uuid.uuid4().hex; item['so_luong']=quantity
    if int(dn['cho_phep_stack'] or 0):
        sig=json.dumps(item.get('opts',[]),sort_keys=True,separators=(',',':'))
        for x in inv:
            if int(x.get('id_vp',-1))==int(item['id_vp']) and int(x.get('pham_cap_id') or dn['pham_cap_id'] or 1)==int(item.get('pham_cap_id') or 1) and int(x.get('do_tinh_khiet_id') or dn['do_tinh_khiet_id'] or 1)==int(item.get('do_tinh_khiet_id') or 1) and int(x.get('do_tinh_khiet') or dn['do_tinh_khiet'] or 20)==int(item.get('do_tinh_khiet') or 20) and json.dumps(x.get('opts',[]),sort_keys=True,separators=(',',':'))==sig:
                x['so_luong']=int(x.get('so_luong',1))+quantity
                await db._save_json_items(user_id,'nhan_khong_gian',inv,commit=False);return
        inv.append(item)
    else:
        item['so_luong']=1;inv.append(item)
        for _ in range(1,quantity):
            clone=dict(item);clone['vp_key']='vp_'+uuid.uuid4().hex;inv.append(clone)
    await db._save_json_items(user_id,'nhan_khong_gian',inv,commit=False)


async def buy_city_stock(db,user_id,shop_id,quantity=1):
    """Mua vật phẩm với kiểm tra stock + tiền + inventory trong một transaction.

    V72.2 khóa inventory theo player và trừ stock bằng UPDATE có điều kiện để
    hai request đồng thời không thể mua quá số lượng còn lại.
    """
    async with inventory_lock(int(user_id)):
        city=await _current_city(db,user_id)
        if not city:return False,'Bạn không đứng trong thành trì.'
        quantity=max(1,int(quantity or 1));cycle,_=shop_cycle_info()
        is_tutorial=int(shop_id)==TUTORIAL_BOOK_SHOP_ID
        is_player=int(shop_id)<0 and not is_tutorial
        if is_tutorial:
            if quantity!=1:return False,'Công pháp nhập môn chỉ có thể mua 1 quyển.'
            if not await _tutorial_book_offer_active(db,user_id):return False,'Công pháp nhiệm vụ hiện không còn được bày bán.'

        try:
            await db._conn.execute('BEGIN IMMEDIATE')
            # Reload player và listing SAU BEGIN để không dùng snapshot cũ.
            p=await (await db._conn.execute('SELECT user_id,cultivation_realm_id,linh_thach,nhan_khong_gian FROM nguoi_choi WHERE user_id=?',(int(user_id),))).fetchone()
            if not p: raise ValueError('Không tìm thấy nhân vật.')

            if is_tutorial:
                listing={'id':0,'tab_id':TUTORIAL_BOOK_TAB_ID,'pham_cap_id':1,'do_tinh_khiet_id':1,'do_tinh_khiet':20,
                         'vp_mua':900001,'so_luong_con':1,'random_opts_json':'[]','item_json':'{}','seller_user_id':0}
                temp_id=TUTORIAL_BOOK_ID;unit_cost=100;grade=1;currency_id=900001
            elif is_player:
                listing=await (await db._conn.execute('SELECT * FROM shop_nguoi_choi_ban WHERE id=? AND so_luong_con>0',(-int(shop_id),))).fetchone()
                if not listing: raise ValueError('Vật phẩm người chơi bán đã hết hoặc không còn tồn tại.')
                temp_id=int(listing['temp_id']);unit_cost=int(listing['cost']);grade=int(_j(listing['item_json'],{}).get('pham_cap_id') or 1);currency_id=900001
            else:
                listing=await (await db._conn.execute('SELECT * FROM shop_thanh_stock WHERE id=? AND cycle_key=? AND thanh_id=? AND so_luong_con>0',(int(shop_id),cycle,int(city['id'])))).fetchone()
                if not listing: raise ValueError('Vật phẩm đã hết hoặc cửa hàng vừa reset.')
                temp_id=int(listing['temp_id']);unit_cost=int(listing['cost']);grade=int(listing['pham_cap_id']);currency_id=int(listing['vp_mua'] or 900001)

            stock=int(listing['so_luong_con'])
            if quantity>stock: raise ValueError(f'Cửa hàng chỉ còn {stock} vật phẩm.')

            rr=await db.def_fetchone('SELECT realm_order,name FROM cultivation_realm WHERE id=?',(int(p['cultivation_realm_id']),));ro=int(rr['realm_order'] if rr else 1)
            is_home_tab=(not is_player and int(listing['tab_id']) in DONG_PHU_TAB_IDS)
            if not is_home_tab and ro<required_realm_order_for_grade(grade):
                need=required_realm_order_for_grade(grade);nr=await db.def_fetchone('SELECT name FROM cultivation_realm WHERE realm_order=?',(need,))
                raise ValueError(f"Cảnh giới chưa đủ. Cần tối thiểu {nr['name'] if nr else 'cảnh giới cao hơn'}.")

            cost=unit_cost*quantity
            inv=db._json_list(p['nhan_khong_gian'])
            currency=await db.get_dinh_nghia_vat_pham(currency_id);currency_name=str(currency['ten'] if currency else 'Tiền tệ')
            if currency_id==900001:
                if _currency_total(inv,int(p['linh_thach'] or 0))<cost: raise ValueError(f'Không đủ {currency_name}. Cần {cost:,}.')
                new_inv,new_lt,_=_spend_currency_without_auto_upgrade(inv,int(p['linh_thach'] or 0),cost)
            else:
                have=sum(max(0,int(x.get('so_luong',0) or 0)) for x in inv if int(x.get('id_vp',-1))==currency_id)
                if have<cost: raise ValueError(f'Không đủ {currency_name}. Cần {cost:,}, hiện có {have:,}.')
                new_inv=[dict(x) for x in inv];remain=cost
                for item_cur in list(new_inv):
                    if remain<=0:break
                    if int(item_cur.get('id_vp',-1))!=currency_id:continue
                    q=max(0,int(item_cur.get('so_luong',0) or 0));take=min(q,remain);q-=take;remain-=take
                    if q<=0:new_inv.remove(item_cur)
                    else:item_cur['so_luong']=q
                if remain>0: raise ValueError(f'Không đủ {currency_name}.')
                new_lt=int(p['linh_thach'] or 0)

            dn=await db.get_dinh_nghia_vat_pham(temp_id)
            if not dn: raise ValueError('Định nghĩa vật phẩm không tồn tại.')
            if not int(dn['cho_phep_stack'] or 0) and quantity>1: raise ValueError('Vật phẩm này không cộng dồn, mỗi lần chỉ có thể mua 1 món.')

            # Giữ stock trước; mọi thay đổi sẽ rollback nếu bước sau lỗi.
            if is_player:
                cur=await db._conn.execute('UPDATE shop_nguoi_choi_ban SET so_luong_con=so_luong_con-? WHERE id=? AND so_luong_con>=?',(quantity,int(listing['id']),quantity))
                if int(cur.rowcount or 0)!=1: raise ValueError('Vật phẩm vừa được người khác mua hết.')
            elif not is_tutorial:
                cur=await db._conn.execute('UPDATE shop_thanh_stock SET so_luong_con=so_luong_con-? WHERE id=? AND so_luong_con>=?',(quantity,int(listing['id']),quantity))
                if int(cur.rowcount or 0)!=1: raise ValueError('Vật phẩm vừa được người khác mua hết.')

            await db._conn.execute('UPDATE nguoi_choi SET linh_thach=?,nhan_khong_gian=?,inventory_version=COALESCE(inventory_version,0)+1 WHERE user_id=?',(new_lt,json.dumps(new_inv,ensure_ascii=False,separators=(',',':')),int(user_id)))

            if is_player:
                item=_j(listing['item_json'],{});item['id_vp']=temp_id
                await _grant_bought_item(db,user_id,item,dn,quantity)
            else:
                opts=await db.get_option_mac_dinh(temp_id)
                item={'vp_key':'vp_'+uuid.uuid4().hex,'id_vp':temp_id,'so_luong':quantity,'opts':[dict(x) for x in opts],'base_opts':[dict(x) for x in opts],'random_opts':[],'pham_cap_id':int(listing['pham_cap_id']),'do_tinh_khiet_id':int(listing['do_tinh_khiet_id']),'do_tinh_khiet':int(listing['do_tinh_khiet'])}
                if int(dn['type']) in (1,2,3,4,5,6):
                    random_opts=_j(listing['random_opts_json'],[]) if hasattr(listing,'keys') and 'random_opts_json' in listing.keys() else []
                    item['random_opts']=[dict(x) for x in random_opts];item['opts']=[dict(x) for x in opts]+[dict(x) for x in random_opts]
                await _grant_bought_item(db,user_id,item,dn,quantity)

            await db._conn.commit()
            return True,f"Đã mua {quantity} {dn['ten']} với giá {cost:,} {currency_name}."
        except Exception as e:
            await db._conn.rollback()
            return False,str(e)


async def profession_info(db,user_id,kind,commit=True):
    # Chỉ ghi khi row chưa tồn tại; tránh COMMIT vô ích mỗi lần mở giao diện nghề.
    r=await (await db._conn.execute('SELECT * FROM nghe_nghiep_tu_vi WHERE user_id=? AND loai=?',(user_id,kind))).fetchone()
    if not r:
        await db._conn.execute('INSERT OR IGNORE INTO nghe_nghiep_tu_vi(user_id,loai) VALUES(?,?)',(user_id,kind))
        if commit:
            await db._conn.commit()
        r=await (await db._conn.execute('SELECT * FROM nghe_nghiep_tu_vi WHERE user_id=? AND loai=?',(user_id,kind))).fetchone()
    cfg=await (await db._conn.execute('SELECT * FROM cau_hinh_nghe_nghiep WHERE cap=? AND loai=?',(int(r['cap']),kind))).fetchone()
    return {'loai':kind,'cap':int(r['cap']),'rank_name':profession_rank_name(int(r['cap']),kind),'exp':int(r['exp']),'exp_can':int(cfg['exp_can'] if cfg else 1),'busy_until':int(r['busy_until'] or 0),'remaining':max(0,int(r['busy_until'] or 0)-int(time.time()))}


async def ensure_profession_ready(db,user_id,kind):
    info=await profession_info(db,user_id,kind)
    return info['remaining']<=0,info


async def craft_duration(db,formation_item_or_id,kind):
    minutes=0.0;pct=0.0
    if formation_item_or_id:
        tid=None
        if isinstance(formation_item_or_id,dict): tid=formation_item_or_id.get('tran_phap_id')
        else: tid=formation_item_or_id
        if tid:
            tr=await (await db._conn.execute('SELECT opts,linh_vuc FROM tran_phap WHERE id_tran_phap=?',(int(tid),))).fetchone()
            if tr and str(tr['linh_vuc'])==kind:
                opts=_j(tr['opts'],[])
                oid_min=24 if kind=='luyen_dan' else 26; oid_pct=25 if kind=='luyen_dan' else 27
                for x in opts:
                    if int(x.get('id',0))==oid_min:minutes+=float(x.get('value',0))
                    if int(x.get('id',0))==oid_pct:pct+=float(x.get('value',0))
    sec=max(60,int(round(max(60,1800-minutes*60)*(1-max(0,min(80,pct))/100.0))))
    return sec


async def finish_craft_profession(db,user_id,kind,duration_seconds,commit=True):
    info=await profession_info(db,user_id,kind,commit=False); lvl=info['cap']
    cfg=await (await db._conn.execute('SELECT * FROM cau_hinh_nghe_nghiep WHERE cap=? AND loai=?',(lvl,kind))).fetchone()
    gain=random.randint(int(cfg['exp_min']),int(cfg['exp_max'])) if cfg else random.randint(180,320)
    exp=info['exp']+gain; cap=lvl
    while cap<100:
        cc=await (await db._conn.execute('SELECT exp_can FROM cau_hinh_nghe_nghiep WHERE cap=? AND loai=?',(cap,kind))).fetchone()
        need=int(cc['exp_can'] if cc else 10**18)
        if exp<need: break
        exp-=need; cap+=1
    busy=int(time.time())+max(60,int(duration_seconds))
    await db._conn.execute('UPDATE nghe_nghiep_tu_vi SET cap=?,exp=?,busy_until=?,tong_lan=tong_lan+1 WHERE user_id=? AND loai=?',(cap,exp,busy,user_id,kind))
    if commit:
        await db._conn.commit()
    return {'exp_nhan':gain,'cap':cap,'exp':exp,'busy_until':busy,'duration_seconds':int(duration_seconds)}


# V62: tỷ lệ Tiến hóa phụ thuộc phẩm cấp trang bị và MỐC tinh khiết đích.
# Càng gần Cực phẩm và phẩm cấp càng cao thì càng khó. Thất bại mất nguyên liệu,
# không giảm độ tinh khiết. Giá trị trả về là phần trăm 0..100.
def _evolution_success_rate(grade:int, next_pct:int) -> float:
    g=max(1,min(11,int(grade or 1)))
    nxt=max(1,min(120,int(next_pct or 1)))
    bands=[
        (1,39,92.0),     # Hạ phẩm
        (40,69,82.0),    # Trung phẩm
        (70,100,66.0),   # Thượng phẩm
        (101,110,45.0),  # vừa bước vào Cực phẩm
        (111,120,36.0),  # mốc Cực phẩm cao nhất
    ]
    lo,hi,base=bands[-1]
    for a,b,r in bands:
        if a<=nxt<=b:
            lo,base=a,r; break
    # Trong cùng một phẩm tinh khiết, mỗi ~10% tiếp theo giảm thêm 4 điểm %.
    steps=max(0,(nxt-lo)//10)
    # Mỗi phẩm cấp vật phẩm cao hơn Phàm giảm 1.5 điểm %.
    rate=base-steps*4.0-(g-1)*1.5
    return round(max(5.0,min(95.0,rate)),2)


async def evolution_info(db,user_id,vp_key):
    inv=await db._get_player_items(user_id,'nhan_khong_gian')
    item=next((x for x in inv if str(x.get('vp_key'))==str(vp_key)),None)
    if not item:return None,'Không tìm thấy trang bị trong Nhẫn Không Gian.'
    dn=await db.get_dinh_nghia_vat_pham(int(item.get('id_vp',-1)))
    if not dn or int(dn['type']) not in (1,2,3,4,5,6):return None,'Chỉ vũ khí, trang bị và pháp bảo mới có thể tiến hóa tinh khiết.'
    pid=int(item.get('do_tinh_khiet_id') or dn['do_tinh_khiet_id'] or 1)
    pct=int(item.get('do_tinh_khiet') or representative_purity(pid))
    if pct>=120:return {'max':True,'current':120,'next':120,'materials':[],'item':item,'dn':dict(dn)},None
    formula=await (await db._conn.execute('SELECT * FROM luyen_khi_cong_thuc WHERE thanh_pham_id=? AND trang_thai=1 ORDER BY id LIMIT 1',(int(dn['id_vp']),))).fetchone()
    if not formula:return None,'Trang bị này chưa có công thức Luyện Khí gốc nên không thể tính nguyên liệu tiến hóa.'
    cfg=await (await db._conn.execute('SELECT * FROM cau_hinh_tien_cap WHERE ? BETWEEN moc_tu AND moc_den ORDER BY moc_tu DESC LIMIT 1',(pct,))).fetchone()
    mul=float(cfg['he_so_nguyen_lieu'] if cfg else 1.0)
    mats=[]
    for req in _j(formula['nguyen_lieu'],[]):
        iid=int(req.get('vat_pham_id'));qty=max(1,int(math.ceil(int(req.get('so_luong',1))*mul)))
        md=await db.get_dinh_nghia_vat_pham(iid);have=await db.dem_vat_pham(user_id,iid)
        mats.append({'id_vp':iid,'ten':md['ten'] if md else f'Item #{iid}','so_luong':qty,'dang_co':have})
    nxt=min(120,pct+10)
    grade=int(item.get('pham_cap_id') or dn['pham_cap_id'] or 1)
    success_rate=_evolution_success_rate(grade,nxt)
    return {'max':False,'current':pct,'next':nxt,'current_purity_id':purity_id_from_percent(pct),'next_purity_id':purity_id_from_percent(nxt),'materials':mats,'item':item,'dn':dict(dn),'he_so_nguyen_lieu':mul,'pham_cap_id':grade,'success_rate_percent':success_rate,'success_rate':success_rate/100.0},None


async def evolve_item(db,user_id,vp_key):
    info,err=await evolution_info(db,user_id,vp_key)
    if err:return False,err,None
    if info['max']:return False,'Vật phẩm đã đạt giới hạn Cực phẩm 120%.',info
    for m in info['materials']:
        if m['dang_co']<m['so_luong']:
            return False,f"Không đủ {m['ten']}: cần {m['so_luong']}, đang có {m['dang_co']}.",info
    # Consume original recipe minerals. Thiên Đạo Thạch remains optional manually in crafting, not required here.
    for m in info['materials']:
        if not await db.tieu_hao_vat_pham(user_id,int(m['id_vp']),int(m['so_luong'])):
            return False,f"Không thể tiêu hao {m['ten']}.",info
    # V62: nguyên liệu bị tiêu hao trước khi roll. Thất bại không tụt tinh khiết.
    success_rate=max(0.05,min(0.95,float(info.get('success_rate',0.05))))
    if random.random() > success_rate:
        return False,f"Tiến hóa thất bại ({float(info.get('success_rate_percent',success_rate*100)):.2f}% thành công). Nguyên liệu đã bị tiêu hao, độ tinh khiết giữ nguyên {int(info['current'])}%.",info
    inv=await db._get_player_items(user_id,'nhan_khong_gian')
    item=next((x for x in inv if str(x.get('vp_key'))==str(vp_key)),None)
    if not item:return False,'Trang bị đã thay đổi trong lúc tiến hóa.',None
    old=int(info['current']);new=int(info['next']);old_pid=purity_id_from_percent(old);new_pid=purity_id_from_percent(new)
    item['do_tinh_khiet']=new;item['do_tinh_khiet_id']=new_pid
    dn=info['dn']; base=item.get('base_opts') if isinstance(item.get('base_opts'),list) else await db.get_option_mac_dinh(int(dn['id_vp']))
    rnd=item.get('random_opts') if isinstance(item.get('random_opts'),list) else []
    # Crossing Trung->Thượng or Thượng->Cực grants exactly one new distinct affix.
    if (old_pid<3<=new_pid) or (old_pid<4<=new_pid):
        from .forging_service import _roll_forge_affixes
        rolled=await _roll_forge_affixes(db,int(item.get('pham_cap_id') or dn['pham_cap_id'] or 1),3)
        existing={int(x.get('id',-1)) for x in rnd}
        for x in rolled:
            if int(x.get('id',-1)) not in existing:
                rnd.append(x);break
    item['base_opts']=[dict(x) for x in base];item['random_opts']=rnd;item['opts']=[dict(x) for x in base]+[dict(x) for x in rnd]
    await db._save_json_items(user_id,'nhan_khong_gian',inv)
    final_info,_ = await evolution_info(db,user_id,vp_key)
    return True,f"Tiến hóa thành công: {old}% → {new}% ({PURITY[new_pid]['name']}).",final_info


async def resource_payload(db,user_id):
    p=await db.get_player(user_id)
    rr=await db.def_fetchone('SELECT realm_order FROM cultivation_realm WHERE id=?',(int(p['cultivation_realm_id']),)) if p else None
    grade=max_grade_for_realm_order(int(rr['realm_order'] if rr else 1))
    herb_map=await _resource_map(db,grade,'thao_duoc'); mineral_map=await _resource_map(db,grade,'khoang_vat')
    rows=await (await db._conn.execute('SELECT * FROM san_vat_state WHERE user_id=? ORDER BY slot',(user_id,))).fetchall()
    states={}
    for sr in rows:
        state=dict(sr); state['remaining']=max(0,int(state['finish_at'])-int(time.time())); state['ready']=state['remaining']==0
        if state.get('linh_thu_id'):
            pr=await (await db._conn.execute('SELECT d.ten FROM linh_thu_so_huu o JOIN linh_thu_dinh_nghia d ON d.id=o.linh_thu_id WHERE o.id=? AND o.user_id=?',(int(state['linh_thu_id']),user_id))).fetchone()
            state['linh_thu_ten']=pr['ten'] if pr else 'Linh Thú đã rời đi'
        states[str(state.get('slot') or ('pet' if state.get('linh_thu_id') else 'player'))]=state
    profession=await _resource_profession_info(db,user_id)
    try:
        from .pet_service import available_resource_pets
        resource_pets=await available_resource_pets(db,user_id)
    except Exception: resource_pets=[]
    is_vip=bool(p and int(p['isvip'] or 0)==1); state=states.get('player') or states.get('pet')
    return {'grade':grade,'profession':profession,'isvip':is_vip,'thao_duoc':{'id':herb_map['id'],'loai':'thao_duoc','ten':herb_map['ten'],'duration':int(herb_map['thoi_gian_tim_kiem'])},'khoang_vat':{'id':mineral_map['id'],'loai':'khoang_vat','ten':mineral_map['ten'],'duration':int(mineral_map['thoi_gian_tim_kiem'])},'resource_pets':resource_pets,'state':state,'states':states}

async def start_resource_search(db,user_id,kind,linh_thu_id=None):
    if kind not in ('thao_duoc','khoang_vat'): return False,'Loại Sản vật không hợp lệ.',None
    p=await db.get_player(user_id)
    if not p:return False,'Không tìm thấy nhân vật.',None
    is_vip=int(p['isvip'] or 0)==1; slot='pet' if linh_thu_id is not None else 'player'
    existing=await (await db._conn.execute('SELECT * FROM san_vat_state WHERE user_id=?',(user_id,))).fetchall()
    if not is_vip and existing:return False,'Bạn đang có một lần tìm kiếm Sản vật chưa nhận. VIP có thể đồng thời cử bản thân và 1 Linh Thú tới hai nơi.',await resource_payload(db,user_id)
    if any(str(x['slot'])==slot for x in existing):return False,('Bạn đã tự mình đi thu thập ở một nơi khác.' if slot=='player' else 'Bạn đã có 1 Linh Thú đang đi thu thập.'),await resource_payload(db,user_id)
    rr=await db.def_fetchone('SELECT realm_order FROM cultivation_realm WHERE id=?',(int(p['cultivation_realm_id']),)); grade=max_grade_for_realm_order(int(rr['realm_order'] if rr else 1)); rmap=await _resource_map(db,grade,kind); map_name=rmap['ten']; pet_name=None
    if linh_thu_id is not None:
        try:
            from .pet_service import _sync_hunger
            await _sync_hunger(db,user_id)
        except Exception: pass
        pet=await (await db._conn.execute('SELECT o.*,d.ten FROM linh_thu_so_huu o JOIN linh_thu_dinh_nghia d ON d.id=o.linh_thu_id WHERE o.id=? AND o.user_id=?',(int(linh_thu_id),user_id))).fetchone()
        if not pet:return False,'Không tìm thấy Linh Thú được chọn.',await resource_payload(db,user_id)
        if int(pet['dang_chien_dau']):return False,'Linh Thú đang đồng hành chiến đấu, hãy cho nghỉ chiến trước.',await resource_payload(db,user_id)
        if int(pet['dang_san_vat']):return False,'Linh Thú này đang đi thu thập.',await resource_payload(db,user_id)
        pet_name=str(pet['ten']); await db._conn.execute('UPDATE linh_thu_so_huu SET dang_san_vat=1 WHERE id=?',(int(linh_thu_id),))
    duration=1800; now=int(time.time()); finish=now+duration
    await db._conn.execute('INSERT INTO san_vat_state(user_id,slot,loai,map_ten,pham_cap_id,started_at,finish_at,reward_json,linh_thu_id) VALUES(?,?,?,?,?,?,?,?,?)',(user_id,slot,kind,map_name,grade,now,finish,'{}',int(linh_thu_id) if linh_thu_id is not None else None)); await db._conn.commit()
    return True,(f'Đã phái {pet_name} tới {map_name}. Thời gian cố định 30 phút.' if pet_name else f'Đã tự mình tới {map_name} thu thập. Thời gian cố định 30 phút.'),await resource_payload(db,user_id)

async def claim_resource_search(db,user_id,slot=None):
    states=await (await db._conn.execute('SELECT * FROM san_vat_state WHERE user_id=? ORDER BY slot',(user_id,))).fetchall()
    if not states:return False,'Không có Sản vật đang chờ nhận.',None
    slot=str(slot or '').strip().lower()
    if slot:
        st=next((x for x in states if str(x['slot']).lower()==slot),None)
        if not st:return False,'Không tìm thấy chuyến thu thập này.',None
    elif len(states)==1: st=states[0]
    else:return False,'Bạn có 2 chuyến thu thập. Hãy chọn nhận chuyến của bản thân hoặc Linh Thú.',await resource_payload(db,user_id)
    if int(time.time())<int(st['finish_at']):return False,f"Còn {int(st['finish_at'])-int(time.time())} giây.",await resource_payload(db,user_id)
    type_id=9 if st['loai']=='thao_duoc' else 13; grade=int(st['pham_cap_id'])
    rows=[dict(x) for x in await (await db._conn.execute('SELECT * FROM vat_pham_dinh_nghia WHERE type=? AND pham_cap_id=? AND hidden=0 AND admin_only=0 AND tao_boi_admin=0 AND id_vp NOT IN (?,?) ORDER BY id_vp',(type_id,grade,SPECIAL_MINERAL_ID,SPECIAL_HERB_ID))).fetchall()]
    if not rows: rows=[dict(x) for x in await (await db._conn.execute('SELECT * FROM vat_pham_dinh_nghia WHERE type=? AND pham_cap_id<=? AND hidden=0 AND admin_only=0 AND tao_boi_admin=0 AND id_vp NOT IN (?,?) ORDER BY pham_cap_id DESC,id_vp',(type_id,grade,SPECIAL_MINERAL_ID,SPECIAL_HERB_ID))).fetchall()]
    if not rows:return False,'Khu vực này chưa được cấu hình Sản vật.',None
    dn=random.choice(rows); pid,pct=roll_purity(RESOURCE_PURITY_WEIGHTS); prof=await _resource_profession_info(db,user_id); qty=random.randint(int(prof['qty_min']),int(prof['qty_max']))
    inv=await db._get_player_items(user_id,'nhan_khong_gian'); inv.append({'vp_key':'vp_'+uuid.uuid4().hex,'id_vp':int(dn['id_vp']),'so_luong':qty,'opts':[],'base_opts':[],'random_opts':[],'pham_cap_id':int(dn['pham_cap_id']),'do_tinh_khiet_id':pid,'do_tinh_khiet':pct}); await db._save_json_items(user_id,'nhan_khong_gian',inv,commit=False)
    await db._conn.execute('INSERT INTO lich_su_san_vat(player_id,map_ten,loai,item_id,so_luong,do_tinh_khiet_id,do_tinh_khiet,created_at) VALUES(?,?,?,?,?,?,?,?)',(user_id,str(st['map_ten']),str(st['loai']),int(dn['id_vp']),qty,pid,pct,int(time.time()))); exp_gain,new_prof=await _grant_resource_exp(db,user_id); pet_suffix=''
    if st['linh_thu_id']:
        pet=await (await db._conn.execute('SELECT d.ten FROM linh_thu_so_huu o JOIN linh_thu_dinh_nghia d ON d.id=o.linh_thu_id WHERE o.id=? AND o.user_id=?',(int(st['linh_thu_id']),user_id))).fetchone(); pet_suffix=f" · {pet['ten']} đã hoàn thành chuyến thu thập" if pet else ''; await db._conn.execute('UPDATE linh_thu_so_huu SET dang_san_vat=0 WHERE id=?',(int(st['linh_thu_id']),))
    await db._conn.execute('DELETE FROM san_vat_state WHERE user_id=? AND slot=?',(user_id,str(st['slot']))); await db._conn.commit()
    return True,f"Tìm kiếm hoàn tất: nhận {qty} {dn['ten']} · {PURITY[pid]['name']} {pct}% · Sản Vật EXP +{exp_gain:,}{pet_suffix}.",{'id_vp':int(dn['id_vp']),'ten':dn['ten'],'qty':qty,'loai':str(st['loai']),'slot':str(st['slot']),'do_tinh_khiet_id':pid,'do_tinh_khiet':pct,'do_tinh_khiet_ten':PURITY[pid]['name'],'do_tinh_khiet_mau':PURITY[pid]['color'],'exp_gain':exp_gain,'profession':new_prof}


async def craft_history(db,user_id,limit=100):
    out=[]
    rows=await (await db._conn.execute('''SELECT h.*,d.ten AS item_ten,pc.ten AS pham_cap_ten,q.ten AS tinh_khiet_ten,q.ma_mau AS tinh_khiet_mau
      FROM lich_su_luyen_dan h LEFT JOIN vat_pham_dinh_nghia d ON d.id_vp=h.dan_id
      LEFT JOIN dan_duoc_cong_thuc ct ON ct.id=h.cong_thuc_id LEFT JOIN pham_cap_vat_pham pc ON pc.id=ct.pham_cap_id
      LEFT JOIN do_tinh_khiet_vat_pham q ON q.id=h.do_tinh_khiet_dan WHERE h.player_id=? ORDER BY h.created_at DESC LIMIT ?''',(user_id,int(limit)))).fetchall()
    for r in rows:
        out.append({'kind':'luyen_dan','ket_qua':r['ket_qua'],'item_ten':r['item_ten'] or 'Không thành đan','so_luong':int(r['so_luong_nhan'] or 0),
                    'pham_cap_ten':r['pham_cap_ten'] or '','tinh_khiet_ten':r['tinh_khiet_ten'] or '','tinh_khiet_mau':r['tinh_khiet_mau'] or '#f4f4f4','created_at':int(r['created_at'])})
    rows=await (await db._conn.execute('''SELECT h.*,d.ten AS item_ten,pc.ten AS pham_cap_ten,q.ten AS tinh_khiet_ten,q.ma_mau AS tinh_khiet_mau
      FROM lich_su_luyen_khi h LEFT JOIN vat_pham_dinh_nghia d ON d.id_vp=h.thanh_pham_id
      LEFT JOIN luyen_khi_cong_thuc ct ON ct.id=h.cong_thuc_id LEFT JOIN pham_cap_vat_pham pc ON pc.id=COALESCE(ct.pham_cap_id,d.pham_cap_id)
      LEFT JOIN do_tinh_khiet_vat_pham q ON q.id=h.do_tinh_khiet_thanh_pham WHERE h.player_id=? ORDER BY h.created_at DESC LIMIT ?''',(user_id,int(limit)))).fetchall()
    for r in rows:
        out.append({'kind':'luyen_khi','ket_qua':r['ket_qua'],'item_ten':r['item_ten'] or 'Không thành khí','so_luong':int(r['so_luong_nhan'] or 0),
                    'pham_cap_ten':r['pham_cap_ten'] or '','tinh_khiet_ten':r['tinh_khiet_ten'] or '','tinh_khiet_mau':r['tinh_khiet_mau'] or '#f4f4f4','created_at':int(r['created_at'])})
    out.sort(key=lambda x:x['created_at'],reverse=True)
    return out[:int(limit)]


async def resource_history(db,user_id,limit=100):
    rows=await (await db._conn.execute('''SELECT h.*,v.ten,q.ten AS tinh_khiet_ten,q.ma_mau AS tinh_khiet_mau FROM lich_su_san_vat h
      LEFT JOIN vat_pham_dinh_nghia v ON v.id_vp=h.item_id LEFT JOIN do_tinh_khiet_vat_pham q ON q.id=h.do_tinh_khiet_id
      WHERE h.player_id=? ORDER BY h.created_at DESC LIMIT ?''',(user_id,int(limit)))).fetchall()
    return [{'map_ten':r['map_ten'],'loai':r['loai'],'item_ten':r['ten'] or f"VP #{r['item_id']}",'so_luong':int(r['so_luong']),
             'tinh_khiet_ten':r['tinh_khiet_ten'] or '','tinh_khiet_mau':r['tinh_khiet_mau'] or '#f4f4f4','do_tinh_khiet':int(r['do_tinh_khiet']),'created_at':int(r['created_at'])} for r in rows]


def match_recipe_with_wildcard(recipe_totals, selected_totals, wildcard_id):
    """True when wildcard units can cover exactly the missing required units, without extra wrong materials."""
    selected=dict(selected_totals); wild=int(selected.pop(int(wildcard_id),0));missing=0
    for iid,need in recipe_totals.items():
        have=int(selected.pop(int(iid),0));
        if have>need:return False
        missing += max(0,int(need)-have)
    if any(v>0 for v in selected.values()):return False
    return missing==wild
