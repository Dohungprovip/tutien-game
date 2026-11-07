from __future__ import annotations

import json
import logging

LOGGER = logging.getLogger("tutien.ky_ngo")
import random
import time
from typing import Any

from src.core.player_locks import player_lock


def _loads(raw: Any, default):
    if isinstance(raw, type(default)):
        return raw
    try:
        value = json.loads(raw or '')
        return value if isinstance(value, type(default)) else default
    except Exception:
        return default


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


async def _player_context(db, user_id: int) -> dict:
    p = await db.get_player(int(user_id))
    if not p:
        raise ValueError('Không tìm thấy nhân vật.')
    realm = await (await db._conn.execute(
        'SELECT realm_order,name FROM cultivation_realm WHERE id=?',
        (int(p['cultivation_realm_id'] or 1),)
    )).fetchone()
    map_row = None
    if int(p['ban_do_hien_tai_id'] or 0):
        map_row = await (await db._conn.execute(
            'SELECT id,khu_vuc_id,ten FROM ban_do WHERE id=?',
            (int(p['ban_do_hien_tai_id']),)
        )).fetchone()
    linh_can = await db.get_linh_can_player(int(user_id)) if int(p['linh_can_da_thuc_tinh'] or 0) else []
    body = None
    if int(p['the_chat_id'] or 0):
        body = await (await db._conn.execute('SELECT * FROM the_chat WHERE id=?', (int(p['the_chat_id']),))).fetchone()
    manuals = await (await db._conn.execute('''
        SELECT DISTINCT c.he
        FROM nguoi_choi_cong_phap n
        JOIN cong_phap c ON c.id=n.cong_phap_id
        WHERE n.user_id=?
    ''', (int(user_id),))).fetchall()
    return {
        'player': p,
        'realm_order': int(realm['realm_order'] or 1) if realm else 1,
        'realm_name': str(realm['name'] or '') if realm else '',
        'map_id': int(map_row['id']) if map_row else None,
        'map_name': str(map_row['ten']) if map_row else '',
        'khu_vuc_id': int(map_row['khu_vuc_id']) if map_row and map_row['khu_vuc_id'] is not None else None,
        'linh_can': [dict(x) for x in linh_can],
        'the_chat': dict(body) if body else None,
        'manual_he': {str(x['he'] or '').lower() for x in manuals},
        'co_duyen': max(0, int(p['cultivation_fate'] or 0)),
        'khi_van': max(0, int(p['khi_van'] or 0)) if 'khi_van' in p.keys() else 0,
        'nghiep_luc': max(0, int(p['nghiep_luc'] or 0)) if 'nghiep_luc' in p.keys() else 0,
        'linh_thach': max(0, int(p['linh_thach'] or 0)),
    }


async def _item_count(db, user_id: int, item_id: int) -> int:
    p = await db.get_player(int(user_id))
    if not p:
        return 0
    items = _loads(p['nhan_khong_gian'], [])
    return sum(max(0, int(x.get('so_luong', 0) or 0)) for x in items if int(x.get('id_vp', -1) or -1) == int(item_id))


async def _requirements(db, user_id: int, cond: dict, ctx: dict | None = None) -> tuple[bool, list[str]]:
    cond = cond or {}
    ctx = ctx or await _player_context(db, user_id)
    reasons: list[str] = []
    if int(cond.get('min_khi_van', 0) or 0) > int(ctx['khi_van']):
        reasons.append(f"Cần Khí Vận ≥ {int(cond['min_khi_van'])}")
    if int(cond.get('min_nghiep_luc', 0) or 0) > int(ctx['nghiep_luc']):
        reasons.append(f"Cần Nghiệp Lực ≥ {int(cond['min_nghiep_luc'])}")
    if cond.get('max_nghiep_luc') is not None and int(ctx['nghiep_luc']) > int(cond['max_nghiep_luc']):
        reasons.append(f"Nghiệp Lực phải ≤ {int(cond['max_nghiep_luc'])}")
    if int(cond.get('min_co_duyen', 0) or 0) > int(ctx['co_duyen']):
        reasons.append(f"Cần Cơ Duyên ≥ {int(cond['min_co_duyen'])}")
    if int(cond.get('min_linh_thach', 0) or 0) > int(ctx['linh_thach']):
        reasons.append(f"Cần {int(cond['min_linh_thach']):,} Linh Thạch")
    if int(cond.get('realm_min', 0) or 0) > int(ctx['realm_order']):
        reasons.append(f"Cần đại cảnh giới bậc {int(cond['realm_min'])} trở lên")

    he = str(cond.get('linh_can_he') or '').strip().lower()
    if he:
        roots = [x for x in ctx['linh_can'] if str(x.get('he') or '').lower() == he]
        if not roots:
            he_name={'kim':'Kim','moc':'Mộc','thuy':'Thủy','hoa':'Hỏa','tho':'Thổ'}.get(he,he.title())
            reasons.append(f"Cần {he_name} Linh Căn")
        else:
            need = int(cond.get('min_linh_can_do_tinh_khiet', 0) or 0)
            if need and max(int(x.get('do_tinh_khiet', 0) or 0) for x in roots) < need:
                reasons.append(f"Độ tinh khiết Linh Căn cần ≥ {need}%")

    manual_he = str(cond.get('cong_phap_he') or '').strip().lower()
    if manual_he and manual_he not in ctx['manual_he']:
        he_name={'kim':'Kim','moc':'Mộc','thuy':'Thủy','hoa':'Hỏa','tho':'Thổ','vo':'Vô'}.get(manual_he,manual_he.title())
        reasons.append(f"Cần sở hữu Công Pháp hệ {he_name}")

    body_grades = cond.get('the_chat_pham')
    if body_grades:
        allowed = {str(x).lower() for x in (body_grades if isinstance(body_grades, list) else [body_grades])}
        current = str((ctx.get('the_chat') or {}).get('pham_chat') or '').lower()
        if current not in allowed:
            reasons.append('Thể Chất không đạt yêu cầu')

    item_id = int(cond.get('item_id', 0) or 0)
    item_qty = max(1, int(cond.get('item_qty', 1) or 1))
    if item_id and await _item_count(db, user_id, item_id) < item_qty:
        dn = await db.get_dinh_nghia_vat_pham(item_id)
        reasons.append(f"Cần {item_qty} {(dn['ten'] if dn else 'vật phẩm')}" )
    return (not reasons), reasons


async def _consume_inventory_item(db, user_id: int, item_id: int, qty: int) -> None:
    qty = max(0, int(qty))
    if qty <= 0:
        return
    p = await db.get_player(int(user_id))
    items = _loads(p['nhan_khong_gian'], [])
    remain = qty
    for item in items:
        if remain <= 0:
            break
        if int(item.get('id_vp', -1) or -1) != int(item_id):
            continue
        have = max(0, int(item.get('so_luong', 0) or 0))
        take = min(have, remain)
        item['so_luong'] = have - take
        remain -= take
    if remain > 0:
        raise ValueError('Không đủ vật phẩm để thực hiện lựa chọn này.')
    items = [x for x in items if int(x.get('so_luong', 0) or 0) > 0]
    await db._conn.execute('UPDATE nguoi_choi SET nhan_khong_gian=?,inventory_version=COALESCE(inventory_version,0)+1 WHERE user_id=?', (_dump(items), int(user_id)))


async def _apply_cost(db, user_id: int, cost: dict) -> list[str]:
    cost = cost or {}
    p = await db.get_player(int(user_id))
    if not p:
        raise ValueError('Không tìm thấy nhân vật.')
    lt = max(0, int(cost.get('linh_thach', 0) or 0))
    fate = max(0, int(cost.get('co_duyen', 0) or 0))
    if lt > int(p['linh_thach'] or 0):
        raise ValueError('Không đủ Linh Thạch.')
    if fate > int(p['cultivation_fate'] or 0):
        raise ValueError('Không đủ Cơ Duyên.')
    for x in cost.get('items', []) or []:
        iid = int(x.get('id', 0) or 0); qty = max(1, int(x.get('qty', 1) or 1))
        if iid and await _item_count(db, user_id, iid) < qty:
            dn = await db.get_dinh_nghia_vat_pham(iid)
            raise ValueError(f"Không đủ {dn['ten'] if dn else 'vật phẩm' }.")
    text=[]
    if lt:
        await db._conn.execute('UPDATE nguoi_choi SET linh_thach=linh_thach-? WHERE user_id=?', (lt, int(user_id)))
        text.append(f'-{lt:,} Linh Thạch')
    if fate:
        await db._conn.execute('UPDATE nguoi_choi SET cultivation_fate=MAX(0,cultivation_fate-?) WHERE user_id=?', (fate, int(user_id)))
        text.append(f'-{fate} Cơ Duyên')
    for x in cost.get('items', []) or []:
        iid = int(x.get('id', 0) or 0); qty = max(1, int(x.get('qty', 1) or 1))
        if not iid: continue
        await _consume_inventory_item(db, user_id, iid, qty)
        dn = await db.get_dinh_nghia_vat_pham(iid)
        text.append(f"-{qty} {dn['ten'] if dn else 'vật phẩm'}")
    return text


async def _apply_reward(db, user_id: int, reward: dict, changes: dict) -> list[str]:
    reward = reward or {}; changes = changes or {}
    out: list[str] = []
    lt = max(0, int(reward.get('linh_thach', 0) or 0))
    fate = int(reward.get('co_duyen', 0) or 0)
    insight = max(0, int(reward.get('diem_linh_ngo', 0) or 0))
    exp = max(0, int(reward.get('exp', 0) or 0))
    if lt:
        await db._conn.execute('UPDATE nguoi_choi SET linh_thach=linh_thach+? WHERE user_id=?', (lt, int(user_id)))
        out.append(f'+{lt:,} Linh Thạch')
    if fate:
        await db._conn.execute('UPDATE nguoi_choi SET cultivation_fate=MIN(100,MAX(0,cultivation_fate+?)) WHERE user_id=?', (fate, int(user_id)))
        out.append(f"{fate:+d} Cơ Duyên")
    if insight:
        await db._conn.execute('UPDATE nguoi_choi SET diem_linh_ngo=diem_linh_ngo+? WHERE user_id=?', (insight, int(user_id)))
        out.append(f'+{insight} Điểm Lĩnh Ngộ')
    if exp:
        actual = await db.cong_thuong_danhquai(int(user_id), exp, 0, commit=False)
        if actual:
            out.append(f'+{actual:,} Tu Vi')

    luck = int(changes.get('khi_van', 0) or 0)
    karma = int(changes.get('nghiep_luc', 0) or 0)
    if karma > 0:
        from src.features.thien_phu.service import get_thien_phu_skills
        from src.features.thien_phu.skills import KARMA_RELIEF
        karma = int(karma * (1.0 - KARMA_RELIEF * (await get_thien_phu_skills(db, int(user_id))).get('do_hoa', 0.0)))
    hp_pct = float(changes.get('hp_percent', 0) or 0)
    if luck:
        await db._conn.execute('UPDATE nguoi_choi SET khi_van=MAX(0,khi_van+?) WHERE user_id=?', (luck, int(user_id)))
        out.append(f"{luck:+d} Khí Vận")
    if karma:
        await db._conn.execute('UPDATE nguoi_choi SET nghiep_luc=MAX(0,nghiep_luc+?) WHERE user_id=?', (karma, int(user_id)))
        out.append(f"{karma:+d} Nghiệp Lực")
    if hp_pct:
        p = await db.get_player(int(user_id))
        cur = max(1, int(p['hp'] or 1))
        in_dungeon = False
        try:
            bst = await db.bicanh_get_state(int(user_id))
            if bst and int(bst.get('tang') or 0) > 0:
                in_dungeon = True
                cur = max(1, int(bst.get('player_hp') or cur))
        except Exception:
            bst = None
        new_hp = max(1, int(round(cur * (1.0 + hp_pct / 100.0))))
        if hp_pct > 0:
            new_hp = min(int(p['hp_max'] or new_hp), new_hp)
        await db._conn.execute('UPDATE nguoi_choi SET hp=? WHERE user_id=?', (new_hp, int(user_id)))
        if in_dungeon:
            await db._conn.execute('UPDATE bicanh_state SET player_hp=? WHERE user_id=?', (new_hp, int(user_id)))
        out.append(f"{hp_pct:+g}% Khí Huyết")

    for item in reward.get('items', []) or []:
        iid = int(item.get('id', 0) or 0); qty = max(1, int(item.get('qty', 1) or 1))
        if not iid: continue
        dn = await db.get_dinh_nghia_vat_pham(iid)
        if not dn: continue
        await db.them_vat_pham(int(user_id), iid, qty, commit=False)
        out.append(f"+{qty} {dn['ten']}")
    if hasattr(db, 'dong_bo_linh_thach_inventory'):
        try: await db.dong_bo_linh_thach_inventory(int(user_id), commit=False)
        except Exception:
            LOGGER.exception("Kỳ Ngộ cập nhật Linh Thạch nhưng mirror chưa đồng bộ user_id=%s", int(user_id))
    return out


async def _history_row_payload(db, row) -> dict:
    if not row:
        return {}
    d = dict(row)
    event = await (await db._conn.execute('SELECT key,ten,loai FROM ky_ngo WHERE id=?', (int(d['ky_ngo_id']),))).fetchone()
    result = _loads(d.get('ket_qua_json'), {})
    return {
        'id': int(d['id']),
        'event_key': str(event['key']) if event else '',
        'ten': str(event['ten']) if event else 'Kỳ Ngộ',
        'loai': str(event['loai']) if event else '',
        'nguon': str(d.get('nguon') or ''),
        'trang_thai': str(d.get('trang_thai') or ''),
        'triggered_at': int(d.get('triggered_at') or 0),
        'resolved_at': int(d.get('resolved_at') or 0),
        'ket_qua': result,
    }


async def _pending_payload(db, user_id: int, row=None) -> dict | None:
    if row is None:
        row = await (await db._conn.execute('''
            SELECT * FROM nguoi_choi_ky_ngo
            WHERE user_id=? AND trang_thai='pending'
            ORDER BY id DESC LIMIT 1
        ''', (int(user_id),))).fetchone()
    if not row:
        return None
    e = await (await db._conn.execute('SELECT * FROM ky_ngo WHERE id=?', (int(row['ky_ngo_id']),))).fetchone()
    if not e:
        return None
    ctx = await _player_context(db, user_id)
    choices = await (await db._conn.execute('''
        SELECT * FROM ky_ngo_lua_chon
        WHERE ky_ngo_id=? AND enabled=1 ORDER BY thu_tu,id
    ''', (int(e['id']),))).fetchall()
    out=[]
    for c in choices:
        ok, reasons = await _requirements(db, user_id, _loads(c['dieu_kien_json'], {}), ctx)
        raw_cost = _loads(c['chi_phi_json'], {})
        cost = dict(raw_cost or {})
        if cost.get('items'):
            named_items = []
            for it in cost.get('items') or []:
                iid = int(it.get('id', 0) or 0)
                qty = max(1, int(it.get('qty', 1) or 1))
                dn = await db.get_dinh_nghia_vat_pham(iid) if iid else None
                named_items.append({'id': iid, 'qty': qty, 'ten': str(dn['ten']) if dn else f'Vật phẩm #{iid}'})
            cost['items'] = named_items
        out.append({
            'id': int(c['id']), 'key': str(c['key']), 'ten': str(c['ten']), 'mo_ta': str(c['mo_ta'] or ''),
            'available': bool(ok), 'requirements': reasons, 'cost': cost,
        })
    return {
        'id': int(row['id']), 'event_id': int(e['id']), 'key': str(e['key']), 'ten': str(e['ten']),
        'mo_ta': str(e['mo_ta'] or ''), 'loai': str(e['loai'] or ''), 'nguon': str(row['nguon'] or ''),
        'triggered_at': int(row['triggered_at'] or 0), 'choices': out,
    }


async def _activate_event_by_key(db, user_id: int, event_key: str, source='chuoi') -> dict | None:
    pending = await _pending_payload(db, user_id)
    if pending:
        return pending
    e = await (await db._conn.execute('SELECT * FROM ky_ngo WHERE key=? AND enabled=1', (str(event_key),))).fetchone()
    if not e:
        return None
    now = int(time.time())
    cur = await db._conn.execute('''
        INSERT INTO nguoi_choi_ky_ngo(user_id,ky_ngo_id,nguon,trang_thai,triggered_at,ket_qua_json)
        VALUES(?,?,?,'pending',?,'{}')
    ''', (int(user_id), int(e['id']), str(source), now))
    await db._conn.commit()
    row = await (await db._conn.execute('SELECT * FROM nguoi_choi_ky_ngo WHERE id=?', (int(cur.lastrowid),))).fetchone()
    return await _pending_payload(db, user_id, row)


async def _activate_due_chain(db, user_id: int) -> dict | None:
    pending = await _pending_payload(db, user_id)
    if pending:
        return pending
    now = int(time.time())
    expired = await (await db._conn.execute('SELECT ky_ngo_key FROM ky_ngo_hen WHERE user_id=? AND expires_at>0 AND expires_at<?', (int(user_id), now))).fetchall()
    for x in expired:
        await db._conn.execute('DELETE FROM ky_ngo_hen WHERE user_id=? AND ky_ngo_key=?', (int(user_id), str(x['ky_ngo_key'])))
    due = await (await db._conn.execute('''
        SELECT * FROM ky_ngo_hen
        WHERE user_id=? AND available_at<=? AND (expires_at=0 OR expires_at>=?)
        ORDER BY available_at ASC LIMIT 1
    ''', (int(user_id), now, now))).fetchone()
    if not due:
        if expired: await db._conn.commit()
        return None
    await db._conn.execute('DELETE FROM ky_ngo_hen WHERE user_id=? AND ky_ngo_key=?', (int(user_id), str(due['ky_ngo_key'])))
    await db._conn.commit()
    return await _activate_event_by_key(db, user_id, str(due['ky_ngo_key']), 'chuoi')


async def _eligible_event(db, user_id: int, e, source: str, ctx: dict) -> bool:
    if int(e['chi_hen'] or 0):
        return False
    sources = {str(x) for x in _loads(e['nguon_json'], [])}
    if source not in sources:
        return False
    realm = int(ctx['realm_order'])
    if realm < int(e['canh_gioi_min'] or 1) or realm > int(e['canh_gioi_max'] or 99):
        return False
    if e['map_id'] is not None and int(ctx['map_id'] or 0) != int(e['map_id']):
        return False
    if e['khu_vuc_id'] is not None and int(ctx['khu_vuc_id'] or 0) != int(e['khu_vuc_id']):
        return False
    ok, _ = await _requirements(db, user_id, _loads(e['dieu_kien_json'], {}), ctx)
    if not ok:
        return False
    now = int(time.time())
    cooldown = max(0, int(e['cooldown_giay'] or 0))
    if cooldown:
        last = await (await db._conn.execute('''
            SELECT MAX(triggered_at) t FROM nguoi_choi_ky_ngo WHERE user_id=? AND ky_ngo_id=?
        ''', (int(user_id), int(e['id'])))).fetchone()
        if last and int(last['t'] or 0) + cooldown > now:
            return False
    daily = max(0, int(e['gioi_han_ngay'] or 0))
    if daily:
        start = now - (now % 86400)
        cnt = await (await db._conn.execute('''
            SELECT COUNT(*) c FROM nguoi_choi_ky_ngo WHERE user_id=? AND ky_ngo_id=? AND triggered_at>=?
        ''', (int(user_id), int(e['id']), start))).fetchone()
        if int(cnt['c'] or 0) >= daily:
            return False
    return True


async def maybe_trigger_ky_ngo(db, user_id: int, source: str) -> dict | None:
    """Roll một Kỳ Ngộ sau hành động gameplay thật. Nếu đã có Kỳ Ngộ chờ xử lý thì trả lại Kỳ Ngộ đó."""
    due = await _activate_due_chain(db, user_id)
    if due:
        return due
    pending = await _pending_payload(db, user_id)
    if pending:
        return pending
    ctx = await _player_context(db, user_id)
    rows = await (await db._conn.execute('SELECT * FROM ky_ngo WHERE enabled=1 ORDER BY id')).fetchall()
    candidates=[]
    for e in rows:
        if await _eligible_event(db, user_id, e, str(source), ctx):
            candidates.append(e)
    if not candidates:
        return None
    chosen = random.choices(candidates, weights=[max(1, int(x['trong_so'] or 1)) for x in candidates], k=1)[0]
    chance = max(0.0, min(1.0, float(chosen['ti_le_co_ban'] or 0)))
    chance *= 1.0 + min(0.40, ctx['co_duyen'] * 0.004) + min(0.50, ctx['khi_van'] * 0.002)
    if str(chosen['loai'] or '') == 'ma_dao':
        chance *= 1.0 + min(0.75, ctx['nghiep_luc'] * 0.005)
    elif ctx['nghiep_luc'] > 80:
        chance *= max(0.55, 1.0 - min(0.40, ctx['nghiep_luc'] * 0.0015))
    chance = min(0.70, chance)
    if random.random() > chance:
        return None
    return await _activate_event_by_key(db, user_id, str(chosen['key']), str(source))


async def _resolve_ky_ngo_choice_unlocked(db, user_id: int, choice_id: int) -> dict:
    pending_row = await (await db._conn.execute('''
        SELECT * FROM nguoi_choi_ky_ngo WHERE user_id=? AND trang_thai='pending' ORDER BY id DESC LIMIT 1
    ''', (int(user_id),))).fetchone()
    if not pending_row:
        raise ValueError('Hiện không có Kỳ Ngộ nào đang chờ lựa chọn.')
    choice = await (await db._conn.execute('''
        SELECT c.*,e.id event_id,e.key event_key,e.ten event_ten
        FROM ky_ngo_lua_chon c JOIN ky_ngo e ON e.id=c.ky_ngo_id
        WHERE c.id=? AND c.ky_ngo_id=? AND c.enabled=1
    ''', (int(choice_id), int(pending_row['ky_ngo_id'])))).fetchone()
    if not choice:
        raise ValueError('Lựa chọn không hợp lệ cho Kỳ Ngộ này.')
    ctx = await _player_context(db, user_id)
    ok, reasons = await _requirements(db, user_id, _loads(choice['dieu_kien_json'], {}), ctx)
    if not ok:
        raise ValueError(' · '.join(reasons))
    outcomes = await (await db._conn.execute('SELECT * FROM ky_ngo_ket_qua WHERE lua_chon_id=? ORDER BY id', (int(choice['id']),))).fetchall()
    if not outcomes:
        raise ValueError('Kỳ Ngộ này chưa được cấu hình kết quả.')
    outcome = random.choices(outcomes, weights=[max(1, int(x['trong_so'] or 1)) for x in outcomes], k=1)[0]
    cost = _loads(choice['chi_phi_json'], {})
    reward = _loads(outcome['phan_thuong_json'], {})
    changes = _loads(outcome['thay_doi_json'], {})
    now = int(time.time())
    try:
        cost_text = await _apply_cost(db, user_id, cost)
        reward_text = await _apply_reward(db, user_id, reward, changes)
        next_key = str(outcome['ky_ngo_tiep_key'] or '').strip()
        next_info = None
        if next_key:
            delay = max(0, int(outcome['delay_seconds'] or 0))
            expire = max(0, int(outcome['expire_seconds'] or 0))
            available_at = now + delay
            expires_at = available_at + expire if expire else 0
            await db._conn.execute('''
                INSERT INTO ky_ngo_hen(user_id,ky_ngo_key,available_at,expires_at,created_at)
                VALUES(?,?,?,?,?)
                ON CONFLICT(user_id,ky_ngo_key) DO UPDATE SET available_at=excluded.available_at,expires_at=excluded.expires_at,created_at=excluded.created_at
            ''', (int(user_id), next_key, available_at, expires_at, now))
            next_event = await (await db._conn.execute('SELECT ten FROM ky_ngo WHERE key=?', (next_key,))).fetchone()
            next_info = {'key': next_key, 'ten': str(next_event['ten']) if next_event else next_key, 'available_at': available_at}
        result_json = {
            'choice': str(choice['ten']), 'result_key': str(outcome['key']), 'text': str(outcome['noi_dung'] or ''),
            'cost': cost_text, 'reward': reward_text, 'next': next_info,
        }
        await db._conn.execute('''
            UPDATE nguoi_choi_ky_ngo
            SET trang_thai='resolved',resolved_at=?,lua_chon_id=?,ket_qua_id=?,ket_qua_json=?
            WHERE id=? AND trang_thai='pending'
        ''', (now, int(choice['id']), int(outcome['id']), _dump(result_json), int(pending_row['id'])))
        await db._conn.commit()
    except Exception:
        await db._conn.rollback()
        raise
    return {
        'ok': True,
        'event': {'key': str(choice['event_key']), 'ten': str(choice['event_ten'])},
        'result': result_json,
        'status': await ky_ngo_status(db, user_id, activate_due=False),
    }


async def resolve_ky_ngo_choice(db, user_id: int, choice_id: int) -> dict:
    async with player_lock(int(user_id)):
        return await _resolve_ky_ngo_choice_unlocked(db, user_id, choice_id)


async def ky_ngo_status(db, user_id: int, activate_due: bool = True) -> dict:
    if activate_due:
        await _activate_due_chain(db, user_id)
    ctx = await _player_context(db, user_id)
    pending = await _pending_payload(db, user_id)
    hist = await (await db._conn.execute('''
        SELECT * FROM nguoi_choi_ky_ngo
        WHERE user_id=? AND trang_thai='resolved'
        ORDER BY resolved_at DESC,id DESC LIMIT 10
    ''', (int(user_id),))).fetchall()
    scheduled = await (await db._conn.execute('''
        SELECT h.ky_ngo_key,h.available_at,h.expires_at,e.ten
        FROM ky_ngo_hen h LEFT JOIN ky_ngo e ON e.key=h.ky_ngo_key
        WHERE h.user_id=? ORDER BY h.available_at
    ''', (int(user_id),))).fetchall()
    discovered = await (await db._conn.execute('''
        SELECT COUNT(DISTINCT ky_ngo_id) c FROM nguoi_choi_ky_ngo WHERE user_id=?
    ''', (int(user_id),))).fetchone()
    total = await (await db._conn.execute('SELECT COUNT(*) c FROM ky_ngo WHERE enabled=1')).fetchone()
    return {
        'stats': {'co_duyen': ctx['co_duyen'], 'khi_van': ctx['khi_van'], 'nghiep_luc': ctx['nghiep_luc']},
        'pending': pending,
        'history': [await _history_row_payload(db, x) for x in hist],
        'scheduled': [{'key':str(x['ky_ngo_key']), 'ten':str(x['ten'] or x['ky_ngo_key']), 'available_at':int(x['available_at'] or 0), 'expires_at':int(x['expires_at'] or 0)} for x in scheduled],
        'discovered': int(discovered['c'] or 0), 'total': int(total['c'] or 0),
    }


