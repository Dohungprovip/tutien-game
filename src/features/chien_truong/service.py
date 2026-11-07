"""V104 · Chiến Trường.

Gồm 4 phần độc lập với luật chiến đấu (luật đánh nằm ở src/api/app.py vì dùng chung
engine kỹ năng/hiệu ứng với Lịch Luyện cũ):

1. Truyền Tống: di chuyển giữa các bản đồ cần thời gian, lưu DB để refresh không mất.
2. Quái chung theo bản đồ: tối đa 20 ô, hồi sinh 60 giây/ô, tỉ lệ loại quái giữ nguyên
   nhưng cùng lúc chỉ có 1 Thủ Lĩnh. HP quái là HP chung của cả map, không reset khi
   người chơi chết; chỉ hồi 10% HP/giây sau 60 giây không nhận sát thương.
3. Tổ Đội: tối đa 3 người, thứ tự Đội Trưởng -> Thành viên 1 -> Thành viên 2.
4. Hiện diện thời gian thực: vị trí người chơi giữ trong RAM, đồng bộ qua WebSocket.
"""
from __future__ import annotations

import asyncio
import logging
import math
import random
import time

LOGGER = logging.getLogger("tutien.chien_truong")

MAP_W = 1600
MAP_H = 1000
SPAWN = (MAP_W / 2, MAP_H / 2)
SAFE_RADIUS = 170          # vùng xuất hiện an toàn, quái không sinh trong bán kính này
MONSTER_GAP = 95           # khoảng cách tối thiểu giữa 2 quái khi sinh
MAP_MARGIN = 70

MAX_QUAI = 20
RESPAWN_SECONDS = 60
REGEN_DELAY = 60           # sau 60 giây không nhận sát thương mới bắt đầu hồi
REGEN_RATE = 0.10          # 10% HP tối đa mỗi giây

PARTY_MAX = 3
INVITE_TTL = 120

MOVE_SPEED = 240.0         # đơn vị bản đồ / giây
ATTACK_RANGE = 170.0       # tầm tiếp cận để khai chiến với quái / khiêu chiến người chơi
TURN_SECONDS = 30          # thời gian mỗi lượt người chơi trong trận Chiến Trường
AFK_LIMIT = 3              # quá giờ liên tiếp N lần thì bị đưa khỏi trận

# V105 · quái đi lang thang + tự kéo vào trận
WANDER_RADIUS = 130.0      # quái chỉ đi quanh vị trí gốc trong bán kính này
WANDER_SPEED = 55.0        # đơn vị/giây (Thủ Lĩnh chậm hơn 20%)
AGGRO_RADIUS = 70.0        # người chơi bước vào bán kính này sẽ bị kéo vào trận
AGGRO_GRACE_JOIN = 3.0     # giây miễn kéo trận sau khi vào map
AGGRO_GRACE_AFTER = 5.0    # sau khi trận kết thúc
AGGRO_GRACE_FLEE = 10.0    # sau khi chạy trốn / bị đưa khỏi trận

TELEPORT_DEFAULTS = {
    'truyen_tong_giay_cung_khu_vuc': 3,
    'truyen_tong_giay_cung_the_gioi': 5,
    'truyen_tong_giay_khac_the_gioi': 8,
}


# ============================================================
# Schema
# ============================================================
async def init_chien_truong(db):
    c = db._conn
    await c.executescript("""
    CREATE TABLE IF NOT EXISTS truyen_tong(
      user_id INTEGER PRIMARY KEY,
      tu_ban_do_id INTEGER,
      den_ban_do_id INTEGER NOT NULL,
      bat_dau INTEGER NOT NULL,
      den_luc INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS chien_truong_quai(
      ban_do_id INTEGER NOT NULL,
      slot_no INTEGER NOT NULL,
      quai_id INTEGER NOT NULL DEFAULT 0,
      hp INTEGER NOT NULL DEFAULT 0,
      hp_max INTEGER NOT NULL DEFAULT 0,
      hp_at INTEGER NOT NULL DEFAULT 0,
      last_hit_at INTEGER NOT NULL DEFAULT 0,
      x REAL NOT NULL DEFAULT 0,
      y REAL NOT NULL DEFAULT 0,
      respawn_at INTEGER NOT NULL DEFAULT 0,
      tran_id INTEGER,
      updated_at INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY(ban_do_id, slot_no)
    );
    CREATE TABLE IF NOT EXISTS chien_truong_tran(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      ban_do_id INTEGER NOT NULL,
      slot_no INTEGER NOT NULL,
      quai_id INTEGER NOT NULL,
      quai_ten TEXT NOT NULL DEFAULT '',
      doi_truong_id INTEGER NOT NULL,
      members_json TEXT NOT NULL DEFAULT '[]',
      order_json TEXT NOT NULL DEFAULT '[]',
      turn_idx INTEGER NOT NULL DEFAULT 0,
      round_no INTEGER NOT NULL DEFAULT 1,
      turn_deadline INTEGER NOT NULL DEFAULT 0,
      trang_thai TEXT NOT NULL DEFAULT 'active',
      created_at INTEGER NOT NULL DEFAULT 0,
      updated_at INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX IF NOT EXISTS idx_chien_truong_tran_active ON chien_truong_tran(trang_thai, turn_deadline);
    CREATE TABLE IF NOT EXISTS to_doi(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      doi_truong_id INTEGER NOT NULL,
      created_at INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS to_doi_thanh_vien(
      user_id INTEGER PRIMARY KEY,
      to_doi_id INTEGER NOT NULL,
      thu_tu INTEGER NOT NULL DEFAULT 0,
      joined_at INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX IF NOT EXISTS idx_to_doi_thanh_vien_doi ON to_doi_thanh_vien(to_doi_id, thu_tu);
    CREATE TABLE IF NOT EXISTS to_doi_loi_moi(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      to_doi_id INTEGER NOT NULL,
      tu_user_id INTEGER NOT NULL,
      den_user_id INTEGER NOT NULL,
      created_at INTEGER NOT NULL,
      UNIQUE(to_doi_id, den_user_id)
    );
    """)
    cols = {r['name'] for r in await (await c.execute("PRAGMA table_info(chien_dau_state)")).fetchall()}
    if 'ct_tran_id' not in cols:
        await c.execute("ALTER TABLE chien_dau_state ADD COLUMN ct_tran_id INTEGER")
    for key, value in TELEPORT_DEFAULTS.items():
        await c.execute("INSERT OR IGNORE INTO cau_hinh(key,value) VALUES(?,?)", (key, str(value)))
    await c.execute("INSERT OR IGNORE INTO cau_hinh(key,value) VALUES('chien_truong_giay_moi_luot',?)", (str(TURN_SECONDS),))
    # Server khởi động lại: trận Chiến Trường cũ không còn ai điều phối -> đóng, thả quái.
    stale = await (await c.execute("SELECT id FROM chien_truong_tran WHERE trang_thai='active'")).fetchall()
    if stale:
        ids = [int(r['id']) for r in stale]
        marks = ','.join('?' * len(ids))
        await c.execute(f"UPDATE chien_truong_tran SET trang_thai='ended',updated_at=? WHERE id IN ({marks})", [int(time.time())] + ids)
        await c.execute(f"UPDATE chien_truong_quai SET tran_id=NULL WHERE tran_id IN ({marks})", ids)
        await c.execute(f"DELETE FROM chien_dau_state WHERE ct_tran_id IN ({marks})", ids)
    await c.execute("DELETE FROM to_doi_loi_moi WHERE created_at<?", (int(time.time()) - INVITE_TTL,))
    await c.commit()


# ============================================================
# Truyền Tống
# ============================================================
async def _teleport_seconds(db, from_map, to_map) -> int:
    async def cfg(key):
        return max(1, int(await db.get_cau_hinh_float(key, TELEPORT_DEFAULTS[key])))
    if not from_map:
        return await cfg('truyen_tong_giay_cung_the_gioi')
    if int(from_map['the_gioi_id']) != int(to_map['the_gioi_id']):
        return await cfg('truyen_tong_giay_khac_the_gioi')
    same_region = from_map['khu_vuc_id'] is not None and from_map['khu_vuc_id'] == to_map['khu_vuc_id']
    both_root = from_map['khu_vuc_id'] is None and to_map['khu_vuc_id'] is None
    if same_region or both_root:
        return await cfg('truyen_tong_giay_cung_khu_vuc')
    return await cfg('truyen_tong_giay_cung_the_gioi')


async def teleport_status(db, user_id: int) -> dict | None:
    r = await (await db._conn.execute(
        "SELECT t.*,b.ten den_ten,b.loai_map den_loai_map FROM truyen_tong t LEFT JOIN ban_do b ON b.id=t.den_ban_do_id WHERE t.user_id=?",
        (int(user_id),),
    )).fetchone()
    if not r:
        return None
    now = int(time.time())
    return {
        'den_ban_do_id': int(r['den_ban_do_id']),
        'den_ten': r['den_ten'] or 'Bản đồ',
        'den_loai_map': int(r['den_loai_map'] or 0),
        'bat_dau': int(r['bat_dau']),
        'den_luc': int(r['den_luc']),
        'tong_giay': max(1, int(r['den_luc']) - int(r['bat_dau'])),
        'con_lai': max(0, int(r['den_luc']) - now),
        'server_time': now,
    }


async def start_teleport(db, user_id: int, ban_do_id: int) -> dict:
    if await teleport_status(db, user_id):
        raise ValueError('Đang truyền tống, hãy chờ hoàn tất hoặc hủy trước.')
    p = await db.get_player(int(user_id))
    m = await db.get_ban_do(int(ban_do_id))
    if not p or not m:
        raise ValueError('Bản đồ không tồn tại hoặc đang đóng.')
    realm = int(p['cultivation_realm_id'] or 1)
    lo = int(m['canh_gioi_thap_nhat'])
    hi = int(m['canh_gioi_cao_nhat']) if m['canh_gioi_cao_nhat'] is not None else None
    if realm < lo:
        raise ValueError(f'Cần ít nhất cảnh giới {lo} để vào bản đồ này.')
    if hi is not None and realm > hi:
        raise ValueError(f'Bản đồ chỉ dành cho cảnh giới {lo} đến {hi}.')
    cur_id = int(p['ban_do_hien_tai_id'] or 0)
    if cur_id == int(ban_do_id):
        raise ValueError('Bạn đang ở bản đồ này.')
    cur = await db.get_ban_do(cur_id) if cur_id else None
    secs = await _teleport_seconds(db, cur, m)
    now = int(time.time())
    await db._conn.execute(
        "INSERT OR REPLACE INTO truyen_tong(user_id,tu_ban_do_id,den_ban_do_id,bat_dau,den_luc) VALUES(?,?,?,?,?)",
        (int(user_id), cur_id or None, int(ban_do_id), now, now + secs),
    )
    await db._conn.commit()
    return await teleport_status(db, user_id)


async def finish_teleport(db, user_id: int) -> tuple[bool, str, dict | None]:
    st = await teleport_status(db, user_id)
    if not st:
        raise ValueError('Không có chuyến truyền tống nào.')
    if st['con_lai'] > 0:
        raise ValueError(f'Trận pháp truyền tống còn {st["con_lai"]} giây.')
    await db._conn.execute("DELETE FROM truyen_tong WHERE user_id=?", (int(user_id),))
    await db._conn.commit()
    ok, msg = await db.di_chuyen_ban_do(int(user_id), st['den_ban_do_id'])
    return ok, msg, st


async def cancel_teleport(db, user_id: int) -> bool:
    cur = await db._conn.execute("DELETE FROM truyen_tong WHERE user_id=?", (int(user_id),))
    await db._conn.commit()
    return int(cur.rowcount or 0) > 0


# ============================================================
# Quái chung trên Chiến Trường
# ============================================================
MAX_TINH_ANH = 4   # tối đa Tinh Anh cùng lúc trên 1 map
MAX_THONG_LINH = 1  # tối đa Thủ Lĩnh cùng lúc trên 1 map


def roll_quai(qs, allow_boss: bool = True, allow_elite: bool = True):
    """Giữ đúng tỉ lệ Lịch Luyện cũ: 5% Thủ Lĩnh, 10% Tinh Anh, còn lại quái thường.

    Khi map đã đủ Thủ Lĩnh, phần 5% Thủ Lĩnh rơi về quái thường để tỉ lệ Tinh Anh không đổi.
    Khi map đã đủ Tinh Anh, phần Tinh Anh cũng rơi về quái thường.
    """
    normal = [q for q in qs if int(q['type'] or 0) not in (1, 2)]
    elite = [q for q in qs if int(q['type'] or 0) == 1]
    boss = [q for q in qs if int(q['type'] or 0) == 2]
    base = normal or (elite if allow_elite else []) or (boss if allow_boss else [])
    r = random.random()
    if boss and r < 0.05:
        if allow_boss:
            return random.choice(boss)
        return random.choice(base) if base else None
    if elite and allow_elite and r < 0.15:
        return random.choice(elite)
    return random.choice(base) if base else None


def _dist(a, b) -> float:
    return math.hypot(float(a[0]) - float(b[0]), float(a[1]) - float(b[1]))


def _random_pos(taken: list[tuple[float, float]]) -> tuple[float, float]:
    best, best_d = None, -1.0
    for _ in range(50):
        x = random.uniform(MAP_MARGIN, MAP_W - MAP_MARGIN)
        y = random.uniform(MAP_MARGIN + 30, MAP_H - MAP_MARGIN)
        if _dist((x, y), SPAWN) < SAFE_RADIUS:
            continue
        d = min((_dist((x, y), p) for p in taken), default=9999.0)
        if d >= MONSTER_GAP:
            return round(x, 1), round(y, 1)
        if d > best_d:
            best, best_d = (round(x, 1), round(y, 1)), d
    return best or (round(random.uniform(MAP_MARGIN, MAP_W - MAP_MARGIN), 1), round(random.uniform(MAP_MARGIN, SPAWN[1] - SAFE_RADIUS), 1))


def effective_hp(row, now: float | None = None) -> int:
    """HP hiện tại có tính hồi phục: 10% HP tối đa/giây sau 60 giây không bị đánh."""
    now = time.time() if now is None else now
    hp = max(0, int(row['hp'] or 0))
    mx = max(1, int(row['hp_max'] or 1))
    if hp >= mx:
        return mx
    if hp <= 0:
        return 0
    start = max(int(row['hp_at'] or 0), int(row['last_hit_at'] or 0) + REGEN_DELAY)
    secs = int(now - start)
    if secs <= 0:
        return hp
    per = max(1, int(math.ceil(mx * REGEN_RATE)))
    return min(mx, hp + secs * per)


async def _field_rows(db, ban_do_id: int):
    return await (await db._conn.execute(
        """SELECT f.*,t.trang_thai tran_tt FROM chien_truong_quai f
           LEFT JOIN chien_truong_tran t ON t.id=f.tran_id
           WHERE f.ban_do_id=? ORDER BY f.slot_no""",
        (int(ban_do_id),),
    )).fetchall()


def _monster_entry(r: dict, q, now: float) -> dict:
    respawn_at = int(r['respawn_at'] or 0)
    alive = respawn_at == 0 and q is not None and int(r['quai_id'] or 0) > 0
    out = {
        'slot': int(r['slot_no']), 'alive': alive, 'x': float(r['x']), 'y': float(r['y']),
        'respawn_at': respawn_at, 'respawn_left': max(0, respawn_at - int(now)) if respawn_at else 0,
    }
    if not alive:
        return out
    out.update({
        'id': int(q['id']), 'ten': q['ten'], 'type': int(q['type'] or 0),
        'canh_gioi': int(q['canh_gioi'] or 1), 'tang': int(q['tang'] or 1),
        'hp': effective_hp(r, now), 'hp_max': int(r['hp_max']),
        'atk': int(q['atk'] or 0), 'def': int(q['def'] or 0), 'toc_do': int(q['toc_do'] or 0),
        'noi_nang': int(q['noi_nang'] or 0) if 'noi_nang' in q.keys() else 0,
        'busy': r['tran_id'] is not None, 'tran_id': int(r['tran_id']) if r['tran_id'] is not None else None,
        'last_hit_at': int(r['last_hit_at'] or 0),
    })
    return out


async def field_monsters(db, ban_do_id: int) -> list[dict]:
    """Đảm bảo bản đồ có đủ 20 ô quái, xử lý hồi sinh từng ô và trả trạng thái hiện tại."""
    mid = int(ban_do_id)
    qs = list(await db.get_quai_ban_do(mid))
    if not qs:
        return []
    qmap = {int(q['id']): q for q in qs}
    now = time.time()
    inow = int(now)
    by_slot = {int(r['slot_no']): dict(r) for r in await _field_rows(db, mid)}
    changed = False
    for r in by_slot.values():
        if r['tran_id'] is not None and r.get('tran_tt') != 'active':
            r['tran_id'] = None
            await db._conn.execute("UPDATE chien_truong_quai SET tran_id=NULL WHERE ban_do_id=? AND slot_no=?", (mid, int(r['slot_no'])))
            changed = True

    def is_boss_alive(r):
        q = qmap.get(int(r['quai_id'] or 0))
        return q is not None and int(r['respawn_at'] or 0) == 0 and int(q['type'] or 0) == 2

    def is_elite_alive(r):
        q = qmap.get(int(r['quai_id'] or 0))
        return q is not None and int(r['respawn_at'] or 0) == 0 and int(q['type'] or 0) == 1

    # Dữ liệu cũ có thể vượt giới hạn: ô dư không đang giao chiến được đưa về hồi sinh ngay để roll lại.
    for check, limit in ((is_elite_alive, MAX_TINH_ANH), (is_boss_alive, MAX_THONG_LINH)):
        alive_slots = [sl for sl, r in sorted(by_slot.items()) if check(r)]
        for sl in alive_slots[limit:]:
            r = by_slot[sl]
            if r['tran_id'] is not None:
                continue
            r['respawn_at'] = inow
            await db._conn.execute("UPDATE chien_truong_quai SET respawn_at=? WHERE ban_do_id=? AND slot_no=?", (inow, mid, sl))
            changed = True
    boss_count = sum(1 for r in by_slot.values() if is_boss_alive(r))
    elite_count = sum(1 for r in by_slot.values() if is_elite_alive(r))
    taken = [(float(r['x']), float(r['y'])) for r in by_slot.values() if int(r['respawn_at'] or 0) == 0]
    for slot in range(1, MAX_QUAI + 1):
        r = by_slot.get(slot)
        need = (
            r is None
            or (int(r['respawn_at'] or 0) > 0 and int(r['respawn_at']) <= inow)
            or (int(r['respawn_at'] or 0) == 0 and int(r['quai_id'] or 0) not in qmap and r['tran_id'] is None)
        )
        if not need:
            continue
        q = roll_quai(qs, allow_boss=boss_count < MAX_THONG_LINH, allow_elite=elite_count < MAX_TINH_ANH)
        if q is None:
            await db._conn.execute(
                """INSERT OR REPLACE INTO chien_truong_quai(ban_do_id,slot_no,quai_id,hp,hp_max,hp_at,last_hit_at,x,y,respawn_at,tran_id,updated_at)
                   VALUES(?,?,0,0,0,?,0,?,?,?,NULL,?)""",
                (mid, slot, inow, float(r['x']) if r else 0.0, float(r['y']) if r else 0.0, inow + RESPAWN_SECONDS, inow),
            )
            by_slot[slot] = dict(await (await db._conn.execute("SELECT * FROM chien_truong_quai WHERE ban_do_id=? AND slot_no=?", (mid, slot))).fetchone())
            changed = True
            continue
        if int(q['type'] or 0) == 2:
            boss_count += 1
        elif int(q['type'] or 0) == 1:
            elite_count += 1
        x, y = _random_pos(taken)
        taken.append((x, y))
        hp = max(1, int(q['hp'] or 1))
        await db._conn.execute(
            """INSERT OR REPLACE INTO chien_truong_quai(ban_do_id,slot_no,quai_id,hp,hp_max,hp_at,last_hit_at,x,y,respawn_at,tran_id,updated_at)
               VALUES(?,?,?,?,?,?,0,?,?,0,NULL,?)""",
            (mid, slot, int(q['id']), hp, hp, inow, x, y, inow),
        )
        by_slot[slot] = {'ban_do_id': mid, 'slot_no': slot, 'quai_id': int(q['id']), 'hp': hp, 'hp_max': hp, 'hp_at': inow,
                         'last_hit_at': 0, 'x': x, 'y': y, 'respawn_at': 0, 'tran_id': None, 'updated_at': inow}
        changed = True
    if changed:
        await db._conn.commit()
    return [_monster_entry(by_slot[s], qmap.get(int(by_slot[s]['quai_id'] or 0)), now) for s in sorted(by_slot) if s <= MAX_QUAI]


async def field_get(db, ban_do_id: int, slot_no: int) -> dict | None:
    r = await (await db._conn.execute(
        "SELECT * FROM chien_truong_quai WHERE ban_do_id=? AND slot_no=?", (int(ban_do_id), int(slot_no))
    )).fetchone()
    if not r:
        return None
    d = dict(r)
    d['hp_now'] = effective_hp(d)
    return d


async def field_set_hp(db, ban_do_id: int, slot_no: int, hp: int, hit: bool) -> None:
    now = int(time.time())
    if hit:
        await db._conn.execute(
            "UPDATE chien_truong_quai SET hp=?,hp_at=?,last_hit_at=?,updated_at=? WHERE ban_do_id=? AND slot_no=?",
            (max(0, int(hp)), now, now, now, int(ban_do_id), int(slot_no)),
        )
    else:
        await db._conn.execute(
            "UPDATE chien_truong_quai SET hp=?,hp_at=?,updated_at=? WHERE ban_do_id=? AND slot_no=?",
            (max(0, int(hp)), now, now, int(ban_do_id), int(slot_no)),
        )
    await db._conn.commit()


async def field_engage(db, ban_do_id: int, slot_no: int, tran_id: int) -> bool:
    cur = await db._conn.execute(
        "UPDATE chien_truong_quai SET tran_id=?,updated_at=? WHERE ban_do_id=? AND slot_no=? AND tran_id IS NULL AND respawn_at=0",
        (int(tran_id), int(time.time()), int(ban_do_id), int(slot_no)),
    )
    await db._conn.commit()
    return int(cur.rowcount or 0) > 0


async def field_release(db, ban_do_id: int, slot_no: int, tran_id: int) -> None:
    await db._conn.execute(
        "UPDATE chien_truong_quai SET tran_id=NULL,updated_at=? WHERE ban_do_id=? AND slot_no=? AND tran_id=?",
        (int(time.time()), int(ban_do_id), int(slot_no), int(tran_id)),
    )
    await db._conn.commit()


async def field_mark_dead(db, ban_do_id: int, slot_no: int) -> int:
    now = int(time.time())
    until = now + RESPAWN_SECONDS
    await db._conn.execute(
        "UPDATE chien_truong_quai SET hp=0,hp_at=?,respawn_at=?,tran_id=NULL,updated_at=? WHERE ban_do_id=? AND slot_no=?",
        (now, until, now, int(ban_do_id), int(slot_no)),
    )
    await db._conn.commit()
    return until


# ============================================================
# Tổ Đội
# ============================================================
async def party_by_id(db, party_id: int) -> dict | None:
    d = await (await db._conn.execute("SELECT * FROM to_doi WHERE id=?", (int(party_id),))).fetchone()
    if not d:
        return None
    rows = await (await db._conn.execute(
        """SELECT tv.user_id,tv.thu_tu,n.ten,COALESCE(n.gioi_tinh,0) gioi_tinh,n.ban_do_hien_tai_id,b.ten ban_do_ten
           FROM to_doi_thanh_vien tv JOIN nguoi_choi n ON n.user_id=tv.user_id
           LEFT JOIN ban_do b ON b.id=n.ban_do_hien_tai_id
           WHERE tv.to_doi_id=? ORDER BY tv.thu_tu,tv.joined_at""",
        (int(party_id),),
    )).fetchall()
    leader = int(d['doi_truong_id'])
    return {
        'id': int(d['id']), 'leader_id': leader,
        'members': [{
            'user_id': int(r['user_id']), 'ten': r['ten'], 'thu_tu': int(r['thu_tu']),
            'is_leader': int(r['user_id']) == leader, 'gioi_tinh': int(r['gioi_tinh'] or 0),
            'ban_do_id': int(r['ban_do_hien_tai_id'] or 0), 'ban_do_ten': r['ban_do_ten'] or '',
        } for r in rows],
    }


async def party_of(db, user_id: int) -> dict | None:
    r = await (await db._conn.execute("SELECT to_doi_id FROM to_doi_thanh_vien WHERE user_id=?", (int(user_id),))).fetchone()
    return await party_by_id(db, int(r['to_doi_id'])) if r else None


async def party_invites_for(db, user_id: int) -> list[dict]:
    rows = await (await db._conn.execute(
        """SELECT i.id,i.to_doi_id,i.tu_user_id,i.created_at,n.ten tu_ten,
                  (SELECT COUNT(*) FROM to_doi_thanh_vien tv WHERE tv.to_doi_id=i.to_doi_id) so_nguoi
           FROM to_doi_loi_moi i JOIN nguoi_choi n ON n.user_id=i.tu_user_id
           WHERE i.den_user_id=? AND i.created_at>=? ORDER BY i.created_at DESC""",
        (int(user_id), int(time.time()) - INVITE_TTL),
    )).fetchall()
    return [{'id': int(r['id']), 'to_doi_id': int(r['to_doi_id']), 'tu_user_id': int(r['tu_user_id']), 'tu_ten': r['tu_ten'],
             'so_nguoi': int(r['so_nguoi'] or 0), 'het_han': int(r['created_at']) + INVITE_TTL} for r in rows]


async def _party_renumber(db, party_id: int) -> None:
    d = await (await db._conn.execute("SELECT doi_truong_id FROM to_doi WHERE id=?", (int(party_id),))).fetchone()
    if not d:
        return
    rows = await (await db._conn.execute(
        "SELECT user_id FROM to_doi_thanh_vien WHERE to_doi_id=? ORDER BY thu_tu,joined_at", (int(party_id),)
    )).fetchall()
    ids = [int(r['user_id']) for r in rows]
    leader = int(d['doi_truong_id'])
    if leader in ids:
        ids.remove(leader)
        ids.insert(0, leader)
    for i, uid in enumerate(ids):
        await db._conn.execute("UPDATE to_doi_thanh_vien SET thu_tu=? WHERE user_id=?", (i, uid))


async def party_invite(db, from_uid: int, to_uid: int) -> dict:
    from_uid, to_uid = int(from_uid), int(to_uid)
    if from_uid == to_uid:
        raise ValueError('Không thể tự mời chính mình.')
    target = await db.get_player(to_uid)
    if not target:
        raise ValueError('Không tìm thấy đạo hữu.')
    if await party_of(db, to_uid):
        raise ValueError(f'{target["ten"]} đã ở trong một Tổ Đội khác.')
    party = await party_of(db, from_uid)
    now = int(time.time())
    if party:
        if party['leader_id'] != from_uid:
            raise ValueError('Chỉ Đội Trưởng mới có thể mời thành viên.')
        if len(party['members']) >= PARTY_MAX:
            raise ValueError(f'Tổ Đội đã đủ {PARTY_MAX} người.')
        pid = party['id']
    else:
        cur = await db._conn.execute("INSERT INTO to_doi(doi_truong_id,created_at) VALUES(?,?)", (from_uid, now))
        pid = int(cur.lastrowid)
        await db._conn.execute("INSERT INTO to_doi_thanh_vien(user_id,to_doi_id,thu_tu,joined_at) VALUES(?,?,0,?)", (from_uid, pid, now))
    await db._conn.execute("DELETE FROM to_doi_loi_moi WHERE created_at<?", (now - INVITE_TTL,))
    await db._conn.execute(
        "INSERT OR REPLACE INTO to_doi_loi_moi(to_doi_id,tu_user_id,den_user_id,created_at) VALUES(?,?,?,?)",
        (pid, from_uid, to_uid, now),
    )
    await db._conn.commit()
    return await party_by_id(db, pid)


async def party_accept(db, user_id: int, invite_id: int) -> dict:
    uid = int(user_id)
    inv = await (await db._conn.execute(
        "SELECT * FROM to_doi_loi_moi WHERE id=? AND den_user_id=?", (int(invite_id), uid)
    )).fetchone()
    if not inv or int(inv['created_at']) < int(time.time()) - INVITE_TTL:
        raise ValueError('Lời mời đã hết hạn.')
    if await party_of(db, uid):
        raise ValueError('Bạn đã ở trong một Tổ Đội. Hãy rời đội trước.')
    party = await party_by_id(db, int(inv['to_doi_id']))
    if not party:
        await db._conn.execute("DELETE FROM to_doi_loi_moi WHERE id=?", (int(invite_id),))
        await db._conn.commit()
        raise ValueError('Tổ Đội không còn tồn tại.')
    if len(party['members']) >= PARTY_MAX:
        raise ValueError(f'Tổ Đội đã đủ {PARTY_MAX} người.')
    nxt = max((m['thu_tu'] for m in party['members']), default=0) + 1
    await db._conn.execute(
        "INSERT INTO to_doi_thanh_vien(user_id,to_doi_id,thu_tu,joined_at) VALUES(?,?,?,?)",
        (uid, party['id'], nxt, int(time.time())),
    )
    await db._conn.execute("DELETE FROM to_doi_loi_moi WHERE den_user_id=?", (uid,))
    await _party_renumber(db, party['id'])
    await db._conn.commit()
    return await party_by_id(db, party['id'])


async def party_decline(db, user_id: int, invite_id: int) -> int | None:
    inv = await (await db._conn.execute(
        "SELECT * FROM to_doi_loi_moi WHERE id=? AND den_user_id=?", (int(invite_id), int(user_id))
    )).fetchone()
    if not inv:
        return None
    await db._conn.execute("DELETE FROM to_doi_loi_moi WHERE id=?", (int(invite_id),))
    await db._conn.commit()
    return int(inv['tu_user_id'])


async def _party_remove(db, party: dict, uid: int) -> list[int]:
    """Gỡ một thành viên; tự chuyển Đội Trưởng hoặc giải tán khi còn 1 người. Trả về user cần báo."""
    notify = [m['user_id'] for m in party['members']]
    await db._conn.execute("DELETE FROM to_doi_thanh_vien WHERE user_id=?", (uid,))
    remain = [m for m in party['members'] if m['user_id'] != uid]
    if len(remain) <= 1:
        await db._conn.execute("DELETE FROM to_doi_thanh_vien WHERE to_doi_id=?", (party['id'],))
        await db._conn.execute("DELETE FROM to_doi_loi_moi WHERE to_doi_id=?", (party['id'],))
        await db._conn.execute("DELETE FROM to_doi WHERE id=?", (party['id'],))
    else:
        if party['leader_id'] == uid:
            await db._conn.execute("UPDATE to_doi SET doi_truong_id=? WHERE id=?", (remain[0]['user_id'], party['id']))
        await _party_renumber(db, party['id'])
    await db._conn.commit()
    return notify


async def party_leave(db, user_id: int) -> list[int]:
    party = await party_of(db, user_id)
    if not party:
        raise ValueError('Bạn chưa ở trong Tổ Đội nào.')
    return await _party_remove(db, party, int(user_id))


async def party_kick(db, leader_id: int, target_id: int) -> list[int]:
    party = await party_of(db, leader_id)
    if not party or party['leader_id'] != int(leader_id):
        raise ValueError('Chỉ Đội Trưởng mới có thể mời thành viên rời đội.')
    if int(target_id) == int(leader_id) or not any(m['user_id'] == int(target_id) for m in party['members']):
        raise ValueError('Thành viên không hợp lệ.')
    return await _party_remove(db, party, int(target_id))


# ============================================================
# Hiện diện thời gian thực (RAM)
# ============================================================
class BattlefieldPresence:
    """Vị trí người chơi trên từng Chiến Trường. Chỉ giữ trong RAM; server là nguồn chuẩn."""

    def __init__(self) -> None:
        self.maps: dict[int, dict[int, dict]] = {}
        self.where: dict[int, int] = {}
        self.dirty: set[int] = set()

    def join(self, uid: int, map_id: int, info: dict) -> dict:
        uid, map_id = int(uid), int(map_id)
        if self.where.get(uid) not in (None, map_id):
            self.leave(uid)
        players = self.maps.setdefault(map_id, {})
        entry = players.get(uid)
        if entry is None:
            entry = {
                'uid': uid,
                'x': round(SPAWN[0] + random.uniform(-60, 60), 1),
                'y': round(SPAWN[1] + random.uniform(-40, 40), 1),
                't': time.monotonic(), 'budget': MOVE_SPEED * 0.5, 'busy': '',
            }
            players[uid] = entry
        entry.update(info)
        self.where[uid] = map_id
        self.dirty.add(map_id)
        return entry

    def leave(self, uid: int) -> int | None:
        uid = int(uid)
        map_id = self.where.pop(uid, None)
        if map_id is None:
            return None
        players = self.maps.get(map_id) or {}
        players.pop(uid, None)
        if not players:
            self.maps.pop(map_id, None)
        self.dirty.add(map_id)
        return map_id

    def get(self, uid: int) -> tuple[int | None, dict | None]:
        map_id = self.where.get(int(uid))
        if map_id is None:
            return None, None
        return map_id, (self.maps.get(map_id) or {}).get(int(uid))

    def move(self, uid: int, x: float, y: float) -> tuple[dict | None, bool]:
        """Áp dụng vị trí client gửi, giới hạn theo tốc độ (token bucket) và biên bản đồ."""
        map_id, e = self.get(uid)
        if e is None:
            return None, False
        try:
            tx, ty = float(x), float(y)
        except (TypeError, ValueError):
            return e, True
        if not (math.isfinite(tx) and math.isfinite(ty)):
            return e, True
        tx = min(MAP_W - 20, max(20, tx))
        ty = min(MAP_H - 20, max(20, ty))
        now = time.monotonic()
        dt = max(0.0, min(2.0, now - float(e.get('t') or now)))
        e['t'] = now
        e['budget'] = min(MOVE_SPEED * 1.2, float(e.get('budget') or 0) + dt * MOVE_SPEED * 1.35)
        d = _dist((e['x'], e['y']), (tx, ty))
        corrected = False
        if d > e['budget'] + 1:
            ratio = max(0.0, e['budget']) / d if d else 0
            tx = e['x'] + (tx - e['x']) * ratio
            ty = e['y'] + (ty - e['y']) * ratio
            d = _dist((e['x'], e['y']), (tx, ty))
            corrected = True
        e['budget'] = max(0.0, e['budget'] - d)
        if d > 0.05:
            e['x'], e['y'] = round(tx, 1), round(ty, 1)
            self.dirty.add(map_id)
        return e, corrected

    def set_info(self, uid: int, **info) -> None:
        map_id, e = self.get(uid)
        if e is None:
            return
        changed = any(e.get(k) != v for k, v in info.items())
        if changed:
            e.update(info)
            self.dirty.add(map_id)

    def users(self, map_id: int) -> list[int]:
        return list((self.maps.get(int(map_id)) or {}).keys())

    def snapshot(self, map_id: int) -> list[dict]:
        return [{
            'id': e['uid'], 'ten': e.get('ten', ''), 'x': e['x'], 'y': e['y'], 'gt': int(e.get('gioi_tinh', 0)),
            'cg': e.get('canh_gioi', ''), 'ro': int(e.get('realm_order', 1)), 'doi': int(e.get('party_id') or 0),
            'busy': e.get('busy', ''),
        } for e in (self.maps.get(int(map_id)) or {}).values()]


async def presence_info(db, user_id: int) -> dict:
    r = await (await db._conn.execute(
        """SELECT n.ten,COALESCE(n.gioi_tinh,0) gioi_tinh,n.cultivation_stage,cr.name realm_name,cr.realm_order,
                  (SELECT to_doi_id FROM to_doi_thanh_vien tv WHERE tv.user_id=n.user_id) party_id
           FROM nguoi_choi n LEFT JOIN cultivation_realm cr ON cr.id=n.cultivation_realm_id WHERE n.user_id=?""",
        (int(user_id),),
    )).fetchone()
    if not r:
        return {}
    return {
        'ten': r['ten'], 'gioi_tinh': int(r['gioi_tinh'] or 0), 'realm_order': int(r['realm_order'] or 1),
        'canh_gioi': f"{r['realm_name'] or 'Phàm Nhân'} tầng {int(r['cultivation_stage'] or 1)}",
        'party_id': int(r['party_id'] or 0),
    }


async def current_battlefield_map(db, user_id: int):
    """Trả bản đồ chiến đấu hiện tại của người chơi, hoặc None nếu đang ở map an toàn/đang truyền tống."""
    p = await db.get_player(int(user_id))
    if not p or not p['ban_do_hien_tai_id']:
        return None
    m = await db.get_ban_do(int(p['ban_do_hien_tai_id']))
    if not m or int(m['loai_map'] or 0) != 1:
        return None
    return m


def _wander_target(hx: float, hy: float) -> tuple[float, float]:
    """Điểm đi lang thang quanh vị trí gốc, tránh vùng an toàn và mép bản đồ."""
    for _ in range(12):
        ang = random.uniform(0, math.tau)
        r = random.uniform(25, WANDER_RADIUS)
        x = min(MAP_W - MAP_MARGIN, max(MAP_MARGIN, hx + math.cos(ang) * r))
        y = min(MAP_H - MAP_MARGIN, max(MAP_MARGIN + 20, hy + math.sin(ang) * r))
        if _dist((x, y), SPAWN) >= SAFE_RADIUS + 10:
            return round(x, 1), round(y, 1)
    return hx, hy


class MonsterMotion:
    """Vị trí hiện tại của quái (RAM). Vị trí gốc nằm trong DB; quái chỉ đi quanh vị trí gốc,
    đứng yên khi đang giao chiến, hồi sinh lại tại vị trí gốc mới."""

    def __init__(self) -> None:
        self.m: dict[tuple[int, int], dict] = {}

    def sync(self, map_id: int, monsters: list[dict]) -> None:
        mid = int(map_id)
        alive = set()
        now = time.monotonic()
        for mon in monsters:
            key = (mid, int(mon['slot']))
            if not mon.get('alive'):
                self.m.pop(key, None)
                continue
            alive.add(key)
            hx, hy = float(mon['x']), float(mon['y'])
            st = self.m.get(key)
            if st is None or st['qid'] != int(mon['id']) or (st['hx'], st['hy']) != (hx, hy):
                st = {'qid': int(mon['id']), 'hx': hx, 'hy': hy, 'x': hx, 'y': hy, 'tx': hx, 'ty': hy,
                      'wait': now + random.uniform(0.5, 3.0),
                      'spd': WANDER_SPEED * (0.8 if int(mon.get('type') or 0) == 2 else 1.0), 'busy': False}
                self.m[key] = st
            st['busy'] = bool(mon.get('busy'))
        for key in [k for k in self.m if k[0] == mid and k not in alive]:
            self.m.pop(key, None)

    def drop_map(self, map_id: int) -> None:
        for key in [k for k in self.m if k[0] == int(map_id)]:
            self.m.pop(key, None)

    def set_busy(self, map_id: int, slot: int, busy: bool) -> None:
        st = self.m.get((int(map_id), int(slot)))
        if st:
            st['busy'] = busy
            if busy:
                st['tx'], st['ty'] = st['x'], st['y']

    def pos(self, map_id: int, slot: int, default=None):
        st = self.m.get((int(map_id), int(slot)))
        return (st['x'], st['y']) if st else default

    def step(self, dt: float) -> None:
        now = time.monotonic()
        for st in self.m.values():
            if st['busy']:
                continue
            dx, dy = st['tx'] - st['x'], st['ty'] - st['y']
            d = math.hypot(dx, dy)
            if d < 1.0:
                if now >= st['wait']:
                    st['tx'], st['ty'] = _wander_target(st['hx'], st['hy'])
                    st['wait'] = now + random.uniform(1.5, 4.5) + _dist((st['x'], st['y']), (st['tx'], st['ty'])) / st['spd']
                continue
            stepd = min(d, st['spd'] * dt)
            st['x'] = round(st['x'] + dx / d * stepd, 1)
            st['y'] = round(st['y'] + dy / d * stepd, 1)

    def overlay(self, map_id: int, monsters: list[dict]) -> list[dict]:
        """Gắn vị trí hiện tại + đích đến vào bản ghi quái gửi cho client."""
        for mon in monsters:
            st = self.m.get((int(map_id), int(mon['slot'])))
            if st and mon.get('alive'):
                mon.update({'hx': st['hx'], 'hy': st['hy'], 'x': st['x'], 'y': st['y'], 'tx': st['tx'], 'ty': st['ty'], 'spd': st['spd']})
        return monsters


class BattlefieldRuntime:
    """Vòng đồng bộ nền: 10 lần/giây gửi vị trí người chơi, 5 lần/giây di chuyển quái
    và kiểm tra kéo trận, mỗi giây gửi trạng thái quái."""

    def __init__(self, db, hub, presence: BattlefieldPresence, on_second=None, on_aggro=None) -> None:
        self.db = db
        self.hub = hub
        self.presence = presence
        self.on_second = on_second
        self.on_aggro = on_aggro          # async fn(uid, map_id, slot)
        self.motion = MonsterMotion()
        self.immune: dict[int, float] = {}

    def grant_immunity(self, uid: int, seconds: float) -> None:
        self.immune[int(uid)] = max(self.immune.get(int(uid), 0.0), time.monotonic() + float(seconds))

    def aggro_target(self, uid: int) -> tuple[int, int] | None:
        """Quái gần nhất đang rảnh mà người chơi đã bước vào vùng kéo trận."""
        mid, e = self.presence.get(uid)
        if e is None or e.get('busy') or self.immune.get(int(uid), 0.0) > time.monotonic():
            return None
        px, py = float(e['x']), float(e['y'])
        if _dist((px, py), SPAWN) < SAFE_RADIUS:
            return None
        best, best_d = None, AGGRO_RADIUS
        for (m, slot), st in self.motion.m.items():
            if m != mid or st['busy']:
                continue
            d = _dist((px, py), (st['x'], st['y']))
            if d <= best_d:
                best, best_d = (mid, slot), d
        return best

    async def check_aggro(self, uid: int) -> bool:
        if not self.on_aggro:
            return False
        tgt = self.aggro_target(uid)
        if not tgt:
            return False
        # Khóa ngắn để không kích hoạt lặp trong lúc trận đang được tạo.
        self.grant_immunity(uid, 1.5)
        try:
            return bool(await self.on_aggro(int(uid), tgt[0], tgt[1]))
        except Exception:
            LOGGER.exception('Kéo trận Chiến Trường lỗi (user_id=%s)', uid)
            return False

    async def motion_tick(self, dt: float) -> None:
        self.motion.step(dt)
        for mid in list(self.presence.maps):
            for uid in self.presence.users(mid):
                await self.check_aggro(uid)

    async def _send_many(self, uids, payload) -> None:
        if uids:
            await asyncio.gather(*(self.hub.send_user(u, payload) for u in uids), return_exceptions=True)

    async def flush_players(self) -> None:
        dirty = list(self.presence.dirty)
        self.presence.dirty.clear()
        for mid in dirty:
            uids = self.presence.users(mid)
            await self._send_many(uids, {'type': 'bf_players', 'map_id': mid, 'players': self.presence.snapshot(mid)})

    async def refresh_busy(self) -> None:
        if not self.presence.where:
            return
        pve = {int(r['user_id']) for r in await (await self.db._conn.execute("SELECT user_id FROM chien_dau_state")).fetchall()}
        pvp = set()
        for r in await (await self.db._conn.execute("SELECT player_1,player_2 FROM pvp_tran_dau WHERE trang_thai='active'")).fetchall():
            pvp.add(int(r['player_1'])); pvp.add(int(r['player_2']))
        for uid in list(self.presence.where):
            self.presence.set_info(uid, busy='pvp' if uid in pvp else ('pve' if uid in pve else ''))

    async def live_monsters(self, map_id: int) -> list[dict]:
        monsters = await field_monsters(self.db, map_id)
        self.motion.sync(map_id, monsters)
        return self.motion.overlay(map_id, monsters)

    async def push_monsters(self, map_id: int, uids=None) -> list[dict]:
        monsters = await self.live_monsters(map_id)
        uids = self.presence.users(map_id) if uids is None else uids
        await self._send_many(uids, {'type': 'bf_monsters', 'map_id': int(map_id), 'monsters': monsters, 'now': int(time.time())})
        return monsters

    async def second(self) -> None:
        await self.refresh_busy()
        active = set(self.presence.maps)
        for mid in active:
            await self.push_monsters(mid)
        # Không còn ai trên map: quên vị trí quái, lần sau quay lại vị trí gốc.
        for mid in {k[0] for k in self.motion.m} - active:
            self.motion.drop_map(mid)
        now = time.monotonic()
        for uid in [u for u, t in self.immune.items() if t < now]:
            self.immune.pop(uid, None)
        if self.on_second:
            await self.on_second()

    async def run(self) -> None:
        tick = 0
        while True:
            await asyncio.sleep(0.1)
            tick += 1
            try:
                await self.flush_players()
            except asyncio.CancelledError:
                raise
            except Exception:
                LOGGER.exception('Đồng bộ vị trí Chiến Trường lỗi')
            if tick % 2 == 0:
                try:
                    await self.motion_tick(0.2)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    LOGGER.exception('Di chuyển quái Chiến Trường lỗi')
            if tick % 10 == 0:
                try:
                    await self.second()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    LOGGER.exception('Đồng bộ quái Chiến Trường lỗi')
