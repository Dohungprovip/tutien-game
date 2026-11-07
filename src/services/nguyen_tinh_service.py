import json
import time
import uuid

NGUYEN_TINH_ID = 900004
LINH_THACH_ID = 900001
EXCHANGE_RATE = 1000
VIP_PACKAGES = [
    {'id': 1, 'nguyen_tinh': 1, 'days': 1, 'name': 'VIP 1 ngày'},
    {'id': 2, 'nguyen_tinh': 10, 'days': 15, 'name': 'VIP 15 ngày'},
    {'id': 3, 'nguyen_tinh': 30, 'days': 60, 'name': 'VIP 60 ngày'},
]


def _json_list(raw):
    if isinstance(raw, list):
        return raw
    try:
        val = json.loads(raw or '[]')
        return val if isinstance(val, list) else []
    except Exception:
        return []


async def _currency_amount(db, user_id: int, item_id: int) -> int:
    if int(item_id) == LINH_THACH_ID:
        p = await db.get_player(user_id)
        return int(p['linh_thach'] or 0) if p else 0
    inv = await db._get_player_items(user_id, 'nhan_khong_gian')
    return sum(int(x.get('so_luong', 0) or 0) for x in inv if int(x.get('id_vp', -1)) == int(item_id))


async def _debit_item_currency_no_commit(db, user_id: int, item_id: int, amount: int) -> bool:
    amount = max(0, int(amount or 0))
    if amount <= 0:
        return True
    if int(item_id) == LINH_THACH_ID:
        p = await db.get_player(user_id)
        have = int(p['linh_thach'] or 0) if p else 0
        if have < amount:
            return False
        new = have - amount
        inv = await db._get_player_items(user_id, 'nhan_khong_gian')
        inv = db._set_currency_quantity(inv, LINH_THACH_ID, new)
        await db._save_json_items(user_id, 'nhan_khong_gian', inv, commit=False)
        await db._conn.execute('UPDATE nguoi_choi SET linh_thach=? WHERE user_id=?', (new, user_id))
        return True
    inv = await db._get_player_items(user_id, 'nhan_khong_gian')
    need = amount
    for x in list(inv):
        if int(x.get('id_vp', -1)) != int(item_id):
            continue
        q = max(0, int(x.get('so_luong', 0) or 0))
        take = min(q, need)
        q -= take
        need -= take
        if q <= 0:
            inv.remove(x)
        else:
            x['so_luong'] = q
        if need <= 0:
            break
    if need > 0:
        return False
    await db._save_json_items(user_id, 'nhan_khong_gian', inv, commit=False)
    return True


async def _credit_linh_thach_no_commit(db, user_id: int, amount: int):
    amount = max(0, int(amount or 0))
    if not amount:
        return
    p = await db.get_player(user_id)
    old = int(p['linh_thach'] or 0) if p else 0
    new = old + amount
    inv = await db._get_player_items(user_id, 'nhan_khong_gian')
    inv = db._set_currency_quantity(inv, LINH_THACH_ID, new)
    await db._save_json_items(user_id, 'nhan_khong_gian', inv, commit=False)
    await db._conn.execute('UPDATE nguoi_choi SET linh_thach=? WHERE user_id=?', (new, user_id))


async def _add_shop_item_no_commit(db, user_id: int, dn, qty: int, purity_id: int, purity_percent: int):
    qty = max(1, int(qty or 1))
    purity_id = max(1, min(4, int(purity_id or dn['do_tinh_khiet_id'] or 1)))
    purity_percent = max(1, min(120, int(purity_percent or dn['do_tinh_khiet'] or 20)))
    pr = await (await db._conn.execute('SELECT min_percent,max_percent FROM do_tinh_khiet_vat_pham WHERE id=?', (purity_id,))).fetchone()
    if pr:
        purity_percent = max(int(pr['min_percent']), min(int(pr['max_percent']), purity_percent))
    inv = await db._get_player_items(user_id, 'nhan_khong_gian')
    base_opts = await db.get_option_mac_dinh(int(dn['id_vp']))
    stack = bool(int(dn['cho_phep_stack'] or 0))
    grade_id = max(1, int(dn['pham_cap_id'] or 1))
    if stack:
        norm = json.dumps(base_opts, sort_keys=True, separators=(',', ':'))
        for item in inv:
            if (int(item.get('id_vp', -1)) == int(dn['id_vp'])
                    and json.dumps(item.get('opts', []), sort_keys=True, separators=(',', ':')) == norm
                    and int(item.get('pham_cap_id') or grade_id) == grade_id
                    and int(item.get('do_tinh_khiet_id') or purity_id) == purity_id
                    and int(item.get('do_tinh_khiet') or purity_percent) == purity_percent):
                item['so_luong'] = int(item.get('so_luong', 1)) + qty
                await db._save_json_items(user_id, 'nhan_khong_gian', inv, commit=False)
                return
    base = {
        'id_vp': int(dn['id_vp']), 'opts': [dict(x) for x in base_opts], 'base_opts': [dict(x) for x in base_opts],
        'random_opts': [], 'pham_cap_id': grade_id, 'do_tinh_khiet_id': purity_id, 'do_tinh_khiet': purity_percent,
        'da_trang_bi': False,
    }
    if stack:
        inv.append(dict(base, vp_key='vp_' + uuid.uuid4().hex, so_luong=qty))
    else:
        for _ in range(qty):
            inv.append(dict(base, vp_key='vp_' + uuid.uuid4().hex, so_luong=1))
    await db._save_json_items(user_id, 'nhan_khong_gian', inv, commit=False)


async def exchange_payload(db, user_id: int):
    return {
        'nguyen_tinh': await _currency_amount(db, user_id, NGUYEN_TINH_ID),
        'linh_thach': await _currency_amount(db, user_id, LINH_THACH_ID),
        'rate': EXCHANGE_RATE,
    }


async def exchange_nguyen_tinh(db, user_id: int, amount: int):
    amount = max(1, int(amount or 0))
    await db._conn.execute('BEGIN IMMEDIATE')
    try:
        if not await _debit_item_currency_no_commit(db, user_id, NGUYEN_TINH_ID, amount):
            raise ValueError('Không đủ Nguyên Tinh.')
        gain = amount * EXCHANGE_RATE
        await _credit_linh_thach_no_commit(db, user_id, gain)
        await db._conn.commit()
        return {'spent': amount, 'received': gain, **await exchange_payload(db, user_id)}
    except Exception:
        await db._conn.rollback()
        raise


async def nguyen_tinh_shop_payload(db, user_id: int):
    rows = await (await db._conn.execute('''SELECT s.*,v.ten,v.mo_ta,v.type,v.pham_cap_id,pc.ten pham_cap_ten,dt.ten do_tinh_khiet_ten
        FROM nguyen_tinh_shop s JOIN vat_pham_dinh_nghia v ON v.id_vp=s.temp_id
        LEFT JOIN pham_cap_vat_pham pc ON pc.id=v.pham_cap_id
        LEFT JOIN do_tinh_khiet_vat_pham dt ON dt.id=s.do_tinh_khiet_id
        WHERE s.is_public=1 AND s.stock>0 ORDER BY s.id DESC''')).fetchall()
    balance = await _currency_amount(db, user_id, NGUYEN_TINH_ID)
    return {'balance': balance, 'currency_id': NGUYEN_TINH_ID, 'currency': 'Nguyên Tinh', 'items': [dict(r) for r in rows]}


async def buy_nguyen_tinh_shop(db, user_id: int, listing_id: int, quantity: int):
    quantity = max(1, min(999999, int(quantity or 1)))
    row = await (await db._conn.execute('SELECT * FROM nguyen_tinh_shop WHERE id=? AND is_public=1', (int(listing_id),))).fetchone()
    if not row or int(row['stock'] or 0) < quantity:
        raise ValueError('Vật phẩm đã hết hoặc không còn được bán.')
    dn = await db.get_dinh_nghia_vat_pham(int(row['temp_id']))
    if not dn:
        raise ValueError('Vật phẩm shop không còn tồn tại.')
    cost = int(row['price_nt']) * quantity
    await db._conn.execute('BEGIN IMMEDIATE')
    try:
        if not await _debit_item_currency_no_commit(db, user_id, NGUYEN_TINH_ID, cost):
            raise ValueError('Không đủ Nguyên Tinh.')
        await _add_shop_item_no_commit(db, user_id, dn, quantity, int(row['do_tinh_khiet_id']), int(row['do_tinh_khiet']))
        await db._conn.execute('UPDATE nguyen_tinh_shop SET stock=stock-?,updated_at=? WHERE id=? AND stock>=?', (quantity, int(time.time()), int(listing_id), quantity))
        await db._conn.commit()
        return {'cost': cost, 'quantity': quantity, 'item_name': str(dn['ten']), 'balance': await _currency_amount(db, user_id, NGUYEN_TINH_ID)}
    except Exception:
        await db._conn.rollback()
        raise


async def vip_payload(db, user_id: int):
    p = await db.get_player(user_id)
    now = int(time.time())
    until = int(p['vip_until'] or 0) if p else 0
    active = bool(p and int(p['isvip'] or 0) == 1 and until > now)
    return {
        'balance': await _currency_amount(db, user_id, NGUYEN_TINH_ID),
        'packages': VIP_PACKAGES,
        'vip_active': active,
        'vip_until': until if active else 0,
        'vip_seconds_left': max(0, until - now) if active else 0,
    }


async def buy_vip(db, user_id: int, package_id: int):
    pkg = next((x for x in VIP_PACKAGES if int(x['id']) == int(package_id)), None)
    if not pkg:
        raise ValueError('Gói VIP không hợp lệ.')
    cost = int(pkg['nguyen_tinh'])
    days = int(pkg['days'])
    await db._conn.execute('BEGIN IMMEDIATE')
    try:
        if not await _debit_item_currency_no_commit(db, user_id, NGUYEN_TINH_ID, cost):
            raise ValueError('Không đủ Nguyên Tinh.')
        p = await db.get_player(user_id)
        now = int(time.time())
        current = int(p['vip_until'] or 0) if p and int(p['isvip'] or 0) == 1 else 0
        base = max(now, current)
        until = base + days * 86400
        await db._conn.execute('UPDATE nguoi_choi SET isvip=1,vip_until=? WHERE user_id=?', (until, user_id))
        await db._conn.commit()
        return {'package': pkg, 'vip_until': until, **await vip_payload(db, user_id)}
    except Exception:
        await db._conn.rollback()
        raise


async def admin_shop_list(db):
    rows = await (await db._conn.execute('''SELECT s.*,v.ten,v.key,pc.ten pham_cap_ten,dt.ten do_tinh_khiet_ten
      FROM nguyen_tinh_shop s JOIN vat_pham_dinh_nghia v ON v.id_vp=s.temp_id
      LEFT JOIN pham_cap_vat_pham pc ON pc.id=v.pham_cap_id
      LEFT JOIN do_tinh_khiet_vat_pham dt ON dt.id=s.do_tinh_khiet_id ORDER BY s.id DESC''')).fetchall()
    return [dict(r) for r in rows]


async def admin_shop_upsert(db, item, price_nt: int, stock: int, purity_id: int = 1, purity_percent: int = 20, is_public: int = 0, listing_id: int | None = None):
    dn = await db.get_dinh_nghia_vat_pham(item)
    if not dn:
        raise ValueError('Vật phẩm không tồn tại.')
    if int(dn['id_vp']) in (LINH_THACH_ID, NGUYEN_TINH_ID):
        raise ValueError('Không đưa trực tiếp Linh Thạch/Nguyên Tinh vào shop này.')
    price_nt = max(1, int(price_nt or 1))
    stock = max(0, min(999999999, int(stock or 0)))
    purity_id = max(1, min(4, int(purity_id or 1)))
    purity_percent = max(1, min(120, int(purity_percent or 20)))
    pr = await (await db._conn.execute('SELECT min_percent,max_percent FROM do_tinh_khiet_vat_pham WHERE id=?', (purity_id,))).fetchone()
    if pr:
        purity_percent = max(int(pr['min_percent']), min(int(pr['max_percent']), purity_percent))
    now = int(time.time())
    if listing_id:
        cur = await db._conn.execute('''UPDATE nguyen_tinh_shop SET temp_id=?,price_nt=?,stock=?,do_tinh_khiet_id=?,do_tinh_khiet=?,is_public=?,updated_at=? WHERE id=?''',
            (int(dn['id_vp']), price_nt, stock, purity_id, purity_percent, 1 if int(is_public) else 0, now, int(listing_id)))
        if cur.rowcount != 1:
            raise ValueError('Listing không tồn tại.')
        lid = int(listing_id)
    else:
        cur = await db._conn.execute('''INSERT INTO nguyen_tinh_shop(temp_id,price_nt,stock,do_tinh_khiet_id,do_tinh_khiet,is_public,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)''',
            (int(dn['id_vp']), price_nt, stock, purity_id, purity_percent, 1 if int(is_public) else 0, now, now))
        lid = int(cur.lastrowid)
    await db._conn.commit()
    return {'id': lid, 'temp_id': int(dn['id_vp']), 'ten': str(dn['ten']), 'price_nt': price_nt, 'stock': stock, 'purity_id': purity_id, 'purity_percent': purity_percent, 'is_public': bool(int(is_public))}


async def admin_shop_delete(db, listing_id: int):
    cur = await db._conn.execute('DELETE FROM nguyen_tinh_shop WHERE id=?', (int(listing_id),))
    await db._conn.commit()
    if cur.rowcount != 1:
        raise ValueError('Listing không tồn tại.')
    return {'ok': True, 'id': int(listing_id)}
