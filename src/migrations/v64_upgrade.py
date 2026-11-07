EGG_ID_MAP = {
    1: 940001,
    2: 940002,
    3: 940003,
    4: 940004,
}

ENHANCE_STONE_ID = 110
ENHANCE_STONE_PRICE = 1000
ENHANCE_STONE_STOCK = 1_000_000


async def init_v64(db):
    """V64: sửa Kho Trứng Linh Thú + mở bán Đá Cường Hóa ở quầy Khoáng vật."""
    c = db._conn

    # Các bản cũ đã lưu nhầm trung_linh_thu_id (1..4) vào kho_trung_linh_thu.trung_id,
    # trong khi toàn bộ hệ Linh Thú JOIN trường này với vat_pham_dinh_nghia.id_vp (940001..940004).
    # Chuyển các dòng lỗi cũ về đúng item id để trứng đã bấm Sử dụng không còn bị "mất" khỏi giao diện.
    repaired = 0
    for old_id, item_id in EGG_ID_MAP.items():
        cur = await c.execute(
            'UPDATE kho_trung_linh_thu SET trung_id=? WHERE trung_id=?',
            (item_id, old_id),
        )
        repaired += max(0, int(cur.rowcount or 0))

    # Đảm bảo 4 item trứng luôn trỏ đúng cấu hình phẩm cấp tương ứng.
    for grade, item_id in EGG_ID_MAP.items():
        await c.execute(
            'UPDATE vat_pham_dinh_nghia SET trung_linh_thu_id=? WHERE id_vp=?',
            (grade, item_id),
        )

    # Đá Cường Hóa cần stack được khi mua số lượng lớn.
    await c.execute(
        'UPDATE vat_pham_dinh_nghia SET cho_phep_stack=1 WHERE id_vp=?',
        (ENHANCE_STONE_ID,),
    )

    # Xóa stock Khoáng vật hiện tại một lần để Đá Cường Hóa xuất hiện ngay sau khi cập nhật,
    # không phải chờ reset shop ngày kế tiếp. ensure_city_stock() sẽ sinh lại 10 khoáng vật + 1 Đá Cường Hóa.
    marker = await (await c.execute(
        "SELECT value FROM cau_hinh WHERE key='v64_enhance_stone_shop_seeded'"
    )).fetchone()
    if not marker or str(marker['value'] or '') != '1':
        mineral_tabs = await (await c.execute(
            "SELECT id_tab_shop FROM tab_shop WHERE key='khoang_vat' AND menu_key='mua_khoang_vat' AND is_active=1"
        )).fetchall()
        tab_ids = [int(r['id_tab_shop']) for r in mineral_tabs]
        if tab_ids:
            placeholders = ','.join('?' for _ in tab_ids)
            await c.execute(
                f'DELETE FROM shop_thanh_stock WHERE tab_id IN ({placeholders})',
                tab_ids,
            )
        await c.execute(
            "INSERT INTO cau_hinh(key,value) VALUES('v64_enhance_stone_shop_seeded','1') "
            "ON CONFLICT(key) DO UPDATE SET value='1'"
        )

    await c.execute(
        "INSERT INTO cau_hinh(key,value) VALUES('v64_pet_egg_storage_fix','1') "
        "ON CONFLICT(key) DO UPDATE SET value='1'"
    )
    await c.execute(
        "INSERT INTO cau_hinh(key,value) VALUES('v64_enhance_stone_shop_price',?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (str(ENHANCE_STONE_PRICE),),
    )
    await c.execute(
        "INSERT INTO cau_hinh(key,value) VALUES('v64_enhance_stone_shop_stock',?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (str(ENHANCE_STONE_STOCK),),
    )
    await c.commit()
    return {'repaired_eggs': repaired}
