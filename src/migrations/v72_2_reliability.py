from __future__ import annotations

import time

VERSION = 722


async def _table_exists(c, name: str) -> bool:
    return bool(await (await c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,))).fetchone())


async def init_v72_2(db):
    """V72.2 Reliability Hardening.

    - sửa dữ liệu player bất hợp lệ ở các cột lõi;
    - chống stock âm ngay ở tầng SQLite;
    - chống một player có nhiều phiên giao dịch hoạt động;
    - thêm index cho các truy vấn trạng thái/lịch sử nóng.
    """
    c = db._conn
    # Các migration trước có thể vừa ALTER TABLE nguoi_choi; làm mới cache hot-path.
    if hasattr(db, '_player_columns_cache'):
        db._player_columns_cache = None

    # 1) Sanitize các JSON 1:1 quan trọng của player. Chỉ chạm cột chắc chắn là LIST.
    cols = {str(r['name']) for r in await (await c.execute('PRAGMA table_info(nguoi_choi)')).fetchall()}
    list_json_cols = (
        'nhan_khong_gian', 'da_trang_bi', 'cong_thuc_da_hoc', 'cong_thuc_dan_da_biet',
        'kn_nguoi_choi', 'kn_da_trang_bi', 'linh_can_chi_tiet_json',
        'hanh_trinh_khoi_dao_claimed_json',
    )
    for name in list_json_cols:
        if name in cols:
            try:
                await c.execute(
                    f"UPDATE nguoi_choi SET {name}='[]' WHERE {name} IS NULL OR TRIM({name})='' OR json_valid({name})=0"
                )
            except Exception:
                # SQLite build thiếu JSON1: chỉ sửa NULL/rỗng, không phá dữ liệu đang có.
                await c.execute(f"UPDATE nguoi_choi SET {name}='[]' WHERE {name} IS NULL OR TRIM({name})='' ")

    # 2) Clamp trạng thái player để lỗi/crash giữa lúc ghi không tạo chỉ số âm hoặc vượt max.
    updates = []
    if 'hp_max' in cols: updates.append('hp_max=MAX(1,COALESCE(hp_max,1))')
    if 'hp' in cols: updates.append('hp=MAX(0,COALESCE(hp,0))')
    if 'noi_nang_max' in cols: updates.append('noi_nang_max=MAX(0,COALESCE(noi_nang_max,0))')
    if 'noi_nang' in cols: updates.append('noi_nang=MAX(0,COALESCE(noi_nang,0))')
    if 'linh_thach' in cols: updates.append('linh_thach=MAX(0,COALESCE(linh_thach,0))')
    if 'cultivation_stage' in cols: updates.append('cultivation_stage=MIN(9,MAX(1,COALESCE(cultivation_stage,1)))')
    if 'cultivation_exp' in cols: updates.append('cultivation_exp=MAX(0,COALESCE(cultivation_exp,0))')
    if 'inventory_version' in cols: updates.append('inventory_version=MAX(0,COALESCE(inventory_version,0))')
    if 'dao_tam_toi_da' in cols: updates.append('dao_tam_toi_da=MAX(1,COALESCE(dao_tam_toi_da,1000))')
    if 'dao_tam' in cols and 'dao_tam_toi_da' in cols: updates.append('dao_tam=MIN(MAX(0,COALESCE(dao_tam,0)),MAX(1,COALESCE(dao_tam_toi_da,1000)))')
    if 'than_thuc_toi_da' in cols: updates.append('than_thuc_toi_da=MAX(0,COALESCE(than_thuc_toi_da,0))')
    if 'than_thuc' in cols and 'than_thuc_toi_da' in cols: updates.append('than_thuc=MIN(MAX(0,COALESCE(than_thuc,0)),MAX(0,COALESCE(than_thuc_toi_da,0)))')
    if 'nguyen_than_cap' in cols: updates.append('nguyen_than_cap=MIN(10,MAX(0,COALESCE(nguyen_than_cap,0)))')
    if 'nguyen_than_exp' in cols: updates.append('nguyen_than_exp=MAX(0,COALESCE(nguyen_than_exp,0))')
    if 'khi_van' in cols: updates.append('khi_van=MAX(0,COALESCE(khi_van,0))')
    if 'nghiep_luc' in cols: updates.append('nghiep_luc=MAX(0,COALESCE(nghiep_luc,0))')
    if updates:
        await c.execute('UPDATE nguoi_choi SET ' + ','.join(updates))

    # 3) Dọn stock legacy âm trước khi bật trigger bảo vệ.
    for table in ('shop_thanh_stock', 'shop_nguoi_choi_ban'):
        if await _table_exists(c, table):
            await c.execute(f'UPDATE {table} SET so_luong_con=MAX(0,COALESCE(so_luong_con,0))')

    if await _table_exists(c, 'shop_thanh_stock'):
        await c.executescript('''
        DROP TRIGGER IF EXISTS trg_shop_thanh_stock_nonnegative_insert;
        DROP TRIGGER IF EXISTS trg_shop_thanh_stock_nonnegative_update;
        CREATE TRIGGER trg_shop_thanh_stock_nonnegative_insert
        BEFORE INSERT ON shop_thanh_stock
        WHEN NEW.so_luong_con < 0
        BEGIN SELECT RAISE(ABORT,'Stock thành trì không thể âm'); END;
        CREATE TRIGGER trg_shop_thanh_stock_nonnegative_update
        BEFORE UPDATE OF so_luong_con ON shop_thanh_stock
        WHEN NEW.so_luong_con < 0
        BEGIN SELECT RAISE(ABORT,'Stock thành trì không thể âm'); END;
        ''')
    if await _table_exists(c, 'shop_nguoi_choi_ban'):
        await c.executescript('''
        DROP TRIGGER IF EXISTS trg_shop_player_stock_nonnegative_insert;
        DROP TRIGGER IF EXISTS trg_shop_player_stock_nonnegative_update;
        CREATE TRIGGER trg_shop_player_stock_nonnegative_insert
        BEFORE INSERT ON shop_nguoi_choi_ban
        WHEN NEW.so_luong_con < 0
        BEGIN SELECT RAISE(ABORT,'Stock ký bán không thể âm'); END;
        CREATE TRIGGER trg_shop_player_stock_nonnegative_update
        BEFORE UPDATE OF so_luong_con ON shop_nguoi_choi_ban
        WHEN NEW.so_luong_con < 0
        BEGIN SELECT RAISE(ABORT,'Stock ký bán không thể âm'); END;
        ''')

    # 4) Một người chỉ được tham gia một phiên giao dịch đang hoạt động.
    if await _table_exists(c, 'giao_dich_phien'):
        # Nếu DB legacy có trùng, giữ phiên mới nhất và hủy các phiên cũ trước khi bật trigger.
        rows = await (await c.execute("SELECT id,nguoi_1,nguoi_2 FROM giao_dich_phien WHERE trang_thai IN ('cho_phan_hoi','dang_giao_dich') ORDER BY id DESC")).fetchall()
        seen = set(); now = int(time.time())
        for r in rows:
            participants = {int(r['nguoi_1']), int(r['nguoi_2'])}
            if participants & seen:
                await c.execute("UPDATE giao_dich_phien SET trang_thai='da_huy',xac_nhan_1=0,xac_nhan_2=0,updated_at=?,expires_at=0 WHERE id=?", (now, int(r['id'])))
            else:
                seen |= participants
        await c.executescript('''
        DROP TRIGGER IF EXISTS trg_trade_single_active_insert;
        DROP TRIGGER IF EXISTS trg_trade_single_active_update;
        CREATE TRIGGER trg_trade_single_active_insert
        BEFORE INSERT ON giao_dich_phien
        WHEN NEW.trang_thai IN ('cho_phan_hoi','dang_giao_dich') AND EXISTS(
          SELECT 1 FROM giao_dich_phien g
          WHERE g.trang_thai IN ('cho_phan_hoi','dang_giao_dich')
            AND (g.nguoi_1 IN (NEW.nguoi_1,NEW.nguoi_2) OR g.nguoi_2 IN (NEW.nguoi_1,NEW.nguoi_2))
        )
        BEGIN SELECT RAISE(ABORT,'Người chơi đang có phiên giao dịch khác'); END;
        CREATE TRIGGER trg_trade_single_active_update
        BEFORE UPDATE OF trang_thai,nguoi_1,nguoi_2 ON giao_dich_phien
        WHEN NEW.trang_thai IN ('cho_phan_hoi','dang_giao_dich') AND EXISTS(
          SELECT 1 FROM giao_dich_phien g
          WHERE g.id<>NEW.id AND g.trang_thai IN ('cho_phan_hoi','dang_giao_dich')
            AND (g.nguoi_1 IN (NEW.nguoi_1,NEW.nguoi_2) OR g.nguoi_2 IN (NEW.nguoi_1,NEW.nguoi_2))
        )
        BEGIN SELECT RAISE(ABORT,'Người chơi đang có phiên giao dịch khác'); END;
        ''')

    # 5) Index cho các màn hình/status được gọi nhiều.
    for sql in (
        "CREATE INDEX IF NOT EXISTS idx_ky_ngo_user_status_time ON nguoi_choi_ky_ngo(user_id,trang_thai,triggered_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_tam_ma_user_status_time ON tam_ma_thu_thach(user_id,trang_thai,created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_thien_kiep_user_status_time ON thien_kiep_thu_thach(user_id,trang_thai,created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_than_hon_log_user_time ON than_hon_nhat_ky(user_id,created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_luyen_dan_player_time ON lich_su_luyen_dan(player_id,created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_luyen_khi_player_time ON lich_su_luyen_khi(player_id,created_at DESC)",
        "CREATE INDEX IF NOT EXISTS idx_trade_active_expire ON giao_dich_phien(trang_thai,expires_at,id)",
        "CREATE INDEX IF NOT EXISTS idx_shop_stock_lookup ON shop_thanh_stock(cycle_key,thanh_id,tab_id,so_luong_con,id)",
    ):
        try:
            await c.execute(sql)
        except Exception:
            pass

    await c.execute(
        'INSERT OR REPLACE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)',
        (VERSION, 'v72_2_reliability_hardening', int(time.time()))
    )
    await c.commit()
    return {'version': VERSION}
