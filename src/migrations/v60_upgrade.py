import math

# V60 - tái cân bằng kinh tế shop + tăng gấp đôi vật liệu Cường Hóa/Tiến Cấp.
TYPE_PRICING = {
    9:  (750, 1.48, 'Thảo dược'),
    10: (6000, 1.58, 'Đan dược'),
    11: (20000, 1.48, 'Lò luyện đan'),
    12: (18000, 1.48, 'Trận pháp Đan Đạo / Khí Đạo'),
    13: (900, 1.48, 'Khoáng vật'),
    14: (10000, 1.52, 'Đan phương'),
    15: (18000, 1.55, 'Công pháp / sách kỹ năng'),
    16: (22000, 1.48, 'Lò luyện khí'),
    17: (10000, 1.52, 'Bản vẽ Luyện Khí'),
}

EVOLUTION = [
    # moc_tu, moc_den, hệ số nguyên liệu, tỷ lệ nền tham khảo V62
    (1, 39, 1.00, 92.0),
    (40, 69, 1.40, 82.0),
    (70, 100, 2.00, 66.0),
    (101, 110, 2.50, 45.0),
    (111, 119, 3.00, 36.0),
]


def _enhance_cost(level: int, grade: int) -> int:
    # V63: Đá Cường Hóa tăng mạnh theo phẩm cấp; mỗi phẩm cộng 0.75 hệ số thay vì 0.35.
    old = max(1, int(math.ceil((level ** 1.35) * (1 + grade * .75))))
    return old * 2


async def init_v60(db):
    c = db._conn

    # Giá shop được ghi lại mỗi lần startup để DB cũ cũng luôn đồng bộ với source hiện hành.
    for tid, (base, mul, name) in TYPE_PRICING.items():
        await c.execute(
            '''INSERT INTO cau_hinh_gia_shop_loai(type_vp_id,gia_co_ban,he_so_pham_cap,mo_ta)
               VALUES(?,?,?,?)
               ON CONFLICT(type_vp_id) DO UPDATE SET
                 gia_co_ban=excluded.gia_co_ban,
                 he_so_pham_cap=excluded.he_so_pham_cap,
                 mo_ta=excluded.mo_ta''',
            (tid, base, mul, f'V60: tăng giá {name}; thành phẩm chế tạo còn có sàn giá theo tổng giá nguyên liệu.')
        )

    # V62: chỉ giữ +1..+15; giảm tỷ lệ cũ 20 điểm %, sàn 1%.
    await c.execute('DELETE FROM cau_hinh_cuong_hoa WHERE cap>15')
    rows = await (await c.execute('SELECT cap,pham_cap_id FROM cau_hinh_cuong_hoa WHERE cap BETWEEN 1 AND 15')).fetchall()
    for r in rows:
        lvl = int(r['cap']); grade = int(r['pham_cap_id'])
        old_rate=max(18, 98 - lvl*4 - max(0,grade-1)*2)
        new_rate=max(1, old_rate-20)
        mult=round(1.0 + lvl*0.03 + max(0,lvl-10)*0.005,4)
        await c.execute(
            '''UPDATE cau_hinh_cuong_hoa
               SET ti_le_thanh_cong=?,so_luong_chi_phi=?,he_so_tang_chi_so=?,co_the_tut_cap=0,mo_ta=?
               WHERE cap=? AND pham_cap_id=?''',
            (new_rate,_enhance_cost(lvl, grade),mult,
             'V63: max +15; tỷ lệ V62 giữ nguyên; Đá Cường Hóa tăng mạnh theo phẩm cấp; mỗi lần còn cần 1/2 nguyên liệu công thức gốc.',
             lvl, grade)
        )

    # Trang bị legacy >+15 được hạ về +15 trong cả Nhẫn và ô đang trang bị.
    for col in ('nhan_khong_gian','da_trang_bi'):
        players=await (await c.execute(f'SELECT user_id,{col} AS items FROM nguoi_choi')).fetchall()
        for pr in players:
            try:
                items=__import__('json').loads(pr['items'] or '[]')
            except Exception:
                continue
            changed=False
            if not isinstance(items,list):
                continue
            for item in items:
                if not isinstance(item,dict): continue
                for opt in item.get('opts',[]) or []:
                    try:
                        if int(opt.get('id',-1))==11 and float(opt.get('value',0))>15:
                            opt['value']=15; changed=True
                    except Exception:
                        pass
            if changed:
                await c.execute(f'UPDATE nguoi_choi SET {col}=? WHERE user_id=?',(__import__('json').dumps(items,ensure_ascii=False,separators=(',',':')),int(pr['user_id'])))

    # Tiến Cấp/Tiến hóa tinh khiết tại thành: hệ số nguyên liệu x2 so với V59.
    for lo, hi, mul, base_rate in EVOLUTION:
        await c.execute(
            '''INSERT INTO cau_hinh_tien_cap(moc_tu,moc_den,he_so_nguyen_lieu,ti_le_thanh_cong,mo_ta)
               VALUES(?,?,?,?,?)
               ON CONFLICT(moc_tu) DO UPDATE SET
                 he_so_nguyen_lieu=excluded.he_so_nguyen_lieu,
                 ti_le_thanh_cong=excluded.ti_le_thanh_cong,
                 mo_ta=excluded.mo_ta''',
            (lo, hi, mul, 100.0,
             'V60: nguyên liệu Tiến Cấp x2 so với V59; mỗi lần tăng 10% độ tinh khiết.')
        )

    # Chỉ xóa stock cũ một lần để ngày hiện tại được sinh lại với giá V60.
    marker = await (await c.execute("SELECT value FROM cau_hinh WHERE key='v60_shop_reprice_done'")).fetchone()
    if not marker or str(marker['value'] or '') != '1':
        await c.execute('DELETE FROM shop_thanh_stock')
        await c.execute(
            "INSERT INTO cau_hinh(key,value) VALUES('v60_shop_reprice_done','1') "
            "ON CONFLICT(key) DO UPDATE SET value='1'"
        )

    await c.execute(
        "INSERT INTO cau_hinh(key,value) VALUES('v60_economy_balance','1') "
        "ON CONFLICT(key) DO UPDATE SET value='1'"
    )
    await c.commit()
