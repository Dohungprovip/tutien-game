from __future__ import annotations

import json
import math
import random
import time
from typing import Any

MAX_SKILL_LEVEL = 10
MAX_ENLIGHTEN_STAGE = 4

# Kỹ năng ngừng cho học mới (quá mạnh so với cân bằng). Người đã học vẫn giữ và dùng bình thường.
# Là tiền đề trong cây Công Pháp thì nút sau không còn đòi kỹ năng này nữa.
KY_NANG_KHOA_HOC = frozenset({'thien_dao'})
KHOA_HOC_MSG = 'Kỹ năng này đã bị phong ấn, không thể lĩnh ngộ thêm.'


def bi_khoa_hoc(key) -> bool:
    return str(key or '') in KY_NANG_KHOA_HOC


# Buff trong trận: dùng lại chỉ LÀM MỚI lên mức mạnh nhất, không cộng dồn (trước đây cộng mãi theo số lần kích hoạt).
# Buff "Khí huyết"/"Nội năng" không có chỉ số tạm để cộng nên quy thành hồi phục, tối đa 25% mỗi lần.
BUFF_RESOURCE_PER_COEFF = 0.05
BUFF_RESOURCE_CAP = 0.25


def buff_effect(kind: int, skill: Any, value: float, cur: dict, base: dict) -> tuple[dict, str]:
    """Tính kết quả buff (kha_nang 2 = Thủ cho đòn kế, 3 = tăng chỉ số).

    cur: buff đang có {'atk','def','speed','crit_rate','crit_damage'}.
    base: chỉ số gốc {'atk','def','hp','hp_max','noi_nang','noi_nang_max'}.
    Trả ({khóa: giá trị MỚI}, mô tả); khóa gồm các buff trên và có thể 'hp' / 'noi_nang'.
    """
    from src.core import config
    sk = _rowdict(skill)
    value = max(0.0, float(value or 0))
    stat = 'def' if int(kind) == 2 else str(sk.get('chi_so_su_dung') or '').lower()
    if stat == 'atk' or stat not in ('def', 'toc_do', 'speed', 'ti_le_bao_kich', 'sat_thuong_bao_kich', 'hp', 'noi_nang'):
        v = min(value, max(0, config.MAX_ATK - float(base.get('atk', 0))))
        return {'atk': max(float(cur.get('atk', 0)), v)}, f'Công +{int(v):,}'
    if stat == 'def':
        v = min(value, max(0, config.MAX_DEF - float(base.get('def', 0))))
        return {'def': max(float(cur.get('def', 0)), v)}, f'Thủ +{int(v):,}'
    if stat in ('toc_do', 'speed'):
        return {'speed': max(float(cur.get('speed', 0)), value)}, f'Thân pháp +{int(value):,}'
    if stat in ('ti_le_bao_kich', 'sat_thuong_bao_kich'):
        amount = max(0.0, float(sk.get('thong_so') or 0))
        key = 'crit_rate' if stat == 'ti_le_bao_kich' else 'crit_damage'
        label = 'Tỷ lệ bạo kích' if key == 'crit_rate' else 'Sát thương bạo kích'
        return {key: max(float(cur.get(key, 0)), amount)}, f'{label} +{amount * 100:g}%'
    # hp / noi_nang: hồi phục theo % tối đa
    pct = min(BUFF_RESOURCE_CAP, BUFF_RESOURCE_PER_COEFF * max(0.0, float(sk.get('thong_so') or 0)))
    mx, now = float(base.get(f'{stat}_max', 0)), float(base.get(stat, 0))
    new = int(min(mx, now + mx * pct))
    label = 'Khí huyết' if stat == 'hp' else 'Nội năng'
    return {stat: new}, f'hồi {max(0, new - int(now)):,} {label}'


def buff_columns(res: dict, suffix: str = '', hp_col: str = 'player_hp') -> dict:
    """Đổi kết quả buff_effect sang tên cột: PvE (chien_dau_state) hoặc PvP (suffix='_1'/'_2', hp_col='hp_1')."""
    names = {'atk': 'buff_atk', 'def': 'buff_def', 'speed': 'buff_speed', 'crit_rate': 'buff_crit_rate', 'crit_damage': 'buff_crit_damage'}
    out = {names[k] + suffix: v for k, v in res.items() if k in names}
    if 'hp' in res:
        out[hp_col] = res['hp']
    return out

ELEMENTS = {
    'kim': ('Kim', 'Canh Kim Kiếm Điển', 'Kiếm ý sắc bén, thiên về phá giáp và Kiếm Ấn.'),
    'moc': ('Mộc', 'Thanh Mộc Trường Sinh Quyết', 'Sinh cơ miên trường, độc và hồi phục.'),
    'thuy': ('Thủy', 'Huyền Thủy Băng Tâm Quyết', 'Hàn khí, khống chế và đóng băng.'),
    'hoa': ('Hỏa', 'Xích Viêm Phần Thiên Quyết', 'Bạo phát, thiêu đốt và dồn sát thương.'),
    'tho': ('Thổ', 'Hậu Thổ Trấn Nhạc Kinh', 'Phòng thủ, phá giáp và trấn áp.'),
    'vo': ('Vô', 'Thái Hư Vô Cực Kinh', 'Không thuộc Ngũ Hành, linh hoạt và liên hoàn.'),
}

MANUAL_TIER_NAMES = {
    'kim': ['Canh Kim Kiếm Quyết','Bạch Đế Kiếm Kinh','Thái Bạch Chân Kinh','Vạn Kiếm Đạo Tạng','Kim Hoàng Thánh Điển'],
    'moc': ['Thanh Mộc Trường Sinh Quyết','Vạn Linh Sinh Tức Kinh','Ất Mộc Chân Giải','Kiến Mộc Thần Điển','Thanh Đế Trường Sinh Kinh'],
    'thuy': ['Huyền Thủy Quyết','Bích Hải Triều Sinh Kinh','Huyền Minh Chân Kinh','Thương Hải Đạo Điển','Hắc Đế Huyền Thủy Kinh'],
    'hoa': ['Xích Diễm Quyết','Ly Hỏa Chân Kinh','Cửu Dương Hỏa Kinh','Phần Thiên Đạo Điển','Viêm Đế Thần Kinh'],
    'tho': ['Hậu Thổ Quyết','Trấn Nhạc Chân Kinh','Huyền Hoàng Kinh','Đại Địa Đạo Tạng','Hoàng Đế Hậu Thổ Kinh'],
    'vo': ['Thái Hư Dẫn Khí Quyết','Vô Tướng Chân Kinh','Hỗn Nguyên Đạo Quyết','Thái Sơ Đạo Tạng','Vô Cực Tiên Kinh'],
}
MANUAL_TIER_REALMS = [(0,2),(3,5),(6,8),(9,11),(12,14)]
MANUAL_TIER_RARITY = ['Phàm','Địa','Thiên','Huyền','Thánh']

def manual_tier_for_realm(realm: int) -> int:
    realm=max(0,int(realm or 0))
    for i,(lo,hi) in enumerate(MANUAL_TIER_REALMS):
        if lo<=realm<=hi:return i
    return 4

BRANCHES = {
    'cuong_cong': {'ten': 'Cường Công', 'power': 1.15, 'mana': 1.10, 'cd': 0, 'mo_ta': '+15% uy lực, +10% Nội năng tiêu hao.'},
    'tinh_xao': {'ten': 'Tinh Xảo', 'power': 1.00, 'mana': 0.85, 'cd': 1, 'mo_ta': '-15% Nội năng, -1 lượt hồi chiêu.'},
    'can_bang': {'ten': 'Cân Bằng', 'power': 1.07, 'mana': 0.93, 'cd': 0, 'mo_ta': '+7% uy lực, -7% Nội năng.'},
}

STAGE_NAMES = ['Nhập Môn', 'Tiểu Thành', 'Đại Thành', 'Viên Mãn', 'Phản Phác Quy Chân']
STAGE_POWER = [0.00, 0.06, 0.14, 0.24, 0.38]
STAGE_MASTERY_NEED = [0, 260, 800, 1800, 3600]

EFFECT_DEFS = {
    'thieu_dot': ('Thiêu Đốt', 'debuff', 5, {'dot_atk_percent': 0.12}, 'Mỗi lượt nhận sát thương theo ATK người gây.'),
    'han_khi': ('Hàn Khí', 'debuff', 5, {'slow_percent': 0.05}, 'Tích tầng Hàn Khí; đủ tầng có thể bị Đóng Băng.'),
    'dong_bang': ('Đóng Băng', 'control', 1, {}, 'Mất 1 lượt hành động.'),
    'kiem_an': ('Kiếm Ấn', 'mark', 5, {}, 'Tích Kiếm Ấn; đủ tầng kích hoạt bạo phát kiếm khí.'),
    'trung_doc': ('Trúng Độc', 'debuff', 5, {'dot_atk_percent': 0.08}, 'Độc gây sát thương theo lượt và cộng dồn.'),
    'pha_giap': ('Phá Giáp', 'debuff', 3, {'def_reduce_percent': 0.12}, 'Giảm phòng ngự mục tiêu theo số tầng.'),
    'chan_nguyen': ('Chấn Nguyên', 'debuff', 3, {}, 'Ấn lực Vô hệ, tăng hiệu quả Liên Hoàn.'),
    'choang': ('Choáng', 'control', 1, {}, 'Mất 1 lượt hành động.'),
}


def _rowdict(row: Any) -> dict:
    if row is None:
        return {}
    return dict(row) if not isinstance(row, dict) else dict(row)


TAM_PHAP_TOKENS = (
    'tâm pháp', 'thần pháp', 'chân kinh', 'đạo kinh', 'tâm kinh', 'tâm quyết', 'quyết',
)


def classify_skill(row: Any) -> str:
    r = _rowdict(row)
    loai = int(r.get('loai_kn', 0) or 0)
    kind = int(r.get('kha_nang', 0) or 0)
    realm = int(r.get('canh_gioi_yeu_cau', 0) or 0)
    name = str(r.get('ten') or '').lower()
    # Tâm Pháp là kỹ năng bị động (loai_kn=1) có tên pháp môn: Quyết / Tâm Pháp / Thần Pháp / Chân Kinh...
    # Không phụ thuộc loại hiệu ứng (kha_nang): trước đây chỉ kha_nang=3 mới được tính nên nhiều Tâm Pháp bị đẩy sang Bị Động.
    # Các Thể/Bộ/Hộ Thể/Chân Thân vẫn là Bị Động. Skill chủ động cảnh giới cao được nâng thành Thần Thông.
    if loai == 1 and any(token in name for token in TAM_PHAP_TOKENS):
        return 'tam_phap'
    if loai == 0 and realm >= 10:
        return 'than_thong'
    return 'bi_dong' if loai == 1 else 'chu_dong'


def category_name(cat: str) -> str:
    return {
        'chu_dong': 'Chủ Động', 'bi_dong': 'Bị Động', 'tam_phap': 'Tâm Pháp', 'than_thong': 'Thần Thông'
    }.get(str(cat), 'Kỹ Năng')


def level_exp_need(level: int) -> int:
    level = max(1, min(MAX_SKILL_LEVEL, int(level)))
    return 120 + (level - 1) * 90 + (level - 1) ** 2 * 18


def stage_name(stage: int) -> str:
    return STAGE_NAMES[max(0, min(MAX_ENLIGHTEN_STAGE, int(stage)))]


def _json(raw, default):
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw or '')
    except Exception:
        return default


async def _realm_order(db, user_id: int) -> int:
    row = await (await db._conn.execute(
        '''SELECT COALESCE(r.realm_order,1) realm_order FROM nguoi_choi n
           LEFT JOIN cultivation_realm r ON r.id=n.cultivation_realm_id WHERE n.user_id=?''',
        (int(user_id),),
    )).fetchone()
    return max(1, int(row['realm_order'] or 1)) if row else 1


async def _ensure_player_columns(db):
    cols = {str(r['name']) for r in await (await db._conn.execute('PRAGMA table_info(nguoi_choi)')).fetchall()}
    if 'diem_linh_ngo' not in cols:
        await db._conn.execute('ALTER TABLE nguoi_choi ADD COLUMN diem_linh_ngo INTEGER NOT NULL DEFAULT 0')
    if 'cong_phap_chinh_id' not in cols:
        await db._conn.execute('ALTER TABLE nguoi_choi ADD COLUMN cong_phap_chinh_id INTEGER')
    if 'diem_linh_ngo_da_khoi_tao' not in cols:
        await db._conn.execute('ALTER TABLE nguoi_choi ADD COLUMN diem_linh_ngo_da_khoi_tao INTEGER NOT NULL DEFAULT 0')


async def init_skill_system(db) -> None:
    await _ensure_player_columns(db)
    await db._conn.executescript('''
    CREATE TABLE IF NOT EXISTS cong_phap(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      key TEXT NOT NULL UNIQUE,
      ten TEXT NOT NULL,
      he TEXT NOT NULL,
      pham_cap TEXT NOT NULL DEFAULT 'Phàm',
      canh_gioi_yeu_cau INTEGER NOT NULL DEFAULT 0,
      max_tang INTEGER NOT NULL DEFAULT 15,
      mo_ta TEXT NOT NULL DEFAULT '',
      enabled INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS cong_phap_tang(
      cong_phap_id INTEGER NOT NULL,
      tang INTEGER NOT NULL,
      exp_can INTEGER NOT NULL,
      bonus_json TEXT NOT NULL DEFAULT '{}',
      mo_ta TEXT NOT NULL DEFAULT '',
      PRIMARY KEY(cong_phap_id,tang)
    );
    CREATE TABLE IF NOT EXISTS cong_phap_ky_nang(
      cong_phap_id INTEGER NOT NULL,
      ky_nang_key TEXT NOT NULL,
      node_order INTEGER NOT NULL DEFAULT 0,
      tang_yeu_cau INTEGER NOT NULL DEFAULT 1,
      diem_linh_ngo INTEGER NOT NULL DEFAULT 1,
      prerequisite_key TEXT,
      PRIMARY KEY(cong_phap_id,ky_nang_key)
    );
    CREATE INDEX IF NOT EXISTS idx_cpk_skill ON cong_phap_ky_nang(ky_nang_key);
    CREATE TABLE IF NOT EXISTS nguoi_choi_cong_phap(
      user_id INTEGER NOT NULL,
      cong_phap_id INTEGER NOT NULL,
      tang INTEGER NOT NULL DEFAULT 1,
      exp INTEGER NOT NULL DEFAULT 0,
      do_thuan_thuc INTEGER NOT NULL DEFAULT 0,
      da_kich_hoat INTEGER NOT NULL DEFAULT 0,
      updated_at INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY(user_id,cong_phap_id)
    );
    CREATE TABLE IF NOT EXISTS nguoi_choi_ky_nang(
      user_id INTEGER NOT NULL,
      ky_nang_key TEXT NOT NULL,
      cap_do INTEGER NOT NULL DEFAULT 1,
      exp INTEGER NOT NULL DEFAULT 0,
      do_thuan_thuc INTEGER NOT NULL DEFAULT 0,
      bac_linh_ngo INTEGER NOT NULL DEFAULT 0,
      nhanh TEXT,
      so_lan_su_dung INTEGER NOT NULL DEFAULT 0,
      tong_sat_thuong INTEGER NOT NULL DEFAULT 0,
      updated_at INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY(user_id,ky_nang_key)
    );
    CREATE TABLE IF NOT EXISTS hieu_ung_chien_dau(
      key TEXT PRIMARY KEY,
      ten TEXT NOT NULL,
      loai TEXT NOT NULL,
      stack_max INTEGER NOT NULL DEFAULT 1,
      config_json TEXT NOT NULL DEFAULT '{}',
      mo_ta TEXT NOT NULL DEFAULT '',
      enabled INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS ky_nang_hieu_ung(
      ky_nang_key TEXT NOT NULL,
      hieu_ung_key TEXT NOT NULL,
      ti_le REAL NOT NULL DEFAULT 0,
      so_luot INTEGER NOT NULL DEFAULT 1,
      gia_tri REAL NOT NULL DEFAULT 0,
      condition_json TEXT NOT NULL DEFAULT '{}',
      PRIMARY KEY(ky_nang_key,hieu_ung_key)
    );
    CREATE TABLE IF NOT EXISTS ky_nang_combo(
      key TEXT PRIMARY KEY,
      ten TEXT NOT NULL,
      he TEXT NOT NULL,
      dieu_kien_hieu_ung TEXT,
      stack_can INTEGER NOT NULL DEFAULT 1,
      bonus_sat_thuong REAL NOT NULL DEFAULT 0,
      tieu_hao_stack INTEGER NOT NULL DEFAULT 0,
      them_hieu_ung TEXT,
      ti_le_them REAL NOT NULL DEFAULT 0,
      mo_ta TEXT NOT NULL DEFAULT '',
      enabled INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS cau_hinh_exp_ky_nang(
      cap_do INTEGER PRIMARY KEY,
      exp_can INTEGER NOT NULL,
      bonus_uy_luc_percent REAL NOT NULL DEFAULT 0,
      giam_noi_nang_percent REAL NOT NULL DEFAULT 0,
      giam_hoi_chieu INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS cau_hinh_slot_ky_nang(
      realm_min INTEGER PRIMARY KEY,
      chu_dong INTEGER NOT NULL,
      bi_dong INTEGER NOT NULL,
      tam_phap INTEGER NOT NULL,
      than_thong INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS chien_dau_hieu_ung(
      user_id INTEGER NOT NULL,
      target TEXT NOT NULL DEFAULT 'monster',
      effect_key TEXT NOT NULL,
      stacks INTEGER NOT NULL DEFAULT 1,
      turns INTEGER NOT NULL DEFAULT 1,
      value REAL NOT NULL DEFAULT 0,
      updated_at INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY(user_id,target,effect_key)
    );
    CREATE TABLE IF NOT EXISTS chien_dau_combo_state(
      user_id INTEGER PRIMARY KEY,
      last_skill_key TEXT,
      last_element TEXT,
      chain_count INTEGER NOT NULL DEFAULT 0,
      updated_at INTEGER NOT NULL DEFAULT 0
    );
    ''')

    # Bổ sung metadata vào bảng kỹ năng cũ để admin có thể cân bằng trực tiếp trong DB.
    cols = {str(r['name']) for r in await (await db._conn.execute('PRAGMA table_info(ky_nang_dinh_nghia)')).fetchall()}
    additions = {
        'phan_loai': "TEXT NOT NULL DEFAULT 'chu_dong'",
        'pham_cap_ky_nang': "TEXT NOT NULL DEFAULT 'Phàm'",
        'combo_tag': "TEXT NOT NULL DEFAULT ''",
    }
    for name, ddl in additions.items():
        if name not in cols:
            await db._conn.execute(f'ALTER TABLE ky_nang_dinh_nghia ADD COLUMN {name} {ddl}')

    # Thể Chất có tương tác riêng với hệ kỹ năng.
    tcols = {str(r['name']) for r in await (await db._conn.execute('PRAGMA table_info(the_chat)')).fetchall()}
    if tcols and 'skill_affinity_json' not in tcols:
        await db._conn.execute("ALTER TABLE the_chat ADD COLUMN skill_affinity_json TEXT NOT NULL DEFAULT '{}'")

    # Cấu hình level / slot.
    for level in range(1, MAX_SKILL_LEVEL + 1):
        await db._conn.execute('''INSERT OR IGNORE INTO cau_hinh_exp_ky_nang(cap_do,exp_can,bonus_uy_luc_percent,giam_noi_nang_percent,giam_hoi_chieu)
                                  VALUES(?,?,?,?,?)''',
                               (level, level_exp_need(level), (level - 1) * 4.0, min(9.0, (level - 1) * 1.0), 1 if level >= 7 else 0))
    slot_rows = [
        (1,2,1,0,0),(2,3,1,0,0),(5,4,1,1,0),(7,4,2,1,0),(9,4,2,1,1),(12,5,3,1,1),(15,5,3,1,2)
    ]
    await db._conn.executemany('INSERT OR IGNORE INTO cau_hinh_slot_ky_nang(realm_min,chu_dong,bi_dong,tam_phap,than_thong) VALUES(?,?,?,?,?)', slot_rows)

    # 30 Công Pháp (5 bậc x 6 hệ), phủ toàn bộ kho kỹ năng hiện có nhưng tránh một cây quá dài.
    manual_ids: dict[tuple[str,int],int] = {}
    next_id=1
    for he, meta in ELEMENTS.items():
        label, _generic_name, desc = meta
        for tier,(realm_lo,realm_hi) in enumerate(MANUAL_TIER_REALMS):
            ten=MANUAL_TIER_NAMES[he][tier]
            key=f'cp_{he}_{tier+1}'
            rarity=MANUAL_TIER_RARITY[tier]
            await db._conn.execute('''INSERT OR IGNORE INTO cong_phap(id,key,ten,he,pham_cap,canh_gioi_yeu_cau,max_tang,mo_ta,enabled)
                                      VALUES(?,?,?,?,?,?,?,?,1)''',
                                   (next_id,key,ten,he,rarity,realm_lo,15,f'{desc} Phù hợp kỹ năng cảnh giới {realm_lo}-{realm_hi}.'))
            row=await (await db._conn.execute('SELECT id FROM cong_phap WHERE key=?',(key,))).fetchone()
            manual_ids[(he,tier)]=int(row['id']);next_id+=1
            for tang in range(1,16):
                exp_can=260+tier*180+(tang-1)*230+(tang-1)**2*32
                bonus={'skill_power_percent':round((tang-1)*1.35+tier*1.5,2),'mana_reduce_percent':min(14, tier*1.0+(tang-1)*0.55)}
                await db._conn.execute('''INSERT OR IGNORE INTO cong_phap_tang(cong_phap_id,tang,exp_can,bonus_json,mo_ta)
                                          VALUES(?,?,?,?,?)''',
                                       (manual_ids[(he,tier)],tang,exp_can,json.dumps(bonus,separators=(',',':')),f'Tầng {tang}: tăng hiệu quả kỹ năng hệ {label}.'))

    skills=await (await db._conn.execute('SELECT * FROM ky_nang_dinh_nghia WHERE enabled=1 ORDER BY he_ky_nang,canh_gioi_yeu_cau,key')).fetchall()
    by_group: dict[tuple[str,int,str],list[Any]]={}
    for sk in skills:
        he=str(sk['he_ky_nang'] or 'vo').lower()
        if he not in ELEMENTS:he='vo'
        # Admin đã đặt tay Tâm Pháp thì giữ nguyên, không để khởi động lại đẩy về Bị Động.
        cat='tam_phap' if str(sk['phan_loai'] or '')=='tam_phap' and int(sk['loai_kn'] or 0)==1 else classify_skill(sk);realm=max(0,int(sk['canh_gioi_yeu_cau'] or 0));tier=manual_tier_for_realm(realm);rarity=MANUAL_TIER_RARITY[tier]
        await db._conn.execute('UPDATE ky_nang_dinh_nghia SET phan_loai=?,pham_cap_ky_nang=?,combo_tag=? WHERE key=?',(cat,rarity,he,sk['key']))
        by_group.setdefault((he,tier,cat),[]).append(sk)
        if int(sk['loai_kn'] or 0)==1:
            # Tên sách theo đúng loại kỹ năng: Tâm Pháp ra Tâm Pháp, Bị Động ra Bị Động (trước đây mọi sách đều tên "Tâm Pháp").
            label='Tâm Pháp' if cat=='tam_phap' else 'Bị Động'
            await db._conn.execute("UPDATE vat_pham_dinh_nghia SET ten=? WHERE ky_nang_key=? AND ten LIKE '%· %' AND (ten LIKE 'Tâm Pháp · %' OR ten LIKE 'Bị Động · %')",(f"{label} · {sk['ten']}",sk['key']))

    # Mỗi loại kỹ năng trong một Công Pháp tạo một nhánh tuyến tính độc lập. Bí Tịch vẫn có thể mở trực tiếp node tương ứng.
    for (he,tier,cat),rows in by_group.items():
        prev=None;manual_id=manual_ids[(he,tier)]
        for order,sk in enumerate(rows,start=1):
            realm=max(0,int(sk['canh_gioi_yeu_cau'] or 0));cost=1+realm//4+(1 if cat=='than_thong' else 0)
            await db._conn.execute('''INSERT INTO cong_phap_ky_nang(cong_phap_id,ky_nang_key,node_order,tang_yeu_cau,diem_linh_ngo,prerequisite_key)
                                      VALUES(?,?,?,?,?,?) ON CONFLICT(cong_phap_id,ky_nang_key) DO UPDATE SET
                                      node_order=excluded.node_order,tang_yeu_cau=excluded.tang_yeu_cau,diem_linh_ngo=excluded.diem_linh_ngo,prerequisite_key=excluded.prerequisite_key''',
                                   (manual_id,sk['key'],order,min(15,realm+1),cost,prev))
            prev=str(sk['key'])

    # Hiệu ứng chiến đấu chuẩn.
    for key,(ten,loai,stack_max,cfg,desc) in EFFECT_DEFS.items():
        await db._conn.execute('''INSERT OR REPLACE INTO hieu_ung_chien_dau(key,ten,loai,stack_max,config_json,mo_ta,enabled)
                                  VALUES(?,?,?,?,?,?,1)''', (key,ten,loai,stack_max,json.dumps(cfg,separators=(',',':')),desc))

    # Gắn hiệu ứng generically cho toàn bộ skill chủ động tấn công theo Ngũ Hành.
    for sk in skills:
        if int(sk['loai_kn'] or 0) != 0 or int(sk['kha_nang'] or 0) != 0:
            continue
        he = str(sk['he_ky_nang'] or 'vo').lower()
        realm = max(0,int(sk['canh_gioi_yeu_cau'] or 0))
        mapping = {
            'hoa': ('thieu_dot', min(.60,.28+realm*.012), 3, .12),
            'thuy': ('han_khi', min(.65,.32+realm*.012), 3, .0),
            'kim': ('kiem_an', min(.75,.45+realm*.01), 4, .0),
            'moc': ('trung_doc', min(.58,.26+realm*.012), 3, .08),
            'tho': ('pha_giap', min(.62,.30+realm*.012), 3, .12),
            'vo': ('chan_nguyen', min(.50,.22+realm*.01), 2, .0),
        }
        eff, rate, turns, value = mapping.get(he, mapping['vo'])
        await db._conn.execute('''INSERT OR REPLACE INTO ky_nang_hieu_ung(ky_nang_key,hieu_ung_key,ti_le,so_luot,gia_tri,condition_json)
                                  VALUES(?,?,?,?,?,?)''', (sk['key'],eff,rate,turns,value,'{}'))

    combos = [
      ('hoa_bao_phat','Liệt Diễm Bạo Phát','hoa','thieu_dot',1,.20,1,None,0,'Kỹ năng Hỏa đánh mục tiêu Thiêu Đốt: +20% sát thương, tiêu 1 tầng.'),
      ('thuy_dong_bang','Hàn Băng Phong Tỏa','thuy','han_khi',2,.12,2,'dong_bang',.45,'Đủ 2 Hàn Khí: +12% sát thương và 45% Đóng Băng.'),
      ('kim_kiem_bao','Vạn Kiếm Quy Nhất','kim','kiem_an',3,.45,3,None,0,'Tiêu 3 Kiếm Ấn để +45% sát thương.'),
      ('moc_doc_bao','Vạn Độc Phệ Tâm','moc','trung_doc',1,.15,0,None,0,'Mỗi tầng Độc tăng hiệu quả combo, cơ bản +15%.'),
      ('tho_tran_ap','Trấn Nhạc Phá Giáp','tho','pha_giap',1,.25,1,None,0,'Mục tiêu Phá Giáp: +25% sát thương.'),
      ('vo_lien_hoan','Thái Hư Liên Hoàn','vo','chan_nguyen',1,.18,1,'choang',.15,'Vô hệ liên hoàn: +18% sát thương, 15% Choáng.'),
    ]
    await db._conn.executemany('''INSERT OR REPLACE INTO ky_nang_combo(key,ten,he,dieu_kien_hieu_ung,stack_can,bonus_sat_thuong,tieu_hao_stack,them_hieu_ung,ti_le_them,mo_ta,enabled)
                                  VALUES(?,?,?,?,?,?,?,?,?,?,1)''', combos)

    await _seed_body_affinities(db)
    await _migrate_existing_players(db)
    await db._conn.commit()


async def _seed_body_affinities(db):
    try:
        rows = await (await db._conn.execute('SELECT id,ten,cap_bac,pham_chat,skill_affinity_json FROM the_chat')).fetchall()
    except Exception:
        return
    opposites = {'kim':'moc','moc':'tho','tho':'thuy','thuy':'hoa','hoa':'kim'}
    for r in rows:
        current = _json(r['skill_affinity_json'], {})
        if current:
            continue
        name = str(r['ten'] or '').lower()
        rank = max(1,min(4,int(r['cap_bac'] or 1)))
        aff: dict[str,float] = {}
        hit = None
        for he, meta in ELEMENTS.items():
            label = meta[0].lower()
            if he != 'vo' and (label in name or he in name):
                hit = he; break
        if rank == 1:
            aff['all'] = -float(2 + (int(r['id']) % 6))
            if hit: aff[hit] = aff['all'] - 2
        elif rank == 2:
            aff['all'] = 1.0
            if hit:
                aff[hit] = 5.0
                aff[opposites.get(hit,'vo')] = -2.0
        elif rank == 3:
            aff['all'] = 4.0
            if hit: aff[hit] = 10.0
        else:
            aff['all'] = 8.0
            if hit: aff[hit] = 16.0
            if 'ngũ hành' in name or 'hỗn độn' in name or 'vô cực' in name: aff = {'all':12.0,'kim':15.0,'moc':15.0,'thuy':15.0,'hoa':15.0,'tho':15.0,'vo':15.0}
        await db._conn.execute('UPDATE the_chat SET skill_affinity_json=? WHERE id=?',(json.dumps(aff,ensure_ascii=False,separators=(',',':')),int(r['id'])))


async def _migrate_existing_players(db):
    players = await (await db._conn.execute('SELECT user_id,kn_nguoi_choi,cultivation_realm_id,cultivation_stage,diem_linh_ngo_da_khoi_tao FROM nguoi_choi')).fetchall()
    for p in players:
        uid=int(p['user_id'])
        try: learned = db._parse_kn_nguoi_choi(p['kn_nguoi_choi'])
        except Exception: learned = []
        for key,_flag in learned:
            await ensure_skill_progress(db,uid,str(key),commit=False)
            await ensure_manual_for_skill(db,uid,str(key),activate=False,commit=False)
        # Người chơi cũ được quy đổi Điểm Lĩnh Ngộ theo tiến độ hiện tại đúng một lần.
        if not int(p['diem_linh_ngo_da_khoi_tao'] or 0):
            rr=await db.def_fetchone('SELECT COALESCE(realm_order,1) realm_order FROM cultivation_realm WHERE id=?',(int(p['cultivation_realm_id'] or 1),))
            realm=max(1,int(rr['realm_order'] or 1)) if rr else 1; stage=max(1,int(p['cultivation_stage'] or 1))
            initial=max(0,(realm-1)*8+(stage-1))
            await db._conn.execute('UPDATE nguoi_choi SET diem_linh_ngo=diem_linh_ngo+?,diem_linh_ngo_da_khoi_tao=1 WHERE user_id=?',(initial,uid))
        # Loadout đang trang bị được GIỮ NGUYÊN khi khởi động: phân loại hoặc số ô có thể đổi giữa các bản cập nhật
        # (vd. Tâm Pháp tách khỏi Bị Động) nhưng không được âm thầm tháo kỹ năng của người chơi cũ.
        # Slot và linh căn chỉ chặn việc trang bị MỚI (set_ky_nang_trang_bi); trong trận kỹ năng sai linh căn vẫn bị bỏ qua.
        learned_state,equipped=await db._get_kn_state(uid)
        kept=[[str(key),max(0,int(cd or 0))] for key,cd in equipped]
        await db._save_kn_state(uid,learned_state,kept,commit=False)


async def ensure_skill_progress(db,user_id:int,key:str,commit:bool=True):
    row=await (await db._conn.execute('SELECT * FROM nguoi_choi_ky_nang WHERE user_id=? AND ky_nang_key=?',(int(user_id),str(key)))).fetchone()
    if row: return row
    await db._conn.execute('''INSERT OR IGNORE INTO nguoi_choi_ky_nang(user_id,ky_nang_key,updated_at) VALUES(?,?,?)''',(int(user_id),str(key),int(time.time())))
    if commit: await db._conn.commit()
    return await (await db._conn.execute('SELECT * FROM nguoi_choi_ky_nang WHERE user_id=? AND ky_nang_key=?',(int(user_id),str(key)))).fetchone()


# Bảng cấu hình tĩnh (EXP theo cấp, hiệu ứng của kỹ năng, combo theo hệ) được đọc mỗi lần trang trí kỹ năng:
# nhớ tạm 60 giây để một đòn đánh không phải đọc lại hàng trăm lần. Admin sửa cấu hình thì tối đa 60 giây sau có hiệu lực.
_STATIC_TTL = 60.0
_static_cache: dict = {}


async def _static_rows(db, key: tuple, sql: str, args: tuple, one: bool):
    now = time.monotonic()
    hit = _static_cache.get(key)
    if hit and hit[0] > now:
        return hit[1]
    cur = await db._conn.execute(sql, args)
    val = await (cur.fetchone() if one else cur.fetchall())
    if len(_static_cache) > 5000:
        _static_cache.clear()
    _static_cache[key] = (now + _STATIC_TTL, val)
    return val


async def ensure_manual_for_skill(db,user_id:int,key:str,activate:bool=False,commit:bool=True):
    row=await (await db._conn.execute('''SELECT c.* FROM cong_phap c JOIN cong_phap_ky_nang k ON k.cong_phap_id=c.id WHERE k.ky_nang_key=? LIMIT 1''',(str(key),))).fetchone()
    if not row: return None
    now=int(time.time())
    await db._conn.execute('''INSERT OR IGNORE INTO nguoi_choi_cong_phap(user_id,cong_phap_id,tang,exp,do_thuan_thuc,da_kich_hoat,updated_at)
                              VALUES(?,?,1,0,0,?,?)''',(int(user_id),int(row['id']),1 if activate else 0,now))
    if activate:
        await db._conn.execute('UPDATE nguoi_choi_cong_phap SET da_kich_hoat=CASE WHEN cong_phap_id=? THEN 1 ELSE 0 END WHERE user_id=?',(int(row['id']),int(user_id)))
        await db._conn.execute('UPDATE nguoi_choi SET cong_phap_chinh_id=? WHERE user_id=?',(int(row['id']),int(user_id)))
    if commit: await db._conn.commit()
    return row


async def body_skill_affinity(db,user_id:int,he:str)->float:
    row=await (await db._conn.execute('''SELECT t.skill_affinity_json FROM nguoi_choi n JOIN the_chat t ON t.id=n.the_chat_id
                                         WHERE n.user_id=? AND n.the_chat_da_thuc_tinh=1''',(int(user_id),))).fetchone()
    if not row:return 0.0
    data=_json(row['skill_affinity_json'],{})
    return float(data.get('all',0) or 0)+float(data.get(str(he or 'vo').lower(),0) or 0)


async def manual_bonus(db,user_id:int,key:str)->dict:
    row=await (await db._conn.execute('''SELECT n.tang,n.da_kich_hoat,c.pham_cap,t.bonus_json FROM nguoi_choi_cong_phap n
      JOIN cong_phap_ky_nang k ON k.cong_phap_id=n.cong_phap_id
      JOIN cong_phap c ON c.id=n.cong_phap_id
      JOIN cong_phap_tang t ON t.cong_phap_id=n.cong_phap_id AND t.tang=n.tang
      WHERE n.user_id=? AND k.ky_nang_key=?''',(int(user_id),str(key)))).fetchone()
    if not row:return {}
    data=dict(_json(row['bonus_json'],{}))
    # Công Pháp đang chọn làm Tâm Pháp chính được cộng thêm hiệu quả, khiến việc chọn pháp môn có ý nghĩa build.
    if int(row['da_kich_hoat'] or 0):
        rarity_bonus={'Phàm':3.0,'Địa':4.0,'Thiên':5.0,'Huyền':6.0,'Thánh':8.0}.get(str(row['pham_cap'] or 'Phàm'),3.0)
        data['skill_power_percent']=float(data.get('skill_power_percent',0) or 0)+rarity_bonus
        data['mana_reduce_percent']=float(data.get('mana_reduce_percent',0) or 0)+2.0
        data['main_manual']=True
    return data


async def decorate_skill(db,user_id:int,row:Any)->dict:
    out=_rowdict(row)
    p=await ensure_skill_progress(db,user_id,str(out.get('key')))
    level=max(1,min(MAX_SKILL_LEVEL,int(p['cap_do'] or 1)))
    stage=max(0,min(MAX_ENLIGHTEN_STAGE,int(p['bac_linh_ngo'] or 0)))
    branch=str(p['nhanh'] or '') or None
    he=str(out.get('he_ky_nang') or 'vo').lower()
    cfg=await _static_rows(db,('cfg',level),'SELECT * FROM cau_hinh_exp_ky_nang WHERE cap_do=?',(level,),True)
    mb=await manual_bonus(db,user_id,str(out.get('key')))
    manual_row=await (await db._conn.execute('''SELECT c.id,c.ten,c.he,c.pham_cap,n.tang,n.exp,n.da_kich_hoat
      FROM cong_phap_ky_nang k JOIN cong_phap c ON c.id=k.cong_phap_id
      LEFT JOIN nguoi_choi_cong_phap n ON n.cong_phap_id=c.id AND n.user_id=?
      WHERE k.ky_nang_key=? LIMIT 1''',(int(user_id),str(out.get('key'))))).fetchone()
    effect_rows=await _static_rows(db,('eff',str(out.get('key'))),'''SELECT k.hieu_ung_key,k.ti_le,k.so_luot,k.gia_tri,h.ten,h.loai,h.stack_max,h.mo_ta
      FROM ky_nang_hieu_ung k JOIN hieu_ung_chien_dau h ON h.key=k.hieu_ung_key
      WHERE k.ky_nang_key=? AND h.enabled=1 ORDER BY h.key''',(str(out.get('key')),),False)
    combo_row=await _static_rows(db,('combo',he),'SELECT * FROM ky_nang_combo WHERE he=? AND enabled=1 LIMIT 1',(he,),True)
    body_pct=await body_skill_affinity(db,user_id,he)
    level_power=float(cfg['bonus_uy_luc_percent'] or 0) if cfg else (level-1)*4.0
    manual_power=float(mb.get('skill_power_percent',0) or 0)
    power=1.0+(level_power+STAGE_POWER[stage]*100+manual_power+body_pct)/100.0
    mana_red=(float(cfg['giam_noi_nang_percent'] or 0) if cfg else 0)+float(mb.get('mana_reduce_percent',0) or 0)
    cd_red=int(cfg['giam_hoi_chieu'] or 0) if cfg else 0
    if branch in BRANCHES:
        b=BRANCHES[branch]; power*=float(b['power']); mana_red += (1-float(b['mana']))*100; cd_red+=int(b['cd'])
    base_coeff=max(0.0,float(out.get('thong_so',0) or 0))
    base_mana=max(0,int(out.get('noinang',0) or 0)); base_cd=max(0,int(out.get('hoi_chieu',0) or 0))
    out['thong_so_goc']=base_coeff; out['noinang_goc']=base_mana; out['hoi_chieu_goc']=base_cd
    out['thong_so']=round(base_coeff*power,6)
    out['noinang']=max(0,int(round(base_mana*max(.45,1-mana_red/100.0))))
    out['hoi_chieu']=max(0,base_cd-cd_red)
    out.update({
      'cap_do':level,'max_cap_do':MAX_SKILL_LEVEL,'exp_ky_nang':int(p['exp'] or 0),'exp_can':level_exp_need(level),
      'do_thuan_thuc':int(p['do_thuan_thuc'] or 0),'bac_linh_ngo':stage,'bac_linh_ngo_ten':stage_name(stage),
      'thuan_thuc_can':STAGE_MASTERY_NEED[min(MAX_ENLIGHTEN_STAGE,stage+1)] if stage<MAX_ENLIGHTEN_STAGE else 0,
      'nhanh':branch,'nhanh_ten':BRANCHES.get(branch,{}).get('ten') if branch else None,
      'phan_loai':str(out.get('phan_loai') or classify_skill(out)),'phan_loai_ten':category_name(str(out.get('phan_loai') or classify_skill(out))),
      'he_ky_nang':he,'the_chat_skill_bonus_percent':round(body_pct,2),'cong_phap_bonus_percent':round(manual_power,2),
      'tong_lan_su_dung':int(p['so_lan_su_dung'] or 0),'tong_sat_thuong':int(p['tong_sat_thuong'] or 0),
      'co_the_linh_ngo':stage<MAX_ENLIGHTEN_STAGE and int(p['do_thuan_thuc'] or 0)>=STAGE_MASTERY_NEED[stage+1],
      'co_the_chon_nhanh':stage>=2 and not branch,
      'uy_luc_multiplier':round(power,4),
      'cong_phap': ({'id':int(manual_row['id']),'ten':str(manual_row['ten']),'he':str(manual_row['he']),
                    'pham_cap':str(manual_row['pham_cap']),'tang':int(manual_row['tang'] or 0),
                    'exp':int(manual_row['exp'] or 0),'kich_hoat':bool(int(manual_row['da_kich_hoat'] or 0))}
                   if manual_row else None),
      'hieu_ung_chien_dau': [
          {'key':str(er['hieu_ung_key']),'ten':str(er['ten']),'loai':str(er['loai']),'stack_max':int(er['stack_max'] or 1),
           'ti_le_goc_percent':round(float(er['ti_le'] or 0)*100,1),
           'ti_le_hien_tai_percent':round(min(.90,max(0,float(er['ti_le'] or 0)+stage*.025))*100,1),
           'so_luot':int(er['so_luot'] or 1),'gia_tri':float(er['gia_tri'] or 0),'mo_ta':str(er['mo_ta'] or '')}
          for er in effect_rows
      ],
      'combo': ({'key':str(combo_row['key']),'ten':str(combo_row['ten']),'stack_can':int(combo_row['stack_can'] or 1),
                 'bonus_sat_thuong_percent':round(float(combo_row['bonus_sat_thuong'] or 0)*100,1),
                 'dieu_kien_hieu_ung':str(combo_row['dieu_kien_hieu_ung'] or ''),'mo_ta':str(combo_row['mo_ta'] or '')}
                if combo_row else None),
    })
    return out


async def gain_skill_usage(db,user_id:int,key:str,damage:int=0,base_exp:int=18)->dict:
    p=await ensure_skill_progress(db,user_id,key,commit=False)
    level=max(1,min(MAX_SKILL_LEVEL,int(p['cap_do'] or 1)))
    realm=await _realm_order(db,user_id)
    gain=max(1,int(base_exp)+realm//2)
    mastery_gain=max(3,8+realm//3)
    exp=int(p['exp'] or 0)+gain
    new_level=level
    leveled=0
    while new_level<MAX_SKILL_LEVEL:
        need=level_exp_need(new_level)
        if exp<need:break
        exp-=need; new_level+=1; leveled+=1
    if new_level>=MAX_SKILL_LEVEL: exp=min(exp,level_exp_need(MAX_SKILL_LEVEL))
    now=int(time.time())
    await db._conn.execute('''UPDATE nguoi_choi_ky_nang SET cap_do=?,exp=?,do_thuan_thuc=do_thuan_thuc+?,so_lan_su_dung=so_lan_su_dung+1,
                              tong_sat_thuong=tong_sat_thuong+?,updated_at=? WHERE user_id=? AND ky_nang_key=?''',
                           (new_level,exp,mastery_gain,max(0,int(damage)),now,int(user_id),str(key)))
    # Công Pháp nhận EXP khi thi triển kỹ năng; tự tăng tầng nhưng không vượt cảnh giới hiện tại.
    cp=await ensure_manual_for_skill(db,user_id,key,commit=False)
    cp_level_up=0
    if cp:
        nr=await (await db._conn.execute('SELECT * FROM nguoi_choi_cong_phap WHERE user_id=? AND cong_phap_id=?',(int(user_id),int(cp['id'])))).fetchone()
        tang=max(1,int(nr['tang'] or 1)); cexp=int(nr['exp'] or 0)+gain*2
        max_tang=min(15,realm)
        while tang<max_tang:
            tr=await (await db._conn.execute('SELECT exp_can FROM cong_phap_tang WHERE cong_phap_id=? AND tang=?',(int(cp['id']),tang))).fetchone()
            need=int(tr['exp_can'] or 1) if tr else 999999999
            if cexp<need:break
            cexp-=need; tang+=1; cp_level_up+=1
        await db._conn.execute('UPDATE nguoi_choi_cong_phap SET tang=?,exp=?,do_thuan_thuc=do_thuan_thuc+?,updated_at=? WHERE user_id=? AND cong_phap_id=?',
                               (tang,cexp,mastery_gain,now,int(user_id),int(cp['id'])))
    await db._conn.commit()
    return {'exp_gain':gain,'mastery_gain':mastery_gain,'level':new_level,'level_up':leveled,'cong_phap_tang_up':cp_level_up}


async def enlighten_skill(db,user_id:int,key:str)->dict:
    p=await ensure_skill_progress(db,user_id,key)
    stage=max(0,min(MAX_ENLIGHTEN_STAGE,int(p['bac_linh_ngo'] or 0)))
    if stage>=MAX_ENLIGHTEN_STAGE:return {'ok':False,'message':'Kỹ năng đã đạt Phản Phác Quy Chân.'}
    need=STAGE_MASTERY_NEED[stage+1]; mastery=int(p['do_thuan_thuc'] or 0)
    if mastery<need:return {'ok':False,'message':f'Độ Thuần Thục chưa đủ ({mastery}/{need}).'}
    player=await db.get_player(user_id); luck=max(0,int(player['may_man'] or 0)) if player else 0
    sk=await db.get_ky_nang_dinh_nghia(key); lc=0.0
    try: lc=max(-5.0,min(8.0,(float(await db.lay_he_so_uy_luc_linh_can(user_id,sk))-100)/3)) if sk else 0.0
    except Exception: pass
    rate=max(35.0,min(96.0,94-stage*12+lc+min(7,math.log10(1+luck)*1.4 if luck>0 else 0)))
    success=random.random()*100<rate
    if success:
        new=stage+1
        await db._conn.execute('UPDATE nguoi_choi_ky_nang SET bac_linh_ngo=?,do_thuan_thuc=0,updated_at=? WHERE user_id=? AND ky_nang_key=?',(new,int(time.time()),int(user_id),str(key)))
        msg=f'Lĩnh ngộ thành công: {stage_name(new)}.'
    else:
        remain=int(mastery*.80)
        await db._conn.execute('UPDATE nguoi_choi_ky_nang SET do_thuan_thuc=?,updated_at=? WHERE user_id=? AND ky_nang_key=?',(remain,int(time.time()),int(user_id),str(key)))
        msg=f'Lĩnh ngộ thất bại, Thuần Thục còn {remain}/{need}.'
    await db._conn.commit(); return {'ok':True,'success':success,'message':msg,'ti_le':round(rate,1)}


async def choose_branch(db,user_id:int,key:str,branch:str)->dict:
    if branch not in BRANCHES:return {'ok':False,'message':'Nhánh kỹ năng không hợp lệ.'}
    p=await ensure_skill_progress(db,user_id,key)
    if int(p['bac_linh_ngo'] or 0)<2:return {'ok':False,'message':'Cần đạt Đại Thành mới chọn được hướng phát triển.'}
    if p['nhanh']:return {'ok':False,'message':'Kỹ năng đã chọn nhánh và không thể đổi.'}
    await db._conn.execute('UPDATE nguoi_choi_ky_nang SET nhanh=?,updated_at=? WHERE user_id=? AND ky_nang_key=?',(branch,int(time.time()),int(user_id),str(key)))
    await db._conn.commit(); return {'ok':True,'message':f"Đã chọn nhánh {BRANCHES[branch]['ten']}."}


async def grant_enlightenment_points(db,user_id:int,amount:int,reason:str='')->dict:
    amount=max(0,int(amount))
    if amount:
        await db._conn.execute('UPDATE nguoi_choi SET diem_linh_ngo=diem_linh_ngo+? WHERE user_id=?',(amount,int(user_id))); await db._conn.commit()
    p=await db.get_player(user_id)
    return {'gain':amount,'total':int(p['diem_linh_ngo'] or 0) if p and 'diem_linh_ngo' in p.keys() else 0,'reason':reason}


async def get_slot_limits(db,user_id:int)->dict:
    realm=await _realm_order(db,user_id)
    row=await (await db._conn.execute('SELECT * FROM cau_hinh_slot_ky_nang WHERE realm_min<=? ORDER BY realm_min DESC LIMIT 1',(realm,))).fetchone()
    if not row:return {'chu_dong':2,'bi_dong':1,'tam_phap':0,'than_thong':0,'realm_order':realm}
    return {'chu_dong':int(row['chu_dong']),'bi_dong':int(row['bi_dong']),'tam_phap':int(row['tam_phap']),'than_thong':int(row['than_thong']),'realm_order':realm}


async def process_skill_book(db,user_id:int,key:str,book_name:str='Bí Tịch')->dict:
    sk=await db.get_ky_nang_dinh_nghia(key)
    if not sk:return {'ok':False,'message':'Kỹ năng trong Bí Tịch không tồn tại.'}
    if not await db.co_the_hoc_ky_nang_linh_can(user_id,sk):return {'ok':False,'message':'Linh căn của bạn không phù hợp với Bí Tịch này.'}
    learned,_=await db._get_kn_state(user_id); keys={str(x[0]) for x in learned}
    now=int(time.time())
    if str(key) not in keys and bi_khoa_hoc(key):return {'ok':False,'message':KHOA_HOC_MSG}
    if str(key) not in keys:
        learned.append([str(key),0]); _,eq=await db._get_kn_state(user_id)
        await db._save_kn_state(user_id,learned,eq,commit=False)
        await ensure_skill_progress(db,user_id,key,commit=False)
        cp=await ensure_manual_for_skill(db,user_id,key,commit=False)
        await db._conn.commit()
        return {'ok':True,'learned':True,'message':f'Đã lĩnh ngộ {sk["ten"]} từ {book_name}.'+(f' Đồng thời nhập môn {cp["ten"]}.' if cp else '')}
    # Sách trùng trở thành tài nguyên tu luyện kỹ năng.
    await ensure_skill_progress(db,user_id,key,commit=False)
    await db._conn.execute('UPDATE nguoi_choi_ky_nang SET exp=exp+250,do_thuan_thuc=do_thuan_thuc+80,updated_at=? WHERE user_id=? AND ky_nang_key=?',(now,int(user_id),str(key)))
    await db._conn.commit()
    # Cho chạy qua logic level-up bằng một lần gain không cộng usage đáng kể.
    p2=await (await db._conn.execute('SELECT * FROM nguoi_choi_ky_nang WHERE user_id=? AND ky_nang_key=?',(int(user_id),str(key)))).fetchone()
    level=int(p2['cap_do'] or 1); exp=int(p2['exp'] or 0); raised=0
    while level<MAX_SKILL_LEVEL and exp>=level_exp_need(level): exp-=level_exp_need(level); level+=1; raised+=1
    if level>=MAX_SKILL_LEVEL: exp=min(exp,level_exp_need(MAX_SKILL_LEVEL))
    await db._conn.execute('UPDATE nguoi_choi_ky_nang SET cap_do=?,exp=? WHERE user_id=? AND ky_nang_key=?',(level,exp,int(user_id),str(key))); await db._conn.commit()
    return {'ok':True,'learned':False,'message':f'Bạn đã biết {sk["ten"]}; {book_name} chuyển thành +250 EXP kỹ năng và +80 Thuần Thục.'+(f' Kỹ năng tăng {raised} cấp.' if raised else '')}


async def unlock_tree_node(db,user_id:int,key:str)->dict:
    node=await (await db._conn.execute('''SELECT k.*,c.ten cong_phap_ten,c.id cong_phap_id,c.he FROM cong_phap_ky_nang k JOIN cong_phap c ON c.id=k.cong_phap_id WHERE k.ky_nang_key=?''',(str(key),))).fetchone()
    if not node:return {'ok':False,'message':'Node kỹ năng không tồn tại.'}
    learned,_=await db._get_kn_state(user_id)
    if str(key) in {str(x[0]) for x in learned}:return {'ok':False,'message':'Bạn đã lĩnh ngộ kỹ năng này.'}
    if bi_khoa_hoc(key):return {'ok':False,'message':KHOA_HOC_MSG}
    realm=await _realm_order(db,user_id)
    sk=await db.get_ky_nang_dinh_nghia(key)
    if realm-1<int(sk['canh_gioi_yeu_cau'] or 0):return {'ok':False,'message':'Cảnh giới chưa đủ.'}
    cp=await (await db._conn.execute('SELECT * FROM nguoi_choi_cong_phap WHERE user_id=? AND cong_phap_id=?',(int(user_id),int(node['cong_phap_id'])))).fetchone()
    if not cp:return {'ok':False,'message':f'Bạn chưa nhập môn {node["cong_phap_ten"]}.'}
    if int(cp['tang'] or 1)<int(node['tang_yeu_cau'] or 1):return {'ok':False,'message':f'Công Pháp cần đạt tầng {node["tang_yeu_cau"]}.'}
    pre=str(node['prerequisite_key'] or '')
    if pre and not bi_khoa_hoc(pre) and pre not in {str(x[0]) for x in learned}:return {'ok':False,'message':'Chưa lĩnh ngộ kỹ năng tiền đề trong cây.'}
    p=await db.get_player(user_id); cost=max(1,int(node['diem_linh_ngo'] or 1))
    if int(p['diem_linh_ngo'] or 0)<cost:return {'ok':False,'message':f'Cần {cost} Điểm Lĩnh Ngộ.'}
    if not await db.co_the_hoc_ky_nang_linh_can(user_id,sk):return {'ok':False,'message':'Linh Căn không phù hợp với kỹ năng.'}
    learned.append([str(key),0]); _,eq=await db._get_kn_state(user_id); await db._save_kn_state(user_id,learned,eq,commit=False)
    await db._conn.execute('UPDATE nguoi_choi SET diem_linh_ngo=diem_linh_ngo-? WHERE user_id=?',(cost,int(user_id)))
    await ensure_skill_progress(db,user_id,key,commit=False)
    await db._conn.commit(); return {'ok':True,'message':f'Đã lĩnh ngộ {sk["ten"]}, tiêu hao {cost} Điểm Lĩnh Ngộ.'}


async def activate_manual(db,user_id:int,manual_id:int)->dict:
    row=await (await db._conn.execute('SELECT * FROM nguoi_choi_cong_phap WHERE user_id=? AND cong_phap_id=?',(int(user_id),int(manual_id)))).fetchone()
    if not row:return {'ok':False,'message':'Bạn chưa nhập môn Công Pháp này.'}
    await db._conn.execute('UPDATE nguoi_choi_cong_phap SET da_kich_hoat=CASE WHEN cong_phap_id=? THEN 1 ELSE 0 END WHERE user_id=?',(int(manual_id),int(user_id)))
    await db._conn.execute('UPDATE nguoi_choi SET cong_phap_chinh_id=? WHERE user_id=?',(int(manual_id),int(user_id))); await db._conn.commit()
    cp=await (await db._conn.execute('SELECT ten FROM cong_phap WHERE id=?',(int(manual_id),))).fetchone()
    return {'ok':True,'message':f'Đã chọn {cp["ten"] if cp else "Công Pháp"} làm Tâm Pháp chính.'}


async def manuals_payload(db,user_id:int,he:str|None=None)->dict:
    p=await db.get_player(user_id); points=int(p['diem_linh_ngo'] or 0) if p and 'diem_linh_ngo' in p.keys() else 0
    slots=await get_slot_limits(db,user_id)
    params=[]; sql='SELECT * FROM cong_phap WHERE enabled=1'
    if he and he in ELEMENTS: sql+=' AND he=?';params.append(he)
    sql+=' ORDER BY id'
    manuals=await (await db._conn.execute(sql,params)).fetchall(); out=[]
    learned,_=await db._get_kn_state(user_id); learned_set={str(x[0]) for x in learned}
    for cp in manuals:
        own=await (await db._conn.execute('SELECT * FROM nguoi_choi_cong_phap WHERE user_id=? AND cong_phap_id=?',(int(user_id),int(cp['id'])))).fetchone()
        nodes=await (await db._conn.execute('''SELECT k.*,s.ten,s.mo_ta,s.phan_loai,s.pham_cap_ky_nang,s.kha_nang,s.loai_kn,s.he_ky_nang,s.canh_gioi_yeu_cau,s.noinang,s.hoi_chieu,pre.ten prerequisite_ten
          FROM cong_phap_ky_nang k JOIN ky_nang_dinh_nghia s ON s.key=k.ky_nang_key
          LEFT JOIN ky_nang_dinh_nghia pre ON pre.key=k.prerequisite_key
          WHERE k.cong_phap_id=? ORDER BY k.tang_yeu_cau,k.node_order''',(int(cp['id']),))).fetchall()
        node_payload=[]
        for n in nodes:
            pr=await ensure_skill_progress(db,user_id,str(n['ky_nang_key']),commit=False) if str(n['ky_nang_key']) in learned_set else None
            nd=dict(n); nd['da_hoc']=str(n['ky_nang_key']) in learned_set
            nd['bi_phong_an']=bi_khoa_hoc(n['ky_nang_key']) and not nd['da_hoc']
            if bi_khoa_hoc(nd.get('prerequisite_key')): nd['prerequisite_key']=None; nd['prerequisite_ten']=None
            nd['cap_do']=int(pr['cap_do'] or 1) if pr else 0; nd['bac_linh_ngo']=int(pr['bac_linh_ngo'] or 0) if pr else 0; nd['bac_linh_ngo_ten']=stage_name(nd['bac_linh_ngo']) if pr else 'Chưa lĩnh ngộ'
            nd['exp_ky_nang']=int(pr['exp'] or 0) if pr else 0; nd['do_thuan_thuc']=int(pr['do_thuan_thuc'] or 0) if pr else 0; nd['nhanh']=str(pr['nhanh'] or '') if pr else ''
            node_payload.append(nd)
        d=dict(cp); d['da_hoc']=bool(own); d['tang']=int(own['tang'] or 1) if own else 0; d['exp']=int(own['exp'] or 0) if own else 0; d['kich_hoat']=bool(own and int(own['da_kich_hoat'] or 0)); d['nodes']=node_payload
        if own:
            tr=await (await db._conn.execute('SELECT exp_can,bonus_json FROM cong_phap_tang WHERE cong_phap_id=? AND tang=?',(int(cp['id']),int(own['tang'] or 1)))).fetchone(); d['exp_can']=int(tr['exp_can'] or 0) if tr else 0;d['bonus']=_json(tr['bonus_json'],{}) if tr else {}
        else:d['exp_can']=0;d['bonus']={}
        out.append(d)
    await db._conn.commit()
    return {'diem_linh_ngo':points,'slots':slots,'cong_phap':out,'nhanh':BRANCHES,'stage_names':STAGE_NAMES}


async def clear_battle_skill_state(db,user_id:int,target:str|None=None):
    """Xoá trạng thái hiệu ứng/combo tạm của một nhân vật.

    `target=None` dùng khi kết thúc hẳn một trận; truyền target khi chỉ muốn xoá
    hiệu ứng trên một mục tiêu cụ thể. Dữ liệu tiến trình kỹ năng không bị đụng tới.
    """
    if target is None:
        await db._conn.execute('DELETE FROM chien_dau_hieu_ung WHERE user_id=?',(int(user_id),))
    else:
        await db._conn.execute('DELETE FROM chien_dau_hieu_ung WHERE user_id=? AND target=?',(int(user_id),str(target)))
    await db._conn.execute('DELETE FROM chien_dau_combo_state WHERE user_id=?',(int(user_id),))
    await db._conn.commit()


def pvp_target_key(battle_key:str,target_user_id:int)->str:
    return f'pvp:{str(battle_key)}:{int(target_user_id)}'


async def _effect_row(db,user_id:int,key:str,target:str='monster'):
    return await (await db._conn.execute(
        'SELECT * FROM chien_dau_hieu_ung WHERE user_id=? AND target=? AND effect_key=?',
        (int(user_id),str(target),str(key))
    )).fetchone()


async def _add_effect(db,user_id:int,key:str,turns:int,value:float=0,stacks:int=1,target:str='monster'):
    meta=await (await db._conn.execute('SELECT stack_max FROM hieu_ung_chien_dau WHERE key=?',(str(key),))).fetchone()
    mx=max(1,int(meta['stack_max'] or 1)) if meta else 1
    old=await _effect_row(db,user_id,key,target)
    ns=min(mx,(int(old['stacks'] or 0) if old else 0)+max(1,int(stacks)))
    nt=max(int(turns),(int(old['turns'] or 0) if old else 0))
    await db._conn.execute('''INSERT INTO chien_dau_hieu_ung(user_id,target,effect_key,stacks,turns,value,updated_at)
      VALUES(?,?,?,?,?,?,?)
      ON CONFLICT(user_id,target,effect_key) DO UPDATE SET
      stacks=excluded.stacks,turns=excluded.turns,value=excluded.value,updated_at=excluded.updated_at''',
      (int(user_id),str(target),str(key),ns,nt,float(value or 0),int(time.time())))


async def combo_multiplier(db,user_id:int,skill:Any,target:str='monster')->tuple[float,list[str]]:
    """Tính combo của kỹ năng trên đúng mục tiêu hiện tại."""
    sk=_rowdict(skill);he=str(sk.get('he_ky_nang') or 'vo').lower(); logs=[]; mult=1.0
    combo=await (await db._conn.execute('SELECT * FROM ky_nang_combo WHERE he=? AND enabled=1 LIMIT 1',(he,))).fetchone()
    if combo:
        effect=str(combo['dieu_kien_hieu_ung'] or '')
        er=await _effect_row(db,user_id,effect,target) if effect else None
        if er and int(er['stacks'] or 0)>=int(combo['stack_can'] or 1):
            bonus=float(combo['bonus_sat_thuong'] or 0)
            if he=='moc': bonus*=min(3,int(er['stacks'] or 1))
            mult*=1+bonus; logs.append(f"🔗 Combo {combo['ten']}: +{bonus*100:.0f}% sát thương.")
            consume=max(0,int(combo['tieu_hao_stack'] or 0))
            if consume:
                left=max(0,int(er['stacks'] or 0)-consume)
                if left<=0:
                    await db._conn.execute('DELETE FROM chien_dau_hieu_ung WHERE user_id=? AND target=? AND effect_key=?',(int(user_id),str(target),effect))
                else:
                    await db._conn.execute('UPDATE chien_dau_hieu_ung SET stacks=? WHERE user_id=? AND target=? AND effect_key=?',(left,int(user_id),str(target),effect))
            add=str(combo['them_hieu_ung'] or '')
            if add and random.random()<float(combo['ti_le_them'] or 0):
                await _add_effect(db,user_id,add,1,0,1,target=target)
                logs.append(f'✨ Combo kích hoạt {EFFECT_DEFS.get(add,(add,))[0]}.')
    state=await (await db._conn.execute('SELECT * FROM chien_dau_combo_state WHERE user_id=?',(int(user_id),))).fetchone()
    if state and str(state['last_skill_key'] or '') and str(state['last_skill_key'])!=str(sk.get('key')):
        chain=min(5,int(state['chain_count'] or 0)+1); mult*=1+min(.10,chain*.02)
        logs.append(f'⚡ Liên Hoàn x{chain}: +{min(10,chain*2)}% sát thương.')
    else:
        chain=1
    await db._conn.execute('''INSERT INTO chien_dau_combo_state(user_id,last_skill_key,last_element,chain_count,updated_at)
      VALUES(?,?,?,?,?)
      ON CONFLICT(user_id) DO UPDATE SET last_skill_key=excluded.last_skill_key,last_element=excluded.last_element,
      chain_count=excluded.chain_count,updated_at=excluded.updated_at''',
      (int(user_id),str(sk.get('key')),he,chain,int(time.time())))
    await db._conn.commit(); return mult,logs


async def apply_skill_effects(db,user_id:int,skill:Any,target:str='monster')->list[str]:
    sk=_rowdict(skill)
    rows=await (await db._conn.execute('''SELECT k.*,h.ten FROM ky_nang_hieu_ung k
      JOIN hieu_ung_chien_dau h ON h.key=k.hieu_ung_key
      WHERE k.ky_nang_key=? AND h.enabled=1''',(str(sk.get('key')),))).fetchall()
    logs=[]
    p=await ensure_skill_progress(db,user_id,str(sk.get('key')),commit=False)
    stage=int(p['bac_linh_ngo'] or 0)
    for r in rows:
        rate=min(.90,max(0,float(r['ti_le'] or 0)+stage*.025))
        if random.random()<=rate:
            await _add_effect(db,user_id,str(r['hieu_ung_key']),int(r['so_luot'] or 1),float(r['gia_tri'] or 0),1,target=target)
            logs.append(f"🜂 {r['ten']} được gây lên mục tiêu.")
            if str(r['hieu_ung_key'])=='han_khi':
                hr=await _effect_row(db,user_id,'han_khi',target)
                if hr and int(hr['stacks'] or 0)>=3 and random.random()<.35:
                    await _add_effect(db,user_id,'dong_bang',1,0,1,target=target)
                    logs.append('❄️ Hàn Khí ngưng kết: mục tiêu bị Đóng Băng!')
    await db._conn.commit();return logs


async def target_def_multiplier(db,user_id:int,target:str='monster')->float:
    r=await _effect_row(db,user_id,'pha_giap',target)
    if not r:return 1.0
    val=float(r['value'] or .12)
    return max(.45,1-min(.55,val*int(r['stacks'] or 1)))


async def monster_def_multiplier(db,user_id:int)->float:
    return await target_def_multiplier(db,user_id,'monster')


async def process_target_effects(db,user_id:int,target:str,target_hp:int,source_atk:int)->dict:
    """Chạy DOT/khống chế do `user_id` đã đặt lên `target` trong một lượt mục tiêu."""
    rows=await (await db._conn.execute(
        'SELECT c.*,h.ten FROM chien_dau_hieu_ung c LEFT JOIN hieu_ung_chien_dau h ON h.key=c.effect_key '
        'WHERE c.user_id=? AND c.target=?',(int(user_id),str(target))
    )).fetchall()
    hp=max(0,int(target_hp));logs=[];stunned=False
    for r in rows:
        key=str(r['effect_key']); stacks=max(1,int(r['stacks'] or 1)); turns=max(0,int(r['turns'] or 0)); val=float(r['value'] or 0)
        if key in ('thieu_dot','trung_doc') and hp>0:
            default=.12 if key=='thieu_dot' else .08
            dmg=max(1,int(max(1,source_atk)*(val or default)*stacks));hp=max(0,hp-dmg)
            logs.append(f"🔥 {r['ten'] or EFFECT_DEFS[key][0]} gây {dmg:,} sát thương.")
        if key in ('dong_bang','choang'):
            stunned=True
        turns-=1
        if turns<=0:
            await db._conn.execute('DELETE FROM chien_dau_hieu_ung WHERE user_id=? AND target=? AND effect_key=?',(int(user_id),str(target),key))
        else:
            await db._conn.execute('UPDATE chien_dau_hieu_ung SET turns=? WHERE user_id=? AND target=? AND effect_key=?',(turns,int(user_id),str(target),key))
    await db._conn.commit();return {'target_hp':hp,'stunned':stunned,'log':logs}


async def process_monster_effects(db,user_id:int,monster_hp:int,player_atk:int)->dict:
    r=await process_target_effects(db,user_id,'monster',monster_hp,player_atk)
    return {'monster_hp':r['target_hp'],'stunned':r['stunned'],'log':r['log']}


async def effects_payload(db,user_id:int)->list[dict]:
    rows=await (await db._conn.execute('''SELECT c.*,h.ten,h.loai,h.mo_ta FROM chien_dau_hieu_ung c
      LEFT JOIN hieu_ung_chien_dau h ON h.key=c.effect_key
      WHERE c.user_id=? ORDER BY c.target,c.effect_key''',(int(user_id),))).fetchall()
    return [dict(r) for r in rows]
