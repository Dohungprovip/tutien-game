import json
import time

from src.core.player_locks import player_lock

MILESTONES = [
    {
        'id': 1, 'minute': 2, 'title': 'Khai Mạch',
        'desc': 'Thức tỉnh Linh Căn và Thể Chất.',
        'reward': {'linh_thach': 300},
    },
    {
        'id': 2, 'minute': 5, 'title': 'Dẫn Khí Nhập Thể',
        'desc': 'Tu luyện ít nhất 3 lần.',
        'reward': {'linh_thach': 500, 'co_duyen': 2},
    },
    {
        'id': 3, 'minute': 8, 'title': 'Sơ Chiến',
        'desc': 'Tiêu diệt 3 yêu thú trong Lịch Luyện.',
        'reward': {'linh_thach': 800},
    },
    {
        'id': 4, 'minute': 12, 'title': 'Ngự Pháp',
        'desc': 'Trang bị 1 kỹ năng và sử dụng kỹ năng ít nhất 3 lần.',
        'reward': {'diem_linh_ngo': 1},
    },
    {
        'id': 5, 'minute': 16, 'title': 'Nhập Thế',
        'desc': 'Vào Thành và mua ít nhất 1 vật phẩm.',
        'reward': {'linh_thach': 1000, 'co_duyen': 1},
    },
    {
        'id': 6, 'minute': 20, 'title': 'Đạo Tâm Sơ Thành',
        'desc': 'Tổng cộng tiêu diệt 5 yêu thú và sử dụng kỹ năng 5 lần.',
        'reward': {'linh_thach': 1500, 'diem_linh_ngo': 2, 'items': [{'id_vp': 111, 'so_luong': 2}]},
    },
]


def _loads(raw, default):
    try:
        value = json.loads(raw or '') if isinstance(raw, str) else raw
        return value if isinstance(value, type(default)) else default
    except Exception:
        return default


async def init_first_journey(db):
    additions={
        'hanh_trinh_khoi_dao_started_at':'INTEGER NOT NULL DEFAULT 0',
        'hanh_trinh_khoi_dao_claimed_json':"TEXT NOT NULL DEFAULT '[]'",
        'hanh_trinh_khoi_dao_updated_at':'INTEGER NOT NULL DEFAULT 0',
    }
    if hasattr(db,'ensure_nguoi_choi_columns'):
        await db.ensure_nguoi_choi_columns(additions)
    else:
        cols={r['name'] for r in await (await db._conn.execute('PRAGMA table_info(nguoi_choi)')).fetchall()}
        for name,definition in additions.items():
            if name not in cols:
                await db._conn.execute(f'ALTER TABLE nguoi_choi ADD COLUMN {name} {definition}')
    # Tương thích DB cũ: nếu bảng 1:1 legacy còn tồn tại thì gom vào nguoi_choi.
    exists=await (await db._conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='hanh_trinh_khoi_dao'")).fetchone()
    if exists:
        await db._conn.execute(
            "UPDATE nguoi_choi SET "
            "hanh_trinh_khoi_dao_started_at=COALESCE((SELECT h.started_at FROM hanh_trinh_khoi_dao h WHERE h.user_id=nguoi_choi.user_id),hanh_trinh_khoi_dao_started_at),"
            "hanh_trinh_khoi_dao_claimed_json=COALESCE((SELECT h.claimed_json FROM hanh_trinh_khoi_dao h WHERE h.user_id=nguoi_choi.user_id),hanh_trinh_khoi_dao_claimed_json),"
            "hanh_trinh_khoi_dao_updated_at=COALESCE((SELECT h.updated_at FROM hanh_trinh_khoi_dao h WHERE h.user_id=nguoi_choi.user_id),hanh_trinh_khoi_dao_updated_at) "
            "WHERE EXISTS(SELECT 1 FROM hanh_trinh_khoi_dao h WHERE h.user_id=nguoi_choi.user_id)"
        )
        await db._conn.execute('DROP TABLE hanh_trinh_khoi_dao')
    await db._conn.commit()


async def _ensure_state(db, user_id: int):
    p = await db.get_player(int(user_id))
    if not p:
        raise ValueError('Người chơi không tồn tại.')
    now = int(time.time())
    started = int(p['hanh_trinh_khoi_dao_started_at'] or 0)
    if started <= 0:
        created = int((p['created_at'] if 'created_at' in p.keys() else 0) or 0)
        started = created if created > 0 else now
        await db._conn.execute(
            'UPDATE nguoi_choi SET hanh_trinh_khoi_dao_started_at=?,hanh_trinh_khoi_dao_updated_at=? WHERE user_id=?',
            (started, now, int(user_id))
        )
        await db._conn.commit()
        p = await db.get_player(int(user_id))
    return {
        'user_id': int(user_id),
        'started_at': int(p['hanh_trinh_khoi_dao_started_at'] or started),
        'claimed_json': str(p['hanh_trinh_khoi_dao_claimed_json'] or '[]'),
        'updated_at': int(p['hanh_trinh_khoi_dao_updated_at'] or 0),
    }


async def _event_total(db, user_id: int, event: str) -> int:
    row = await (await db._conn.execute(
        'SELECT COALESCE(SUM(gia_tri),0) AS total FROM nhiem_vu_su_kien_nguoi_choi WHERE player_id=? AND su_kien=?',
        (int(user_id), str(event))
    )).fetchone()
    return max(0, int(row['total'] if row else 0))


async def _objective(db, user_id: int, milestone_id: int):
    p = await db.get_player(int(user_id))
    if milestone_id == 1:
        linh = 1 if p and int(p['linh_can_da_thuc_tinh'] or 0) else 0
        the = 1 if p and int(p['the_chat_da_thuc_tinh'] or 0) else 0
        return linh + the, 2, ['Linh Căn', 'Thể Chất']
    if milestone_id == 2:
        n = await _event_total(db, user_id, 'tu_luyen')
        return min(n, 3), 3, ['Tu luyện']
    if milestone_id == 3:
        n = await _event_total(db, user_id, 'diet_quai')
        return min(n, 3), 3, ['Diệt yêu thú']
    if milestone_id == 4:
        equip = 1 if await _event_total(db, user_id, 'trang_bi_ky_nang') > 0 else 0
        use = min(await _event_total(db, user_id, 'dung_ky_nang'), 3)
        return equip + use, 4, ['Trang bị kỹ năng', 'Dùng kỹ năng x3']
    if milestone_id == 5:
        city = 1 if await _event_total(db, user_id, 'vao_thanh') > 0 else 0
        buy = 1 if await _event_total(db, user_id, 'mua_vat_pham') > 0 else 0
        return city + buy, 2, ['Vào Thành', 'Mua vật phẩm']
    if milestone_id == 6:
        kill = min(await _event_total(db, user_id, 'diet_quai'), 5)
        use = min(await _event_total(db, user_id, 'dung_ky_nang'), 5)
        return kill + use, 10, ['Diệt yêu thú x5', 'Dùng kỹ năng x5']
    return 0, 1, []


def _reward_text(reward: dict):
    out = []
    if reward.get('linh_thach'): out.append(f"{int(reward['linh_thach']):,} Linh Thạch".replace(',', '.'))
    if reward.get('co_duyen'): out.append(f"{int(reward['co_duyen'])} Cơ Duyên")
    if reward.get('diem_linh_ngo'): out.append(f"{int(reward['diem_linh_ngo'])} Điểm Lĩnh Ngộ")
    for item in reward.get('items', []) or []:
        if int(item.get('id_vp', 0)) == 111:
            out.append(f"Hồi Máu Đan x{max(1, int(item.get('so_luong', 1)))}")
        else:
            out.append(f"Vật phẩm {item.get('id_vp')} x{max(1, int(item.get('so_luong', 1)))}")
    return ' · '.join(out)


async def first_journey_payload(db, user_id: int):
    state = await _ensure_state(db, user_id)
    claimed = {int(x) for x in _loads(state.get('claimed_json'), []) if str(x).isdigit()}
    now = int(time.time())
    elapsed = max(0, now - int(state.get('started_at') or now))
    rows = []
    previous_claimed = True
    for cfg in MILESTONES:
        mid = int(cfg['id'])
        progress, target, labels = await _objective(db, user_id, mid)
        time_need = int(cfg['minute']) * 60
        time_ok = elapsed >= time_need
        done = progress >= target
        is_claimed = mid in claimed
        can_claim = (not is_claimed) and previous_claimed and time_ok and done
        rows.append({
            **cfg,
            'progress': int(progress),
            'target': int(target),
            'objective_done': bool(done),
            'time_ok': bool(time_ok),
            'time_remaining': max(0, time_need - elapsed),
            'claimed': bool(is_claimed),
            'can_claim': bool(can_claim),
            'reward_text': _reward_text(cfg['reward']),
            'labels': labels,
        })
        previous_claimed = previous_claimed and is_claimed
    return {
        'started_at': int(state.get('started_at') or now),
        'elapsed_seconds': elapsed,
        'claimed_count': len(claimed),
        'total': len(MILESTONES),
        'completed': len(claimed) >= len(MILESTONES),
        'milestones': rows,
    }


async def _grant_reward(db, user_id: int, reward: dict):
    granted = []
    lt = max(0, int(reward.get('linh_thach', 0) or 0))
    fate = max(0, int(reward.get('co_duyen', 0) or 0))
    insight = max(0, int(reward.get('diem_linh_ngo', 0) or 0))
    if lt:
        await db._conn.execute('UPDATE nguoi_choi SET linh_thach=linh_thach+? WHERE user_id=?', (lt, int(user_id)))
        granted.append(f'{lt} Linh Thạch')
    if fate:
        await db._conn.execute('UPDATE nguoi_choi SET cultivation_fate=MIN(100,cultivation_fate+?) WHERE user_id=?', (fate, int(user_id)))
        granted.append(f'{fate} Cơ Duyên')
    if insight:
        await db._conn.execute('UPDATE nguoi_choi SET diem_linh_ngo=diem_linh_ngo+? WHERE user_id=?', (insight, int(user_id)))
        granted.append(f'{insight} Điểm Lĩnh Ngộ')
    for item in reward.get('items', []) or []:
        iid = int(item.get('id_vp', 0) or 0)
        qty = max(1, int(item.get('so_luong', 1) or 1))
        if not iid:
            continue
        dn = await db.get_dinh_nghia_vat_pham(iid)
        if not dn:
            continue
        await db.them_vat_pham(int(user_id), iid, qty, commit=False)
        granted.append(f"{dn['ten']} x{qty}")
    if hasattr(db, 'dong_bo_linh_thach_inventory'):
        await db.dong_bo_linh_thach_inventory(int(user_id), commit=False)
    return granted


async def _claim_first_journey_unlocked(db, user_id: int, milestone_id: int):
    milestone_id = int(milestone_id)
    cfg = next((x for x in MILESTONES if int(x['id']) == milestone_id), None)
    if not cfg:
        raise ValueError('Mốc Khởi Đạo không tồn tại.')
    state = await _ensure_state(db, user_id)
    claimed = {int(x) for x in _loads(state.get('claimed_json'), []) if str(x).isdigit()}
    if milestone_id in claimed:
        raise ValueError('Mốc này đã nhận thưởng.')
    if any(i not in claimed for i in range(1, milestone_id)):
        raise ValueError('Hãy nhận các mốc Khởi Đạo trước đó trước.')
    payload = await first_journey_payload(db, user_id)
    row = next((x for x in payload['milestones'] if int(x['id']) == milestone_id), None)
    if not row or not row['time_ok']:
        raise ValueError('Chưa đủ thời gian Khởi Đạo của mốc này.')
    if not row['objective_done']:
        raise ValueError('Bạn chưa hoàn thành mục tiêu của mốc này.')
    try:
        granted = await _grant_reward(db, user_id, cfg['reward'])
        claimed.add(milestone_id)
        await db._conn.execute(
            'UPDATE nguoi_choi SET hanh_trinh_khoi_dao_claimed_json=?,hanh_trinh_khoi_dao_updated_at=? WHERE user_id=?',
            (json.dumps(sorted(claimed), separators=(',', ':')), int(time.time()), int(user_id))
        )
        await db._conn.commit()
    except Exception:
        await db._conn.rollback()
        raise
    return {
        'ok': True,
        'message': f"Đã nhận thưởng mốc {cfg['title']}.",
        'reward': granted,
        'payload': await first_journey_payload(db, user_id),
    }


async def claim_first_journey(db, user_id: int, milestone_id: int):
    async with player_lock(int(user_id)):
        return await _claim_first_journey_unlocked(db, user_id, milestone_id)
