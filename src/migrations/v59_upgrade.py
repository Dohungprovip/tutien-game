import time

TUTORIAL_BOOK_ID = 60902
TUTORIAL_BOOK_KEY = 'sach_vo_tuong_kiem_quyet_nhap_mon'
TUTORIAL_SKILL_KEY = 'vo_tuong_kiem_quyet_nhap_mon'


async def init_v59(db):
    c = db._conn
    now = int(time.time())

    # Ledger nhiệm vụ: quest_service cũng tự tạo để tương thích khi module được dùng độc lập.
    await c.executescript('''
    CREATE TABLE IF NOT EXISTS nhiem_vu_su_kien_nguoi_choi(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      player_id INTEGER NOT NULL,
      su_kien TEXT NOT NULL,
      gia_tri INTEGER NOT NULL DEFAULT 1,
      du_lieu_json TEXT NOT NULL DEFAULT '{}',
      created_at INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_nv_su_kien_player_event
      ON nhiem_vu_su_kien_nguoi_choi(player_id,su_kien,id);
    ''')

    # Công pháp hệ Vô dùng riêng cho chuỗi nhiệm vụ nhập môn Tàng Kinh Các.
    skill_desc = (
        'Linh Căn cần: Không yêu cầu Linh Căn để học\n'
        'Cảnh giới cần: Thối Thể\n'
        'Nội năng tiêu hao: 30\n'
        'Dùng Chiến lực ×2.2 để tấn công\n'
        'Hồi chiêu: 2 lượt\n'
        'Loại kỹ năng: Chủ động\n'
        'Hệ kỹ năng: Vô'
    )
    await c.execute('''INSERT INTO ky_nang_dinh_nghia(
        key,ten,kha_nang,chi_so_su_dung,thong_so,canh_gioi_yeu_cau,hoi_chieu,mo_ta,enabled,created_at,noinang,loai_kn,linh_can_can,he_ky_nang
      ) VALUES(?,?,?,?,?,?,?,?,1,?,?,?,?,?)
      ON CONFLICT(key) DO UPDATE SET
        ten=excluded.ten,kha_nang=excluded.kha_nang,chi_so_su_dung=excluded.chi_so_su_dung,
        thong_so=excluded.thong_so,canh_gioi_yeu_cau=excluded.canh_gioi_yeu_cau,hoi_chieu=excluded.hoi_chieu,
        mo_ta=excluded.mo_ta,enabled=1,noinang=excluded.noinang,loai_kn=excluded.loai_kn,
        linh_can_can='vo',he_ky_nang='vo' ''',
      (TUTORIAL_SKILL_KEY,'Vô Tướng Kiếm Quyết · Nhập Môn',0,'atk',2.2,0,2,skill_desc,now,30,0,'vo','vo'))

    book_desc = (
        'Công Pháp hệ Vô dành cho nhiệm vụ nhập môn Tàng Kinh Các.\n'
        'Dùng để học: Vô Tướng Kiếm Quyết · Nhập Môn\n' + skill_desc +
        '\nGiá nhiệm vụ: 100 Linh Thạch. Sau khi lĩnh ngộ, Tàng Kinh Các thu mua lại đúng 100.000 Linh Thạch.'
    )
    await c.execute('''INSERT INTO vat_pham_dinh_nghia(
        id_vp,key,ten,type,do_tinh_khiet,canh_gioi_yeu_cau,tao_boi_admin,drop_rate,admin_only,hidden,
        cho_phep_stack,mo_ta,pham_cap_id,do_tinh_khiet_id,ky_nang_key,thoi_gian_ap
      ) VALUES(?,?,?,?,?,0,0,0,0,0,0,?,1,1,?,0)
      ON CONFLICT(id_vp) DO UPDATE SET
        key=excluded.key,ten=excluded.ten,type=15,do_tinh_khiet=20,canh_gioi_yeu_cau=0,
        tao_boi_admin=0,drop_rate=0,admin_only=0,hidden=0,cho_phep_stack=0,mo_ta=excluded.mo_ta,
        pham_cap_id=1,do_tinh_khiet_id=1,ky_nang_key=excluded.ky_nang_key,thoi_gian_ap=0''',
      (TUTORIAL_BOOK_ID,TUTORIAL_BOOK_KEY,'Võ Kinh · Vô Tướng Kiếm Quyết · Nhập Môn',15,20,book_desc,TUTORIAL_SKILL_KEY))

    # Tàng Kinh Các phải hoạt động; listing 100 Linh Thạch được inject riêng theo trạng thái quest,
    # không tham gia random 10 slot của shop thường.
    await c.execute("UPDATE tab_shop SET is_active=1,type_vp_id=15,menu_key='mua_cong_phap' WHERE id_tab_shop=101")

    # Chỉ cập nhật mô tả bảng nhiệm vụ legacy khi nâng DB cũ. Fresh DB V67 không tạo lại bảng này.
    has_legacy_quests=await (await c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='nhiem_vu_cot_truyen'")).fetchone()
    if has_legacy_quests:
        await c.execute("UPDATE nhiem_vu_cot_truyen SET mo_ta='Mở Tàng Kinh Các và mua Võ Kinh · Vô Tướng Kiếm Quyết · Nhập Môn (hệ Vô) với giá 100 Linh Thạch.' WHERE key='nv_mua_sach'")
        await c.execute("""UPDATE nhiem_vu_cot_truyen
            SET loai='hoc_ky_nang',muc_tieu=1,tham_so_json=?,
                mo_ta='Sử dụng Võ Kinh · Vô Tướng Kiếm Quyết · Nhập Môn để lĩnh ngộ Công Pháp hệ Vô. Quyển sách nhiệm vụ sẽ được giữ lại sau khi học.'
            WHERE key='nv_hoc_kn'""", ('{"ky_nang_key":"'+TUTORIAL_SKILL_KEY+'"}',))
        await c.execute("UPDATE nhiem_vu_cot_truyen SET mo_ta='Bán một vật phẩm cho NPC. Võ Kinh · Vô Tướng Kiếm Quyết đã lĩnh ngộ có thể bán lại Tàng Kinh Các để nhận 100.000 Linh Thạch.' WHERE key='nv_ban_do'")

    await c.execute("INSERT INTO cau_hinh(key,value) VALUES('v59_bicanh_quest_tutorial_book','1') ON CONFLICT(key) DO UPDATE SET value='1'")
    await c.commit()
