import json
import time

# Option IDs dành riêng cho bài trí Động Phủ.
OPT_CULTIVATE_CD_REDUCTION = 30
OPT_RETREAT_EXP_BONUS = 31
OPT_REGEN_AMOUNT_BONUS = 32
OPT_REGEN_SPEED_BONUS = 33
OPT_RESPAWN_HP_BONUS = 34
OPT_HOME_LUCK = 35

DECOR_TYPES = {
    'tu_linh_tran': 'Tụ Linh Trận',
    'da_linh_chau': 'Dạ Linh Châu',
    'giuong': 'Giường/Linh Sàng',
    'noi_that': 'Nội thất',
}


def _json(v, default=None):
    if default is None:
        default = []
    if isinstance(v, (list, dict)):
        return v
    try:
        return json.loads(v or json.dumps(default))
    except Exception:
        return default


def _opt_map(opts):
    out = {}
    for x in opts or []:
        if not isinstance(x, dict):
            continue
        try:
            oid = int(x.get('id', x.get('id_chi_so', 0)) or 0)
            val = float(x.get('value', x.get('gia_tri', 0)) or 0)
        except Exception:
            continue
        if oid:
            out[oid] = out.get(oid, 0.0) + val
    return out


async def cleanup_expired_decor(db, user_id=None):
    now = int(time.time())
    if user_id is None:
        await db._conn.execute('DELETE FROM dong_phu_bai_tri WHERE het_han_luc>0 AND het_han_luc<=?', (now,))
    else:
        await db._conn.execute('DELETE FROM dong_phu_bai_tri WHERE user_id=? AND het_han_luc>0 AND het_han_luc<=?', (int(user_id), now))
    # SQLite mở transaction ngay cả khi DELETE không xóa dòng nào; commit để các luồng
    # sau (ví dụ death_and_respawn BEGIN IMMEDIATE) không bị nested transaction.
    await db._conn.commit()


async def get_dong_phu_bonuses(db, user_id):
    # Hàm này được gọi sâu trong nhiều luồng tính chỉ số/giao dịch. Không DELETE/COMMIT
    # tại đây để tránh vô tình commit transaction của caller. Bản ghi hết hạn chỉ cần
    # bị bỏ qua bằng điều kiện het_han_luc > now; cleanup thật được thực hiện ở API
    # Động Phủ và trước khi thay bài trí.
    rows = await (await db._conn.execute(
        'SELECT opts_json FROM dong_phu_bai_tri WHERE user_id=? AND het_han_luc>?',
        (int(user_id), int(time.time()))
    )).fetchall()
    total = {}
    for r in rows:
        for oid, val in _opt_map(_json(r['opts_json'], [])).items():
            total[oid] = total.get(oid, 0.0) + float(val)
    return {
        'cultivation_cd_reduction_percent': min(80.0, max(0.0, total.get(OPT_CULTIVATE_CD_REDUCTION, 0.0))),
        'retreat_exp_bonus_percent': min(200.0, max(0.0, total.get(OPT_RETREAT_EXP_BONUS, 0.0))),
        'regen_amount_bonus_percent': min(400.0, max(0.0, total.get(OPT_REGEN_AMOUNT_BONUS, 0.0))),
        'regen_speed_bonus_percent': min(400.0, max(0.0, total.get(OPT_REGEN_SPEED_BONUS, 0.0))),
        'respawn_hp_bonus_percent': min(80.0, max(0.0, total.get(OPT_RESPAWN_HP_BONUS, 0.0))),
        'luck_flat': max(0, int(round(total.get(OPT_HOME_LUCK, 0.0)))),
    }


async def dong_phu_payload(db, user_id):
    await cleanup_expired_decor(db, user_id)
    now = int(time.time())
    rows = await (await db._conn.execute('''
        SELECT b.*, v.ten, v.key, v.type, q.ten AS do_tinh_khiet_ten, q.ma_mau
        FROM dong_phu_bai_tri b
        JOIN vat_pham_dinh_nghia v ON v.id_vp=b.temp_id
        LEFT JOIN do_tinh_khiet_vat_pham q ON q.id=b.do_tinh_khiet_id
        WHERE b.user_id=? AND b.het_han_luc>?
        ORDER BY b.loai
    ''', (int(user_id), now))).fetchall()
    active = []
    for r in rows:
        d = dict(r)
        d['opts'] = _json(d.get('opts_json'), [])
        d['remaining_seconds'] = max(0, int(d['het_han_luc']) - now)
        active.append(d)

    # Chỉ trả các vật phẩm bài trí đang nằm trong Nhẫn Không Gian.
    inv = await db._get_player_items(user_id, 'nhan_khong_gian')
    type_rows = await (await db._conn.execute("SELECT id_type,ten_type FROM type_vp WHERE ten_type IN ('dong_phu_tu_linh_tran','dong_phu_da_linh_chau','dong_phu_giuong','dong_phu_noi_that')")).fetchall()
    type_to_loai = {
        'dong_phu_tu_linh_tran': 'tu_linh_tran',
        'dong_phu_da_linh_chau': 'da_linh_chau',
        'dong_phu_giuong': 'giuong',
        'dong_phu_noi_that': 'noi_that',
    }
    id_to_loai = {int(x['id_type']): type_to_loai[str(x['ten_type'])] for x in type_rows}
    candidates = []
    for item in inv:
        try:
            iid = int(item.get('id_vp', -1))
        except Exception:
            continue
        dn = await db.get_dinh_nghia_vat_pham(iid)
        if not dn or int(dn['type']) not in id_to_loai:
            continue
        pid = int(item.get('do_tinh_khiet_id') or dn['do_tinh_khiet_id'] or 1)
        q = await (await db._conn.execute('SELECT ten,ma_mau FROM do_tinh_khiet_vat_pham WHERE id=?', (pid,))).fetchone()
        opts = item.get('opts') if isinstance(item.get('opts'), list) else [dict(x) for x in await db.get_option_mac_dinh(iid)]
        cfg = await (await db._conn.execute('SELECT * FROM dong_phu_vat_pham_cau_hinh WHERE temp_id=? AND active=1', (iid,))).fetchone()
        duration = int(cfg['thoi_gian_ton_tai_giay'] if cfg else dn['thoi_gian_ap'] or 0)
        candidates.append({
            'vp_key': str(item.get('vp_key') or ''), 'id_vp': iid, 'ten': str(dn['ten']), 'loai': id_to_loai[int(dn['type'])],
            'loai_ten': DECOR_TYPES[id_to_loai[int(dn['type'])]], 'do_tinh_khiet_id': pid,
            'do_tinh_khiet_ten': str(q['ten'] if q else 'Hạ phẩm'), 'do_tinh_khiet_mau': str(q['ma_mau'] if q else '#f4f4f4'),
            'duration_seconds': duration, 'opts': opts, 'qty': int(item.get('so_luong', 1) or 1), 'mo_ta': str(dn['mo_ta'] or '')
        })
    return {'active': active, 'candidates': candidates, 'bonuses': await get_dong_phu_bonuses(db, user_id), 'now': now}


async def place_dong_phu_item(db, user_id, vp_key):
    p = await db.get_player(user_id)
    if not p:
        raise ValueError('Không tìm thấy nhân vật.')
    if int(p['is_retreating'] or 0):
        raise ValueError('Đang Bế Quan, không thể thay đổi bài trí Động Phủ.')
    if await db.get_chien_dau_state(user_id):
        raise ValueError('Đang chiến đấu, không thể bài trí Động Phủ.')
    bc = await (await db._conn.execute('SELECT tang FROM bicanh_state WHERE user_id=?', (user_id,))).fetchone()
    if bc and int(bc['tang'] or 0) > 0:
        raise ValueError('Đang ở Bí Cảnh, không thể bài trí Động Phủ.')

    inv = await db._get_player_items(user_id, 'nhan_khong_gian')
    idx = next((i for i, x in enumerate(inv) if str(x.get('vp_key')) == str(vp_key)), None)
    if idx is None:
        raise ValueError('Vật phẩm không còn trong Nhẫn Không Gian.')
    item = inv[idx]
    dn = await db.get_dinh_nghia_vat_pham(int(item.get('id_vp', -1)))
    if not dn:
        raise ValueError('Định nghĩa vật phẩm không tồn tại.')
    tr = await (await db._conn.execute('SELECT ten_type FROM type_vp WHERE id_type=?', (int(dn['type']),))).fetchone()
    type_to_loai = {
        'dong_phu_tu_linh_tran': 'tu_linh_tran',
        'dong_phu_da_linh_chau': 'da_linh_chau',
        'dong_phu_giuong': 'giuong',
        'dong_phu_noi_that': 'noi_that',
    }
    loai = type_to_loai.get(str(tr['ten_type']) if tr else '')
    if not loai:
        raise ValueError('Vật phẩm này không phải đồ bài trí Động Phủ.')

    await cleanup_expired_decor(db, user_id)
    occupied = await (await db._conn.execute('SELECT ten,het_han_luc FROM dong_phu_bai_tri WHERE user_id=? AND loai=?', (user_id, loai))).fetchone()
    if occupied:
        remain = max(0, int(occupied['het_han_luc']) - int(time.time()))
        raise ValueError(f"Vị trí {DECOR_TYPES[loai]} đang có {occupied['ten']}, còn {max(1, remain//3600)} giờ. Hãy chờ hết hiệu lực trước khi thay.")

    cfg = await (await db._conn.execute('SELECT * FROM dong_phu_vat_pham_cau_hinh WHERE temp_id=? AND active=1', (int(dn['id_vp']),))).fetchone()
    if not cfg:
        raise ValueError('Vật phẩm này chưa có cấu hình Động Phủ.')
    opts = item.get('opts') if isinstance(item.get('opts'), list) else [dict(x) for x in await db.get_option_mac_dinh(int(dn['id_vp']))]
    now = int(time.time()); duration = max(60, int(cfg['thoi_gian_ton_tai_giay'] or dn['thoi_gian_ap'] or 0)); end = now + duration

    # Non-stack là mặc định, nhưng vẫn xử lý an toàn nếu dữ liệu cũ có stack.
    qty = max(1, int(item.get('so_luong', 1) or 1))
    if qty <= 1:
        inv.pop(idx)
    else:
        item['so_luong'] = qty - 1
    await db._save_json_items(user_id, 'nhan_khong_gian', inv, commit=False)
    await db._conn.execute('''INSERT INTO dong_phu_bai_tri(user_id,loai,temp_id,ten,do_tinh_khiet_id,opts_json,bat_dau_luc,het_han_luc)
      VALUES(?,?,?,?,?,?,?,?)''', (user_id, loai, int(dn['id_vp']), str(dn['ten']), int(cfg['do_tinh_khiet_id']), json.dumps(opts, ensure_ascii=False, separators=(',', ':')), now, end))
    await db._conn.commit()
    days = duration / 86400
    return {'message': f"Đã bài trí {dn['ten']} trong Động Phủ. Hiệu lực {days:g} ngày.", 'payload': await dong_phu_payload(db, user_id)}
