from __future__ import annotations

import json
import random

from .seed import DEFAULT_CONSTITUTIONS, GRADE_META

SUPPORTED_EFFECTS = {
    "hp_percent", "atk_percent", "def_percent", "noi_nang_percent", "speed_percent",
    "crit_rate_percent", "crit_damage_percent", "luck_flat", "cultivation_exp_percent",
}


async def init_the_chat_system(db) -> None:
    await db._conn.executescript("""
    CREATE TABLE IF NOT EXISTS the_chat(
      id INTEGER PRIMARY KEY,
      key TEXT NOT NULL UNIQUE,
      ten TEXT NOT NULL UNIQUE,
      pham_chat TEXT NOT NULL CHECK(pham_chat IN ('ha','thuong','trung','thuong_pham')),
      ten_pham_chat TEXT NOT NULL,
      cap_bac INTEGER NOT NULL CHECK(cap_bac BETWEEN 1 AND 4),
      trong_so INTEGER NOT NULL CHECK(trong_so >= 0),
      hieu_ung_json TEXT NOT NULL DEFAULT '{}',
      mo_ta TEXT NOT NULL DEFAULT '',
      enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1))
    );
    CREATE INDEX IF NOT EXISTS idx_the_chat_roll ON the_chat(enabled,cap_bac,trong_so);
    """)
    cols = {str(r["name"]) for r in await (await db._conn.execute("PRAGMA table_info(nguoi_choi)")).fetchall()}
    if "the_chat_id" not in cols:
        await db._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN the_chat_id INTEGER")
    if "the_chat_da_thuc_tinh" not in cols:
        await db._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN the_chat_da_thuc_tinh INTEGER NOT NULL DEFAULT 0")
    # Chỉ seed những bản ghi còn thiếu. Không ghi đè trọng số/hiệu ứng đã được
    # cân bằng trực tiếp trong DB ở các lần khởi động sau.
    await db._conn.executemany(
        """INSERT OR IGNORE INTO the_chat(
             id,key,ten,pham_chat,ten_pham_chat,cap_bac,trong_so,hieu_ung_json,mo_ta,enabled
           ) VALUES(:id,:key,:ten,:pham_chat,:ten_pham_chat,:cap_bac,:trong_so,:hieu_ung_json,:mo_ta,1)""",
        DEFAULT_CONSTITUTIONS,
    )
    await db._conn.execute("CREATE INDEX IF NOT EXISTS idx_nguoi_choi_the_chat ON nguoi_choi(the_chat_id)")
    await db._conn.commit()


def _effects(raw) -> dict[str, float]:
    try:
        data = json.loads(raw or "{}") if not isinstance(raw, dict) else raw
    except Exception:
        data = {}
    out: dict[str, float] = {}
    for k, v in (data or {}).items():
        if k not in SUPPORTED_EFFECTS:
            continue
        try:
            out[k] = float(v)
        except (TypeError, ValueError):
            continue
    return out


async def get_the_chat_row(db, user_id: int):
    return await (await db._conn.execute(
        """SELECT t.* FROM nguoi_choi n
           LEFT JOIN the_chat t ON t.id=n.the_chat_id
           WHERE n.user_id=? AND n.the_chat_da_thuc_tinh=1""",
        (int(user_id),),
    )).fetchone()


async def get_the_chat_bonuses(db, user_id: int) -> dict[str, float]:
    row = await get_the_chat_row(db, user_id)
    return _effects(row["hieu_ung_json"]) if row else {}


async def the_chat_payload(db, user_id: int) -> dict:
    p = await db.get_player(int(user_id))
    awakened = bool(p and int(p["the_chat_da_thuc_tinh"] or 0)) if p and "the_chat_da_thuc_tinh" in p.keys() else False
    row = await get_the_chat_row(db, int(user_id)) if awakened else None
    grade_rates = []
    total = sum(int(x["total_weight"]) for x in GRADE_META.values()) or 1
    for key, meta in GRADE_META.items():
        grade_rates.append({
            "key": key,
            "ten": meta["name"],
            "ti_le": round(int(meta["total_weight"]) * 100.0 / total, 4),
        })
    if not row:
        return {"da_thuc_tinh": False, "the_chat": None, "ti_le_pham_chat": grade_rates}
    data = dict(row)
    data["hieu_ung"] = _effects(data.pop("hieu_ung_json", "{}"))
    data["ti_le_rieng"] = round(int(data["trong_so"] or 0) / total * 100.0, 6)
    return {"da_thuc_tinh": True, "the_chat": data, "ti_le_pham_chat": grade_rates}


async def thuc_tinh_the_chat(db, user_id: int) -> tuple[dict | None, str | None]:
    p = await db.get_player(int(user_id))
    if not p:
        return None, "Người chơi không tồn tại."
    if "the_chat_da_thuc_tinh" in p.keys() and int(p["the_chat_da_thuc_tinh"] or 0):
        return None, "Bạn đã thức tỉnh Thể Chất."
    rows = await (await db._conn.execute(
        "SELECT * FROM the_chat WHERE enabled=1 AND trong_so>0 ORDER BY id"
    )).fetchall()
    if not rows:
        return None, "Chưa có cấu hình Thể Chất khả dụng."
    total = sum(max(0, int(r["trong_so"] or 0)) for r in rows)
    roll = random.randint(1, total)
    acc = 0
    chosen = rows[-1]
    for row in rows:
        acc += max(0, int(row["trong_so"] or 0))
        if roll <= acc:
            chosen = row
            break
    await db._conn.execute(
        "UPDATE nguoi_choi SET the_chat_id=?,the_chat_da_thuc_tinh=1 WHERE user_id=?",
        (int(chosen["id"]), int(user_id)),
    )
    await db._conn.commit()
    data = dict(chosen)
    data["hieu_ung"] = _effects(data.pop("hieu_ung_json", "{}"))
    data["ti_le_rieng"] = round(int(data["trong_so"] or 0) / total * 100.0, 6)
    return data, None

# ===== V92 · Tiến hóa / sở hữu nhiều Thể Chất =====
# Các điều kiện được seed thành bảng DB để admin có thể cân bằng sau này mà
# không phải sửa code. Mỗi Thể Chất chỉ tiến hóa lên phẩm kế tiếp.
_EVOLUTION_TIER = {
    2: {  # Hạ -> Thường
        'realm_order': 3,
        'realm_name': 'Khí Động',
        'items': [{'id': 30001, 'qty': 5}, {'id': 20001, 'qty': 3}],
        'manual_level': 1,
    },
    3: {  # Thường -> Trung
        'realm_order': 6,
        'realm_name': 'Thần Du',
        'items': [{'id': 30002, 'qty': 8}, {'id': 40001, 'qty': 3}, {'id': 20001, 'qty': 8}],
        'manual_level': 2,
    },
    4: {  # Trung -> Thượng
        'realm_order': 9,
        'realm_name': 'Thánh Vương',
        'items': [{'id': 30002, 'qty': 15}, {'id': 40001, 'qty': 8}, {'id': 20001, 'qty': 15}],
        'manual_level': 3,
    },
}

_ELEMENT_WORDS = {
    'kim': ('kim', 'kiếm', 'cang', 'bạch đế', 'canh'),
    'moc': ('mộc', 'thanh liên', 'trường sinh', 'kiến mộc'),
    'thuy': ('thủy', 'hải', 'băng', 'huyền minh'),
    'hoa': ('hỏa', 'viêm', 'dương', 'nhật', 'phượng'),
    'tho': ('thổ', 'địa', 'sơn', 'hậu thổ'),
}


def _body_element(name: str, body_id: int) -> str:
    s = str(name or '').lower()
    for he, words in _ELEMENT_WORDS.items():
        if any(w in s for w in words):
            return he
    return ('kim', 'moc', 'thuy', 'hoa', 'tho')[max(0, int(body_id) - 1) % 5]


def _manual_key_for_target(target: dict, target_rank: int) -> str:
    he = _body_element(str(target.get('ten') or ''), int(target.get('id') or 1))
    lv = int(_EVOLUTION_TIER.get(int(target_rank), {}).get('manual_level', 1))
    return f'cp_{he}_{lv}'


async def _ensure_the_chat_evolution_schema(db) -> None:
    await db._conn.executescript("""
    CREATE TABLE IF NOT EXISTS nguoi_choi_the_chat_so_huu(
      user_id INTEGER NOT NULL,
      the_chat_id INTEGER NOT NULL,
      acquired_at INTEGER NOT NULL DEFAULT 0,
      source TEXT NOT NULL DEFAULT 'awaken',
      PRIMARY KEY(user_id,the_chat_id)
    );
    CREATE INDEX IF NOT EXISTS idx_the_chat_owned_user ON nguoi_choi_the_chat_so_huu(user_id,acquired_at);

    CREATE TABLE IF NOT EXISTS the_chat_tien_hoa(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      from_the_chat_id INTEGER NOT NULL,
      to_the_chat_id INTEGER NOT NULL,
      dieu_kien_json TEXT NOT NULL DEFAULT '{}',
      huong_dan TEXT NOT NULL DEFAULT '',
      enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
      UNIQUE(from_the_chat_id,to_the_chat_id)
    );
    CREATE INDEX IF NOT EXISTS idx_the_chat_evolve_from ON the_chat_tien_hoa(from_the_chat_id,enabled);

    CREATE TABLE IF NOT EXISTS lich_su_tien_hoa_the_chat(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id INTEGER NOT NULL,
      from_the_chat_id INTEGER NOT NULL,
      to_the_chat_id INTEGER NOT NULL,
      old_realm_order INTEGER NOT NULL DEFAULT 1,
      old_stage INTEGER NOT NULL DEFAULT 1,
      old_exp INTEGER NOT NULL DEFAULT 0,
      created_at INTEGER NOT NULL DEFAULT 0
    );
    """)
    # Đồng bộ người chơi cũ: Thể Chất đang dùng luôn được coi là đã sở hữu.
    await db._conn.execute("""
      INSERT OR IGNORE INTO nguoi_choi_the_chat_so_huu(user_id,the_chat_id,acquired_at,source)
      SELECT user_id,the_chat_id,strftime('%s','now'),'legacy'
      FROM nguoi_choi
      WHERE COALESCE(the_chat_da_thuc_tinh,0)=1 AND the_chat_id IS NOT NULL
    """)


async def _seed_the_chat_evolution_rules(db) -> None:
    existing = await (await db._conn.execute('SELECT COUNT(*) AS c FROM the_chat_tien_hoa')).fetchone()
    if existing and int(existing['c'] or 0) > 0:
        return
    rows = [dict(r) for r in await (await db._conn.execute(
        'SELECT id,key,ten,pham_chat,ten_pham_chat,cap_bac FROM the_chat WHERE enabled=1 ORDER BY cap_bac,id'
    )).fetchall()]
    by_rank: dict[int, list[dict]] = {}
    for r in rows:
        by_rank.setdefault(int(r['cap_bac']), []).append(r)
    for rank in (1, 2, 3):
        srcs = by_rank.get(rank, [])
        dsts = by_rank.get(rank + 1, [])
        if not srcs or not dsts:
            continue
        tier = _EVOLUTION_TIER[rank + 1]
        for i, src in enumerate(srcs):
            # 3 nhánh kế tiếp, ổn định theo ID để mỗi Thể Chất có lựa chọn riêng.
            indexes = []
            for off in (0, 1, 2):
                idx = (i * 3 + off * 7 + int(src['id'])) % len(dsts)
                if idx not in indexes:
                    indexes.append(idx)
            for idx in indexes:
                dst = dsts[idx]
                manual_key = _manual_key_for_target(dst, rank + 1)
                cond = {
                    'realm_order': int(tier['realm_order']),
                    'items': [dict(x) for x in tier['items']],
                    'cong_phap_key': manual_key,
                }
                guide = (
                    f"Muốn tiến hóa từ {src['ten']} lên {dst['ten']}, cần đạt tối thiểu "
                    f"{tier['realm_name']}, sở hữu đủ vật phẩm và đã lĩnh ngộ Công Pháp yêu cầu. "
                    "Khi tiến hóa thành công, toàn bộ tiến độ Tu Vi/Cảnh Giới sẽ trở về Thối Thể tầng 1, EXP 0; "
                    "Thể Chất cũ vẫn được giữ và có thể chuyển lại miễn phí."
                )
                await db._conn.execute(
                    '''INSERT OR IGNORE INTO the_chat_tien_hoa(from_the_chat_id,to_the_chat_id,dieu_kien_json,huong_dan,enabled)
                       VALUES(?,?,?,?,1)''',
                    (int(src['id']), int(dst['id']), json.dumps(cond, ensure_ascii=False, separators=(',', ':')), guide),
                )


# Giữ lại init gốc rồi bọc thêm schema tiến hóa.
_init_the_chat_system_base = init_the_chat_system


async def init_the_chat_system(db) -> None:
    await _init_the_chat_system_base(db)
    await _ensure_the_chat_evolution_schema(db)
    await _seed_the_chat_evolution_rules(db)
    await db._conn.commit()


def _safe_json(raw, fallback):
    try:
        return json.loads(raw or '') if isinstance(raw, str) else (raw if raw is not None else fallback)
    except Exception:
        return fallback


async def _item_count(db, user_id: int, item_id: int) -> int:
    inv = await db._get_player_items(int(user_id), 'nhan_khong_gian')
    return sum(max(0, int(x.get('so_luong', 1) or 0)) for x in inv if int(x.get('id_vp', -1) or -1) == int(item_id))


async def _consume_items_no_commit(db, user_id: int, requirements: list[dict]) -> None:
    inv = await db._get_player_items(int(user_id), 'nhan_khong_gian')
    for req in requirements:
        iid = int(req.get('id') or 0); need = max(0, int(req.get('qty') or 0))
        if iid <= 0 or need <= 0:
            continue
        total = sum(max(0, int(x.get('so_luong', 1) or 0)) for x in inv if int(x.get('id_vp', -1) or -1) == iid)
        if total < need:
            dn = await db.get_dinh_nghia_vat_pham(iid)
            raise ValueError(f"Không đủ {dn['ten'] if dn else f'vật phẩm #{iid}'}. Cần {need}, đang có {total}.")
    for req in requirements:
        iid = int(req.get('id') or 0); remain = max(0, int(req.get('qty') or 0))
        for item in list(inv):
            if remain <= 0:
                break
            if int(item.get('id_vp', -1) or -1) != iid:
                continue
            have = max(0, int(item.get('so_luong', 1) or 0)); take = min(have, remain)
            have -= take; remain -= take
            if have <= 0:
                inv.remove(item)
            else:
                item['so_luong'] = have
    await db._save_json_items(int(user_id), 'nhan_khong_gian', inv, commit=False)


async def _condition_status(db, user_id: int, cond: dict) -> tuple[bool, list[dict]]:
    p = await db.get_player(int(user_id))
    if not p:
        return False, []
    rr = await db.def_fetchone('SELECT realm_order,name FROM cultivation_realm WHERE id=?', (int(p['cultivation_realm_id']),))
    cur_order = int(rr['realm_order'] if rr else 1)
    need_order = max(1, int(cond.get('realm_order', 1) or 1))
    need_realm = await db.def_fetchone('SELECT name FROM cultivation_realm WHERE realm_order=?', (need_order,))
    checks: list[dict] = [{
        'type': 'realm', 'label': f"Cảnh giới tối thiểu: {need_realm['name'] if need_realm else f'bậc {need_order}'}",
        'ok': cur_order >= need_order,
        'current': rr['name'] if rr else '',
    }]
    for req in cond.get('items', []) or []:
        iid = int(req.get('id') or 0); qty = max(1, int(req.get('qty') or 1)); have = await _item_count(db, user_id, iid)
        dn = await db.get_dinh_nghia_vat_pham(iid)
        checks.append({'type': 'item', 'item_id': iid, 'label': f"{dn['ten'] if dn else f'Vật phẩm #{iid}'} x{qty}", 'ok': have >= qty, 'current': have, 'need': qty})
    cp_key = str(cond.get('cong_phap_key') or '')
    if cp_key:
        cp = await (await db._conn.execute('SELECT id,ten FROM cong_phap WHERE key=?', (cp_key,))).fetchone()
        own = None
        if cp:
            own = await (await db._conn.execute('SELECT tang FROM nguoi_choi_cong_phap WHERE user_id=? AND cong_phap_id=?', (int(user_id), int(cp['id'])))).fetchone()
        checks.append({'type': 'cong_phap', 'key': cp_key, 'label': f"Công Pháp: {cp['ten'] if cp else cp_key}", 'ok': bool(own), 'current': int(own['tang']) if own else 0})
    return all(bool(x.get('ok')) for x in checks), checks


async def _owned_the_chat_rows(db, user_id: int) -> list[dict]:
    rows = await (await db._conn.execute('''
      SELECT t.*,o.acquired_at,o.source
      FROM nguoi_choi_the_chat_so_huu o JOIN the_chat t ON t.id=o.the_chat_id
      WHERE o.user_id=? ORDER BY t.cap_bac DESC,o.acquired_at ASC,t.id ASC
    ''', (int(user_id),))).fetchall()
    out=[]
    for r in rows:
        d=dict(r); d['hieu_ung']=_effects(d.pop('hieu_ung_json','{}')); out.append(d)
    return out


_the_chat_payload_base = the_chat_payload


def _with_dac_thu(d: dict) -> dict:
    """Gắn nội tại chiến đấu riêng của Thể Chất Thượng phẩm (nếu có) để hiển thị."""
    from src.features.thien_phu.skills import THE_CHAT_SKILLS
    special = THE_CHAT_SKILLS.get(str((d or {}).get('key') or ''))
    return dict(d, dac_thu={'ten': special['name'], 'mo_ta': special['desc']}) if special else d


async def the_chat_payload(db, user_id: int) -> dict:
    base = await _the_chat_payload_base(db, int(user_id))
    if not base.get('da_thuc_tinh') or not base.get('the_chat'):
        base['so_huu'] = []
        base['tien_hoa'] = []
        base['canh_bao_tien_hoa'] = 'Tiến hóa Thể Chất sẽ reset toàn bộ Tu Vi/Cảnh Giới về Thối Thể tầng 1, EXP 0.'
        return base
    current_id = int(base['the_chat']['id'])
    owned = await _owned_the_chat_rows(db, int(user_id))
    owned_ids = {int(x['id']) for x in owned}
    rules = await (await db._conn.execute('''
      SELECT e.id AS rule_id,e.dieu_kien_json,e.huong_dan,t.*
      FROM the_chat_tien_hoa e JOIN the_chat t ON t.id=e.to_the_chat_id
      WHERE e.from_the_chat_id=? AND e.enabled=1 AND t.enabled=1
      ORDER BY t.cap_bac,t.id
    ''', (current_id,))).fetchall()
    evos=[]
    for r in rules:
        d=dict(r); cond=_safe_json(d.pop('dieu_kien_json','{}'),{}); guide=str(d.pop('huong_dan','') or '')
        effects=_effects(d.pop('hieu_ung_json','{}')); can,checks=await _condition_status(db,int(user_id),cond)
        tid=int(d['id'])
        evos.append({
            'rule_id':int(d.pop('rule_id')),
            'target':dict(d,hieu_ung=effects),
            'conditions':checks,
            'can_evolve':bool(can and tid not in owned_ids),
            'already_owned':tid in owned_ids,
            'guide':guide,
        })
    base['so_huu']=[_with_dac_thu(x) for x in owned]
    base['tien_hoa']=[dict(e,target=_with_dac_thu(e['target'])) for e in evos]
    base['the_chat']=_with_dac_thu(base['the_chat'])
    base['canh_bao_tien_hoa']='⚠️ Mỗi lần tiến hóa: toàn bộ Tu Vi/Cảnh Giới và bonus tích lũy từ tu luyện sẽ về Thối Thể tầng 1, EXP 0. Trang bị, vật phẩm, Công Pháp, Kỹ Năng và các Thể Chất đã sở hữu vẫn giữ nguyên.'
    return base


async def chuyen_the_chat(db, user_id: int, target_id: int) -> tuple[bool, str]:
    target_id=int(target_id); user_id=int(user_id)
    p=await db.get_player(user_id)
    if not p or not int(p['the_chat_da_thuc_tinh'] or 0):
        return False,'Bạn chưa thức tỉnh Thể Chất.'
    own=await (await db._conn.execute('SELECT 1 FROM nguoi_choi_the_chat_so_huu WHERE user_id=? AND the_chat_id=?',(user_id,target_id))).fetchone()
    if not own:
        return False,'Bạn chưa sở hữu Thể Chất này.'
    if int(p['the_chat_id'] or 0)==target_id:
        return False,'Thể Chất này đang được sử dụng.'
    row=await (await db._conn.execute('SELECT ten FROM the_chat WHERE id=? AND enabled=1',(target_id,))).fetchone()
    if not row:
        return False,'Thể Chất không tồn tại hoặc đã bị khóa.'
    await db._conn.execute('UPDATE nguoi_choi SET the_chat_id=? WHERE user_id=?',(target_id,user_id))
    await db._conn.commit()
    return True,f"Đã chuyển sang Thể Chất {row['ten']}. Việc chuyển đổi không ảnh hưởng Tu Vi."


async def tien_hoa_the_chat(db, user_id: int, target_id: int) -> tuple[bool, str]:
    from src.core.player_locks import inventory_lock
    import time
    user_id=int(user_id); target_id=int(target_id)
    async with inventory_lock(user_id):
        p=await db.get_player(user_id)
        if not p or not int(p['the_chat_da_thuc_tinh'] or 0) or not p['the_chat_id']:
            return False,'Bạn chưa thức tỉnh Thể Chất.'
        from_id=int(p['the_chat_id'])
        rule=await (await db._conn.execute('''SELECT * FROM the_chat_tien_hoa WHERE from_the_chat_id=? AND to_the_chat_id=? AND enabled=1''',(from_id,target_id))).fetchone()
        if not rule:
            return False,'Thể Chất hiện tại không có nhánh tiến hóa tới mục tiêu này.'
        own=await (await db._conn.execute('SELECT 1 FROM nguoi_choi_the_chat_so_huu WHERE user_id=? AND the_chat_id=?',(user_id,target_id))).fetchone()
        if own:
            return False,'Bạn đã sở hữu Thể Chất này. Hãy dùng chức năng Chuyển đổi.'
        cond=_safe_json(rule['dieu_kien_json'],{})
        can,checks=await _condition_status(db,user_id,cond)
        if not can:
            missing=', '.join(str(x['label']) for x in checks if not x.get('ok'))
            return False,'Chưa đủ điều kiện tiến hóa: '+missing
        target=await (await db._conn.execute('SELECT ten,ten_pham_chat FROM the_chat WHERE id=? AND enabled=1',(target_id,))).fetchone()
        if not target:
            return False,'Thể Chất mục tiêu không khả dụng.'
        rr=await db.def_fetchone('SELECT realm_order FROM cultivation_realm WHERE id=?',(int(p['cultivation_realm_id']),))
        old_order=int(rr['realm_order'] if rr else 1); old_stage=int(p['cultivation_stage'] or 1); old_exp=int(p['cultivation_exp'] or 0)
        try:
            await db._conn.execute('BEGIN IMMEDIATE')
            await _consume_items_no_commit(db,user_id,cond.get('items',[]) or [])
            first=await (await db._conn.execute('SELECT id FROM cultivation_realm ORDER BY realm_order ASC LIMIT 1')).fetchone()
            first_id=int(first['id'] if first else 1)
            await db._conn.execute('''UPDATE nguoi_choi SET
                the_chat_id=?, cultivation_realm_id=?, cultivation_stage=1, cultivation_exp=0,
                cultivation_fate=0, tribulation_bonus=0, is_demonized=0, demonized_original_realm=NULL,
                cultivation_stat_bonus=0, cultivation_speed_bonus=0, cultivation_crit_rate_bonus=0,
                is_retreating=0, retreat_start_time=0, retreat_end_time=0, retreat_realm_id=NULL,
                retreat_stage=NULL, retreat_claimed_until=0
                WHERE user_id=?''',(target_id,first_id,user_id))
            now=int(time.time())
            await db._conn.execute('INSERT OR IGNORE INTO nguoi_choi_the_chat_so_huu(user_id,the_chat_id,acquired_at,source) VALUES(?,?,?,?)',(user_id,from_id,now,'evolution_previous'))
            await db._conn.execute('INSERT INTO nguoi_choi_the_chat_so_huu(user_id,the_chat_id,acquired_at,source) VALUES(?,?,?,?)',(user_id,target_id,now,'evolution'))
            await db._conn.execute('INSERT INTO lich_su_tien_hoa_the_chat(user_id,from_the_chat_id,to_the_chat_id,old_realm_order,old_stage,old_exp,created_at) VALUES(?,?,?,?,?,?,?)',(user_id,from_id,target_id,old_order,old_stage,old_exp,now))
            await db._conn.commit()
        except Exception:
            await db._conn.rollback()
            raise
        return True,f"Tiến hóa thành công: {target['ten']} · {target['ten_pham_chat']}. Toàn bộ Tu Vi đã trở về Thối Thể tầng 1 để tu luyện lại từ đầu."
