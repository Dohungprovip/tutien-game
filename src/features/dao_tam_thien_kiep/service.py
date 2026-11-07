from __future__ import annotations

import json
import random
import time
import unicodedata

from src.core.player_locks import player_lock
from src.core.tribulation_backlash import (
    backlash_status, BACKLASH_MIN_SECONDS, BACKLASH_MAX_SECONDS, BACKLASH_EXP_LOSS_RATE
)

DAO_TAM_MAX_DEFAULT = 1000


def _dump(v):
    return json.dumps(v, ensure_ascii=False, separators=(',', ':'))


def _loads(v, default):
    if v in (None, ''):
        return default
    try:
        return json.loads(v)
    except Exception:
        return default


def _strip(v: str) -> str:
    s = unicodedata.normalize('NFD', str(v or ''))
    s = ''.join(ch for ch in s if unicodedata.category(ch) != 'Mn')
    return s.lower()


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _dao_tam_tang(dao_tam: int) -> str:
    v = int(dao_tam or 0)
    if v >= 900:
        return 'Tâm Như Chỉ Thủy'
    if v >= 760:
        return 'Minh Kính'
    if v >= 620:
        return 'Kiên Định'
    if v >= 460:
        return 'Bình Ổn'
    if v >= 280:
        return 'Dao Động'
    return 'Loạn Tâm'


def _body_grade_bonus(body: dict | None) -> float:
    if not body:
        return 0.0
    raw = _strip(body.get('pham_chat') or body.get('pham_chat_ten') or body.get('ten') or '')
    if 'thuong' in raw and 'pham' in raw:
        return 0.08
    if 'trung' in raw:
        return 0.04
    if raw.startswith('ha'):
        return -0.03
    return 0.01


def _manual_bonus(manual: dict | None) -> float:
    if not manual:
        return 0.0
    raw = _strip(manual.get('pham_cap') or manual.get('pham_cap_ten') or manual.get('ten') or '')
    if 'de' in raw:
        return 0.06
    if 'dao nguyen' in raw:
        return 0.05
    if 'hu vuong' in raw or 'phan hu' in raw:
        return 0.04
    if 'thanh vuong' in raw or 'thanh' in raw:
        return 0.03
    if 'linh' in raw or 'huyen' in raw:
        return 0.02
    return 0.01


async def _columns(db, table: str) -> set[str]:
    return {str(x['name']) for x in await (await db._conn.execute(f'PRAGMA table_info({table})')).fetchall()}


async def _player(db, user_id: int):
    getter = getattr(db, 'get_player_core', None)
    p = await getter(int(user_id)) if getter else await db.get_player(int(user_id))
    if not p:
        raise ValueError('Không tìm thấy nhân vật.')
    return p


async def _realm(db, p):
    try:
        return await db.get_cultivation_realm(int(p['cultivation_realm_id'] or 1))
    except Exception:
        return None


async def _main_manual(db, p):
    if 'cong_phap_chinh_id' not in p.keys() or not p['cong_phap_chinh_id']:
        return None
    try:
        row = await (await db._conn.execute('SELECT id,key,ten,he,pham_cap FROM cong_phap WHERE id=?', (int(p['cong_phap_chinh_id']),))).fetchone()
        return dict(row) if row else None
    except Exception:
        return None


async def _body(db, p):
    if 'the_chat_id' not in p.keys() or not p['the_chat_id']:
        return None
    try:
        row = await (await db._conn.execute('SELECT * FROM the_chat WHERE id=?', (int(p['the_chat_id']),))).fetchone()
        return dict(row) if row else None
    except Exception:
        return None


async def _advance_readiness(db, p) -> dict:
    realm = await _realm(db, p)
    if not realm:
        return {'ready': False, 'reasons': ['Không tìm thấy cấu hình cảnh giới.'], 'realm': None, 'next_realm': None, 'stage': None}
    stage = await (await db._conn.execute(
        'SELECT * FROM cultivation_stage WHERE realm_id=? AND stage=?',
        (int(realm['id']), int(p['cultivation_stage'] or 1))
    )).fetchone()
    next_realm = await (await db._conn.execute(
        'SELECT * FROM cultivation_realm WHERE realm_order=?',
        (int(realm['realm_order']) + 1,)
    )).fetchone()
    reasons=[]
    if 'is_retreating' in p.keys() and int(p['is_retreating'] or 0):
        reasons.append('Đang Bế Quan.')
    if int(p['cultivation_stage'] or 1) < int(realm['max_stage'] or 1):
        reasons.append(f"Cần đạt tầng {int(realm['max_stage'] or 1)}.")
    req = int(stage['required_exp'] or 0) if stage else 0
    if int(p['cultivation_exp'] or 0) < req:
        reasons.append(f'Cần đủ {req:,} EXP của tầng hiện tại.')
    if int(p['cultivation_fate'] or 0) < 100:
        reasons.append(f"Cần 100 Cơ Duyên (hiện {int(p['cultivation_fate'] or 0)}/100).")
    if not next_realm:
        reasons.append('Đã đạt cảnh giới cao nhất.')
    else:
        location_ok,location_message,_=await db.kiem_tra_vi_tri_dot_pha(int(p['user_id']),int(next_realm['realm_order']))
        if not location_ok:
            reasons.append(location_message)
    return {'ready': not reasons, 'reasons': reasons, 'realm': realm, 'next_realm': next_realm, 'stage': stage}


async def _effective_combat_stats(db, p) -> dict:
    try:
        from src.services.game_service import recalculate_player_stats
        return await recalculate_player_stats(db, p)
    except Exception:
        return {
            'atk': max(1, int(p['atk'] or 1)),
            'def': max(0, int(p['def'] or 0)),
            'hp_max': max(1, int(p['hp_max'] or 1)),
            'may_man': max(0, int(p['may_man'] or 0)) if 'may_man' in p.keys() else 0,
        }


async def _insert_log(db, user_id: int, loai: str, delta: int, mo_ta: str):
    now = int(time.time())
    await db._conn.execute(
        'INSERT INTO dao_tam_nhat_ky(user_id,loai,delta,mo_ta,created_at) VALUES(?,?,?,?,?)',
        (int(user_id), str(loai), int(delta), str(mo_ta or ''), now),
    )


async def _shift_dao_tam(db, user_id: int, delta: int, reason: str, loai: str = 'system') -> int:
    p = await _player(db, user_id)
    maxv = int(p['dao_tam_toi_da'] or DAO_TAM_MAX_DEFAULT) if 'dao_tam_toi_da' in p.keys() else DAO_TAM_MAX_DEFAULT
    cur = int(p['dao_tam'] or 300) if 'dao_tam' in p.keys() else 300
    newv = _clamp(cur + int(delta), 0, maxv)
    real_delta = newv - cur
    await db._conn.execute('UPDATE nguoi_choi SET dao_tam=? WHERE user_id=?', (newv, int(user_id)))
    if real_delta:
        await _insert_log(db, user_id, loai, real_delta, reason)
    return newv


async def _recent_logs(db, user_id: int, limit: int = 12) -> list[dict]:
    rows = await (await db._conn.execute(
        'SELECT id,loai,delta,mo_ta,created_at FROM dao_tam_nhat_ky WHERE user_id=? ORDER BY id DESC LIMIT ?',
        (int(user_id), int(limit)),
    )).fetchall()
    out = []
    for row in rows:
        out.append({
            'id': int(row['id']), 'loai': str(row['loai'] or ''), 'delta': int(row['delta'] or 0),
            'mo_ta': str(row['mo_ta'] or ''), 'created_at': int(row['created_at'] or 0)
        })
    return out


async def _pending_tam_ma_row(db, user_id: int):
    return await (await db._conn.execute(
        "SELECT * FROM tam_ma_thu_thach WHERE user_id=? AND trang_thai='pending' ORDER BY id DESC LIMIT 1",
        (int(user_id),),
    )).fetchone()


async def _pending_thien_kiep_row(db, user_id: int):
    return await (await db._conn.execute(
        "SELECT * FROM thien_kiep_thu_thach WHERE user_id=? AND trang_thai='pending' ORDER BY id DESC LIMIT 1",
        (int(user_id),),
    )).fetchone()


async def _tam_ma_payload(db, row) -> dict | None:
    if not row:
        return None
    logs = _loads(row['log_json'], [])
    p = await _player(db, int(row['user_id']))
    return {
        'id': int(row['id']),
        'target_name': str(row['target_name'] or 'Tâm Ma'),
        'hp': int(row['demon_hp'] or 0),
        'hp_max': int(row['demon_hp_max'] or 1),
        'stability': int(row['stability'] or 0),
        'turn': int(row['turn'] or 0),
        'max_turn': int(row['max_turn'] or 3),
        'status': str(row['trang_thai'] or 'pending'),
        'actions': [
            {'key': 'meditate', 'ten': 'Tĩnh Tâm', 'mo_ta': 'Tăng ổn định, sát thương đều và an toàn.'},
            {'key': 'suppress', 'ten': 'Trấn Áp', 'mo_ta': 'Lấy chiến ý đè Tâm Ma, sát thương tốt.'},
            {'key': 'merge', 'ten': 'Dung Hợp Chấp Niệm', 'mo_ta': 'Mạo hiểm, mạnh hơn nhưng dễ loạn tâm.'},
        ],
        'logs': logs[-8:],
        'player_name': str(p['ten'] or 'Đạo Hữu'),
    }


async def _thien_kiep_payload(db, row) -> dict | None:
    if not row:
        return None
    logs = _loads(row['log_json'], [])
    p = await _player(db, int(row['user_id']))
    return {
        'id': int(row['id']),
        'target_name': str(row['target_name'] or 'Thiên Kiếp'),
        'wave': int(row['wave'] or 1),
        'max_wave': int(row['max_wave'] or 1),
        'hp': int(row['current_hp'] or 0),
        'hp_max': int(row['current_hp_max'] or 1),
        'status': str(row['trang_thai'] or 'pending'),
        'hard_mode': bool(int(row['hard_mode'] or 0)),
        'actions': [
            {'key': 'resist', 'ten': 'Chính Diện Chống Đỡ', 'mo_ta': 'Ổn định nhất, dựa vào Đạo Tâm và phòng ngự.'},
            {'key': 'guide', 'ten': 'Dẫn Lôi Luyện Thể', 'mo_ta': 'Nguy hiểm hơn nhưng tăng thưởng và Đạo Tâm.'},
            {'key': 'artifact', 'ten': 'Pháp Bảo Hộ Thân', 'mo_ta': 'Tiêu hao Linh Thạch để giảm sát thương Thiên Lôi.'},
        ],
        'logs': logs[-10:],
        'player_name': str(p['ten'] or 'Đạo Hữu'),
    }


async def breakthrough_preview(db, user_id: int, is_tribulation: bool = False) -> dict:
    p = await _player(db, user_id)
    ready = await _advance_readiness(db, p)
    realm = ready['realm']
    next_realm = ready['next_realm']
    body = await _body(db, p)
    manual = await _main_manual(db, p)
    order = int(realm['realm_order'] or 1) if realm else int(p['cultivation_realm_id'] or 1)
    dao_tam = int(p['dao_tam'] or 300) if 'dao_tam' in p.keys() else 300
    fate = int(p['cultivation_fate'] or 0)
    khi_van = int(p['khi_van'] or 0) if 'khi_van' in p.keys() else 0
    nghiep = int(p['nghiep_luc'] or 0) if 'nghiep_luc' in p.keys() else 0
    dao_bonus = min(0.18, (dao_tam / max(1, int(p['dao_tam_toi_da'] or DAO_TAM_MAX_DEFAULT))) * 0.18)
    soul_level = int(p['nguyen_than_cap'] or 0) if 'nguyen_than_cap' in p.keys() else 0
    soul_success_bonus = min(0.05, max(0, soul_level) * 0.005)
    soul_risk_reduction = min(0.06, max(0, soul_level) * 0.006)
    fate_bonus = min(0.10, fate / 1000.0)
    luck_bonus = min(0.08, khi_van / 500.0)
    karma_penalty = min(0.12, max(0, nghiep - 30) / 650.0)
    body_bonus = _body_grade_bonus(body)
    manual_bonus = _manual_bonus(manual)
    combat = await _effective_combat_stats(db, p)
    combat_luck = max(0, int(combat.get('may_man', 0) or 0))
    combat_luck_bonus = min(0.06, combat_luck * 0.00001)
    target_name = str(next_realm['name']) if next_realm else 'Cảnh giới tối cao'

    if is_tribulation:
        backlash = backlash_status(p)
        trib_reasons = list(ready['reasons'])
        if backlash['active']:
            hours = backlash['remaining_seconds'] / 3600.0
            trib_reasons.append(f'Đang chịu Thiên Lôi Phản Phệ, còn khoảng {hours:.1f} giờ.')
        cfg = await (await db._conn.execute('SELECT * FROM thien_kiep_cau_hinh WHERE realm_order=?', (order,))).fetchone()
        waves = int(cfg['waves'] or 3) if cfg else max(3, min(9, order // 2 + 2))
        dmg = float(cfg['base_damage_percent'] or 0.18) if cfg else min(0.55, 0.16 + order * 0.01)
        # Chỉ số thực của player tác động trực tiếp độ khó, không chỉ số gốc.
        stat_guard = min(0.16, (combat.get('def', 0) / max(1, combat.get('hp_max', 1))) * 2.5)
        diff = _clamp(
            0.55 + dmg + karma_penalty
            - dao_bonus * 0.55 - luck_bonus * 0.35 - body_bonus * 0.30
            - manual_bonus * 0.20 - soul_success_bonus * 0.70 - stat_guard,
            0.12, 0.95
        )
        return {
            'mode': 'tribulation',
            'target': target_name,
            'ready': bool(ready['ready'] and not backlash['active']),
            'not_ready_reasons': trib_reasons,
            'waves': waves,
            'base_damage_percent': round(dmg * 100, 1),
            'difficulty_percent': round(diff * 100, 1),
            'effective_stats': {'atk': int(combat.get('atk', 1)), 'def': int(combat.get('def', 0)), 'hp_max': int(combat.get('hp_max', 1))},
            'modifiers': {
                'dao_tam_percent': round(dao_bonus * 100, 1),
                'khi_van_percent': round(luck_bonus * 100, 1),
                'the_chat_percent': round(body_bonus * 100, 1),
                'cong_phap_percent': round(manual_bonus * 100, 1),
                'nghiep_luc_penalty_percent': round(karma_penalty * 100, 1),
                'than_hon_percent': round(soul_success_bonus * 100, 1),
                'combat_guard_percent': round(stat_guard * 100, 1),
            },
        }

    base = float(realm['breakthrough_rate'] or 0.0) if realm else 0.40
    raw_pill = max(0.0, float(p['dot_pha_bonus'] or 0)) if 'dot_pha_bonus' in p.keys() else 0.0
    pill_target = max(0, int(p['dot_pha_bonus_muc_tieu'] or 0)) if 'dot_pha_bonus_muc_tieu' in p.keys() else 0
    target_order = int(next_realm['realm_order'] or 0) if next_realm else 0
    pill_bonus = raw_pill if raw_pill > 0 and (pill_target == 0 or pill_target == target_order) else 0.0
    total = _clamp(
        base + dao_bonus + fate_bonus + luck_bonus + combat_luck_bonus + body_bonus + manual_bonus
        + soul_success_bonus + pill_bonus - karma_penalty,
        0.05, 0.97
    )
    tam_ma_risk = _clamp(
        0.07 + max(0, 450 - dao_tam) / 900.0 + max(0, nghiep - 10) / 450.0
        - khi_van / 800.0 - max(0, body_bonus) * 0.35 - soul_risk_reduction - combat_luck_bonus * 0.40,
        0.03, 0.80
    )
    return {
        'mode': 'breakthrough',
        'target': target_name,
        'ready': bool(ready['ready']),
        'not_ready_reasons': ready['reasons'],
        'base_success_percent': round(base * 100, 1),
        'final_success_percent': round(total * 100, 1),
        'tam_ma_risk_percent': round(tam_ma_risk * 100, 1),
        'modifiers': {
            'dao_tam_percent': round(dao_bonus * 100, 1),
            'co_duyen_percent': round(fate_bonus * 100, 1),
            'khi_van_percent': round(luck_bonus * 100, 1),
            'may_man_chien_dau_percent': round(combat_luck_bonus * 100, 1),
            'the_chat_percent': round(body_bonus * 100, 1),
            'cong_phap_percent': round(manual_bonus * 100, 1),
            'nghiep_luc_penalty_percent': round(karma_penalty * 100, 1),
            'than_hon_percent': round(soul_success_bonus * 100, 1),
            'giam_tam_ma_percent': round(soul_risk_reduction * 100, 1),
            'dan_pha_canh_percent': round(pill_bonus * 100, 1),
        },
    }


async def _create_tam_ma(db, user_id: int, preview: dict | None = None) -> dict:
    existing = await _pending_tam_ma_row(db, user_id)
    if existing:
        return await _tam_ma_payload(db, existing)
    p = await _player(db, user_id)
    ready = await _advance_readiness(db, p)
    if not ready['ready']:
        raise ValueError('Chưa đủ điều kiện Phá Cảnh: ' + ' '.join(ready['reasons']))
    preview = preview or await breakthrough_preview(db, user_id, False)
    combat = await _effective_combat_stats(db, p)
    hp = int(180 + preview['tam_ma_risk_percent'] * 5 + int(combat.get('atk', 10)) * 0.35)
    stab = _clamp(int((int(p['dao_tam'] or 300) / max(1, int(p['dao_tam_toi_da'] or DAO_TAM_MAX_DEFAULT))) * 100), 20, 100)
    target = f"Chấp Niệm của {p['ten']}"
    now = int(time.time())
    try:
        await db._conn.execute(
            '''INSERT INTO tam_ma_thu_thach(
                 user_id,target_realm_id,target_name,demon_hp,demon_hp_max,stability,turn,max_turn,
                 trang_thai,log_json,reward_json,created_at,updated_at,source_realm_id,target_next_realm_id
               ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (
                int(user_id), int(ready['next_realm']['id']), target, hp, hp, stab, 0, 3, 'pending',
                _dump([f'Tâm Ma bắt đầu hiện hình trước khi phá cảnh tới {preview.get("target","")}.' ]),
                _dump({'dao_tam': 40, 'diem_linh_ngo': 2, 'co_duyen': 3}), now, now,
                int(ready['realm']['id']), int(ready['next_realm']['id'])
            )
        )
        await db._conn.commit()
    except Exception:
        await db._conn.rollback()
        existing = await _pending_tam_ma_row(db, user_id)
        if not existing:
            raise
    row = await _pending_tam_ma_row(db, user_id)
    return await _tam_ma_payload(db, row)


async def _create_thien_kiep(db, user_id: int) -> dict:
    existing = await _pending_thien_kiep_row(db, user_id)
    if existing:
        return await _thien_kiep_payload(db, existing)
    p = await _player(db, user_id)
    ready = await _advance_readiness(db, p)
    if not ready['ready']:
        raise ValueError('Chưa đủ điều kiện mở Thiên Kiếp: ' + ' '.join(ready['reasons']))
    preview = await breakthrough_preview(db, user_id, True)
    combat = await _effective_combat_stats(db, p)
    hp_max = max(80, int(combat.get('hp_max', p['hp_max'] or 100)))
    hp = min(hp_max, max(1, int(p['hp'] or hp_max)))
    hp = max(hp, int(hp_max * 0.65))
    now = int(time.time())
    stats_json = _dump({
        'atk': int(combat.get('atk', 1)), 'def': int(combat.get('def', 0)), 'hp_max': hp_max,
        'dao_tam': int(p['dao_tam'] or 300), 'nghiep_luc': int(p['nghiep_luc'] or 0),
        'cultivation_fate': int(p['cultivation_fate'] or 0), 'nguyen_than_cap': int(p['nguyen_than_cap'] or 0),
    })
    try:
        await db._conn.execute(
            '''INSERT INTO thien_kiep_thu_thach(
                 user_id,target_realm_id,target_name,wave,max_wave,current_hp,current_hp_max,trang_thai,
                 hard_mode,log_json,reward_json,created_at,updated_at,source_realm_id,target_next_realm_id,
                 combat_stats_json,base_damage_percent,difficulty_percent
               ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (
                int(user_id), int(ready['next_realm']['id']), preview.get('target', 'Thiên Kiếp'), 1,
                int(preview.get('waves', 3) or 3), hp, hp_max, 'pending', 0,
                _dump([f'Thiên Kiếp hướng tới {preview.get("target","Thiên Kiếp")} giáng xuống. Chỉ số chiến đấu đã được khóa tại thời điểm bắt đầu.']),
                _dump({'dao_tam': 60, 'diem_linh_ngo': 4, 'tribulation_bonus': 0.01}), now, now,
                int(ready['realm']['id']), int(ready['next_realm']['id']), stats_json,
                float(preview.get('base_damage_percent', 18) or 18) / 100.0,
                float(preview.get('difficulty_percent', 50) or 50) / 100.0,
            )
        )
        await db._conn.commit()
    except Exception:
        await db._conn.rollback()
        existing = await _pending_thien_kiep_row(db, user_id)
        if not existing:
            raise
    row = await _pending_thien_kiep_row(db, user_id)
    return await _thien_kiep_payload(db, row)


async def dao_tam_status(db, user_id: int) -> dict:
    p = await _player(db, user_id)
    dao_tam = int(p['dao_tam'] or 300) if 'dao_tam' in p.keys() else 300
    maxv = int(p['dao_tam_toi_da'] or DAO_TAM_MAX_DEFAULT) if 'dao_tam_toi_da' in p.keys() else DAO_TAM_MAX_DEFAULT
    pending_tam = await _tam_ma_payload(db, await _pending_tam_ma_row(db, user_id))
    pending_thien = await _thien_kiep_payload(db, await _pending_thien_kiep_row(db, user_id))
    preview_bt = await breakthrough_preview(db, user_id, False)
    preview_tb = await breakthrough_preview(db, user_id, True)
    return {
        'dao_tam': dao_tam,
        'dao_tam_toi_da': maxv,
        'dao_tam_percent': round((dao_tam / max(1, maxv)) * 100, 1),
        'dao_tam_tang': _dao_tam_tang(dao_tam),
        'khi_van': int(p['khi_van'] or 0) if 'khi_van' in p.keys() else 0,
        'nghiep_luc': int(p['nghiep_luc'] or 0) if 'nghiep_luc' in p.keys() else 0,
        'co_duyen': int(p['cultivation_fate'] or 0),
        'tam_ma_da_thang': int(p['tam_ma_da_thang'] or 0) if 'tam_ma_da_thang' in p.keys() else 0,
        'thien_kiep_da_thang': int(p['thien_kiep_da_thang'] or 0) if 'thien_kiep_da_thang' in p.keys() else 0,
        'last_tinh_tam': int(p['last_tinh_tam'] or 0) if 'last_tinh_tam' in p.keys() else 0,
        'preview_breakthrough': preview_bt,
        'preview_tribulation': preview_tb,
        'pending_tam_ma': pending_tam,
        'pending_thien_kiep': pending_thien,
        'thien_loi_phan_phe': backlash_status(p),
        'history': await _recent_logs(db, user_id, 10),
    }


async def meditate_dao_tam(db, user_id: int) -> dict:
    async with player_lock(int(user_id)):
        p = await _player(db, user_id)
        if 'is_retreating' in p.keys() and int(p['is_retreating'] or 0):
            return {'ok': False, 'message': 'Đang Bế Quan, không thể Tĩnh Tâm riêng trong lúc này.', 'status': await dao_tam_status(db, user_id)}
        now = int(time.time())
        last = int(p['last_tinh_tam'] or 0) if 'last_tinh_tam' in p.keys() else 0
        cooldown = 300
        if now - last < cooldown:
            remain = cooldown - (now - last)
            return {'ok': False, 'message': f'Vừa tĩnh tâm, hãy chờ thêm {remain} giây.', 'status': await dao_tam_status(db, user_id)}
        gain = random.randint(22, 48)
        if int(p['nghiep_luc'] or 0) > 120:
            gain -= random.randint(0, 8)
        newv = await _shift_dao_tam(db, user_id, gain, 'Tĩnh tâm trong Động Phủ', 'tinh_tam')
        await db._conn.execute('UPDATE nguoi_choi SET last_tinh_tam=? WHERE user_id=?', (now, int(user_id)))
        await db._conn.commit()
        return {'ok': True, 'message': f'Ngưng thần tĩnh khí, Đạo Tâm tăng lên {newv}.', 'status': await dao_tam_status(db, user_id)}


async def guarded_breakthrough(db, user_id: int, advance_realm_fn):
    async with player_lock(int(user_id)):
        p = await _player(db, user_id)
        ready = await _advance_readiness(db, p)
        if not ready['ready']:
            return {
                'ok': False,
                'message': 'Chưa đủ điều kiện Đột Phá: ' + ' '.join(ready['reasons']),
                'dao_tam_status': await dao_tam_status(db, user_id)
            }
        pending = await _pending_thien_kiep_row(db, user_id)
        if pending:
            return {'ok': False, 'needs_thien_kiep': True, 'message': 'Thiên Kiếp đang chờ phía trước, hãy hóa giải trước.', 'dao_tam_status': await dao_tam_status(db, user_id)}
        pending_tm = await _pending_tam_ma_row(db, user_id)
        if pending_tm:
            return {'ok': False, 'needs_tam_ma': True, 'message': 'Tâm Ma vẫn đang quấy nhiễu, hãy ổn định đạo tâm trước khi phá cảnh.', 'dao_tam_status': await dao_tam_status(db, user_id)}
        preview = await breakthrough_preview(db, user_id, False)
        if random.random() < (float(preview.get('tam_ma_risk_percent', 0)) / 100.0):
            await _create_tam_ma(db, user_id, preview)
            return {'ok': False, 'needs_tam_ma': True, 'message': 'Đạo tâm chấn động, Tâm Ma xuất hiện trong lúc phá cảnh!', 'dao_tam_status': await dao_tam_status(db, user_id)}
        # UI preview bao nhiêu thì server roll đúng tỷ lệ đó; không cộng bonus lần hai trong cultivation_service.
        final_rate = float(preview.get('final_success_percent', 0) or 0) / 100.0
        result = await advance_realm_fn(db, user_id, False, override_rate=final_rate)
        if result.get('ok'):
            await _shift_dao_tam(db, user_id, 26, f'Đột phá thành công tới {preview.get("target","")}', 'dot_pha')
        else:
            await _shift_dao_tam(db, user_id, -18, f'Đột phá thất bại khi hướng tới {preview.get("target","")}', 'dot_pha')
        await db._conn.commit()
        result['preview'] = preview
        result['dao_tam_status'] = await dao_tam_status(db, user_id)
        return result


async def request_tribulation(db, user_id: int):
    async with player_lock(int(user_id)):
        p = await _player(db, user_id)
        backlash = backlash_status(p)
        if backlash['active']:
            remain = int(backlash['remaining_seconds'])
            hours, rem = divmod(remain, 3600)
            minutes = rem // 60
            return {
                'ok': False,
                'message': f'Đang chịu Thiên Lôi Phản Phệ, không thể tiếp tục Độ Kiếp. Còn {hours} giờ {minutes} phút.',
                'thien_loi_phan_phe': backlash,
                'dao_tam_status': await dao_tam_status(db, user_id),
            }
        ready = await _advance_readiness(db, p)
        if not ready['ready']:
            return {'ok': False, 'message': 'Chưa đủ điều kiện mở Thiên Kiếp: ' + ' '.join(ready['reasons']), 'dao_tam_status': await dao_tam_status(db, user_id)}
        pending_tm = await _pending_tam_ma_row(db, user_id)
        if pending_tm:
            return {'ok': False, 'needs_tam_ma': True, 'message': 'Tâm Ma chưa yên, chưa thể nghênh đón Thiên Kiếp.', 'dao_tam_status': await dao_tam_status(db, user_id)}
        trial = await _create_thien_kiep(db, user_id)
        return {'ok': True, 'needs_thien_kiep': True, 'message': 'Thiên Kiếp đã bắt đầu. Vượt toàn bộ đạo lôi sẽ trực tiếp hoàn thành Độ Kiếp.', 'thien_kiep': trial, 'dao_tam_status': await dao_tam_status(db, user_id)}


async def act_tam_ma(db, user_id: int, action: str) -> dict:
    if action not in ('meditate', 'suppress', 'merge'):
        return {'ok': False, 'message': 'Hành động Tâm Ma không hợp lệ.'}
    async with player_lock(int(user_id)):
        row = await _pending_tam_ma_row(db, user_id)
        if not row:
            return {'ok': False, 'message': 'Không có Tâm Ma đang chờ.'}
        p = await _player(db, user_id)
        if 'source_realm_id' in row.keys() and int(row['source_realm_id'] or 0) and int(row['source_realm_id']) != int(p['cultivation_realm_id'] or 0):
            now=int(time.time())
            await db._conn.execute("UPDATE tam_ma_thu_thach SET trang_thai='cancelled',resolved_at=?,updated_at=? WHERE id=?",(now,now,int(row['id'])))
            await db._conn.commit()
            return {'ok': False, 'completed': True, 'message': 'Cảnh giới đã thay đổi, Tâm Ma cũ tự tiêu tán.', 'status': await dao_tam_status(db, user_id)}
        combat = await _effective_combat_stats(db, p)
        logs = _loads(row['log_json'], [])
        turn = int(row['turn'] or 0) + 1
        hp = int(row['demon_hp'] or 0)
        hp_max = int(row['demon_hp_max'] or 1)
        stability = int(row['stability'] or 0)
        atk = max(1, int(combat.get('atk', 10)))
        defend = max(1, int(combat.get('def', 5)))
        if action == 'meditate':
            dmg = int(65 + (int(p['dao_tam'] or 300) * 0.11) + random.randint(8, 20))
            stability = _clamp(stability + random.randint(8, 14), 0, 100)
            karm = 0
            text = f'Lượt {turn}: Bạn tĩnh tâm, hóa giải chấp niệm và gây {dmg} tổn thương lên Tâm Ma.'
        elif action == 'merge':
            dmg = int(atk * 0.16 + random.randint(24, 48))
            stability = _clamp(stability - random.randint(6, 12), 0, 100)
            karm = 4
            text = f'Lượt {turn}: Bạn cưỡng ép dung hợp chấp niệm, bộc phát {dmg} sát thương nhưng tâm cảnh rung lắc.'
        else:
            dmg = int(atk * 0.11 + defend * 0.06 + random.randint(18, 32))
            stability = _clamp(stability + random.randint(2, 6), 0, 100)
            karm = 0
            text = f'Lượt {turn}: Bạn trấn áp Tâm Ma bằng chiến ý, gây {dmg} sát thương.'
        hp = max(0, hp - dmg)
        if karm:
            await db._conn.execute('UPDATE nguoi_choi SET nghiep_luc=MAX(0,nghiep_luc+?) WHERE user_id=?', (karm, int(user_id)))
        if hp > 0:
            stability = _clamp(stability - random.randint(3, 8), 0, 100)
            text += f' Tâm Ma phản chấn, ổn định còn {stability}%.'
        logs.append(text)
        now = int(time.time())
        if hp <= 0:
            await db._conn.execute("UPDATE tam_ma_thu_thach SET demon_hp=0,stability=?,turn=?,trang_thai='resolved',log_json=?,resolved_at=?,updated_at=? WHERE id=? AND trang_thai='pending'", (stability, turn, _dump(logs), now, now, int(row['id'])))
            await _shift_dao_tam(db, user_id, 42, 'Tâm Ma tiêu tan, Đạo Tâm được rèn luyện', 'tam_ma')
            await db._conn.execute('UPDATE nguoi_choi SET tam_ma_da_thang=COALESCE(tam_ma_da_thang,0)+1, diem_linh_ngo=diem_linh_ngo+2, cultivation_fate=MIN(100,cultivation_fate+3) WHERE user_id=?', (int(user_id),))
            await db._conn.commit()
            return {'ok': True, 'completed': True, 'message': 'Bạn đã vượt qua Tâm Ma. Đạo Tâm vững chắc hơn, có thể thử Đột Phá lại.', 'status': await dao_tam_status(db, user_id)}
        if turn >= int(row['max_turn'] or 3) or stability <= 0:
            await db._conn.execute("UPDATE tam_ma_thu_thach SET demon_hp=?,stability=?,turn=?,trang_thai='failed',log_json=?,resolved_at=?,updated_at=? WHERE id=? AND trang_thai='pending'", (hp, stability, turn, _dump(logs), now, now, int(row['id'])))
            await _shift_dao_tam(db, user_id, -35, 'Tâm Ma phản phệ do hóa giải thất bại', 'tam_ma')
            await db._conn.execute('UPDATE nguoi_choi SET nghiep_luc=MAX(0,nghiep_luc+2) WHERE user_id=?', (int(user_id),))
            await db._conn.commit()
            return {'ok': False, 'completed': True, 'message': 'Tâm Ma chưa thể bị dập tắt. Hãy tĩnh dưỡng rồi thử đột phá lại sau.', 'status': await dao_tam_status(db, user_id)}
        await db._conn.execute('UPDATE tam_ma_thu_thach SET demon_hp=?,stability=?,turn=?,log_json=?,updated_at=? WHERE id=? AND trang_thai=\'pending\'', (hp, stability, turn, _dump(logs), now, int(row['id'])))
        await db._conn.commit()
        return {'ok': True, 'message': f'Bạn đã chạm tới Tâm Ma thêm một bước. Còn {hp}/{hp_max}.', 'status': await dao_tam_status(db, user_id)}


async def act_thien_kiep(db, user_id: int, action: str, advance_realm_fn) -> dict:
    if action not in ('resist', 'guide', 'artifact'):
        return {'ok': False, 'message': 'Hành động Thiên Kiếp không hợp lệ.'}
    async with player_lock(int(user_id)):
        row = await _pending_thien_kiep_row(db, user_id)
        if not row:
            return {'ok': False, 'message': 'Không có Thiên Kiếp đang chờ.'}
        p = await _player(db, user_id)
        backlash = backlash_status(p)
        if backlash['active']:
            return {'ok': False, 'message': 'Thiên Lôi Phản Phệ chưa tan, không thể tiếp tục Độ Kiếp.', 'thien_loi_phan_phe': backlash, 'status': await dao_tam_status(db, user_id)}
        if 'is_retreating' in p.keys() and int(p['is_retreating'] or 0):
            return {'ok': False, 'message': 'Đang Bế Quan, không thể tiếp tục Thiên Kiếp.', 'status': await dao_tam_status(db, user_id)}
        ready = await _advance_readiness(db, p)
        source_realm = int(row['source_realm_id'] or 0) if 'source_realm_id' in row.keys() else int(p['cultivation_realm_id'] or 0)
        if int(p['cultivation_realm_id'] or 0) != source_realm or not ready['ready']:
            now=int(time.time())
            await db._conn.execute("UPDATE thien_kiep_thu_thach SET trang_thai='cancelled',resolved_at=?,updated_at=? WHERE id=?",(now,now,int(row['id'])))
            await db._conn.commit()
            reason=' '.join(ready['reasons']) if not ready['ready'] else 'Cảnh giới nguồn đã thay đổi.'
            return {'ok': False, 'completed': True, 'message': 'Thiên Kiếp bị hủy vì trạng thái Phá Cảnh không còn hợp lệ. '+reason, 'status': await dao_tam_status(db, user_id)}

        logs = _loads(row['log_json'], [])
        wave = int(row['wave'] or 1)
        max_wave = int(row['max_wave'] or 1)
        hp = int(row['current_hp'] or 0)
        hp_max = int(row['current_hp_max'] or 1)
        snap = _loads(row['combat_stats_json'], {}) if 'combat_stats_json' in row.keys() else {}
        if not snap:
            combat = await _effective_combat_stats(db, p)
            snap = {'atk': combat.get('atk',1), 'def': combat.get('def',0), 'hp_max': combat.get('hp_max',hp_max), 'dao_tam': int(p['dao_tam'] or 300), 'nghiep_luc': int(p['nghiep_luc'] or 0), 'cultivation_fate': int(p['cultivation_fate'] or 0), 'nguyen_than_cap': int(p['nguyen_than_cap'] or 0)}
        dao_tam = int(snap.get('dao_tam', p['dao_tam'] or 300))
        atk = max(1, int(snap.get('atk', p['atk'] or 10)))
        defend = max(1, int(snap.get('def', p['def'] or 5)))
        fate = int(snap.get('cultivation_fate', p['cultivation_fate'] or 0))
        soul_level = max(0, int(snap.get('nguyen_than_cap', p['nguyen_than_cap'] or 0)))
        karma = max(0, int(snap.get('nghiep_luc', p['nghiep_luc'] or 0)))
        base_dmg = float(row['base_damage_percent'] or 0.18) if 'base_damage_percent' in row.keys() else 0.18
        difficulty = float(row['difficulty_percent'] or 0.50) if 'difficulty_percent' in row.keys() else 0.50
        incoming = int(hp_max * (base_dmg * (0.70 + wave * 0.10) + difficulty * 0.035 + max(0, karma - 60) / 5000.0))
        incoming = max(1, incoming)
        bonus_reward = 0
        cost_text = ''
        if action == 'artifact':
            cost = 1000 * wave
            if int(p['linh_thach'] or 0) < cost:
                return {'ok': False, 'message': f'Không đủ {cost:,} Linh Thạch để kích hoạt pháp bảo hộ thân.', 'status': await dao_tam_status(db, user_id)}
            await db._conn.execute('UPDATE nguoi_choi SET linh_thach=linh_thach-? WHERE user_id=? AND linh_thach>=?', (cost, int(user_id), cost))
            mitigate = int(incoming * 0.58 + defend * 0.10 + dao_tam * 0.05 + soul_level * hp_max * 0.002)
            cost_text = f' Tiêu hao {cost:,} Linh Thạch.'
            text = f'Đạo lôi {wave}/{max_wave}: Pháp bảo hộ thân hấp thu phần lớn thiên lôi.'
        elif action == 'guide':
            mitigate = int(incoming * 0.27 + atk * 0.07 + fate * 2 + soul_level * hp_max * 0.0015)
            bonus_reward = 8
            text = f'Đạo lôi {wave}/{max_wave}: Bạn dẫn thiên lôi luyện thể, đổi nguy thành cơ.'
        else:
            mitigate = int(incoming * 0.43 + defend * 0.13 + dao_tam * 0.07 + soul_level * hp_max * 0.0018)
            text = f'Đạo lôi {wave}/{max_wave}: Bạn trực diện chống đỡ thiên lôi bằng Đạo Tâm.'
        damage = max(0, incoming - mitigate)
        hp = max(0, hp - damage)
        logs.append(f'{text} Sát thương nhận: {damage}.{cost_text}')
        now = int(time.time())
        if hp <= 0:
            duration = random.randint(BACKLASH_MIN_SECONDS, BACKLASH_MAX_SECONDS)
            backlash_until = now + duration
            current_exp = max(0, int(p['cultivation_exp'] or 0))
            remaining_exp = max(0, int(current_exp * (1.0 - BACKLASH_EXP_LOSS_RATE)))
            exp_lost = max(0, current_exp - remaining_exp)
            await db._conn.execute("UPDATE thien_kiep_thu_thach SET current_hp=0,trang_thai='failed',log_json=?,resolved_at=?,updated_at=? WHERE id=? AND trang_thai='pending'", (_dump(logs), now, now, int(row['id'])))
            await _shift_dao_tam(db, user_id, -45, 'Bị Thiên Lôi đánh bại', 'thien_kiep')
            new_hp = max(1, int(max(1, int(p['hp_max'] or 100)) * 0.1))
            await db._conn.execute(
                '''UPDATE nguoi_choi
                   SET hp=?,cultivation_exp=?,thien_loi_phan_phe_started_at=?,thien_loi_phan_phe_until=?
                   WHERE user_id=?''',
                (new_hp, remaining_exp, now, backlash_until, int(user_id))
            )
            await db._conn.commit()
            hours = duration / 3600.0
            return {
                'ok': False, 'completed': True,
                'message': f'Thiên Kiếp thất bại. Thiên Lôi Phản Phệ kéo dài {hours:.1f} giờ: toàn bộ chỉ số -20%, EXP tu luyện nhận -20%, không thể Độ Kiếp; mất {exp_lost:,} EXP tầng hiện tại (90%).',
                'exp_lost': exp_lost,
                'exp_remaining': remaining_exp,
                'thien_loi_phan_phe': backlash_status(await _player(db, user_id), now),
                'status': await dao_tam_status(db, user_id),
            }

        await _shift_dao_tam(db, user_id, 6 + bonus_reward, 'Vượt qua một đạo thiên lôi', 'thien_kiep')
        if wave >= max_wave:
            # Sống sót toàn bộ multi-wave chính là bài kiểm tra Độ Kiếp; không roll thêm lần hai.
            result = await advance_realm_fn(db, user_id, True, force_success=True)
            if not result.get('ok'):
                await db._conn.rollback()
                return {'ok': False, 'completed': False, 'message': 'Không thể hoàn tất Độ Kiếp: '+str(result.get('message') or ''), 'status': await dao_tam_status(db, user_id)}
            await db._conn.execute("UPDATE thien_kiep_thu_thach SET wave=?,current_hp=?,trang_thai='resolved',log_json=?,resolved_at=?,updated_at=? WHERE id=? AND trang_thai='pending'", (wave, hp, _dump(logs), now, now, int(row['id'])))
            await db._conn.execute('UPDATE nguoi_choi SET thien_kiep_da_thang=COALESCE(thien_kiep_da_thang,0)+1, diem_linh_ngo=diem_linh_ngo+4, tribulation_bonus=MIN(0.95,tribulation_bonus+0.01) WHERE user_id=?', (int(user_id),))
            await _shift_dao_tam(db, user_id, 38 + bonus_reward, 'Độ Kiếp thành công, đạo tâm tinh tiến', 'thien_kiep')
            await db._conn.commit()
            return {'ok': True, 'completed': True, 'message': 'Bạn đã vượt qua toàn bộ Thiên Kiếp. '+str(result.get('message') or ''), 'breakthrough': result, 'status': await dao_tam_status(db, user_id)}
        wave += 1
        await db._conn.execute("UPDATE thien_kiep_thu_thach SET wave=?,current_hp=?,log_json=?,updated_at=? WHERE id=? AND trang_thai='pending'", (wave, hp, _dump(logs), now, int(row['id'])))
        await db._conn.commit()
        return {'ok': True, 'message': f'Vượt qua một đạo thiên lôi. Chuẩn bị nghênh đón đạo lôi {wave}/{max_wave}.', 'status': await dao_tam_status(db, user_id)}

