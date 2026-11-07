"""Engine trận Chiến Trường (V104–V106).

- Trận tổ đội: HP quái chung, thứ tự ra đòn theo SPD, hết giờ mất lượt, rời trận/bại trận.
- Kéo trận khi bước vào vùng quái, WebSocket vào/rời bản đồ + đồng bộ vị trí.
- BF_PRESENCE (vị trí người chơi) và BF_RUNTIME (vòng đồng bộ nền) là trạng thái RAM của process.
Phần dữ liệu thuần (quái chung, tổ đội, truyền tống) nằm ở service.py.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import random
import time

from fastapi import HTTPException

from src.services.game_service import player_payload, effective_stats
from src.services.adventure_service import prepare_battle, finish_battle_history, death_and_respawn
from src.services.pet_service import grant_pet_exp
from src.services.event_service import record_thien_kiep_kill
from src.features.ky_ngo.service import maybe_trigger_ky_ngo
from src.features.skill_system.service import process_monster_effects, clear_battle_skill_state, effects_payload
from src.features.combat.engine import (
    _battle_payload, _apply_passive_skills, _monster_passive_modifiers, _monster_strike, _grant_quai_items, roll_linh_can_drop, _dang_bicanh,
)
from src.features.thien_phu import skills as tp_skills
from src.services.tu_vong_service import ghi_nhan_tu_vong, thong_bao_phat, ly_do_cam_chien_dau
from src.features.chien_truong.service import (
    BattlefieldPresence, BattlefieldRuntime,
    field_get as bf_field_get, field_set_hp as bf_field_set_hp, field_engage as bf_field_engage,
    field_release as bf_field_release, field_mark_dead as bf_field_mark_dead,
    teleport_status as bf_teleport_status, party_of, party_invites_for,
    presence_info as bf_presence_info, current_battlefield_map as bf_current_map,
    MAP_W as BF_MAP_W, MAP_H as BF_MAP_H, SPAWN as BF_SPAWN, SAFE_RADIUS as BF_SAFE_RADIUS, MAX_QUAI as BF_MAX_QUAI,
    RESPAWN_SECONDS as BF_RESPAWN_SECONDS, REGEN_DELAY as BF_REGEN_DELAY, REGEN_RATE as BF_REGEN_RATE,
    PARTY_MAX as BF_PARTY_MAX, MOVE_SPEED as BF_MOVE_SPEED, ATTACK_RANGE as BF_ATTACK_RANGE,
    TURN_SECONDS as BF_TURN_SECONDS, AFK_LIMIT as BF_AFK_LIMIT,
    AGGRO_RADIUS as BF_AGGRO_RADIUS, AGGRO_GRACE_JOIN as BF_AGGRO_GRACE_JOIN, AGGRO_GRACE_AFTER as BF_AGGRO_GRACE_AFTER,
    AGGRO_GRACE_FLEE as BF_AGGRO_GRACE_FLEE, WANDER_SPEED as BF_WANDER_SPEED,
)

LOGGER = logging.getLogger("tutien.chien_truong")
BF_PRESENCE = BattlefieldPresence()


# ------------------------------------------------------------------ phụ thuộc
# Gắn từ src/api/app.py lúc khởi động (bind_features) để module không import ngược app.py.
db = None
REALTIME = None
BF_RUNTIME = None
_quest_progress = None


def bind(*, db, hub, quest_progress):
    """Gắn DB/hub và dựng lại BF_RUNTIME (giữ nguyên trạng thái quái/miễn kéo trận nếu đã có)."""
    global BF_RUNTIME
    old = BF_RUNTIME
    globals().update(db=db, REALTIME=hub, _quest_progress=quest_progress)
    BF_RUNTIME = BattlefieldRuntime(db, hub, BF_PRESENCE, on_second=_bf_on_second,
                                    on_aggro=lambda uid, mid, slot: _bf_on_aggro(uid, mid, slot))
    if old is not None:
        BF_RUNTIME.motion, BF_RUNTIME.immune = old.motion, old.immune


# ============================================================
# Trận Chiến Trường — quái dùng chung, tổ đội, lượt theo tốc độ
# ------------------------------------------------------------
# Mỗi thành viên vẫn có chien_dau_state riêng (buff, kỹ năng, hiệu ứng, Linh Thú...),
# nhưng HP quái là HP chung trong chien_truong_quai: trước mỗi hành động kéo HP chung
# vào state của người đang ra đòn, sau hành động đẩy ngược lại.
# Thứ tự ra đòn: SPD cao đi trước; bằng SPD thì Đội Trưởng -> TV1 -> TV2;
# quái chỉ đi trước người chơi khi SPD của quái CAO HƠN.
# ============================================================
_BF_TRAN_LOCKS: dict[int, asyncio.Lock] = {}
_BF_MAP_LOCKS: dict[int, asyncio.Lock] = {}
_BF_PENDING_RESULTS: dict[int, dict] = {}


def _bf_tran_lock(tran_id: int) -> asyncio.Lock:
    return _BF_TRAN_LOCKS.setdefault(int(tran_id), asyncio.Lock())


def _bf_map_lock(map_id: int) -> asyncio.Lock:
    return _BF_MAP_LOCKS.setdefault(int(map_id), asyncio.Lock())


def _bf_tid(st) -> int:
    try:
        return int(st['ct_tran_id']) if st and st['ct_tran_id'] is not None else 0
    except (IndexError, KeyError):
        return 0


class _BfUserLock:
    """Giữ khóa trận Chiến Trường của người chơi (nếu có) trong suốt một hành động."""
    def __init__(self, user_id: int):
        self.user_id = int(user_id)
        self.lock = None

    async def __aenter__(self):
        tid = _bf_tid(await db.get_chien_dau_state(self.user_id))
        if tid:
            self.lock = _bf_tran_lock(tid)
            await self.lock.acquire()
        return self

    async def __aexit__(self, *exc):
        if self.lock:
            self.lock.release()
        return False


async def _bf_tran(tran_id: int):
    return await (await db._conn.execute('SELECT * FROM chien_truong_tran WHERE id=?', (int(tran_id),))).fetchone()


def _bf_members(tran) -> list[dict]:
    try:
        return json.loads(tran['members_json'] or '[]')
    except Exception:
        return []


def _bf_alive(tran) -> list[dict]:
    return [m for m in _bf_members(tran) if m.get('state') == 'alive']


def _bf_order(tran) -> list[dict]:
    try:
        return json.loads(tran['order_json'] or '[]')
    except Exception:
        return []


def _bf_order_text(order: list[dict]) -> str:
    return ' → '.join(f"{x.get('ten')} ({int(x.get('spd') or 0)} SPD)" for x in order)


async def _bf_save(tran_id: int, **values):
    allowed = {'members_json', 'order_json', 'turn_idx', 'round_no', 'turn_deadline', 'trang_thai'}
    pairs = [(k, v) for k, v in values.items() if k in allowed]
    if not pairs:
        return
    sql = 'UPDATE chien_truong_tran SET ' + ','.join(f'{k}=?' for k, _ in pairs) + ',updated_at=? WHERE id=?'
    await db._conn.execute(sql, [v for _, v in pairs] + [int(time.time()), int(tran_id)])
    await db._conn.commit()


async def _bf_shared_hp(tran) -> int:
    f = await bf_field_get(db, int(tran['ban_do_id']), int(tran['slot_no']))
    return int(f['hp_now']) if f else 0


async def _bf_pull(tran, user_id: int) -> int:
    """HP chung -> state của người chơi; đồng bộ số lượt để Cuồng Bạo tính theo vòng của cả trận."""
    hp = await _bf_shared_hp(tran)
    await db._conn.execute('UPDATE chien_dau_state SET monster_hp=?,turn_no=? WHERE user_id=? AND ct_tran_id=?',
                           (hp, int(tran['round_no']), int(user_id), int(tran['id'])))
    await db._conn.commit()
    return hp


async def _bf_push(tran, user_id: int) -> int:
    """State của người chơi -> HP chung. Giảm HP được tính là 'nhận sát thương' (reset hồi máu 60 giây)."""
    st = await db.get_chien_dau_state(int(user_id))
    old = await _bf_shared_hp(tran)
    if not st or _bf_tid(st) != int(tran['id']):
        return old
    new = max(0, int(st['monster_hp']))
    if new != old:
        await bf_field_set_hp(db, int(tran['ban_do_id']), int(tran['slot_no']), new, hit=new < old)
    return new


async def _bf_turn_seconds() -> int:
    return max(10, int(await db.get_cau_hinh_float('chien_truong_giay_moi_luot', BF_TURN_SECONDS)))


async def _bf_monster_speed(tran) -> int:
    q = await (await db._conn.execute('SELECT toc_do FROM quai WHERE id=?', (int(tran['quai_id']),))).fetchone()
    base = int(q['toc_do'] or 0) if q else 0
    mods = await _monster_passive_modifiers({'quai_id': int(tran['quai_id'])})
    return max(1, int(base * (1.0 + mods['speed'])))


async def _bf_compute_order(tran) -> list[dict]:
    actors = []
    for m in _bf_alive(tran):
        uid = int(m['uid'])
        p = await db.get_player(uid)
        if not p:
            continue
        stats = await effective_stats(db, p)
        st = await db.get_chien_dau_state(uid)
        spd = float(stats['toc_do']) + (float(st['buff_speed'] or 0) if st else 0.0)
        actors.append((-spd, int(m.get('tt', 0)), {'k': f'u{uid}', 'ten': m['ten'], 'spd': int(spd)}))
    mspd = await _bf_monster_speed(tran)
    # Ưu tiên phụ 99: quái chỉ vượt lên trước người chơi khi SPD cao hơn hẳn.
    actors.append((-float(mspd), 99, {'k': 'm', 'ten': tran['quai_ten'], 'spd': mspd}))
    actors.sort(key=lambda a: (a[0], a[1]))
    return [a[2] for a in actors]


async def _bf_append_log(tran_id: int, log: list[str]):
    if not log:
        return
    rows = await (await db._conn.execute('SELECT user_id FROM chien_dau_state WHERE ct_tran_id=?', (int(tran_id),))).fetchall()
    for r in rows:
        await db.them_log_chien_dau(int(r['user_id']), log)


async def _bf_notify(tran_id: int, exclude: int | None = None):
    tran = await _bf_tran(tran_id)
    if not tran:
        return
    uids = [int(m['uid']) for m in _bf_members(tran) if int(m['uid']) != int(exclude or 0)]
    if uids:
        await asyncio.gather(*(REALTIME.send_user(u, {'type': 'bf_battle_update', 'tran_id': int(tran_id)}) for u in uids), return_exceptions=True)


async def _bf_end_empty(tran, log: list[str]):
    """Không còn ai trụ lại: trận kết thúc, quái giữ nguyên HP hiện có (không hồi đầy)."""
    cur = await db._conn.execute("UPDATE chien_truong_tran SET trang_thai='ended',turn_deadline=0,updated_at=? WHERE id=? AND trang_thai='active'",
                                 (int(time.time()), int(tran['id'])))
    await db._conn.commit()
    if not int(cur.rowcount or 0):
        return
    hp = await _bf_shared_hp(tran)
    if hp <= 0:
        await bf_field_mark_dead(db, int(tran['ban_do_id']), int(tran['slot_no']))
        return
    await bf_field_release(db, int(tran['ban_do_id']), int(tran['slot_no']), int(tran['id']))
    BF_RUNTIME.motion.set_busy(int(tran['ban_do_id']), int(tran['slot_no']), False)
    f = await bf_field_get(db, int(tran['ban_do_id']), int(tran['slot_no']))
    log.append(f"🩸 Trận kết thúc. {tran['quai_ten']} còn {hp:,}/{int(f['hp_max']) if f else hp:,} HP — chỉ hồi 10% HP/giây sau {BF_REGEN_DELAY} giây không bị tấn công.")


async def _bf_member_out(tran_id: int, user_id: int, reason: str, log: list[str]):
    """Đưa một thành viên ra khỏi trận. reason: dead | fled | afk."""
    tran = await _bf_tran(tran_id)
    if not tran:
        return
    members = _bf_members(tran)
    m = next((x for x in members if int(x['uid']) == int(user_id)), None)
    if not m or m.get('state') != 'alive':
        return
    m['state'] = reason
    await _bf_save(tran_id, members_json=json.dumps(members, ensure_ascii=False))
    uid = int(user_id)
    st = await db.get_chien_dau_state(uid)
    p = await db.get_player(uid)
    result = {'ended': True, 'win': False}
    if reason == 'dead':
        stats = await effective_stats(db, p)
        death = await death_and_respawn(db, uid, stats['hp_max'])
        loss = '; '.join(f"-{x['so_luong']} {x['ten']}" for x in death['mat_tien']) or 'Không mất tiền tệ'
        log.append(f"💥 {m['ten']} đã bị {tran['quai_ten']} đánh bại, trở về {death['thanh_ten']} (hồi {death['hp']} HP). Tổn thất: {loss}.")
        phat = thong_bao_phat(await ghi_nhan_tu_vong(db, uid, 'chien_truong'))
        if phat:
            log.append(f"{m['ten']}: {phat}")
        if st:
            await finish_battle_history(db, uid, st, 'thua', 0, [], log)
        result['death'] = death
        BF_PRESENCE.leave(uid)
    else:
        log.append(f"💨 {m['ten']} đã rút khỏi trận." if reason == 'fled' else f"⏱️ {m['ten']} quá giờ {BF_AFK_LIMIT} lượt liên tiếp, bị đưa khỏi trận.")
        if st:
            await finish_battle_history(db, uid, st, 'bo_chay', 0, [], log)
        result = {'ended': False, 'left': True, 'escaped': reason == 'fled', 'afk': reason == 'afk'}
        BF_RUNTIME.grant_immunity(uid, BF_AGGRO_GRACE_FLEE)
    await db.end_chien_dau(uid)
    await clear_battle_skill_state(db, uid)
    await db.reset_hoi_chieu_ky_nang_luot(uid)
    _BF_PENDING_RESULTS[uid] = result


async def _bf_finish_win(tran, log: list[str]):
    now = int(time.time())
    cur = await db._conn.execute("UPDATE chien_truong_tran SET trang_thai='ended',turn_deadline=0,updated_at=? WHERE id=? AND trang_thai='active'",
                                 (now, int(tran['id'])))
    await db._conn.commit()
    if not int(cur.rowcount or 0):
        return
    respawn_at = await bf_field_mark_dead(db, int(tran['ban_do_id']), int(tran['slot_no']))
    q = await (await db._conn.execute('SELECT * FROM quai WHERE id=?', (int(tran['quai_id']),))).fetchone()
    raw_exp = int(q['exp'] or 0) if q else 0
    log.append(f"🏆 {tran['quai_ten']} đã bị tiêu diệt! Vị trí này hồi sinh quái mới sau {BF_RESPAWN_SECONDS} giây.")
    thien_kiep = await record_thien_kiep_kill(db, 1)
    if thien_kiep and thien_kiep.get('finished'):
        log.append('⚡ Thiên Kiếp đã được toàn server hóa giải!')
    for m in _bf_alive(tran):
        uid = int(m['uid'])
        st = await db.get_chien_dau_state(uid)
        if not st or _bf_tid(st) != int(tran['id']):
            continue
        try:
            mlog = []
            exp = await db.cong_thuong_danhquai(uid, raw_exp, 0)
            pet_gain = await grant_pet_exp(db, uid, raw_exp)
            if pet_gain:
                mlog.append(f"🐾 Linh Thú của {m['ten']} nhận +{pet_gain['gain']:,} EXP." + (f" Tăng {pet_gain['up']} cấp/tầng." if pet_gain.get('up') else ''))
            rewards = await _grant_quai_items(uid, q['item_roi'] if q else '[]', q)
            rewards += await roll_linh_can_drop(db, uid, q)
            reward_text = ', '.join(f"{x['so_luong']:,} {x['ten']}" for x in rewards)
            mlog.append(f"🎁 {m['ten']}: +{exp:,} tu vi" + (f", nhận {reward_text}." if reward_text else "."))
            await finish_battle_history(db, uid, st, 'thang', exp, rewards, log + mlog)
            await _quest_progress(uid, 'diet_quai')
            ky_ngo = await maybe_trigger_ky_ngo(db, uid, 'lich_luyen')
            log.extend(mlog)
            _BF_PENDING_RESULTS[uid] = {'ended': True, 'win': True, 'rewards': rewards, 'exp': exp, 'thien_kiep': thien_kiep,
                                        'ky_ngo': ky_ngo, 'respawn_at': respawn_at, 'respawn_seconds': BF_RESPAWN_SECONDS,
                                        'party_size': len(_bf_members(tran))}
        except Exception:
            LOGGER.exception('Trao thưởng Chiến Trường lỗi (user_id=%s)', uid)
        finally:
            await db.end_chien_dau(uid)
            await clear_battle_skill_state(db, uid)
            await db.reset_hoi_chieu_ky_nang_luot(uid)
            BF_RUNTIME.grant_immunity(uid, BF_AGGRO_GRACE_AFTER)
            BF_PRESENCE.set_info(uid, busy='')


async def _bf_monster_act(tran, log: list[str]) -> bool:
    """Lượt của quái: hiệu ứng/DOT của từng thành viên, khống chế, rồi đánh 1 mục tiêu. True nếu trận kết thúc."""
    alive = [int(m['uid']) for m in _bf_alive(tran)]
    hp = await _bf_shared_hp(tran)
    start_hp, stunned = hp, False
    for uid in alive:
        st = await db.get_chien_dau_state(uid)
        if not st:
            continue
        if int(st['monster_stunned'] or 0):
            stunned = True
        p = await db.get_player(uid)
        stats = await effective_stats(db, p)
        tick = await process_monster_effects(db, uid, hp, int(stats['atk']))
        if tick.get('log'):
            log.extend(tick['log'])
        hp = max(0, int(tick.get('monster_hp', hp)))
        if tick.get('stunned'):
            stunned = True
    if hp != start_hp:
        await bf_field_set_hp(db, int(tran['ban_do_id']), int(tran['slot_no']), hp, hit=hp < start_hp)
    if hp <= 0:
        await _bf_finish_win(tran, log)
        return True
    # Chống khóa khống chế: quái vừa mất lượt thì kháng khống chế ở lượt kế tiếp.
    states = {uid: await tp_skills.load_state(db, uid) for uid in alive}
    immune = any(x.get('quai_khang_kc') for x in states.values())
    for uid in alive:
        await db._conn.execute('UPDATE chien_dau_state SET monster_stunned=0 WHERE user_id=?', (uid,))
        states[uid]['quai_khang_kc'] = 1 if (stunned and not immune) else 0
        await tp_skills.save_state(db, uid, states[uid], commit=False)
    await db._conn.commit()
    if stunned and not immune:
        log.append(f"🌀 {tran['quai_ten']} bị khống chế, mất lượt.")
        return False
    if stunned:
        log.append(f"💢 {tran['quai_ten']} vừa thoát khống chế, kháng hiệu ứng khống chế lượt này.")
    target = random.choice(alive)
    await _bf_pull(tran, target)
    st = await db.get_chien_dau_state(target)
    tp = await db.get_player(target)
    if len(alive) > 1:
        log.append(f"🎯 {tran['quai_ten']} nhắm vào {tp['ten'] if tp else 'đạo hữu'}.")
    st = await _monster_strike({'user_id': target, 'name': tp['ten'] if tp else ''}, st, log)
    await _bf_push(tran, target)
    if st and int(st['player_hp']) <= 0:
        await _bf_member_out(int(tran['id']), target, 'dead', log)
    tran = await _bf_tran(int(tran['id']))
    if await _bf_shared_hp(tran) <= 0:
        if _bf_alive(tran):
            await _bf_finish_win(tran, log)
        else:
            await _bf_end_empty(tran, log)
        return True
    if not _bf_alive(tran):
        await _bf_end_empty(tran, log)
        return True
    return False


async def _bf_advance(tran_id: int, log: list[str]):
    """Giải quyết từ vị trí lượt hiện tại: tự chạy lượt quái, bỏ qua người đã rời trận,
    sang vòng mới khi hết thứ tự; dừng khi tới lượt một người chơi còn sống hoặc trận kết thúc."""
    for _ in range(40):
        tran = await _bf_tran(tran_id)
        if not tran or tran['trang_thai'] != 'active':
            return
        alive = {int(m['uid']) for m in _bf_alive(tran)}
        if not alive:
            await _bf_end_empty(tran, log)
            return
        order = _bf_order(tran)
        idx = int(tran['turn_idx'] or 0)
        if idx >= len(order):
            rnd = int(tran['round_no']) + 1
            order = await _bf_compute_order(tran)
            await _bf_save(tran_id, order_json=json.dumps(order, ensure_ascii=False), turn_idx=0, round_no=rnd, turn_deadline=0)
            log.append(f"🔁 Vòng {rnd} · {_bf_order_text(order)}")
            continue
        actor = str(order[idx].get('k'))
        if actor == 'm':
            if await _bf_monster_act(tran, log):
                return
            await _bf_save(tran_id, turn_idx=idx + 1)
            continue
        if int(actor[1:]) not in alive:
            await _bf_save(tran_id, turn_idx=idx + 1)
            continue
        await _bf_save(tran_id, turn_deadline=int(time.time()) + await _bf_turn_seconds())
        return


async def _bf_party_info(tran, user_id: int) -> dict:
    order = _bf_order(tran)
    idx = int(tran['turn_idx'] or 0)
    cur = order[idx] if 0 <= idx < len(order) else None
    me = f'u{int(user_id)}'
    members = []
    for m in _bf_members(tran):
        uid = int(m['uid'])
        p = await db.get_player(uid)
        st = await db.get_chien_dau_state(uid)
        hp_max = int((await effective_stats(db, p))['hp_max']) if p else 1
        hp = int(st['player_hp']) if st and _bf_tid(st) == int(tran['id']) else 0
        members.append({'user_id': uid, 'ten': m['ten'], 'state': m.get('state'), 'hp': hp, 'hp_max': hp_max,
                        'is_leader': uid == int(tran['doi_truong_id']), 'is_me': uid == int(user_id),
                        'gioi_tinh': int(p['gioi_tinh'] or 0) if p else 0, 'afk': int(m.get('afk') or 0)})
    return {'tran_id': int(tran['id']), 'round': int(tran['round_no']), 'status': tran['trang_thai'],
            'order': [{**o, 'active': bool(cur) and o.get('k') == cur.get('k'), 'is_me': o.get('k') == me} for o in order],
            'current': cur.get('k') if cur else '', 'current_ten': cur.get('ten') if cur else '',
            'my_turn': bool(cur) and cur.get('k') == me, 'deadline': int(tran['turn_deadline'] or 0),
            'server_time': int(time.time()), 'members': members, 'solo': len(members) == 1, 'afk_limit': BF_AFK_LIMIT}


async def _combat_battle_payload(user_id: int, st) -> dict:
    b = _battle_payload(st)
    tid = _bf_tid(st)
    if not b.get('active') or not tid:
        return b
    tran = await _bf_tran(tid)
    if not tran:
        return b
    b['monster']['hp'] = await _bf_shared_hp(tran)
    b['turn'] = int(tran['round_no'])
    b['party'] = await _bf_party_info(tran, user_id)
    return b


async def _bf_before_action(s, st):
    """Chặn hành động khi chưa tới lượt; nạp HP chung của quái vào state trước khi ra đòn."""
    tid = _bf_tid(st)
    if not tid:
        return st
    uid = int(s['user_id'])
    tran = await _bf_tran(tid)
    if not tran or tran['trang_thai'] != 'active':
        await db.end_chien_dau(uid)
        await clear_battle_skill_state(db, uid)
        await db.reset_hoi_chieu_ky_nang_luot(uid)
        raise HTTPException(400, 'Trận Chiến Trường đã kết thúc.')
    order = _bf_order(tran)
    idx = int(tran['turn_idx'] or 0)
    cur = order[idx] if 0 <= idx < len(order) else None
    if not cur or cur.get('k') != f'u{uid}':
        raise HTTPException(409, f"Chưa tới lượt của bạn. Đang chờ {cur.get('ten') if cur else 'vòng mới'} ra đòn.")
    await _bf_pull(tran, uid)
    return await db.get_chien_dau_state(uid)


async def _bf_respond(s, tran_id: int, log: list[str], extra: dict | None = None) -> dict:
    uid = int(s['user_id'])
    await _bf_append_log(tran_id, log)
    result = _BF_PENDING_RESULTS.pop(uid, None) or {'ended': False}
    st = await db.get_chien_dau_state(uid)
    out = {'ok': True, 'log': log, 'result': result, 'battle': await _combat_battle_payload(uid, st),
           'player': await player_payload(db, uid, s['name']), 'effects': await effects_payload(db, uid) if st else []}
    if extra:
        out.update(extra)
    await _bf_notify(tran_id, exclude=uid)
    return out


async def _bf_after_action(s, st, log: list[str], extra: dict | None = None) -> dict:
    uid = int(s['user_id'])
    tid = _bf_tid(st)
    tran = await _bf_tran(tid)
    await _bf_push(tran, uid)
    if await _bf_shared_hp(tran) <= 0:
        await _bf_finish_win(tran, log)
    else:
        st = await db.get_chien_dau_state(uid)
        if st:
            st = await _apply_passive_skills(s, st, log)
            await _bf_push(tran, uid)
        if await _bf_shared_hp(tran) <= 0:
            await _bf_finish_win(tran, log)
        else:
            tran = await _bf_tran(tid)
            members = _bf_members(tran)
            for m in members:
                if int(m['uid']) == uid:
                    m['afk'] = 0
            await _bf_save(tid, members_json=json.dumps(members, ensure_ascii=False), turn_idx=int(tran['turn_idx'] or 0) + 1, turn_deadline=0)
            await _bf_advance(tid, log)
    return await _bf_respond(s, tid, log, extra)




async def _bf_flee_success(s, st, log: list[str], chance_pct: int) -> dict:
    uid = int(s['user_id'])
    tid = _bf_tid(st)
    await _bf_member_out(tid, uid, 'fled', log)
    tran = await _bf_tran(tid)
    if tran and tran['trang_thai'] == 'active':
        await _bf_save(tid, turn_idx=int(tran['turn_idx'] or 0) + 1, turn_deadline=0)
        await _bf_advance(tid, log)
    out = await _bf_respond(s, tid, log, {'escaped': True, 'chance': chance_pct})
    out['battle'] = {'active': False}
    return out


async def _bf_process_timeouts():
    now = int(time.time())
    rows = await (await db._conn.execute(
        "SELECT id FROM chien_truong_tran WHERE trang_thai='active' AND turn_deadline>0 AND turn_deadline<?", (now,)
    )).fetchall()
    for r in rows:
        tid = int(r['id'])
        lock = _bf_tran_lock(tid)
        if lock.locked():
            continue
        async with lock:
            tran = await _bf_tran(tid)
            if not tran or tran['trang_thai'] != 'active' or not (0 < int(tran['turn_deadline'] or 0) < int(time.time())):
                continue
            order = _bf_order(tran)
            idx = int(tran['turn_idx'] or 0)
            cur = order[idx] if 0 <= idx < len(order) else None
            log = []
            members = _bf_members(tran)
            kick = None
            if cur and str(cur.get('k', '')).startswith('u'):
                uid = int(cur['k'][1:])
                m = next((x for x in members if int(x['uid']) == uid), None)
                if m:
                    m['afk'] = int(m.get('afk') or 0) + 1
                    log.append(f"⏱️ {m['ten']} quá {await _bf_turn_seconds()} giây không ra chiêu, mất lượt ({m['afk']}/{BF_AFK_LIMIT}).")
                    await db.giam_hoi_chieu_ky_nang_mot_luot(uid)
                    if m['afk'] >= BF_AFK_LIMIT:
                        kick = uid
            await _bf_save(tid, members_json=json.dumps(members, ensure_ascii=False), turn_idx=idx + 1, turn_deadline=0)
            if kick:
                await _bf_member_out(tid, kick, 'afk', log)
            await _bf_advance(tid, log)
            await _bf_append_log(tid, log)
            await _bf_notify(tid)
    # Dọn khóa của trận đã kết thúc.
    for tid in [k for k, v in _BF_TRAN_LOCKS.items() if not v.locked()]:
        tran = await _bf_tran(tid)
        if not tran or tran['trang_thai'] != 'active':
            _BF_TRAN_LOCKS.pop(tid, None)


async def _bf_on_second():
    await _bf_process_timeouts()
    # Người chơi dùng HTTP fallback (không WebSocket) mà im lặng quá 60 giây thì rời Chiến Trường.
    now = time.monotonic()
    for uid in list(BF_PRESENCE.where):
        _mid, e = BF_PRESENCE.get(uid)
        if e and now - float(e.get('seen') or now) > 60 and not await REALTIME.has_user(uid):
            BF_PRESENCE.leave(uid)




async def _bf_heal_stale_state(user_id: int) -> bool:
    """V108: xóa trạng thái chiến đấu mồ côi để người chơi không bị kẹt 'đang chiến đấu' mà không thấy trận nào.

    Mồ côi = không gắn trận Chiến Trường (tàn dư hệ 4 ô quái cũ trước V107), hoặc trận đã kết thúc/bị xóa,
    hoặc người chơi không còn trong danh sách trận. Trạng thái chưa gắn trận nhưng vừa tạo (< 15 giây)
    có thể đang được _bf_start_battle khởi tạo nên được giữ nguyên.
    """
    uid = int(user_id)
    st = await db.get_chien_dau_state(uid)
    if not st:
        return False
    tid = _bf_tid(st)
    if tid:
        tran = await _bf_tran(tid)
        if tran and tran['trang_thai'] == 'active' and any(int(m.get('uid', 0)) == uid for m in _bf_members(tran)):
            return False
    elif int(time.time()) - int(st['started_at'] or 0) < 15:
        return False
    await db.end_chien_dau(uid)
    await clear_battle_skill_state(db, uid)
    await db.reset_hoi_chieu_ky_nang_luot(uid)
    BF_PRESENCE.set_info(uid, busy='')
    return True


async def _bf_busy_reason(user_id: int) -> str:
    p = await db.get_player(int(user_id))
    if not p:
        return 'không tồn tại'
    if int(p['is_retreating'] or 0):
        return 'đang Bế Quan'
    if await ly_do_cam_chien_dau(db, int(user_id)):
        return 'đang bị cấm chiến đấu vì tử vong quá nhiều'
    await _bf_heal_stale_state(int(user_id))
    if await db.get_chien_dau_state(int(user_id)):
        return 'đang chiến đấu'
    if await _dang_bicanh(int(user_id)):
        return 'đang ở Bí Cảnh'
    r = await (await db._conn.execute("SELECT 1 FROM pvp_tran_dau WHERE trang_thai='active' AND (player_1=? OR player_2=?) LIMIT 1",
                                      (int(user_id), int(user_id)))).fetchone()
    if r:
        return 'đang Đối Chiến'
    if await bf_teleport_status(db, int(user_id)):
        return 'đang truyền tống'
    return ''


async def _bf_name(user_id: int, fallback: str = '') -> str:
    p = await db.get_player(int(user_id))
    return str(p['ten']) if p and p['ten'] else (fallback or 'Đạo hữu')


async def _bf_refresh_party_presence(user_ids):
    for uid in {int(x) for x in user_ids}:
        party = await party_of(db, uid)
        BF_PRESENCE.set_info(uid, party_id=int(party['id']) if party else 0)


async def _bf_send(user_ids, payload: dict):
    uids = [int(x) for x in user_ids]
    if uids:
        await asyncio.gather(*(REALTIME.send_user(u, payload) for u in uids), return_exceptions=True)


def _bf_public_map(m) -> dict:
    return {'id': int(m['id']), 'ten': m['ten'], 'the_gioi_ten': m['the_gioi_ten'], 'khu_vuc_ten': m['khu_vuc_ten'],
            'canh_gioi_thap_nhat': int(m['canh_gioi_thap_nhat']),
            'canh_gioi_cao_nhat': int(m['canh_gioi_cao_nhat']) if m['canh_gioi_cao_nhat'] is not None else None}


def _bf_config() -> dict:
    return {'w': BF_MAP_W, 'h': BF_MAP_H, 'spawn': list(BF_SPAWN), 'attack_range': BF_ATTACK_RANGE, 'move_speed': BF_MOVE_SPEED,
            'respawn_seconds': BF_RESPAWN_SECONDS, 'regen_delay': BF_REGEN_DELAY, 'regen_rate': BF_REGEN_RATE,
            'max_quai': BF_MAX_QUAI, 'party_max': BF_PARTY_MAX, 'safe_radius': BF_SAFE_RADIUS,
            'aggro_radius': BF_AGGRO_RADIUS, 'wander_speed': BF_WANDER_SPEED}


async def _party_payload(user_id: int) -> dict:
    return {'party': await party_of(db, user_id), 'invites': await party_invites_for(db, user_id)}


# ----- WebSocket: vào/rời Chiến Trường và đồng bộ vị trí -----
def _bf_join_presence(user_id: int, map_id: int, info: dict) -> dict:
    """Vào Chiến Trường; lần đầu xuất hiện được miễn bị quái kéo trận vài giây."""
    old_map, _old = BF_PRESENCE.get(user_id)
    e = BF_PRESENCE.join(user_id, int(map_id), info)
    if old_map != int(map_id):
        BF_RUNTIME.grant_immunity(user_id, BF_AGGRO_GRACE_JOIN)
    e['seen'] = time.monotonic()
    return e


async def _ws_bf_join(user_id: int, msg: dict):
    m = await bf_current_map(db, user_id)
    if not m or await bf_teleport_status(db, user_id):
        BF_PRESENCE.leave(user_id)
        await REALTIME.send_user(user_id, {'type': 'bf_joined', 'ok': False})
        return
    e = _bf_join_presence(user_id, int(m['id']), await bf_presence_info(db, user_id))
    await REALTIME.send_user(user_id, {'type': 'bf_joined', 'ok': True, 'map_id': int(m['id']), 'me': {'x': e['x'], 'y': e['y']},
                                       'players': BF_PRESENCE.snapshot(int(m['id']))})
    await BF_RUNTIME.push_monsters(int(m['id']), [user_id])


async def _ws_bf_leave(user_id: int, msg: dict):
    BF_PRESENCE.leave(user_id)


async def _ws_bf_pos(user_id: int, msg: dict):
    e, corrected = BF_PRESENCE.move(user_id, msg.get('x'), msg.get('y'))
    if e is None:
        return
    e['seen'] = time.monotonic()
    if corrected:
        await REALTIME.send_user(user_id, {'type': 'bf_correct', 'x': e['x'], 'y': e['y']})
    await BF_RUNTIME.check_aggro(user_id)


async def _ws_bf_disconnect(user_id: int):
    BF_PRESENCE.leave(user_id)


async def _bf_on_aggro(user_id: int, map_id: int, slot_no: int) -> bool:
    """Người chơi bước vào vùng của quái: tự kéo cả tổ đội (cùng bản đồ) vào trận."""
    try:
        tid, log = await _bf_start_battle(int(user_id), int(slot_no), aggro=True)
    except HTTPException:
        return False
    await _bf_append_log(tid, log)
    tran = await _bf_tran(tid)
    await REALTIME.send_user(int(user_id), {'type': 'bf_aggro', 'ten': tran['quai_ten'] if tran else ''})
    await _bf_notify(tid)
    return True


async def _bf_start_battle(uid: int, slot_no: int, aggro: bool = False) -> tuple[int, list[str]]:
    """Tạo trận Chiến Trường. aggro=True: quái phát hiện người chơi (không cần Đội Trưởng chọn)."""
    m = await bf_current_map(db, uid)
    if not m:
        raise HTTPException(400, 'Bạn không đứng ở bản đồ chiến đấu.')
    party = await party_of(db, uid)
    if not aggro and party and len(party['members']) > 1 and int(party['leader_id']) != uid:
        raise HTTPException(403, 'Chỉ Đội Trưởng mới có quyền dẫn đội chọn quái để tấn công.')
    mid = int(m['id'])
    pmap, pos = BF_PRESENCE.get(uid)
    if pos is None or pmap != mid:
        raise HTTPException(400, 'Hãy mở Chiến Trường để định vị nhân vật trước.')
    async with _bf_map_lock(mid):
        reason = await _bf_busy_reason(uid)
        if reason:
            raise HTTPException(400, f'Bạn {reason}, chưa thể khai chiến.')
        monsters = await BF_RUNTIME.live_monsters(mid)
        mon = next((x for x in monsters if int(x['slot']) == int(slot_no)), None)
        if not mon or not mon.get('alive'):
            raise HTTPException(400, 'Quái ở vị trí này đã bị hạ, đang chờ hồi sinh.')
        if mon.get('busy'):
            raise HTTPException(409, 'Quái này đang bị đạo hữu khác giao chiến. Hãy tìm mục tiêu khác!')
        reach = (BF_AGGRO_RADIUS + 40) if aggro else (BF_ATTACK_RANGE + 30)
        if math.hypot(float(pos['x']) - float(mon['x']), float(pos['y']) - float(mon['y'])) > reach:
            raise HTTPException(400, 'Còn quá xa mục tiêu, hãy tiến lại gần hơn.')
        me = await db.get_player(uid)
        my_name = me['ten'] if me else 'Đạo hữu'
        roster = party['members'] if party and len(party['members']) > 1 else [{'user_id': uid, 'ten': my_name, 'ban_do_id': mid}]
        member_ids, names, skipped = [], [], []
        for pm in roster:   # đã sắp theo Đội Trưởng -> TV1 -> TV2
            u = int(pm['user_id'])
            if u == uid:
                member_ids.append(u); names.append(my_name)
                continue
            why = 'không ở cùng bản đồ' if int(pm['ban_do_id']) != mid else await _bf_busy_reason(u)
            if why:
                skipped.append(f"{pm['ten']} ({why})")
            else:
                member_ids.append(u); names.append(pm['ten'])
        leader_id = int(party['leader_id']) if party and int(party['leader_id']) in member_ids else uid
        q = await (await db._conn.execute('SELECT * FROM quai WHERE id=?', (int(mon['id']),))).fetchone()
        if not q:
            raise HTTPException(400, 'Quái không còn tồn tại.')
        now = int(time.time())
        members = [{'uid': u, 'ten': n, 'tt': i, 'state': 'alive', 'afk': 0} for i, (u, n) in enumerate(zip(member_ids, names))]
        cur = await db._conn.execute(
            """INSERT INTO chien_truong_tran(ban_do_id,slot_no,quai_id,quai_ten,doi_truong_id,members_json,order_json,turn_idx,round_no,turn_deadline,trang_thai,created_at,updated_at)
               VALUES(?,?,?,?,?,?,'[]',0,1,0,'active',?,?)""",
            (mid, int(slot_no), int(q['id']), q['ten'], leader_id, json.dumps(members, ensure_ascii=False), now, now))
        tid = int(cur.lastrowid)
        await db._conn.commit()
        if not await bf_field_engage(db, mid, int(slot_no), tid):
            await _bf_save(tid, trang_thai='ended')
            raise HTTPException(409, 'Quái này vừa bị đạo hữu khác giành trước!')
        BF_RUNTIME.motion.set_busy(mid, int(slot_no), True)
        hp_now, hp_max = int(mon['hp']), int(mon['hp_max'])
        for u in member_ids:
            BF_PRESENCE.set_info(u, busy='pve')
            p = await db.get_player(u)
            stats = await effective_stats(db, p)
            await db.reset_hoi_chieu_ky_nang_luot(u)
            await clear_battle_skill_state(db, u)
            await db.start_chien_dau(u, {'ten': q['ten'], 'hp': hp_now, 'atk': int(q['atk']), 'def': int(q['def']),
                                         'speed': int(q['toc_do']), 'realm': int(q['canh_gioi'])}, min(int(p['hp']), stats['hp_max']))
            await prepare_battle(db, u, int(q['id']), None)
            await db._conn.execute('UPDATE chien_dau_state SET monster_hp=?,monster_hp_max=?,ct_tran_id=? WHERE user_id=?', (hp_now, hp_max, tid, u))
        await db._conn.commit()
    async with _bf_tran_lock(tid):
        log = []
        if aggro:
            log.append(f"⚠️ {q['ten']} phát hiện {my_name} và lao tới tấn công!")
        log.append(f"⚔️ {' · '.join(names)} khai chiến với {q['ten']} (HP {hp_now:,}/{hp_max:,}).")
        if skipped:
            log.append('⚠️ Không thể tham chiến: ' + ', '.join(skipped) + '.')
        if hp_now < hp_max:
            log.append(f"🩸 {q['ten']} đang mang thương tích từ trận trước.")
        tran = await _bf_tran(tid)
        for u in member_ids:
            await _bf_pull(tran, u)
            st = await db.get_chien_dau_state(u)
            await _apply_passive_skills({'user_id': u, 'name': ''}, st, log)
            await _bf_push(tran, u)
        if await _bf_shared_hp(tran) <= 0:
            await _bf_finish_win(tran, log)
        else:
            order = await _bf_compute_order(tran)
            await _bf_save(tid, order_json=json.dumps(order, ensure_ascii=False), turn_idx=0, round_no=1)
            log.append('🌀 Thứ tự ra đòn: ' + _bf_order_text(order))
            await _bf_advance(tid, log)
    return tid, log
