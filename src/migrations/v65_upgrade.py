import json

NGUYEN_TINH_ID = 900004

async def _cols(db, table):
    return {str(r['name']) for r in await (await db._conn.execute(f'PRAGMA table_info({table})')).fetchall()}

async def init_v65(db):
    c = db._conn
    await c.executescript('''
    CREATE TABLE IF NOT EXISTS nguyen_tinh_shop(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      temp_id INTEGER NOT NULL,
      price_nt INTEGER NOT NULL DEFAULT 1,
      stock INTEGER NOT NULL DEFAULT 0,
      do_tinh_khiet_id INTEGER NOT NULL DEFAULT 1,
      do_tinh_khiet INTEGER NOT NULL DEFAULT 20,
      is_public INTEGER NOT NULL DEFAULT 0,
      created_at INTEGER NOT NULL DEFAULT 0,
      updated_at INTEGER NOT NULL DEFAULT 0,
      FOREIGN KEY(temp_id) REFERENCES vat_pham_dinh_nghia(id_vp)
    );
    CREATE INDEX IF NOT EXISTS idx_nguyen_tinh_shop_public ON nguyen_tinh_shop(is_public,id);
    ''')

    # Nguyên Tinh được dùng đấu giá, quy đổi theo đúng thương hội: 1 NT = 1000 Linh Thạch cơ sở.
    await c.execute('''INSERT INTO dau_gia_tien_te(vp_id,he_so_quy_doi,is_active) VALUES(?,?,1)
                       ON CONFLICT(vp_id) DO UPDATE SET he_so_quy_doi=excluded.he_so_quy_doi,is_active=1''', (NGUYEN_TINH_ID, 1000))
    cols = await _cols(db, 'dau_gia_phien')
    if 'bat_buoc_tien_te' not in cols:
        await c.execute('ALTER TABLE dau_gia_phien ADD COLUMN bat_buoc_tien_te INTEGER')

    # NPC Thương Hội.
    npc = await (await c.execute("SELECT id_npc FROM npc_template WHERE key='npc_nguyen_tinh_thuong_hoi' LIMIT 1")).fetchone()
    if npc:
        npc_id = int(npc['id_npc'])
        await c.execute("UPDATE npc_template SET ten_npc='Nguyên Tinh Thương Hội',avatar='💠',loai_npc='nguyen_tinh_thuong_hoi',loi_chao='Nguyên Tinh là tín vật quý hiếm. Bản hội chỉ cho phép quy đổi xuống Linh Thạch, mua hàng đặc tuyển và gia hạn VIP.' WHERE id_npc=?", (npc_id,))
    else:
        cur = await c.execute("INSERT INTO npc_template(key,ten_npc,avatar,loai_npc,loi_chao,mo_ta) VALUES('npc_nguyen_tinh_thuong_hoi','Nguyên Tinh Thương Hội','💠','nguyen_tinh_thuong_hoi','Nguyên Tinh là tín vật quý hiếm. Bản hội chỉ cho phép quy đổi xuống Linh Thạch, mua hàng đặc tuyển và gia hạn VIP.','Thương hội chuyên giao dịch bằng Nguyên Tinh.')")
        npc_id = int(cur.lastrowid)

    menu = [
        {'key':'quy_doi_nguyen_tinh','ten':'Quy đổi Nguyên Tinh','icon':'💱','kieu':'nt_exchange'},
        {'key':'mua_nguyen_tinh_shop','ten':'Nguyên Tinh','icon':'💎','kieu':'nt_shop'},
        {'key':'mua_vip_nguyen_tinh','ten':'Mua VIP','icon':'👑','kieu':'nt_vip'},
    ]
    loc = await (await c.execute("SELECT id FROM dia_diem_thanh WHERE key='nguyen_tinh_thuong_hoi' LIMIT 1")).fetchone()
    if loc:
        loc_id = int(loc['id'])
        await c.execute("UPDATE dia_diem_thanh SET ten='Nguyên Tinh Thương Hội',npc_id=?,thu_tu=99,mo_ta='Quy đổi Nguyên Tinh, mua vật phẩm đặc tuyển và VIP.',menu_json=? WHERE id=?", (npc_id, json.dumps(menu, ensure_ascii=False), loc_id))
    else:
        cur = await c.execute("INSERT INTO dia_diem_thanh(key,ten,npc_id,thu_tu,mo_ta,menu_json) VALUES('nguyen_tinh_thuong_hoi','Nguyên Tinh Thương Hội',?,99,'Quy đổi Nguyên Tinh, mua vật phẩm đặc tuyển và VIP.',?)", (npc_id, json.dumps(menu, ensure_ascii=False)))
        loc_id = int(cur.lastrowid)

    # Có tab_shop thật để cấu trúc Thành Trì vẫn nhận diện đây là một tab shop độc lập.
    tab = await (await c.execute("SELECT id_tab_shop FROM tab_shop WHERE key='nguyen_tinh_shop' LIMIT 1")).fetchone()
    if tab:
        await c.execute("UPDATE tab_shop SET ten_tab_shop='Nguyên Tinh',dia_diem_id=?,type_vp_id=NULL,menu_key='mua_nguyen_tinh_shop',thu_tu=1,is_active=1 WHERE id_tab_shop=?", (loc_id, int(tab['id_tab_shop'])))
    else:
        await c.execute("INSERT INTO tab_shop(key,ten_tab_shop,dia_diem_id,type_vp_id,menu_key,thu_tu,is_active) VALUES('nguyen_tinh_shop','Nguyên Tinh',?,NULL,'mua_nguyen_tinh_shop',1,1)", (loc_id,))

    await c.execute("INSERT INTO cau_hinh(key,value) VALUES('v65_nguyen_tinh_thuong_hoi','1') ON CONFLICT(key) DO UPDATE SET value='1'")
    await c.commit()
