from __future__ import annotations

import random
import time

from src.core.player_locks import player_lock

# EXP Thần Hồn nhận được mỗi lần Luyện Thần / Thăm Dò chỉ còn một nửa so với trước.
EXP_GAIN_MULT = 0.5


def _scale_exp(v: int) -> int:
    return max(1, int(round(int(v) * EXP_GAIN_MULT))) if int(v) > 0 else 0


async def _player(db, user_id: int):
    getter=getattr(db,'get_player_core',None)
    p = await getter(int(user_id)) if getter else await db.get_player(int(user_id))
    if not p:
        raise ValueError('Không tìm thấy nhân vật.')
    return p


async def _realm_order(db, player) -> int:
    row = await (await db._conn.execute(
        'SELECT realm_order FROM cultivation_realm WHERE id=?',
        (int(player['cultivation_realm_id'] or 1),),
    )).fetchone()
    return int(row['realm_order'] or 1) if row else 1


async def _config(db, cap: int):
    return await (await db._conn.execute(
        'SELECT * FROM than_hon_cau_hinh WHERE cap=?', (int(cap),)
    )).fetchone()


async def _log(db, user_id: int, loai: str, mo_ta: str, exp_delta: int = 0,
               than_thuc_delta: int = 0, linh_thach_delta: int = 0):
    await db._conn.execute('''
        INSERT INTO than_hon_nhat_ky(
            user_id,loai,mo_ta,exp_delta,than_thuc_delta,linh_thach_delta,created_at
        ) VALUES(?,?,?,?,?,?,?)
    ''', (int(user_id), str(loai), str(mo_ta), int(exp_delta), int(than_thuc_delta),
          int(linh_thach_delta), int(time.time())))


async def _ensure_unlocked(db, user_id: int):
    p = await _player(db, user_id)
    realm_order = await _realm_order(db, p)
    unlock_order = max(1, int(await db.get_cau_hinh_float('than_hon_mo_canh_gioi_order', 6)))
    cap = int(p['nguyen_than_cap'] or 0) if 'nguyen_than_cap' in p.keys() else 0
    if realm_order < unlock_order:
        return p, realm_order, unlock_order, False
    if cap <= 0:
        cfg = await _config(db, 1)
        max_sense = int(cfg['than_thuc_toi_da'] or 120) if cfg else 120
        now = int(time.time())
        await db._conn.execute('''
            UPDATE nguoi_choi
            SET nguyen_than_cap=1,nguyen_than_exp=0,than_thuc=?,than_thuc_toi_da=?,last_than_thuc_regen=?
            WHERE user_id=?
        ''', (max_sense, max_sense, now, int(user_id)))
        await _log(db, user_id, 'mo_khoa', 'Thức Hải khai mở. Bạn đã thức tỉnh Thần Thức.', 0, max_sense, 0)
        await db._conn.commit()
        p = await _player(db, user_id)
    return p, realm_order, unlock_order, True


async def _regen(db, user_id: int, player):
    if int(player['nguyen_than_cap'] or 0) <= 0:
        return player
    now = int(time.time())
    last = int(player['last_than_thuc_regen'] or 0)
    if last <= 0:
        await db._conn.execute('UPDATE nguoi_choi SET last_than_thuc_regen=? WHERE user_id=?', (now, int(user_id)))
        await db._conn.commit()
        return await _player(db, user_id)
    interval = max(15, int(await db.get_cau_hinh_float('than_thuc_regen_interval_seconds', 60)))
    amount = max(1, int(await db.get_cau_hinh_float('than_thuc_regen_amount', 2)))
    turns = max(0, (now - last) // interval)
    if turns <= 0:
        return player
    cap = max(1, int(player['nguyen_than_cap'] or 1))
    # Thần Hồn càng cao hồi phục càng nhanh một chút.
    gain_per_turn = amount + max(0, (cap - 1) // 3)
    cur = int(player['than_thuc'] or 0)
    maxv = max(1, int(player['than_thuc_toi_da'] or 1))
    newv = min(maxv, cur + turns * gain_per_turn)
    new_last = last + turns * interval
    await db._conn.execute(
        'UPDATE nguoi_choi SET than_thuc=?,last_than_thuc_regen=? WHERE user_id=?',
        (newv, new_last, int(user_id)),
    )
    await db._conn.commit()
    return await _player(db, user_id)


async def get_than_hon_bonuses(db, user_id: int) -> dict:
    """Bonus chiến đấu thụ động; không tự mở khóa khi chỉ đang tính chỉ số."""
    try:
        p = await _player(db, user_id)
        cap = int(p['nguyen_than_cap'] or 0) if 'nguyen_than_cap' in p.keys() else 0
        if cap <= 0:
            return {'atk_percent': 0.0, 'def_percent': 0.0, 'hp_percent': 0.0, 'may_man_bonus': 0}
        cfg = await _config(db, cap)
        if not cfg:
            return {'atk_percent': 0.0, 'def_percent': 0.0, 'hp_percent': 0.0, 'may_man_bonus': 0}
        return {
            'atk_percent': float(cfg['atk_percent'] or 0),
            'def_percent': float(cfg['def_percent'] or 0),
            'hp_percent': float(cfg['hp_percent'] or 0),
            'may_man_bonus': int(cfg['may_man_bonus'] or 0),
        }
    except Exception:
        return {'atk_percent': 0.0, 'def_percent': 0.0, 'hp_percent': 0.0, 'may_man_bonus': 0}


async def _history(db, user_id: int, limit: int = 10):
    rows = await (await db._conn.execute('''
        SELECT id,loai,mo_ta,exp_delta,than_thuc_delta,linh_thach_delta,created_at
        FROM than_hon_nhat_ky WHERE user_id=? ORDER BY id DESC LIMIT ?
    ''', (int(user_id), int(limit)))).fetchall()
    return [{
        'id': int(r['id']), 'loai': str(r['loai'] or ''), 'mo_ta': str(r['mo_ta'] or ''),
        'exp_delta': int(r['exp_delta'] or 0), 'than_thuc_delta': int(r['than_thuc_delta'] or 0),
        'linh_thach_delta': int(r['linh_thach_delta'] or 0), 'created_at': int(r['created_at'] or 0),
    } for r in rows]


async def _map_context(db, player) -> tuple[str, str]:
    map_id = int(player['ban_do_hien_tai_id'] or 0) if 'ban_do_hien_tai_id' in player.keys() else 0
    if not map_id:
        return '', 'normal'
    row = await (await db._conn.execute('SELECT ten FROM ban_do WHERE id=?', (map_id,))).fetchone()
    name = str(row['ten'] or '') if row else ''
    low = name.lower()
    if any(x in low for x in ('dược', 'thảo', 'linh dược')):
        kind = 'duoc'
    elif any(x in low for x in ('sơn', 'mỏ', 'hắc phong', 'hang')):
        kind = 'khoang'
    elif any(x in low for x in ('tháp', 'trận pháp', 'truyền thừa', 'động thiên')):
        kind = 'dao_van'
    elif any(x in low for x in ('thành', 'trung đô', 'các', 'bang', 'lâu')):
        kind = 'nhan_gian'
    else:
        kind = 'normal'
    return name, kind


async def than_hon_status(db, user_id: int) -> dict:
    p, realm_order, unlock_order, unlocked = await _ensure_unlocked(db, user_id)
    if not unlocked:
        rr = await (await db._conn.execute(
            'SELECT name FROM cultivation_realm WHERE realm_order=?', (unlock_order,)
        )).fetchone()
        return {
            'unlocked': False,
            'realm_order': realm_order,
            'unlock_realm_order': unlock_order,
            'unlock_realm_name': str(rr['name']) if rr else f'Cảnh giới {unlock_order}',
            'message': f'Thần Hồn sẽ thức tỉnh khi đạt {str(rr["name"]) if rr else f"cảnh giới {unlock_order}"}.',
            'history': await _history(db, user_id),
        }
    p = await _regen(db, user_id, p)
    cap = max(1, int(p['nguyen_than_cap'] or 1))
    cfg = await _config(db, cap)
    next_cfg = await _config(db, cap + 1)
    now = int(time.time())
    cooldown = max(0, int(await db.get_cau_hinh_float('luyen_than_cooldown_seconds', 300)))
    left = max(0, cooldown - (now - int(p['last_luyen_than'] or 0)))
    bonuses = await get_than_hon_bonuses(db, user_id)
    exp = int(p['nguyen_than_exp'] or 0)
    exp_need = int(cfg['exp_can'] or 0) if cfg else 0
    advance_cost = int(cfg['linh_thach_can'] or 0) if cfg and next_cfg else 0
    next_required_order = int(next_cfg['realm_order_yeu_cau'] or unlock_order) if next_cfg and 'realm_order_yeu_cau' in next_cfg.keys() else unlock_order
    next_realm = await db.def_fetchone('SELECT name FROM cultivation_realm WHERE realm_order=?',(next_required_order,)) if next_cfg else None
    can_realm = bool(not next_cfg or realm_order >= next_required_order)
    interval = max(15, int(await db.get_cau_hinh_float('than_thuc_regen_interval_seconds', 60)))
    amount = max(1, int(await db.get_cau_hinh_float('than_thuc_regen_amount', 2))) + max(0, (cap - 1) // 3)
    cur_sense = int(p['than_thuc'] or 0)
    max_sense = int(p['than_thuc_toi_da'] or 0)
    missing = max(0, max_sense - cur_sense)
    turns_to_full = (missing + amount - 1)//amount if missing else 0
    seconds_to_full = turns_to_full * interval
    map_name, map_kind = await _map_context(db, p)
    next_payload = None
    if next_cfg:
        next_payload = {
            'cap': cap + 1,
            'ten': str(next_cfg['ten']),
            'realm_order_yeu_cau': next_required_order,
            'realm_name_yeu_cau': str(next_realm['name']) if next_realm else f'Cảnh giới {next_required_order}',
            'realm_ok': can_realm,
            'bonuses': {
                'atk_percent': float(next_cfg['atk_percent'] or 0),
                'def_percent': float(next_cfg['def_percent'] or 0),
                'hp_percent': float(next_cfg['hp_percent'] or 0),
                'may_man_bonus': int(next_cfg['may_man_bonus'] or 0),
            },
            'than_thuc_toi_da': int(next_cfg['than_thuc_toi_da'] or max_sense),
        }
    return {
        'unlocked': True,
        'realm_order': realm_order,
        'cap': cap,
        'max_cap': 10,
        'ten': str(cfg['ten']) if cfg else f'Thần Hồn cấp {cap}',
        'exp': exp,
        'exp_need': exp_need,
        'can_advance': bool(next_cfg and exp_need > 0 and exp >= exp_need and int(p['linh_thach'] or 0) >= advance_cost and can_realm),
        'advance_cost': advance_cost,
        'advance_realm_ok': can_realm,
        'next': next_payload,
        'than_thuc': cur_sense,
        'than_thuc_toi_da': max_sense,
        'regen_interval_seconds': interval,
        'regen_amount': amount,
        'seconds_to_full': seconds_to_full,
        'luyen_than_cooldown': left,
        'noi_nang': int(p['noi_nang'] or 0),
        'is_retreating': bool(int(p['is_retreating'] or 0)) if 'is_retreating' in p.keys() else False,
        'luyen_than_noi_nang_cost': max(0, int(await db.get_cau_hinh_float('luyen_than_noi_nang_cost', 500))),
        'tham_do_cost': max(1, int(await db.get_cau_hinh_float('than_thuc_tham_do_cost', 30))),
        'tham_do_lan': int(p['than_thuc_tham_do_lan'] or 0),
        'map_name': map_name,
        'map_kind': map_kind,
        'bonuses': bonuses,
        'history': await _history(db, user_id),
    }


async def luyen_than(db, user_id: int) -> dict:
    async with player_lock(int(user_id)):
        p, realm_order, unlock_order, unlocked = await _ensure_unlocked(db, user_id)
        if 'is_retreating' in p.keys() and int(p['is_retreating'] or 0):
            raise ValueError('Đang Bế Quan, không thể thao tác Thần Hồn/Thần Thức.')
        if not unlocked:
            raise ValueError(f'Cần đạt cảnh giới thứ {unlock_order} mới có thể Luyện Thần.')
        p = await _regen(db, user_id, p)
        now = int(time.time())
        cooldown = max(0, int(await db.get_cau_hinh_float('luyen_than_cooldown_seconds', 300)))
        left = max(0, cooldown - (now - int(p['last_luyen_than'] or 0)))
        if left > 0:
            raise ValueError(f'Thức Hải chưa ổn định. Hãy chờ thêm {left} giây.')
        energy_cost = max(0, int(await db.get_cau_hinh_float('luyen_than_noi_nang_cost', 500)))
        if int(p['noi_nang'] or 0) < energy_cost:
            raise ValueError(f'Cần ít nhất {energy_cost:,} Nội Năng để Luyện Thần.')
        cap = max(1, int(p['nguyen_than_cap'] or 1))
        dao_tam = int(p['dao_tam'] or 300) if 'dao_tam' in p.keys() else 300
        base_exp = max(1, int(await db.get_cau_hinh_float('luyen_than_exp_base', 22)))
        base_sense = max(1, int(await db.get_cau_hinh_float('luyen_than_than_thuc_base', 28)))
        exp_gain = base_exp + realm_order * 3 + cap * 2 + random.randint(0, 12) + dao_tam // 180
        exp_gain = _scale_exp(exp_gain)
        sense_gain = base_sense + cap * 3 + random.randint(0, 14) + dao_tam // 220
        max_sense = max(1, int(p['than_thuc_toi_da'] or 1))
        old_sense = int(p['than_thuc'] or 0)
        new_sense = min(max_sense, old_sense + sense_gain)
        actual_sense = new_sense - old_sense
        # Lock + điều kiện timestamp khiến double-click không thể cùng ăn một cooldown.
        cur = await db._conn.execute('''
            UPDATE nguoi_choi SET
              noi_nang=noi_nang-?, nguyen_than_exp=nguyen_than_exp+?,
              than_thuc=?, last_luyen_than=?, last_than_thuc_regen=?
            WHERE user_id=? AND noi_nang>=? AND last_luyen_than=?
        ''', (energy_cost, exp_gain, new_sense, now, now, int(user_id), energy_cost, int(p['last_luyen_than'] or 0)))
        if getattr(cur, 'rowcount', 1) == 0:
            await db._conn.rollback()
            raise ValueError('Trạng thái nhân vật vừa thay đổi, hãy thử Luyện Thần lại.')
        await _log(db, user_id, 'luyen_than', f'Luyện Thần thành công, tiêu hao {energy_cost:,} Nội Năng.', exp_gain, actual_sense, 0)
        await db._conn.commit()
        status = await than_hon_status(db, user_id)
        return {'ok': True,'message': f'Luyện Thần thành công: +{exp_gain} EXP Thần Hồn, +{actual_sense} Thần Thức.','exp_gain': exp_gain,'than_thuc_gain': actual_sense,'status': status}


async def nang_cap_than_hon(db, user_id: int) -> dict:
    async with player_lock(int(user_id)):
        p, realm_order, unlock_order, unlocked = await _ensure_unlocked(db, user_id)
        if 'is_retreating' in p.keys() and int(p['is_retreating'] or 0):
            raise ValueError('Đang Bế Quan, không thể thao tác Thần Hồn/Thần Thức.')
        if not unlocked:
            raise ValueError(f'Cần đạt cảnh giới thứ {unlock_order} mới có thể ngưng luyện Thần Hồn.')
        cap = max(1, int(p['nguyen_than_cap'] or 1))
        cfg = await _config(db, cap)
        next_cfg = await _config(db, cap + 1)
        if not next_cfg or not cfg:
            raise ValueError('Thần Hồn đã đạt cảnh giới viên mãn hiện tại.')
        required_order = int(next_cfg['realm_order_yeu_cau'] or unlock_order) if 'realm_order_yeu_cau' in next_cfg.keys() else unlock_order
        if realm_order < required_order:
            rr=await db.def_fetchone('SELECT name FROM cultivation_realm WHERE realm_order=?',(required_order,))
            raise ValueError(f'Cần đạt {rr["name"] if rr else f"cảnh giới bậc {required_order}"} mới có thể nâng Thần Hồn lên cấp {cap+1}.')
        exp_need = max(1, int(cfg['exp_can'] or 0))
        cost = max(0, int(cfg['linh_thach_can'] or 0))
        if int(p['nguyen_than_exp'] or 0) < exp_need:
            raise ValueError(f'Cần {exp_need:,} EXP Thần Hồn để nâng cấp.')
        if int(p['linh_thach'] or 0) < cost:
            raise ValueError(f'Cần {cost:,} Linh Thạch để củng cố Thức Hải.')
        new_max = int(next_cfg['than_thuc_toi_da'] or p['than_thuc_toi_da'] or 100)
        now = int(time.time())
        cur=await db._conn.execute('''
            UPDATE nguoi_choi SET
              nguyen_than_cap=?, nguyen_than_exp=nguyen_than_exp-?, linh_thach=linh_thach-?,
              than_thuc_toi_da=?, than_thuc=?, last_than_thuc_regen=?
            WHERE user_id=? AND nguyen_than_cap=? AND nguyen_than_exp>=? AND linh_thach>=?
        ''', (cap + 1, exp_need, cost, new_max, new_max, now, int(user_id), cap, exp_need, cost))
        if getattr(cur,'rowcount',1)==0:
            await db._conn.rollback()
            raise ValueError('Tài nguyên vừa thay đổi, nâng cấp Thần Hồn không được thực hiện.')
        await _log(db, user_id, 'nang_cap', f'Thần Hồn đột phá đến {next_cfg["ten"]}.', -exp_need, new_max - int(p['than_thuc'] or 0), -cost)
        await db._conn.commit()
        if hasattr(db, 'dong_bo_linh_thach_inventory'):
            try:
                await db.dong_bo_linh_thach_inventory(int(user_id))
            except Exception:
                pass
        status = await than_hon_status(db, user_id)
        return {'ok': True,'message': f'Thần Hồn đã tiến vào {next_cfg["ten"]}. Thần Thức được hồi đầy.','status': status}


async def tham_do_than_thuc(db, user_id: int) -> dict:
    async with player_lock(int(user_id)):
        p, realm_order, unlock_order, unlocked = await _ensure_unlocked(db, user_id)
        if 'is_retreating' in p.keys() and int(p['is_retreating'] or 0):
            raise ValueError('Đang Bế Quan, không thể thao tác Thần Hồn/Thần Thức.')
        if not unlocked:
            raise ValueError(f'Cần đạt cảnh giới thứ {unlock_order} mới có thể dùng Thần Thức thăm dò.')
        p = await _regen(db, user_id, p)
        cost = max(1, int(await db.get_cau_hinh_float('than_thuc_tham_do_cost', 30)))
        if int(p['than_thuc'] or 0) < cost:
            raise ValueError(f'Không đủ Thần Thức. Cần {cost} điểm để thăm dò.')
        cap = max(1, int(p['nguyen_than_cap'] or 1))
        luck = int(p['khi_van'] or 0) if 'khi_van' in p.keys() else 0
        map_name, map_kind = await _map_context(db, p)
        roll = random.random() - min(0.08, luck / 2500.0) - min(0.05, cap / 250.0)
        # Map thay đổi trọng số: Dược -> cơ duyên; khoáng/sơn -> linh thạch; tháp/truyền thừa -> lĩnh ngộ; thành -> khí vận.
        if map_kind == 'duoc': roll -= 0.055
        elif map_kind == 'dao_van': roll -= 0.075
        elif map_kind == 'nhan_gian': roll -= 0.025
        elif map_kind == 'khoang': roll += 0.045
        msg=''; exp_gain=0; stone_gain=0; fate_gain=0; luck_gain=0; insight_gain=0
        if roll < 0.035:
            insight_gain = 1; exp_gain = 22 + cap * 4
            msg = f'Thần niệm tại {map_name or "khu vực hiện tại"} chạm vào một tia đạo vận cổ xưa.'
        elif roll < 0.11:
            luck_gain = random.randint(1, 2); exp_gain = 18 + cap * 3
            msg = f'Bạn bắt được một luồng thiên cơ mơ hồ quanh {map_name or "hư không"}.'
        elif roll < 0.24:
            fate_gain = random.randint(2, 5) + (1 if map_kind=='duoc' else 0); exp_gain = 16 + cap * 3
            msg = f'Thần Thức phát hiện dấu vết cơ duyên tại {map_name or "khu vực hiện tại"}.'
        elif roll < 0.53:
            exp_gain = random.randint(25, 42) + realm_order * 2 + cap * 3
            msg = 'Một đoạn tàn niệm giúp Thức Hải của bạn được tôi luyện.'
        else:
            stone_gain = random.randint(600, 1200) * max(1, realm_order) + cap * 350
            if map_kind=='khoang': stone_gain=int(stone_gain*1.35)
            exp_gain = random.randint(8, 16) + cap
            msg = f'Thần Thức tìm thấy linh khí kết tinh bị che giấu dưới {map_name or "địa mạch"}.'
        exp_gain = _scale_exp(exp_gain)
        cur=await db._conn.execute('''
            UPDATE nguoi_choi SET
              than_thuc=than_thuc-?, nguyen_than_exp=nguyen_than_exp+?,
              linh_thach=linh_thach+?, cultivation_fate=MIN(100,cultivation_fate+?),
              khi_van=khi_van+?, diem_linh_ngo=diem_linh_ngo+?,
              than_thuc_tham_do_lan=than_thuc_tham_do_lan+1
            WHERE user_id=? AND than_thuc>=?
        ''', (cost, exp_gain, stone_gain, fate_gain, luck_gain, insight_gain, int(user_id), cost))
        if getattr(cur,'rowcount',1)==0:
            await db._conn.rollback()
            raise ValueError('Thần Thức vừa thay đổi, không thể thăm dò lần này.')
        rewards=[]
        if stone_gain: rewards.append(f'+{stone_gain:,} Linh Thạch')
        if exp_gain: rewards.append(f'+{exp_gain} EXP Thần Hồn')
        if fate_gain: rewards.append(f'+{fate_gain} Cơ Duyên')
        if luck_gain: rewards.append(f'+{luck_gain} Khí Vận')
        if insight_gain: rewards.append(f'+{insight_gain} Điểm Lĩnh Ngộ')
        await _log(db, user_id, 'tham_do', msg + (' ' + ', '.join(rewards) if rewards else ''), exp_gain, -cost, stone_gain)
        await db._conn.commit()
        if stone_gain and hasattr(db, 'dong_bo_linh_thach_inventory'):
            try:
                await db.dong_bo_linh_thach_inventory(int(user_id))
            except Exception:
                pass
        return {'ok': True,'message': msg,'rewards': rewards,'map_name': map_name,'status': await than_hon_status(db, user_id)}

