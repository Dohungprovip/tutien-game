import json


def _entry_item_id(entry):
    try:
        if isinstance(entry, dict):
            return int(entry.get('id') or entry.get('id_vp') or 0)
        if isinstance(entry, (list, tuple)) and entry:
            return int(entry[0])
    except Exception:
        return 0
    return 0


async def init_v61(db):
    c = db._conn

    # Dọn trang bị khỏi item_roi hiện có. Runtime app.py vẫn chặn thêm một lớp,
    # nên DB legacy hoặc chỉnh tay sau này cũng không làm trang bị rơi từ quái.
    equip_rows = await (await c.execute(
        'SELECT id_vp FROM vat_pham_dinh_nghia WHERE type IN (1,2,3,4,5,6)'
    )).fetchall()
    equip_ids = {int(r['id_vp']) for r in equip_rows}

    monsters = await (await c.execute('SELECT id,item_roi FROM quai')).fetchall()
    removed = 0
    changed = 0
    for q in monsters:
        try:
            drops = json.loads(q['item_roi'] or '[]')
        except Exception:
            drops = []
        if not isinstance(drops, list):
            continue
        clean = []
        local_removed = 0
        for e in drops:
            iid = _entry_item_id(e)
            if iid and iid in equip_ids:
                local_removed += 1
                continue
            clean.append(e)
        if local_removed:
            removed += local_removed
            changed += 1
            await c.execute(
                'UPDATE quai SET item_roi=? WHERE id=?',
                (json.dumps(clean, ensure_ascii=False, separators=(',', ':')), int(q['id']))
            )

    # Làm mới stock một lần để giá thành phẩm dùng ngay sàn 155% mới.
    marker = await (await c.execute("SELECT value FROM cau_hinh WHERE key='v61_shop_reprice_done'")).fetchone()
    if not marker or str(marker['value'] or '') != '1':
        await c.execute('DELETE FROM shop_thanh_stock')
        await c.execute(
            "INSERT INTO cau_hinh(key,value) VALUES('v61_shop_reprice_done','1') "
            "ON CONFLICT(key) DO UPDATE SET value='1'"
        )

    await c.execute(
        "INSERT INTO cau_hinh(key,value) VALUES('v61_craft_price_floor_percent','155') "
        "ON CONFLICT(key) DO UPDATE SET value='155'"
    )
    await c.execute(
        "INSERT INTO cau_hinh(key,value) VALUES('v61_monster_equipment_drop_blocked','1') "
        "ON CONFLICT(key) DO UPDATE SET value='1'"
    )
    await c.execute(
        "INSERT INTO cau_hinh(key,value) VALUES('v61_removed_equipment_drop_entries',?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (str(removed),)
    )
    await c.commit()
    return {'changed_monsters': changed, 'removed_entries': removed}
