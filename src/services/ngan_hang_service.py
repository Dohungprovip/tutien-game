"""Ngân Hàng: gửi mọi loại tiền tệ, không giới hạn; rút ra mất phí 2% (bị đốt khỏi nền kinh tế).

Tiền trong Ngân Hàng nằm ngoài túi đồ nên không bị cướp khi thua Đối Chiến, bị Đột Kích Động Phủ hay khi chết.
Sau mỗi lần gửi một loại tiền, phải chờ 1 giờ mới rút được loại tiền đó (không gửi ngay trước trận rồi rút ngay sau).
Chỉnh trong bảng cau_hinh: ngan_hang_phi_rut_percent (mặc định 2), ngan_hang_cho_rut_giay (mặc định 3600).
"""
from __future__ import annotations

import math
import time

from src.core.player_locks import inventory_lock


def _vn(n) -> str:
    """Số kiểu Việt: 20000 -> '20.000' (chỉ đổi dấu trong con số, không đụng dấu phẩy của câu)."""
    return f'{int(n):,}'.replace(',', '.')

LINH_THACH = 900001


async def init_ngan_hang(db):
    await db._conn.executescript('''
    CREATE TABLE IF NOT EXISTS ngan_hang_so_du(
      user_id INTEGER NOT NULL, vp_id INTEGER NOT NULL, so_du INTEGER NOT NULL DEFAULT 0, updated_at INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY(user_id, vp_id)
    );
    CREATE TABLE IF NOT EXISTS ngan_hang_lich_su(
      id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, loai TEXT NOT NULL, vp_id INTEGER NOT NULL,
      so_luong INTEGER NOT NULL, phi INTEGER NOT NULL DEFAULT 0, created_at INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_ngan_hang_lich_su_user ON ngan_hang_lich_su(user_id, created_at DESC);
    ''')
    await db._conn.commit()


async def _currencies(db) -> list[dict]:
    rows = await (await db._conn.execute('''SELECT v.id_vp,v.ten FROM vat_pham_dinh_nghia v JOIN type_vp t ON t.id_type=v.type
                                            WHERE t.ten_type='tien_te' ORDER BY v.id_vp''')).fetchall()
    return [{'vp_id': int(r['id_vp']), 'ten': str(r['ten'])} for r in rows]


async def _fee_rate(db) -> float:
    return max(0.0, min(100.0, float(await db.get_cau_hinh_float('ngan_hang_phi_rut_percent', 2)))) / 100.0


async def _wait_seconds(db) -> int:
    return max(0, int(await db.get_cau_hinh_float('ngan_hang_cho_rut_giay', 3600)))


async def _withdraw_at(db, user_id: int, vp_id: int) -> int:
    """Thời điểm (unix) được rút loại tiền này; 0 nếu chưa từng gửi."""
    try:
        r = await (await db._conn.execute('SELECT gui_luc FROM ngan_hang_so_du WHERE user_id=? AND vp_id=?', (int(user_id), int(vp_id)))).fetchone()
    except Exception:
        return 0    # DB chưa chạy V122: chưa có cột
    return int(r['gui_luc'] or 0) + await _wait_seconds(db) if r and int(r['gui_luc'] or 0) else 0


async def _balance(db, user_id: int, vp_id: int) -> int:
    r = await (await db._conn.execute('SELECT so_du FROM ngan_hang_so_du WHERE user_id=? AND vp_id=?', (int(user_id), int(vp_id)))).fetchone()
    return int(r['so_du']) if r else 0


async def _wallet(db, user_id: int, vp_id: int) -> int:
    return int(await db.dem_vat_pham(int(user_id), int(vp_id)))


async def _set_wallet(db, user_id: int, vp_id: int, amount: int):
    """Đặt số tiền trong túi (Linh Thạch là cột riêng + bản sao trong túi; tiền khác nằm trong túi đồ). Không commit."""
    if int(vp_id) == LINH_THACH:
        await db._conn.execute('UPDATE nguoi_choi SET linh_thach=? WHERE user_id=?', (int(amount), int(user_id)))
        return
    inv = await db._get_player_items(int(user_id), 'nhan_khong_gian')
    await db._save_json_items(int(user_id), 'nhan_khong_gian', db._set_currency_quantity(inv, int(vp_id), int(amount)), commit=False)


async def ngan_hang_payload(db, user_id: int) -> dict:
    out = []
    for cur in await _currencies(db):
        at = await _withdraw_at(db, user_id, cur['vp_id'])
        out.append({**cur, 'so_du': await _balance(db, user_id, cur['vp_id']), 'trong_tui': await _wallet(db, user_id, cur['vp_id']),
                    'rut_duoc_sau': max(0, at - int(time.time()))})
    hist = await (await db._conn.execute('''SELECT h.*,v.ten FROM ngan_hang_lich_su h LEFT JOIN vat_pham_dinh_nghia v ON v.id_vp=h.vp_id
                                            WHERE h.user_id=? ORDER BY h.created_at DESC LIMIT 20''', (int(user_id),))).fetchall()
    return {'tien_te': out, 'phi_rut_percent': round(await _fee_rate(db) * 100, 2), 'cho_rut_phut': await _wait_seconds(db) // 60,
            'lich_su': [{'loai': r['loai'], 'ten': r['ten'], 'so_luong': int(r['so_luong']), 'phi': int(r['phi']), 'created_at': int(r['created_at'])} for r in hist]}


async def _check_currency(db, vp_id: int) -> str:
    return '' if any(c['vp_id'] == int(vp_id) for c in await _currencies(db)) else 'Ngân Hàng chỉ nhận tiền tệ.'


async def gui_tien(db, user_id: int, vp_id: int, so_luong: int) -> tuple[bool, str]:
    so_luong = int(so_luong)
    if so_luong < 1:
        return False, 'Số tiền phải lớn hơn 0.'
    why = await _check_currency(db, vp_id)
    if why:
        return False, why
    async with inventory_lock(int(user_id)):
        have = await _wallet(db, user_id, vp_id)
        if have < so_luong:
            return False, f'Bạn chỉ có {_vn(have)} trong túi.'
        now = int(time.time())
        await _set_wallet(db, user_id, vp_id, have - so_luong)
        await db._conn.execute('''INSERT INTO ngan_hang_so_du(user_id,vp_id,so_du,updated_at,gui_luc) VALUES(?,?,?,?,?)
                                  ON CONFLICT(user_id,vp_id) DO UPDATE SET so_du=so_du+excluded.so_du,updated_at=excluded.updated_at,gui_luc=excluded.gui_luc''',
                               (int(user_id), int(vp_id), so_luong, now, now))
        await db._conn.execute('INSERT INTO ngan_hang_lich_su(user_id,loai,vp_id,so_luong,phi,created_at) VALUES(?,?,?,?,0,?)',
                               (int(user_id), 'gui', int(vp_id), so_luong, now))
        await db._conn.commit()
    if int(vp_id) == LINH_THACH:
        await db.dong_bo_linh_thach_inventory(int(user_id))
    return True, f'Đã gửi {_vn(so_luong)} vào Ngân Hàng. Sau {await _wait_seconds(db) // 60} phút mới rút được loại tiền này.'


async def rut_tien(db, user_id: int, vp_id: int, so_luong: int) -> tuple[bool, str]:
    """Rút so_luong khỏi tài khoản; nhận về so_luong trừ phí."""
    so_luong = int(so_luong)
    if so_luong < 1:
        return False, 'Số tiền phải lớn hơn 0.'
    why = await _check_currency(db, vp_id)
    if why:
        return False, why
    fee = int(math.ceil(so_luong * await _fee_rate(db)))
    async with inventory_lock(int(user_id)):
        now = int(time.time())
        wait = await _withdraw_at(db, user_id, vp_id) - now
        if wait > 0:
            return False, f'Vừa gửi tiền loại này, cần chờ thêm {max(1, -(-wait // 60))} phút mới rút được.'
        cur = await db._conn.execute('UPDATE ngan_hang_so_du SET so_du=so_du-?,updated_at=? WHERE user_id=? AND vp_id=? AND so_du>=?',
                                     (so_luong, now, int(user_id), int(vp_id), so_luong))
        if not int(cur.rowcount or 0):
            bal = await _balance(db, user_id, vp_id)
            return False, f'Số dư Ngân Hàng chỉ còn {_vn(bal)}.'
        await _set_wallet(db, user_id, vp_id, await _wallet(db, user_id, vp_id) + so_luong - fee)
        await db._conn.execute('INSERT INTO ngan_hang_lich_su(user_id,loai,vp_id,so_luong,phi,created_at) VALUES(?,?,?,?,?,?)',
                               (int(user_id), 'rut', int(vp_id), so_luong, fee, now))
        await db._conn.commit()
    if int(vp_id) == LINH_THACH:
        await db.dong_bo_linh_thach_inventory(int(user_id))
    return True, f'Đã rút {_vn(so_luong)}, phí {_vn(fee)}, nhận về {_vn(so_luong - fee)}.'
