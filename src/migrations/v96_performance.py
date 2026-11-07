"""V96: index truy vấn nóng + tối ưu SQLite an toàn."""

async def init_v96(db):
    c = db._conn
    statements = [
        "CREATE INDEX IF NOT EXISTS idx_player_realm_exp ON nguoi_choi(cultivation_realm_id,cultivation_stage,cultivation_exp DESC)",
        "CREATE INDEX IF NOT EXISTS idx_player_map ON nguoi_choi(ban_do_hien_tai_id,user_id)",
        "CREATE INDEX IF NOT EXISTS idx_player_sect_online ON nguoi_choi(mon_phai_id,last_online DESC)",
        "CREATE INDEX IF NOT EXISTS idx_account_admin_ban ON web_tai_khoan(is_admin,is_banned,user_id)",
        "CREATE INDEX IF NOT EXISTS idx_private_sender_time ON chat_rieng(nguoi_gui,created_at DESC,id DESC)",
        "CREATE INDEX IF NOT EXISTS idx_world_chat_user_time ON chat_the_gioi(user_id,created_at DESC,id DESC)",
        "CREATE INDEX IF NOT EXISTS idx_trade_expire_state ON giao_dich_phien(trang_thai,expires_at,id)",
        "CREATE INDEX IF NOT EXISTS idx_pvp_active_player1 ON pvp_tran_dau(trang_thai,player_1)",
        "CREATE INDEX IF NOT EXISTS idx_pvp_active_player2 ON pvp_tran_dau(trang_thai,player_2)",
    ]
    tables = {r['name'] for r in await (await c.execute("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()}
    for sql in statements:
        # Tên bảng là token thứ 6 sau "... ON"; nếu migration cũ chưa tạo bảng thì bỏ qua.
        try:
            table = sql.split(' ON ', 1)[1].split('(', 1)[0].strip()
            if table in tables:
                await c.execute(sql)
        except Exception:
            # Index tối ưu không được phép làm server không khởi động.
            pass
    try:
        await c.execute('PRAGMA optimize')
    except Exception:
        pass
    await c.commit()
