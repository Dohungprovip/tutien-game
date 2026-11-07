"""Chợ Đen: người chơi treo bán vật phẩm với giá tự đặt.

- Chỉ tài khoản có nguoi_choi.isopenshop = 1 mới được treo bán / mua (xem vẫn được). Tài khoản mới mặc định 0.
- Giá treo trong khoảng 70% đến 30 lần giá tham chiếu của món đó (giá Thành Trì theo phẩm cấp/độ tinh khiết/cường hóa).
- Người bán chọn loại tiền: Linh Thạch, Thánh Tinh, Thánh Tinh Nguyên hoặc Nguyên Tinh; giới hạn giá quy đổi theo
  bảng cau_hinh_quy_doi_tien_te (1 / 10 / 100 / 1.000 Linh Thạch).
- Người mua trả như shop Thành Trì: món treo bằng Linh Thạch / Thánh Tinh / Thánh Tinh Nguyên trả gộp được các loại này
  (tiêu Linh Thạch trước, tiền thừa trả về Linh Thạch). Món treo bằng Nguyên Tinh (tiền nạp) phải trả đúng Nguyên Tinh.
- Bán được: người bán nhận 90% bằng đúng loại tiền đã treo; 10% là phí (bị đốt khỏi nền kinh tế).
- Vật phẩm được giữ ở Chợ Đen trong lúc treo; hủy treo trả lại nguyên vẹn, không mất phí.
Chỉnh trong bảng cau_hinh: cho_den_gia_toi_thieu_percent (70), cho_den_gia_toi_da_lan (30), cho_den_phi_percent (10),
cho_den_toi_da_rao (10).
"""
from __future__ import annotations

import json
import math
import time
import uuid

from src.core.player_locks import lock_players, inventory_lock
from src.services.adventure_service import TUTORIAL_BOOK_ID   # sách nhập môn của nhiệm vụ: không cho bán qua Chợ Đen


def _vn(n) -> str:
    """Số kiểu Việt: 20000 -> '20.000' (chỉ đổi dấu trong con số, không đụng dấu phẩy của câu)."""
    return f'{int(n):,}'.replace(',', '.')


LINH_THACH = 900001
NGUYEN_TINH = 900004
# Tiền trả gộp được như shop Thành Trì (Nguyên Tinh là tiền nạp: không quy đổi lên).
GOP_DUOC = (900001, 900002, 900003)
DEFAULT_RATES = {900001: 1, 900002: 10, 900003: 100, 900004: 1000}
KHOA_MSG = 'Tài khoản của bạn chưa được mở quyền giao dịch ở Chợ Đen. Hãy liên hệ quản trị viên.'


async def init_cho_den(db):
    await db._conn.executescript('''
    CREATE TABLE IF NOT EXISTS cho_den_rao_ban(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      seller_id INTEGER NOT NULL,
      id_vp INTEGER NOT NULL,
      ten TEXT NOT NULL DEFAULT '',
      item_json TEXT NOT NULL,
      so_luong INTEGER NOT NULL DEFAULT 1,
      gia INTEGER NOT NULL,
      gia_tham_chieu INTEGER NOT NULL DEFAULT 0,
      trang_thai TEXT NOT NULL DEFAULT 'dang_ban',
      buyer_id INTEGER,
      phi INTEGER NOT NULL DEFAULT 0,
      created_at INTEGER NOT NULL,
      ket_thuc_at INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX IF NOT EXISTS idx_cho_den_active ON cho_den_rao_ban(trang_thai,created_at DESC);
    CREATE INDEX IF NOT EXISTS idx_cho_den_seller ON cho_den_rao_ban(seller_id,trang_thai);
    ''')
    await db._conn.commit()


async def _cfg(db):
    floor = max(0.0, float(await db.get_cau_hinh_float('cho_den_gia_toi_thieu_percent', 70))) / 100.0
    cap = max(1.0, float(await db.get_cau_hinh_float('cho_den_gia_toi_da_lan', 30)))
    fee = max(0.0, min(100.0, float(await db.get_cau_hinh_float('cho_den_phi_percent', 10)))) / 100.0
    limit = max(1, int(await db.get_cau_hinh_float('cho_den_toi_da_rao', 10)))
    return floor, cap, fee, limit


async def _currencies(db) -> dict[int, dict]:
    """{vp_id: {'ten', 'gia_tri'}}: giá trị quy đổi ra Linh Thạch."""
    rates = dict(DEFAULT_RATES)
    try:
        for r in await (await db._conn.execute('SELECT vp_id,gia_tri_linh_thach FROM cau_hinh_quy_doi_tien_te')).fetchall():
            rates[int(r['vp_id'])] = max(1, int(r['gia_tri_linh_thach']))
    except Exception:
        pass
    names = {int(r['id_vp']): str(r['ten']) for r in await (await db._conn.execute(
        f"SELECT id_vp,ten FROM vat_pham_dinh_nghia WHERE id_vp IN ({','.join('?' * len(DEFAULT_RATES))})", tuple(DEFAULT_RATES))).fetchall()}
    return {k: {'ten': names.get(k, str(k)), 'gia_tri': int(rates[k])} for k in DEFAULT_RATES}


async def duoc_giao_dich(db, user_id: int) -> bool:
    try:
        r = await (await db._conn.execute('SELECT COALESCE(isopenshop,0) v FROM nguoi_choi WHERE user_id=?', (int(user_id),))).fetchone()
    except Exception:
        return True     # DB chưa chạy V122: chưa có cột thì không chặn
    return bool(r and int(r['v']))


async def _sellable(db, item: dict):
    """(dn, lý do không bán được). dn có 'ten_type'."""
    dn = await (await db._conn.execute('''SELECT v.*,t.ten_type FROM vat_pham_dinh_nghia v LEFT JOIN type_vp t ON t.id_type=v.type
                                          WHERE v.id_vp=?''', (int(item.get('id_vp', -1)),))).fetchone()
    if not dn:
        return None, 'Vật phẩm không tồn tại.'
    if str(dn['ten_type'] or '') == 'tien_te':
        return dn, 'Tiền tệ không bán qua Chợ Đen.'
    if int(dn['admin_only'] or 0) or int(dn['id_vp']) == TUTORIAL_BOOK_ID:
        return dn, 'Vật phẩm này không thể giao dịch.'
    return dn, ''


async def _ref_price(db, item: dict, qty: int) -> int:
    """Giá tham chiếu (Linh Thạch) cho qty món."""
    from src.services.city_service import quote_instance_price
    return max(1, int(await quote_instance_price(db, dict(item)))) * max(1, int(qty))


def _bounds(ref_lt: int, rate: int, floor: float, cap: float) -> tuple[int, int]:
    """(giá thấp nhất, giá cao nhất) theo loại tiền có giá trị `rate` Linh Thạch."""
    lo = max(1, math.ceil(ref_lt * floor / rate))
    hi = max(lo, int(ref_lt * cap // rate))
    return lo, hi


def _fee(gia: int, fee: float) -> int:
    return int(math.ceil(int(gia) * fee))


def _public(r, me: int, cur: dict) -> dict:
    item = json.loads(r['item_json'] or '{}')
    tt = int(r['tien_te'] or LINH_THACH) if 'tien_te' in r.keys() else LINH_THACH
    return {'id': int(r['id']), 'ten': r['ten'], 'id_vp': int(r['id_vp']), 'so_luong': int(r['so_luong']), 'gia': int(r['gia']),
            'tien_te': tt, 'tien_te_ten': cur.get(tt, {}).get('ten', ''), 'gia_quy_doi': int(r['gia']) * cur.get(tt, {}).get('gia_tri', 1),
            'type': int(r['type_vp'] or 0) if 'type_vp' in r.keys() else 0,
            'gia_tham_chieu': int(r['gia_tham_chieu']), 'cua_toi': int(r['seller_id']) == int(me), 'created_at': int(r['created_at']),
            'pham_cap_id': int(item.get('pham_cap_id') or 0), 'do_tinh_khiet': int(item.get('do_tinh_khiet') or 0), 'opts': item.get('opts') or []}


async def _wallet_payload(db, user_id: int, cur: dict) -> dict:
    return {str(k): int(await db.dem_vat_pham(int(user_id), k)) for k in cur}


async def cho_den_payload(db, user_id: int, tim: str = '') -> dict:
    floor, cap, fee, limit = await _cfg(db)
    cur = await _currencies(db)
    sql = "SELECT * FROM cho_den_rao_ban WHERE trang_thai='dang_ban'"
    args: list = []
    if tim.strip():
        sql += ' AND ten LIKE ?'
        args.append(f'%{tim.strip()}%')
    rows = await (await db._conn.execute(sql + ' ORDER BY created_at DESC LIMIT 200', args)).fetchall()
    mine = await (await db._conn.execute("SELECT * FROM cho_den_rao_ban WHERE seller_id=? AND trang_thai='dang_ban' ORDER BY created_at DESC", (int(user_id),))).fetchall()
    # Đồ trong túi có thể treo bán, kèm giá tham chiếu (Linh Thạch) cho 1 món.
    inv = await db._get_player_items(int(user_id), 'nhan_khong_gian')
    sellable = []
    for it in inv:
        if not isinstance(it, dict) or int(it.get('so_luong', 1)) <= 0:
            continue
        dn, why = await _sellable(db, it)
        if why or not dn:
            continue
        sellable.append({'vp_key': it.get('vp_key'), 'ten': dn['ten'], 'type': int(dn['type'] or 0), 'so_luong': int(it.get('so_luong', 1)),
                         'cho_phep_stack': bool(int(dn['cho_phep_stack'] or 0)), 'gia_tham_chieu': await _ref_price(db, it, 1)})
    wallet = await _wallet_payload(db, user_id, cur)
    return {'rao_ban': [_public(r, user_id, cur) for r in rows], 'cua_toi': [_public(r, user_id, cur) for r in mine], 'tui_do': sellable,
            'tien_te': [{'vp_id': k, **v, 'trong_tui': wallet[str(k)], 'gop_duoc': k in GOP_DUOC} for k, v in cur.items()],
            'linh_thach': wallet[str(LINH_THACH)], 'duoc_giao_dich': await duoc_giao_dich(db, user_id),
            'phi_percent': round(fee * 100, 2), 'gia_toi_thieu_percent': round(floor * 100, 2), 'gia_toi_da_lan': cap, 'toi_da_rao': limit}


async def lich_su(db, user_id: int, id_vp: int | None = None, limit: int = 30) -> dict:
    """Lịch sử giao dịch đã khớp: theo một vật phẩm (giá thị trường gần đây) và của riêng người chơi."""
    cur = await _currencies(db)

    def row(r, me=None):
        tt = int(r['tien_te'] or LINH_THACH)
        out = {'ten': r['ten'], 'id_vp': int(r['id_vp']), 'so_luong': int(r['so_luong']), 'gia': int(r['gia']), 'tien_te': tt,
               'tien_te_ten': cur.get(tt, {}).get('ten', ''), 'gia_quy_doi': int(r['gia']) * cur.get(tt, {}).get('gia_tri', 1),
               'luc': int(r['ket_thuc_at'] or r['created_at'])}
        if me is not None:
            out['vai_tro'] = 'ban' if int(r['seller_id']) == int(me) else 'mua'
            out['phi'] = int(r['phi'] or 0) if out['vai_tro'] == 'ban' else 0
        return out
    item_rows = []
    if id_vp:
        item_rows = await (await db._conn.execute("SELECT * FROM cho_den_rao_ban WHERE id_vp=? AND trang_thai='da_ban' ORDER BY ket_thuc_at DESC LIMIT ?",
                                                  (int(id_vp), int(limit)))).fetchall()
    mine = await (await db._conn.execute("""SELECT * FROM cho_den_rao_ban WHERE trang_thai='da_ban' AND (seller_id=? OR buyer_id=?)
                                            ORDER BY ket_thuc_at DESC LIMIT ?""", (int(user_id), int(user_id), int(limit)))).fetchall()
    recent = await (await db._conn.execute("SELECT * FROM cho_den_rao_ban WHERE trang_thai='da_ban' ORDER BY ket_thuc_at DESC LIMIT ?", (int(limit),))).fetchall()
    return {'vat_pham': [row(r) for r in item_rows], 'cua_toi': [row(r, user_id) for r in mine], 'gan_day': [row(r) for r in recent]}


async def rao_ban(db, user_id: int, vp_key: str, so_luong: int, gia: int, tien_te: int = LINH_THACH) -> tuple[bool, str]:
    if not await duoc_giao_dich(db, user_id):
        return False, KHOA_MSG
    floor, cap, fee, limit = await _cfg(db)
    cur = await _currencies(db)
    so_luong, gia, tien_te = int(so_luong), int(gia), int(tien_te)
    if tien_te not in cur:
        return False, 'Loại tiền không hợp lệ.'
    if so_luong < 1 or gia < 1:
        return False, 'Số lượng và giá phải lớn hơn 0.'
    ten_tien = cur[tien_te]['ten']
    async with inventory_lock(int(user_id)):
        n = await (await db._conn.execute("SELECT COUNT(*) n FROM cho_den_rao_ban WHERE seller_id=? AND trang_thai='dang_ban'", (int(user_id),))).fetchone()
        if int(n['n']) >= limit:
            return False, f'Mỗi người chỉ treo tối đa {limit} món cùng lúc.'
        inv = await db._get_player_items(int(user_id), 'nhan_khong_gian')
        item = next((x for x in inv if isinstance(x, dict) and str(x.get('vp_key')) == str(vp_key)), None)
        if not item:
            return False, 'Vật phẩm không còn trong túi.'
        dn, why = await _sellable(db, item)
        if why:
            return False, why
        owned = int(item.get('so_luong', 1))
        if so_luong > owned:
            return False, f'Bạn chỉ có {owned} {dn["ten"]}.'
        if so_luong > 1 and not int(dn['cho_phep_stack'] or 0):
            return False, 'Vật phẩm này không cộng dồn, mỗi lần chỉ treo 1 món.'
        ref = await _ref_price(db, item, so_luong)
        lo, hi = _bounds(ref, cur[tien_te]['gia_tri'], floor, cap)
        if gia < lo:
            return False, f'Giá tối thiểu là {_vn(lo)} {ten_tien} ({floor * 100:g}% giá tham chiếu).'
        if gia > hi:
            return False, f'Giá tối đa là {_vn(hi)} {ten_tien} ({cap:g} lần giá tham chiếu).'
        listed = dict(item)
        listed['so_luong'] = so_luong
        if owned == so_luong:
            inv.remove(item)
        else:
            item['so_luong'] = owned - so_luong
        await db._save_json_items(int(user_id), 'nhan_khong_gian', inv, commit=False)
        await db._conn.execute('''INSERT INTO cho_den_rao_ban(seller_id,id_vp,ten,item_json,so_luong,gia,gia_tham_chieu,created_at,tien_te,type_vp)
                                  VALUES(?,?,?,?,?,?,?,?,?,?)''',
                               (int(user_id), int(dn['id_vp']), str(dn['ten']), json.dumps(listed, ensure_ascii=False, separators=(',', ':')),
                                so_luong, gia, ref, int(time.time()), tien_te, int(dn['type'] or 0)))
        await db._conn.commit()
    return True, f'Đã treo {so_luong} {dn["ten"]} giá {_vn(gia)} {ten_tien}. Bán được bạn nhận {_vn(gia - _fee(gia, fee))} {ten_tien}.'


def _give(inv: list, listed: dict) -> list:
    item = dict(listed)
    item['vp_key'] = 'vp_' + uuid.uuid4().hex
    inv.append(item)
    return inv


async def huy_rao(db, user_id: int, listing_id: int) -> tuple[bool, str]:
    async with inventory_lock(int(user_id)):
        r = await (await db._conn.execute("SELECT * FROM cho_den_rao_ban WHERE id=? AND seller_id=? AND trang_thai='dang_ban'",
                                          (int(listing_id), int(user_id)))).fetchone()
        if not r:
            return False, 'Món hàng không còn treo bán.'
        cur = await db._conn.execute("UPDATE cho_den_rao_ban SET trang_thai='da_huy',ket_thuc_at=? WHERE id=? AND trang_thai='dang_ban'",
                                     (int(time.time()), int(listing_id)))
        if not int(cur.rowcount or 0):
            return False, 'Món hàng vừa được bán.'
        inv = _give(await db._get_player_items(int(user_id), 'nhan_khong_gian'), json.loads(r['item_json']))
        await db._save_json_items(int(user_id), 'nhan_khong_gian', inv, commit=False)
        await db._conn.commit()
    return True, f'Đã thu hồi {r["so_luong"]} {r["ten"]} về túi.'


async def _pay(db, buyer: int, tien_te: int, gia: int, cur: dict) -> str:
    """Trừ tiền người mua (trong transaction, không commit). Trả '' nếu thành công, ngược lại là lý do."""
    if tien_te in GOP_DUOC:
        from src.services.city_service import _spend_currency_without_auto_upgrade
        p = await db.get_player(int(buyer))
        inv = await db._get_player_items(int(buyer), 'nhan_khong_gian')
        try:
            work, new_lt, _qty = _spend_currency_without_auto_upgrade(inv, int(p['linh_thach'] or 0), gia * cur[tien_te]['gia_tri'])
        except ValueError:
            return f'Không đủ tiền: cần {_vn(gia)} {cur[tien_te]["ten"]} (= {_vn(gia * cur[tien_te]["gia_tri"])} Linh Thạch quy đổi).'
        await db._save_json_items(int(buyer), 'nhan_khong_gian', work, commit=False)
        await db._conn.execute('UPDATE nguoi_choi SET linh_thach=? WHERE user_id=?', (int(new_lt), int(buyer)))
        return ''
    have = await db.dem_vat_pham(int(buyer), tien_te)
    if have < gia:
        return f'Cần {_vn(gia)} {cur[tien_te]["ten"]} (món này chỉ nhận đúng {cur[tien_te]["ten"]}).'
    inv = await db._get_player_items(int(buyer), 'nhan_khong_gian')
    await db._save_json_items(int(buyer), 'nhan_khong_gian', db._set_currency_quantity(inv, tien_te, have - gia), commit=False)
    return ''


async def _credit(db, seller: int, tien_te: int, amount: int):
    if tien_te == LINH_THACH:
        await db._conn.execute('UPDATE nguoi_choi SET linh_thach=linh_thach+? WHERE user_id=?', (int(amount), int(seller)))
        return
    have = await db.dem_vat_pham(int(seller), tien_te)
    inv = await db._get_player_items(int(seller), 'nhan_khong_gian')
    await db._save_json_items(int(seller), 'nhan_khong_gian', db._set_currency_quantity(inv, tien_te, have + int(amount)), commit=False)


async def mua(db, user_id: int, listing_id: int) -> tuple[bool, str]:
    if not await duoc_giao_dich(db, user_id):
        return False, KHOA_MSG
    _floor, _cap, fee, _limit = await _cfg(db)
    cur = await _currencies(db)
    r = await (await db._conn.execute("SELECT * FROM cho_den_rao_ban WHERE id=? AND trang_thai='dang_ban'", (int(listing_id),))).fetchone()
    if not r:
        return False, 'Món hàng đã được bán hoặc bị thu hồi.'
    seller = int(r['seller_id'])
    if seller == int(user_id):
        return False, 'Không thể mua hàng của chính mình.'
    gia, tien_te = int(r['gia']), int(r['tien_te'] or LINH_THACH)
    phi = _fee(gia, fee)
    async with lock_players(int(user_id), seller, inventory=True):
        # Giữ chỗ món hàng trước, rồi mới trừ tiền: hai người bấm cùng lúc chỉ một người mua được.
        cur_row = await db._conn.execute("UPDATE cho_den_rao_ban SET trang_thai='dang_xu_ly' WHERE id=? AND trang_thai='dang_ban'", (int(listing_id),))
        if not int(cur_row.rowcount or 0):
            await db._conn.commit()
            return False, 'Món hàng vừa có người khác mua.'
        why = await _pay(db, int(user_id), tien_te, gia, cur)
        if why:
            await db._conn.execute("UPDATE cho_den_rao_ban SET trang_thai='dang_ban' WHERE id=?", (int(listing_id),))
            await db._conn.commit()
            return False, why
        await _credit(db, seller, tien_te, gia - phi)
        inv = _give(await db._get_player_items(int(user_id), 'nhan_khong_gian'), json.loads(r['item_json']))
        await db._save_json_items(int(user_id), 'nhan_khong_gian', inv, commit=False)
        await db._conn.execute("UPDATE cho_den_rao_ban SET trang_thai='da_ban',buyer_id=?,phi=?,ket_thuc_at=? WHERE id=?",
                               (int(user_id), phi, int(time.time()), int(listing_id)))
        await db._conn.commit()
    await db.dong_bo_linh_thach_inventory(int(user_id))
    await db.dong_bo_linh_thach_inventory(seller)
    return True, f'Đã mua {r["so_luong"]} {r["ten"]} với giá {_vn(gia)} {cur[tien_te]["ten"]}.'
