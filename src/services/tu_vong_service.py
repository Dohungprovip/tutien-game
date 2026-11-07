"""Phạt khi chết quá nhiều: đếm số lần chết trong 5 giờ gần nhất (cửa sổ trượt).

- 3 lần: giảm 10% chỉ số (Công, Thủ, Khí huyết, Thân pháp) trong 1 giờ.
- 6 lần: giảm 40% chỉ số trong 1 giờ.
- 9 lần: không thể chiến đấu ở bất kỳ hình thức nào (Chiến Trường, Đối Chiến, Bí Cảnh, Đột Kích Động Phủ) trong 1 giờ.
Mỗi lần chết thêm khi đã đủ ngưỡng sẽ tính lại mức phạt và gia hạn thêm 1 giờ kể từ lần chết đó.
Chỉ tính chết do quái (Lịch Luyện / Chiến Trường / Bí Cảnh); thua Đối Chiến không tính, để người khác không thể
cố tình đánh thua liên tục khiến một người bị cấm chiến đấu.
Thời lượng và cửa sổ chỉnh trong cau_hinh: tu_vong_cua_so_gio (5), tu_vong_thoi_gian_phat_giay (3600).
"""
from __future__ import annotations

import time

# (số lần chết tối thiểu, mã mức, % giảm chỉ số, tên hiển thị)
MUC_PHAT = [
    (9, 'cam', 0.40, 'Cấm chiến đấu'),
    (6, 'nang', 0.40, 'Trọng thương'),
    (3, 'nhe', 0.10, 'Suy nhược'),
]


async def init_tu_vong(db):
    await db._conn.executescript('''
    CREATE TABLE IF NOT EXISTS nguoi_choi_tu_vong(
      id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, nguon TEXT NOT NULL DEFAULT '', created_at INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_tu_vong_user_time ON nguoi_choi_tu_vong(user_id, created_at);
    CREATE TABLE IF NOT EXISTS nguoi_choi_phat_tu_vong(
      user_id INTEGER PRIMARY KEY, muc TEXT NOT NULL, giam REAL NOT NULL DEFAULT 0, het_han INTEGER NOT NULL DEFAULT 0
    );
    ''')
    await db._conn.commit()


async def _settings(db) -> tuple[int, int]:
    window = max(1, int(await db.get_cau_hinh_float('tu_vong_cua_so_gio', 5))) * 3600
    duration = max(60, int(await db.get_cau_hinh_float('tu_vong_thoi_gian_phat_giay', 3600)))
    return window, duration


async def _count(db, user_id: int, now: int, window: int) -> int:
    r = await (await db._conn.execute('SELECT COUNT(*) n FROM nguoi_choi_tu_vong WHERE user_id=? AND created_at>?',
                                      (int(user_id), now - window))).fetchone()
    return int(r['n'] or 0)


async def ghi_nhan_tu_vong(db, user_id: int, nguon: str = '') -> dict:
    """Ghi một lần chết và áp mức phạt nếu đủ ngưỡng. Trả trạng thái phạt (để báo trong nhật ký trận)."""
    now = int(time.time())
    window, duration = await _settings(db)
    await db._conn.execute('INSERT INTO nguoi_choi_tu_vong(user_id,nguon,created_at) VALUES(?,?,?)', (int(user_id), str(nguon), now))
    await db._conn.execute('DELETE FROM nguoi_choi_tu_vong WHERE created_at<?', (now - 2 * window,))   # dọn bản ghi cũ
    n = await _count(db, user_id, now, window)
    level = next((x for x in MUC_PHAT if n >= x[0]), None)
    if level:
        await db._conn.execute('''INSERT INTO nguoi_choi_phat_tu_vong(user_id,muc,giam,het_han) VALUES(?,?,?,?)
                                  ON CONFLICT(user_id) DO UPDATE SET muc=excluded.muc,giam=excluded.giam,het_han=excluded.het_han''',
                               (int(user_id), level[1], level[2], now + duration))
    await db._conn.commit()
    return await trang_thai_phat(db, user_id, now)


async def trang_thai_phat(db, user_id: int, now: int | None = None) -> dict:
    now = int(time.time()) if now is None else int(now)
    window, _duration = await _settings(db)
    try:
        r = await (await db._conn.execute('SELECT * FROM nguoi_choi_phat_tu_vong WHERE user_id=?', (int(user_id),))).fetchone()
        n = await _count(db, user_id, now, window)
    except Exception:
        return {'active': False, 'so_lan_5h': 0}
    active = bool(r and int(r['het_han']) > now)
    name = next((x[3] for x in MUC_PHAT if r and x[1] == r['muc']), '')
    return {'active': active, 'muc': r['muc'] if active else '', 'ten': name if active else '', 'giam': float(r['giam']) if active else 0.0,
            'cam_chien_dau': bool(active and r['muc'] == 'cam'), 'remaining': max(0, int(r['het_han']) - now) if active else 0,
            'so_lan_5h': n}


async def he_so_chi_so(db, user_id: int) -> float:
    """Hệ số nhân chỉ số do phạt chết (1.0 nếu không bị phạt)."""
    st = await trang_thai_phat(db, user_id)
    return 1.0 - float(st['giam']) if st['active'] else 1.0


async def ly_do_cam_chien_dau(db, user_id: int) -> str:
    """'' nếu được chiến đấu; ngược lại là thông báo cho người chơi."""
    st = await trang_thai_phat(db, user_id)
    if not st.get('cam_chien_dau'):
        return ''
    m = max(1, st['remaining'] // 60)
    return f'Bạn đã tử vong {st["so_lan_5h"]} lần trong 5 giờ, nguyên thần trọng thương nên không thể chiến đấu thêm {m} phút.'


def thong_bao_phat(st: dict) -> str:
    """Dòng nhật ký báo mức phạt vừa áp (rỗng nếu chưa đủ ngưỡng)."""
    if not st.get('active'):
        return ''
    m = max(1, int(st['remaining']) // 60)
    if st.get('cam_chien_dau'):
        return f"☠️ Tử vong {st['so_lan_5h']} lần trong 5 giờ: {st['ten']}, không thể chiến đấu trong {m} phút."
    return f"☠️ Tử vong {st['so_lan_5h']} lần trong 5 giờ: {st['ten']}, chỉ số -{int(st['giam'] * 100)}% trong {m} phút."
