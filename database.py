"""
Quản lý toàn bộ truy vấn database cho bot tu tiên.
Dùng aiosqlite để không block event loop của discord.py khi đọc/ghi.
"""

import time
import random
import datetime
import json
import aiosqlite
import config
from config import (
    DATABASE_PATH, CANH_GIOI, LINH_CAN, PHA_CANH_DAN_BONUS_TOI_DA,
    THANH_TUU, TRANG_BI, KY_NANG, KY_NANG_CAP_TOI_DA,
)


class Database:
    def __init__(self, path: str = DATABASE_PATH):
        self.path = path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self):
        self._conn = await aiosqlite.connect(self.path)
        self._conn.row_factory = aiosqlite.Row
        await self._create_tables()

    async def close(self):
        if self._conn:
            await self._conn.close()

    async def _create_tables(self):
        await self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS nguoi_choi (
                user_id         INTEGER PRIMARY KEY,
                ten             TEXT NOT NULL,
                tu_vi           INTEGER NOT NULL DEFAULT 0,
                canh_gioi_idx   INTEGER NOT NULL DEFAULT 0,
                linh_thach      INTEGER NOT NULL DEFAULT 0,
                hp              INTEGER NOT NULL DEFAULT 100,
                hp_max          INTEGER NOT NULL DEFAULT 100,
                atk             INTEGER NOT NULL DEFAULT 10,
                def             INTEGER NOT NULL DEFAULT 5,
                last_tuluyen    INTEGER NOT NULL DEFAULT 0,
                last_danhquai   INTEGER NOT NULL DEFAULT 0,
                dong_gop        INTEGER NOT NULL DEFAULT 0,
                mon_phai_id     INTEGER,
                created_at      INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS mon_phai (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                ten             TEXT NOT NULL UNIQUE,
                chu_nhan_id     INTEGER NOT NULL,
                created_at      INTEGER NOT NULL,
                kho_linh_thach  INTEGER NOT NULL DEFAULT 0,
                buff_het_han    INTEGER NOT NULL DEFAULT 0,
                danh_hieu       TEXT NOT NULL DEFAULT '',
                danh_hieu_het_han INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS nhiem_vu_ngay (
                user_id         INTEGER NOT NULL,
                ngay            TEXT NOT NULL,
                tuluyen_count   INTEGER NOT NULL DEFAULT 0,
                danhquai_count  INTEGER NOT NULL DEFAULT 0,
                da_nhan         TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (user_id, ngay)
            );

            CREATE TABLE IF NOT EXISTS nhiem_vu_tuan (
                user_id         INTEGER NOT NULL,
                tuan            TEXT NOT NULL,
                tuluyen_count   INTEGER NOT NULL DEFAULT 0,
                danhquai_count  INTEGER NOT NULL DEFAULT 0,
                da_nhan         TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (user_id, tuan)
            );

            CREATE TABLE IF NOT EXISTS doi_lu_de_nghi (
                nguoi_gui   INTEGER NOT NULL,
                nguoi_nhan  INTEGER NOT NULL,
                created_at  INTEGER NOT NULL,
                PRIMARY KEY (nguoi_gui, nguoi_nhan)
            );

            CREATE TABLE IF NOT EXISTS tong_mon_chien (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                mon_phai_a  INTEGER NOT NULL,
                mon_phai_b  INTEGER NOT NULL,
                bat_dau     INTEGER NOT NULL,
                ket_thuc    INTEGER NOT NULL,
                diem_a      INTEGER NOT NULL DEFAULT 0,
                diem_b      INTEGER NOT NULL DEFAULT 0,
                da_ket_thuc INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS thien_kiep (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                bat_dau             INTEGER NOT NULL,
                ket_thuc            INTEGER NOT NULL,
                da_co_nguoi_thang   INTEGER NOT NULL DEFAULT 0,
                nguoi_thang_id      INTEGER
            );

            CREATE TABLE IF NOT EXISTS broadcast_chat (
                chat_id     INTEGER PRIMARY KEY,
                updated_at  INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS su_kien (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                ten             TEXT NOT NULL,
                mo_ta           TEXT NOT NULL DEFAULT '',
                he_so_tuvi      REAL NOT NULL DEFAULT 1.0,
                he_so_linhthach REAL NOT NULL DEFAULT 1.0,
                bat_dau         INTEGER NOT NULL,
                ket_thuc        INTEGER NOT NULL,
                tao_boi         INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS vat_pham_so_huu (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id         INTEGER NOT NULL,
                vat_pham_key    TEXT NOT NULL,
                da_trang_bi     INTEGER NOT NULL DEFAULT 0,
                nhan_luc        INTEGER NOT NULL,
                so_luong        INTEGER NOT NULL DEFAULT 1,
                cuong_hoa_cap   INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS bicanh_state (
                user_id INTEGER PRIMARY KEY,
                tang INTEGER NOT NULL DEFAULT 0,
                quai INTEGER NOT NULL DEFAULT 0,
                quai_hp INTEGER NOT NULL DEFAULT 0,
                quai_hp_max INTEGER NOT NULL DEFAULT 0,
                player_hp INTEGER NOT NULL DEFAULT 0,
                buff_json TEXT NOT NULL DEFAULT '[]',
                inventory_json TEXT NOT NULL DEFAULT '{}',
                updated_at INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS danh_hieu_dinh_nghia (
                key TEXT PRIMARY KEY, ten TEXT NOT NULL, mo_ta TEXT NOT NULL DEFAULT '',
                atk REAL NOT NULL DEFAULT 0, def REAL NOT NULL DEFAULT 0, hp REAL NOT NULL DEFAULT 0,
                stat_json TEXT NOT NULL DEFAULT '{}', enabled INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS ky_nang_nguoi_choi (
                user_id       INTEGER NOT NULL,
                ky_nang_key   TEXT NOT NULL,
                cap_do        INTEGER NOT NULL DEFAULT 0,
                last_su_dung  INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (user_id, ky_nang_key)
            );

            CREATE TABLE IF NOT EXISTS ky_nang_dinh_nghia (
                key                 TEXT PRIMARY KEY,
                ten                 TEXT NOT NULL,
                kha_nang            INTEGER NOT NULL CHECK (kha_nang BETWEEN 0 AND 4),
                chi_so_su_dung      TEXT NOT NULL,
                thong_so            REAL NOT NULL DEFAULT 1,
                canh_gioi_yeu_cau   INTEGER NOT NULL DEFAULT 0,
                hoi_chieu           INTEGER NOT NULL DEFAULT 0,
                mo_ta               TEXT NOT NULL DEFAULT '',
                enabled             INTEGER NOT NULL DEFAULT 1,
                created_at          INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS cau_hinh (
                key     TEXT PRIMARY KEY,
                value   TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS mon_phai_don_xin (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                mon_phai_id INTEGER NOT NULL,
                user_id     INTEGER NOT NULL,
                created_at  INTEGER NOT NULL,
                UNIQUE(mon_phai_id, user_id)
            );

            CREATE TABLE IF NOT EXISTS vat_pham_dinh_nghia (
                id_so               INTEGER PRIMARY KEY AUTOINCREMENT,
                key                 TEXT NOT NULL UNIQUE,
                ten                 TEXT NOT NULL,
                loai                TEXT NOT NULL,
                do_hiem             TEXT NOT NULL,
                atk_bonus           INTEGER NOT NULL DEFAULT 0,
                def_bonus           INTEGER NOT NULL DEFAULT 0,
                hp_bonus            INTEGER NOT NULL DEFAULT 0,
                canh_gioi_yeu_cau   INTEGER NOT NULL DEFAULT 0,
                trong_so            INTEGER NOT NULL DEFAULT 50,
                gia_ban             INTEGER NOT NULL DEFAULT 20,
                tao_boi_admin       INTEGER NOT NULL DEFAULT 0,
                drop_rate           REAL NOT NULL DEFAULT 1.0,
                admin_only          INTEGER NOT NULL DEFAULT 0,
                hidden              INTEGER NOT NULL DEFAULT 0
            );
            """
        )
        await self._conn.commit()
        await self._migrate_them_cot()

    async def _migrate_them_cot(self):
        """Thêm cột mới vào database cũ (tạo trước khi có tính năng đánh quái/tông môn)."""
        cursor = await self._conn.execute("PRAGMA table_info(nguoi_choi)")
        cols = {row["name"] for row in await cursor.fetchall()}

        if "last_danhquai" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN last_danhquai INTEGER NOT NULL DEFAULT 0"
            )
        if "dong_gop" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN dong_gop INTEGER NOT NULL DEFAULT 0"
            )
        if "linh_can" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN linh_can TEXT"
            )
        if "last_daotoa" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN last_daotoa INTEGER NOT NULL DEFAULT 0"
            )
        if "dot_pha_bonus" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN dot_pha_bonus REAL NOT NULL DEFAULT 0"
            )
        if "tong_tuluyen" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN tong_tuluyen INTEGER NOT NULL DEFAULT 0"
            )
        if "tong_danhquai_thang" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN tong_danhquai_thang INTEGER NOT NULL DEFAULT 0"
            )
        if "danh_hieu_dat_duoc" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN danh_hieu_dat_duoc TEXT NOT NULL DEFAULT ''"
            )
        if "tu_vi_tuan" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN tu_vi_tuan INTEGER NOT NULL DEFAULT 0"
            )
        if "tuan_hien_tai" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN tuan_hien_tai TEXT NOT NULL DEFAULT ''"
            )
        if "nhiem_vu_chinh_idx" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN nhiem_vu_chinh_idx INTEGER NOT NULL DEFAULT 0"
            )
        if "nhiem_vu_chinh_tien_do" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN nhiem_vu_chinh_tien_do INTEGER NOT NULL DEFAULT 0"
            )
        if "doi_lu_id" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN doi_lu_id INTEGER"
            )
        if "diem_ky_nang" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN diem_ky_nang INTEGER NOT NULL DEFAULT 0"
            )
        if "last_hp_regen" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN last_hp_regen INTEGER NOT NULL DEFAULT 0"
            )
        if "debuff_atk_phan_tram" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN debuff_atk_phan_tram REAL NOT NULL DEFAULT 0"
            )
        if "debuff_het_han" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN debuff_het_han INTEGER NOT NULL DEFAULT 0"
            )
        if "bicanh_tang_hien_tai" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN bicanh_tang_hien_tai INTEGER NOT NULL DEFAULT 0"
            )
        if "bicanh_ngay" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN bicanh_ngay TEXT NOT NULL DEFAULT ''"
            )
        if "bicanh_luot_da_dung" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN bicanh_luot_da_dung INTEGER NOT NULL DEFAULT 0"
            )
        if "bicanh_tu_vi_tich_luy" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN bicanh_tu_vi_tich_luy INTEGER NOT NULL DEFAULT 0"
            )
        if "bicanh_linhthach_tich_luy" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN bicanh_linhthach_tich_luy INTEGER NOT NULL DEFAULT 0"
            )
        if "danh_hieu_dang_dung" not in cols:
            await self._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN danh_hieu_dang_dung TEXT NOT NULL DEFAULT ''")
        # Migration danh hiệu: bảo đảm các cột stat riêng tồn tại cả với DB tạo từ bản cũ.
        cur_dh = await self._conn.execute("PRAGMA table_info(danh_hieu_dinh_nghia)")
        cols_dh = {row[1] for row in await cur_dh.fetchall()}
        for col, definition in (("atk", "REAL NOT NULL DEFAULT 0"), ("def", "REAL NOT NULL DEFAULT 0"), ("hp", "REAL NOT NULL DEFAULT 0"), ("stat_json", "TEXT NOT NULL DEFAULT '{}'"), ("enabled", "INTEGER NOT NULL DEFAULT 1")):
            if col not in cols_dh:
                await self._conn.execute(f"ALTER TABLE danh_hieu_dinh_nghia ADD COLUMN {col} {definition}")
        # Migration inventory: các DB cũ mặc định 1 món / record.
        cursor_vpi = await self._conn.execute("PRAGMA table_info(vat_pham_so_huu)")
        cols_vpi = {row["name"] for row in await cursor_vpi.fetchall()}
        if "so_luong" not in cols_vpi:
            await self._conn.execute("ALTER TABLE vat_pham_so_huu ADD COLUMN so_luong INTEGER NOT NULL DEFAULT 1")
        if "cuong_hoa_cap" not in cols_vpi:
            await self._conn.execute("ALTER TABLE vat_pham_so_huu ADD COLUMN cuong_hoa_cap INTEGER NOT NULL DEFAULT 0")
        cursor_kn = await self._conn.execute("PRAGMA table_info(ky_nang_nguoi_choi)")
        cols_kn = {row["name"] for row in await cursor_kn.fetchall()}
        if "last_su_dung" not in cols_kn:
            await self._conn.execute(
                "ALTER TABLE ky_nang_nguoi_choi ADD COLUMN last_su_dung INTEGER NOT NULL DEFAULT 0"
            )

        cursor_d = await self._conn.execute("PRAGMA table_info(vat_pham_dinh_nghia)")
        cols_d = {row["name"] for row in await cursor_d.fetchall()}
        if "drop_rate" not in cols_d: await self._conn.execute("ALTER TABLE vat_pham_dinh_nghia ADD COLUMN drop_rate REAL NOT NULL DEFAULT 1.0")
        if "admin_only" not in cols_d: await self._conn.execute("ALTER TABLE vat_pham_dinh_nghia ADD COLUMN admin_only INTEGER NOT NULL DEFAULT 0")
        if "hidden" not in cols_d: await self._conn.execute("ALTER TABLE vat_pham_dinh_nghia ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0")
        await self._conn.commit()

        # Migration riêng cho bảng mon_phai (tông môn chiến / kho / danh hiệu)
        cursor_mp = await self._conn.execute("PRAGMA table_info(mon_phai)")
        cols_mp = {row["name"] for row in await cursor_mp.fetchall()}
        if "kho_linh_thach" not in cols_mp:
            await self._conn.execute(
                "ALTER TABLE mon_phai ADD COLUMN kho_linh_thach INTEGER NOT NULL DEFAULT 0"
            )
        if "buff_het_han" not in cols_mp:
            await self._conn.execute(
                "ALTER TABLE mon_phai ADD COLUMN buff_het_han INTEGER NOT NULL DEFAULT 0"
            )
        if "danh_hieu" not in cols_mp:
            await self._conn.execute(
                "ALTER TABLE mon_phai ADD COLUMN danh_hieu TEXT NOT NULL DEFAULT ''"
            )
        if "danh_hieu_het_han" not in cols_mp:
            await self._conn.execute(
                "ALTER TABLE mon_phai ADD COLUMN danh_hieu_het_han INTEGER NOT NULL DEFAULT 0"
            )
        if "yeu_cau_duyet" not in cols_mp:
            await self._conn.execute(
                "ALTER TABLE mon_phai ADD COLUMN yeu_cau_duyet INTEGER NOT NULL DEFAULT 0"
            )
        await self._conn.commit()

        # Backfill cho người chơi tạo trước khi có hệ thống thiên phú / đả tọa
        cursor = await self._conn.execute(
            "SELECT user_id, created_at FROM nguoi_choi WHERE linh_can IS NULL OR linh_can = ''"
        )
        can_backfill = await cursor.fetchall()
        for row in can_backfill:
            linh_can_key = random.choice(list(LINH_CAN.keys()))
            await self._conn.execute(
                """UPDATE nguoi_choi
                   SET linh_can = ?,
                       last_daotoa = CASE WHEN last_daotoa = 0 THEN ? ELSE last_daotoa END
                   WHERE user_id = ?""",
                (linh_can_key, row["created_at"], row["user_id"]),
            )
        if can_backfill:
            await self._conn.commit()

        # Bù 1 LẦN DUY NHẤT: trước đây bonus ATK/DEF/HP theo cảnh giới chỉ được tính "ảo"
        # lúc combat, chưa từng cộng thật vào chỉ số nhân vật. Migrate này cộng bù đúng phần
        # người chơi đã đột phá đạt được, đánh dấu bằng cờ trong cau_hinh để không lặp lại.
        cursor_co = await self._conn.execute(
            "SELECT value FROM cau_hinh WHERE key = 'da_bu_chi_so_dot_pha_v1'"
        )
        da_bu = await cursor_co.fetchone()
        if da_bu is None:
            cursor_all = await self._conn.execute(
                "SELECT user_id, canh_gioi_idx FROM nguoi_choi WHERE canh_gioi_idx > 0"
            )
            danh_sach_can_bu = await cursor_all.fetchall()
            for row in danh_sach_can_bu:
                idx = min(row["canh_gioi_idx"], len(CANH_GIOI) - 1)
                canh_gioi = CANH_GIOI[idx]
                await self._conn.execute(
                    """UPDATE nguoi_choi
                       SET atk = atk + ?, def = def + ?, hp_max = hp_max + ?, hp = hp + ?
                       WHERE user_id = ?""",
                    (canh_gioi["atk_bonus"], canh_gioi["def_bonus"], canh_gioi["hp_bonus"],
                     canh_gioi["hp_bonus"], row["user_id"]),
                )
            await self._conn.execute(
                "INSERT INTO cau_hinh (key, value) VALUES ('da_bu_chi_so_dot_pha_v1', '1')"
            )
            await self._conn.commit()

        # Bù 1 LẦN DUY NHẤT: khởi tạo bảng vat_pham_dinh_nghia từ 108 món trang bị gốc sinh
        # bằng công thức trong config.py. Từ đây về sau, TOÀN BỘ trang bị (kể cả 108 món gốc)
        # đều đọc/ghi qua bảng này — cho phép admin thêm/sửa đạo cụ trực tiếp từ panel mà
        # không cần sửa code.
        cursor_vp = await self._conn.execute(
            "SELECT value FROM cau_hinh WHERE key = 'da_khoi_tao_vat_pham_dinh_nghia_v1'"
        )
        da_khoi_tao_vp = await cursor_vp.fetchone()
        if da_khoi_tao_vp is None:
            for t in TRANG_BI:
                await self._conn.execute(
                    """INSERT OR IGNORE INTO vat_pham_dinh_nghia
                       (key, ten, loai, do_hiem, atk_bonus, def_bonus, hp_bonus,
                        canh_gioi_yeu_cau, trong_so, gia_ban, tao_boi_admin)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
                    (t["key"], t["ten"], t["loai"], t["do_hiem"], t["atk_bonus"],
                     t["def_bonus"], t["hp_bonus"], t["canh_gioi_yeu_cau"], t["trong_so"], t["gia_ban"]),
                )
            await self._conn.execute(
                "INSERT INTO cau_hinh (key, value) VALUES ('da_khoi_tao_vat_pham_dinh_nghia_v1', '1')"
            )
            await self._conn.commit()
        # Item consumable mặc định cho hệ thống stack/cường hóa.
        await self._conn.execute("INSERT OR IGNORE INTO vat_pham_dinh_nghia (key,ten,loai,do_hiem,gia_ban,drop_rate) VALUES ('da_cuong_hoa','Đá Cường Hóa','vat_pham','Linh',50,1.0)")
        await self._conn.execute("INSERT OR IGNORE INTO vat_pham_dinh_nghia (key,ten,loai,do_hiem,gia_ban,drop_rate) VALUES ('hoi_mau_dan','Hồi Máu Đan','vat_pham','Phàm',20,1.0)")
        for tt in THANH_TUU:
            await self._conn.execute("INSERT OR IGNORE INTO danh_hieu_dinh_nghia(key,ten,mo_ta) VALUES(?,?,?)",(tt["id"],tt["ten"],f"Thành tựu: {tt['muc_tieu']} {tt['loai']}"))
        await self._conn.commit()

    # ---------- Người chơi ----------

    async def get_player(self, user_id: int) -> aiosqlite.Row | None:
        cursor = await self._conn.execute(
            "SELECT * FROM nguoi_choi WHERE user_id = ?", (user_id,)
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        return await self._ap_dung_hoi_phuc_hp(row)

    async def _ap_dung_hoi_phuc_hp(self, row: aiosqlite.Row) -> aiosqlite.Row:
        """Hồi máu thụ động HOI_PHUC_HP_MOI_PHUT HP/phút, tính theo thời gian trôi qua
        kể từ lần cuối được tính (last_hp_regen), áp dụng mỗi lần đọc thông tin người chơi."""
        if row["hp"] >= row["hp_max"]:
            return row

        now = int(time.time())
        phut_troi_qua = (now - row["last_hp_regen"]) // 60
        if phut_troi_qua <= 0:
            return row

        hoi = phut_troi_qua * config.HOI_PHUC_HP_MOI_PHUT
        hp_moi = min(row["hp_max"], row["hp"] + hoi)
        last_moi = row["last_hp_regen"] + phut_troi_qua * 60

        await self._conn.execute(
            "UPDATE nguoi_choi SET hp = ?, last_hp_regen = ? WHERE user_id = ?",
            (hp_moi, last_moi, row["user_id"]),
        )
        await self._conn.commit()

        cursor = await self._conn.execute(
            "SELECT * FROM nguoi_choi WHERE user_id = ?", (row["user_id"],)
        )
        return await cursor.fetchone()

    async def create_player(self, user_id: int, ten: str) -> aiosqlite.Row:
        now = int(time.time())
        # Chọn Đơn/Song/Tam linh căn bằng rate lưu trong cau_hinh, tương thích người chơi cũ.
        loai_rates={
            "don": await self.get_cau_hinh_float("linh_can_rate_don", 0.80),
            "song": await self.get_cau_hinh_float("linh_can_rate_song", 0.18),
            "tam": await self.get_cau_hinh_float("linh_can_rate_tam", 0.02),
        }
        loai=random.choices(list(loai_rates), weights=[max(0,v) for v in loai_rates.values()], k=1)[0] if sum(max(0,v) for v in loai_rates.values())>0 else "don"
        keys=list(LINH_CAN.keys())
        weights=[max(0,await self.get_cau_hinh_float(f"linh_can_rate_{k}",0.20)) for k in keys]
        if loai=="don": chosen=[random.choices(keys,weights=weights,k=1)[0]]
        else:
            n=2 if loai=="song" else 3; chosen=random.sample(keys,n)
        linh_can_key="+".join(chosen)
        lcs=[]
        for k in chosen:
            base=LINH_CAN[k].copy()
            base["atk_bonus"]=await self.get_cau_hinh_float(f"linhcan_{k}_atk",base.get("atk_bonus",0))
            base["def_bonus"]=await self.get_cau_hinh_float(f"linhcan_{k}_def",base.get("def_bonus",0))
            base["hp_bonus"]=await self.get_cau_hinh_float(f"linhcan_{k}_hp",base.get("hp_bonus",0))
            lcs.append(base)
        lc={"atk_bonus":sum(x.get("atk_bonus",0) for x in lcs),"def_bonus":sum(x.get("def_bonus",0) for x in lcs),"hp_bonus":sum(x.get("hp_bonus",0) for x in lcs)}
        # Chỉ số linh căn cộng dồn; các effect nâng cao có thể lưu trong cau_hinh JSON về sau.
        if loai=="song":
            lc["atk_bonus"]*=0.85; lc["def_bonus"]*=0.85; lc["hp_bonus"]*=0.85
        elif loai=="tam":
            lc["atk_bonus"]*=0.70; lc["def_bonus"]*=0.70; lc["hp_bonus"]*=0.70
        atk = int(round(10 * (1 + lc.get("atk_bonus", 0))))
        def_ = int(round(5 * (1 + lc.get("def_bonus", 0))))
        hp_max = int(round(100 * (1 + lc.get("hp_bonus", 0))))

        await self._conn.execute(
            """INSERT INTO nguoi_choi
               (user_id, ten, created_at, linh_can, last_daotoa, last_hp_regen, atk, def, hp, hp_max)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (user_id, ten, now, linh_can_key, now, now, atk, def_, hp_max, hp_max),
        )
        await self._conn.commit()
        return await self.get_player(user_id)

    async def get_or_create_player(self, user_id: int, ten: str) -> aiosqlite.Row:
        player = await self.get_player(user_id)
        if player is None:
            player = await self.create_player(user_id, ten)
        return player

    async def update_tuluyen(self, user_id: int, tu_vi_them: int, linh_thach_them: int):
        await self._conn.execute(
            """UPDATE nguoi_choi
               SET tu_vi = tu_vi + ?,
                   linh_thach = linh_thach + ?,
                   last_tuluyen = ?
               WHERE user_id = ?""",
            (tu_vi_them, linh_thach_them, int(time.time()), user_id),
        )
        await self._conn.commit()

    async def set_canh_gioi(self, user_id: int, idx: int):
        await self._conn.execute(
            "UPDATE nguoi_choi SET canh_gioi_idx = ? WHERE user_id = ?",
            (idx, user_id),
        )
        await self._conn.commit()

    async def cong_chi_so_dot_pha(self, user_id: int, delta_atk: int, delta_def: int, delta_hp: int):
        """Cộng THẲNG vào ATK/DEF/HP tối đa thật của nhân vật (không phải bonus ảo tính lúc
        combat) — gọi ngay sau khi đột phá thành công. HP hiện tại cũng tăng theo HP tối đa
        mới (đột phá xong tràn đầy sinh lực)."""
        await self._conn.execute(
            """UPDATE nguoi_choi
               SET atk = atk + ?, def = def + ?, hp_max = hp_max + ?, hp = hp + ?
               WHERE user_id = ?""",
            (delta_atk, delta_def, delta_hp, delta_hp, user_id),
        )
        await self._conn.commit()

    async def apply_hinh_phat(self, user_id: int, tu_vi_mat: int):
        await self._conn.execute(
            """UPDATE nguoi_choi
               SET tu_vi = MAX(0, tu_vi - ?)
               WHERE user_id = ?""",
            (tu_vi_mat, user_id),
        )
        await self._conn.commit()

    async def apply_sat_thuong(self, user_id: int, hp_mat: int):
        await self._conn.execute(
            """UPDATE nguoi_choi
               SET hp = MAX(1, hp - ?)
               WHERE user_id = ?""",
            (hp_mat, user_id),
        )
        await self._conn.commit()

    async def heal_full(self, user_id: int):
        await self._conn.execute(
            "UPDATE nguoi_choi SET hp = hp_max WHERE user_id = ?", (user_id,)
        )
        await self._conn.commit()

    async def heal_them(self, user_id: int, so_luong: int):
        await self._conn.execute(
            "UPDATE nguoi_choi SET hp = MIN(hp_max, hp + ?) WHERE user_id = ?",
            (so_luong, user_id),
        )
        await self._conn.commit()

    async def dat_last_danhquai(self, user_id: int, timestamp: int):
        await self._conn.execute(
            "UPDATE nguoi_choi SET last_danhquai = ? WHERE user_id = ?", (timestamp, user_id)
        )
        await self._conn.commit()

    async def get_top_tu_vi(self, limit: int = 10) -> list[aiosqlite.Row]:
        if config.ADMIN_USER_IDS:
            placeholder = ",".join("?" * len(config.ADMIN_USER_IDS))
            cursor = await self._conn.execute(
                f"SELECT * FROM nguoi_choi WHERE user_id NOT IN ({placeholder}) "
                f"ORDER BY tu_vi DESC LIMIT ?",
                (*config.ADMIN_USER_IDS, limit),
            )
        else:
            cursor = await self._conn.execute(
                "SELECT * FROM nguoi_choi ORDER BY tu_vi DESC LIMIT ?", (limit,)
            )
        return await cursor.fetchall()

    # ---------- Đánh quái ----------

    async def cap_nhat_sau_danhquai(self, user_id: int):
        await self._conn.execute(
            "UPDATE nguoi_choi SET last_danhquai = ? WHERE user_id = ?",
            (int(time.time()), user_id),
        )
        await self._conn.commit()

    async def cong_thuong_danhquai(self, user_id: int, tu_vi_them: int, linh_thach_them: int):
        await self._conn.execute(
            """UPDATE nguoi_choi
               SET tu_vi = tu_vi + ?, linh_thach = linh_thach + ?, last_danhquai = ?
               WHERE user_id = ?""",
            (tu_vi_them, linh_thach_them, int(time.time()), user_id),
        )
        await self._conn.commit()

    # ---------- Đả tọa ----------

    async def update_daotoa(self, user_id: int, tu_vi_them: int, linh_thach_them: int):
        await self._conn.execute(
            """UPDATE nguoi_choi
               SET tu_vi = tu_vi + ?, linh_thach = linh_thach + ?, last_daotoa = ?
               WHERE user_id = ?""",
            (tu_vi_them, linh_thach_them, int(time.time()), user_id),
        )
        await self._conn.commit()

    # ---------- Đan dược (Phá Cảnh Đan) ----------

    async def dung_them_dan(self, user_id: int, bonus: float):
        """Cộng dồn hiệu lực Phá Cảnh Đan cho lần đột phá tiếp theo (có trần)."""
        await self._conn.execute(
            "UPDATE nguoi_choi SET dot_pha_bonus = MIN(dot_pha_bonus + ?, ?) WHERE user_id = ?",
            (bonus, PHA_CANH_DAN_BONUS_TOI_DA, user_id),
        )
        await self._conn.commit()

    async def reset_dot_pha_bonus(self, user_id: int):
        await self._conn.execute(
            "UPDATE nguoi_choi SET dot_pha_bonus = 0 WHERE user_id = ?", (user_id,)
        )
        await self._conn.commit()

    # ---------- Nhiệm vụ hằng ngày ----------

    async def get_or_create_nhiemvu_ngay(self, user_id: int, ngay: str) -> aiosqlite.Row:
        cursor = await self._conn.execute(
            "SELECT * FROM nhiem_vu_ngay WHERE user_id = ? AND ngay = ?",
            (user_id, ngay),
        )
        row = await cursor.fetchone()
        if row is None:
            await self._conn.execute(
                "INSERT INTO nhiem_vu_ngay (user_id, ngay) VALUES (?, ?)",
                (user_id, ngay),
            )
            await self._conn.commit()
            cursor = await self._conn.execute(
                "SELECT * FROM nhiem_vu_ngay WHERE user_id = ? AND ngay = ?",
                (user_id, ngay),
            )
            row = await cursor.fetchone()
        return row

    async def tang_dem_nhiemvu(self, user_id: int, ngay: str, loai: str):
        await self.get_or_create_nhiemvu_ngay(user_id, ngay)
        cot = "tuluyen_count" if loai == "tuluyen" else "danhquai_count"
        await self._conn.execute(
            f"UPDATE nhiem_vu_ngay SET {cot} = {cot} + 1 WHERE user_id = ? AND ngay = ?",
            (user_id, ngay),
        )
        await self._conn.commit()

    async def danh_dau_da_nhan(self, user_id: int, ngay: str, nhiem_vu_id: str):
        row = await self.get_or_create_nhiemvu_ngay(user_id, ngay)
        da_nhan = set(filter(None, row["da_nhan"].split(",")))
        da_nhan.add(nhiem_vu_id)
        await self._conn.execute(
            "UPDATE nhiem_vu_ngay SET da_nhan = ? WHERE user_id = ? AND ngay = ?",
            (",".join(da_nhan), user_id, ngay),
        )
        await self._conn.commit()

    async def them_thuong(self, user_id: int, tu_vi_them: int, linh_thach_them: int):
        await self._conn.execute(
            "UPDATE nguoi_choi SET tu_vi = tu_vi + ?, linh_thach = linh_thach + ? WHERE user_id = ?",
            (tu_vi_them, linh_thach_them, user_id),
        )
        await self._conn.commit()

    # ---------- Nhiệm vụ hằng tuần ----------

    async def get_or_create_nhiemvu_tuan(self, user_id: int, tuan: str) -> aiosqlite.Row:
        cursor = await self._conn.execute(
            "SELECT * FROM nhiem_vu_tuan WHERE user_id = ? AND tuan = ?", (user_id, tuan)
        )
        row = await cursor.fetchone()
        if row is None:
            await self._conn.execute(
                "INSERT INTO nhiem_vu_tuan (user_id, tuan) VALUES (?, ?)", (user_id, tuan)
            )
            await self._conn.commit()
            cursor = await self._conn.execute(
                "SELECT * FROM nhiem_vu_tuan WHERE user_id = ? AND tuan = ?", (user_id, tuan)
            )
            row = await cursor.fetchone()
        return row

    async def tang_dem_nhiemvu_tuan(self, user_id: int, loai: str):
        tuan = self._tuan_iso_hien_tai()
        await self.get_or_create_nhiemvu_tuan(user_id, tuan)
        cot = "tuluyen_count" if loai == "tuluyen" else "danhquai_count"
        await self._conn.execute(
            f"UPDATE nhiem_vu_tuan SET {cot} = {cot} + 1 WHERE user_id = ? AND tuan = ?",
            (user_id, tuan),
        )
        await self._conn.commit()

    async def danh_dau_da_nhan_tuan(self, user_id: int, tuan: str, nhiem_vu_id: str):
        row = await self.get_or_create_nhiemvu_tuan(user_id, tuan)
        da_nhan = set(filter(None, row["da_nhan"].split(",")))
        da_nhan.add(nhiem_vu_id)
        await self._conn.execute(
            "UPDATE nhiem_vu_tuan SET da_nhan = ? WHERE user_id = ? AND tuan = ?",
            (",".join(da_nhan), user_id, tuan),
        )
        await self._conn.commit()

    # ---------- Tông môn ----------

    async def tao_mon_phai(self, ten: str, chu_nhan_id: int) -> int:
        cursor = await self._conn.execute(
            "INSERT INTO mon_phai (ten, chu_nhan_id, created_at) VALUES (?, ?, ?)",
            (ten, chu_nhan_id, int(time.time())),
        )
        await self._conn.commit()
        return cursor.lastrowid

    async def get_mon_phai_by_ten(self, ten: str) -> aiosqlite.Row | None:
        cursor = await self._conn.execute(
            "SELECT * FROM mon_phai WHERE ten = ?", (ten,)
        )
        return await cursor.fetchone()

    async def get_mon_phai_by_id(self, mon_phai_id: int) -> aiosqlite.Row | None:
        cursor = await self._conn.execute(
            "SELECT * FROM mon_phai WHERE id = ?", (mon_phai_id,)
        )
        return await cursor.fetchone()

    async def gia_nhap_mon_phai(self, user_id: int, mon_phai_id: int):
        await self._conn.execute(
            "UPDATE nguoi_choi SET mon_phai_id = ?, dong_gop = 0 WHERE user_id = ?",
            (mon_phai_id, user_id),
        )
        await self._conn.commit()

    async def roi_mon_phai(self, user_id: int):
        await self._conn.execute(
            "UPDATE nguoi_choi SET mon_phai_id = NULL, dong_gop = 0 WHERE user_id = ?",
            (user_id,),
        )
        await self._conn.commit()

    async def dem_thanh_vien_mon_phai(self, mon_phai_id: int) -> int:
        cursor = await self._conn.execute(
            "SELECT COUNT(*) AS so_luong FROM nguoi_choi WHERE mon_phai_id = ?",
            (mon_phai_id,),
        )
        row = await cursor.fetchone()
        return row["so_luong"]

    async def top_mon_phai(self, limit: int = 10) -> list[aiosqlite.Row]:
        cursor = await self._conn.execute(
            """SELECT mp.id, mp.ten, mp.chu_nhan_id, COUNT(nc.user_id) AS thanh_vien,
                      COALESCE(SUM(nc.tu_vi), 0) AS tong_tu_vi
               FROM mon_phai mp
               LEFT JOIN nguoi_choi nc ON nc.mon_phai_id = mp.id
               GROUP BY mp.id
               ORDER BY tong_tu_vi DESC
               LIMIT ?""",
            (limit,),
        )
        return await cursor.fetchall()

    async def top_thanh_vien_mon_phai(self, mon_phai_id: int, limit: int = 10) -> list[aiosqlite.Row]:
        cursor = await self._conn.execute(
            """SELECT * FROM nguoi_choi WHERE mon_phai_id = ?
               ORDER BY dong_gop DESC LIMIT ?""",
            (mon_phai_id, limit),
        )
        return await cursor.fetchall()

    async def tru_linh_thach(self, user_id: int, so_luong: int) -> bool:
        """Trừ linh thạch nếu đủ. Trả về True nếu trừ thành công."""
        player = await self.get_player(user_id)
        if player["linh_thach"] < so_luong:
            return False
        await self._conn.execute(
            "UPDATE nguoi_choi SET linh_thach = linh_thach - ? WHERE user_id = ?",
            (so_luong, user_id),
        )
        await self._conn.commit()
        return True

    # ---------- BXH theo tuần (reset lazy) ----------

    @staticmethod
    def _tuan_iso_hien_tai() -> str:
        nam, tuan, _ = datetime.date.today().isocalendar()
        return f"{nam}-W{tuan:02d}"

    def tuan_iso_hien_tai(self) -> str:
        return self._tuan_iso_hien_tai()

    async def cong_tuvi_tuan(self, user_id: int, tu_vi_them: int):
        tuan = self._tuan_iso_hien_tai()
        player = await self.get_player(user_id)
        if player["tuan_hien_tai"] != tuan:
            await self._conn.execute(
                "UPDATE nguoi_choi SET tu_vi_tuan = ?, tuan_hien_tai = ? WHERE user_id = ?",
                (max(0, tu_vi_them), tuan, user_id),
            )
        else:
            await self._conn.execute(
                "UPDATE nguoi_choi SET tu_vi_tuan = tu_vi_tuan + ? WHERE user_id = ?",
                (tu_vi_them, user_id),
            )
        await self._conn.commit()

    async def get_top_tuvi_tuan(self, limit: int = 10) -> list[aiosqlite.Row]:
        tuan = self._tuan_iso_hien_tai()
        if config.ADMIN_USER_IDS:
            placeholder = ",".join("?" * len(config.ADMIN_USER_IDS))
            cursor = await self._conn.execute(
                f"SELECT * FROM nguoi_choi WHERE tuan_hien_tai = ? "
                f"AND user_id NOT IN ({placeholder}) ORDER BY tu_vi_tuan DESC LIMIT ?",
                (tuan, *config.ADMIN_USER_IDS, limit),
            )
        else:
            cursor = await self._conn.execute(
                "SELECT * FROM nguoi_choi WHERE tuan_hien_tai = ? ORDER BY tu_vi_tuan DESC LIMIT ?",
                (tuan, limit),
            )
        return await cursor.fetchall()

    # ---------- Danh hiệu / thành tựu ----------

    async def tang_tong_tuluyen(self, user_id: int):
        await self._conn.execute(
            "UPDATE nguoi_choi SET tong_tuluyen = tong_tuluyen + 1 WHERE user_id = ?",
            (user_id,),
        )
        await self._conn.commit()

    async def tang_tong_danhquai_thang(self, user_id: int):
        await self._conn.execute(
            "UPDATE nguoi_choi SET tong_danhquai_thang = tong_danhquai_thang + 1 WHERE user_id = ?",
            (user_id,),
        )
        await self._conn.commit()

    async def kiem_tra_va_mo_khoa_thanh_tuu(self, user_id: int) -> list[dict]:
        """Kiểm tra điều kiện, tự mở khóa danh hiệu mới đạt được. Trả về danh sách danh hiệu vừa mở."""
        player = await self.get_player(user_id)
        da_dat = set(filter(None, player["danh_hieu_dat_duoc"].split(",")))
        vua_mo_khoa = []

        gia_tri_theo_loai = {
            "tong_tuluyen": player["tong_tuluyen"],
            "tong_danhquai_thang": player["tong_danhquai_thang"],
            "chinhtuyen_hoan_thanh": player["nhiem_vu_chinh_idx"],
        }

        for tt in THANH_TUU:
            if tt["id"] in da_dat:
                continue
            if gia_tri_theo_loai.get(tt["loai"], 0) >= tt["muc_tieu"]:
                da_dat.add(tt["id"])
                vua_mo_khoa.append(tt)

        if vua_mo_khoa:
            await self._conn.execute(
                "UPDATE nguoi_choi SET danh_hieu_dat_duoc = ? WHERE user_id = ?",
                (",".join(da_dat), user_id),
            )
            await self._conn.commit()

        return vua_mo_khoa

    def danh_hieu_cao_nhat(self, player) -> str | None:
        da_dat = list(filter(None, player["danh_hieu_dat_duoc"].split(",")))
        if not da_dat:
            return None
        # Danh hiệu cuối cùng trong THANH_TUU có id trong da_dat là danh hiệu "cao nhất"
        # vì THANH_TUU được định nghĩa tăng dần độ khó theo từng nhóm.
        ten_cao_nhat = None
        for tt in THANH_TUU:
            if tt["id"] in da_dat:
                ten_cao_nhat = tt["ten"]
        return ten_cao_nhat

    # ---------- Nhiệm vụ chính tuyến ----------

    async def tang_tien_do_chinhtuyen(self, user_id: int, so_them: int = 1):
        await self._conn.execute(
            "UPDATE nguoi_choi SET nhiem_vu_chinh_tien_do = nhiem_vu_chinh_tien_do + ? WHERE user_id = ?",
            (so_them, user_id),
        )
        await self._conn.commit()

    async def hoan_thanh_chinhtuyen(self, user_id: int):
        await self._conn.execute(
            """UPDATE nguoi_choi
               SET nhiem_vu_chinh_idx = nhiem_vu_chinh_idx + 1, nhiem_vu_chinh_tien_do = 0
               WHERE user_id = ?""",
            (user_id,),
        )
        await self._conn.commit()

    # ---------- Đạo lữ ----------

    async def gui_de_nghi_doilu(self, nguoi_gui: int, nguoi_nhan: int):
        await self._conn.execute(
            """INSERT OR REPLACE INTO doi_lu_de_nghi (nguoi_gui, nguoi_nhan, created_at)
               VALUES (?, ?, ?)""",
            (nguoi_gui, nguoi_nhan, int(time.time())),
        )
        await self._conn.commit()

    async def get_de_nghi_doilu(self, nguoi_gui: int, nguoi_nhan: int) -> aiosqlite.Row | None:
        cursor = await self._conn.execute(
            "SELECT * FROM doi_lu_de_nghi WHERE nguoi_gui = ? AND nguoi_nhan = ?",
            (nguoi_gui, nguoi_nhan),
        )
        return await cursor.fetchone()

    async def xoa_de_nghi_doilu(self, nguoi_gui: int, nguoi_nhan: int):
        await self._conn.execute(
            "DELETE FROM doi_lu_de_nghi WHERE nguoi_gui = ? AND nguoi_nhan = ?",
            (nguoi_gui, nguoi_nhan),
        )
        await self._conn.commit()

    async def ket_doi_lu(self, user_a: int, user_b: int):
        await self._conn.execute(
            "UPDATE nguoi_choi SET doi_lu_id = ? WHERE user_id = ?", (user_b, user_a)
        )
        await self._conn.execute(
            "UPDATE nguoi_choi SET doi_lu_id = ? WHERE user_id = ?", (user_a, user_b)
        )
        await self._conn.commit()

    async def huy_doi_lu(self, user_a: int, user_b: int):
        await self._conn.execute(
            "UPDATE nguoi_choi SET doi_lu_id = NULL WHERE user_id IN (?, ?)",
            (user_a, user_b),
        )
        await self._conn.commit()

    # ---------- Tông môn: kho / buff / danh hiệu ----------

    async def gop_quy_tong_mon(self, mon_phai_id: int, user_id: int, so_luong: int) -> bool:
        if not await self.tru_linh_thach(user_id, so_luong):
            return False
        await self._conn.execute(
            "UPDATE mon_phai SET kho_linh_thach = kho_linh_thach + ? WHERE id = ?",
            (so_luong, mon_phai_id),
        )
        await self._conn.execute(
            "UPDATE nguoi_choi SET dong_gop = dong_gop + ? WHERE user_id = ?",
            (so_luong, user_id),
        )
        await self._conn.commit()
        return True

    async def kich_hoat_buff_tong_mon(self, mon_phai_id: int, giay: int, muc_tieu: int):
        await self._conn.execute(
            """UPDATE mon_phai
               SET kho_linh_thach = kho_linh_thach - ?, buff_het_han = ?
               WHERE id = ?""",
            (muc_tieu, int(time.time()) + giay, mon_phai_id),
        )
        await self._conn.commit()

    async def kick_thanh_vien(self, user_id: int):
        await self.roi_mon_phai(user_id)

    # ---------- Tông môn chiến ----------

    async def tao_thach_dau(self, mon_phai_a: int, mon_phai_b: int, thoi_luong_giay: int) -> int:
        now = int(time.time())
        cursor = await self._conn.execute(
            """INSERT INTO tong_mon_chien (mon_phai_a, mon_phai_b, bat_dau, ket_thuc)
               VALUES (?, ?, ?, ?)""",
            (mon_phai_a, mon_phai_b, now, now + thoi_luong_giay),
        )
        await self._conn.commit()
        return cursor.lastrowid

    async def get_thach_dau_dang_dien_ra(self, mon_phai_id: int) -> aiosqlite.Row | None:
        now = int(time.time())
        cursor = await self._conn.execute(
            """SELECT * FROM tong_mon_chien
               WHERE (mon_phai_a = ? OR mon_phai_b = ?) AND da_ket_thuc = 0
               ORDER BY id DESC LIMIT 1""",
            (mon_phai_id, mon_phai_id),
        )
        return await cursor.fetchone()

    async def cong_diem_thach_dau(self, thach_dau_id: int, mon_phai_id: int, mon_phai_a: int, diem: int):
        cot = "diem_a" if mon_phai_id == mon_phai_a else "diem_b"
        await self._conn.execute(
            f"UPDATE tong_mon_chien SET {cot} = {cot} + ? WHERE id = ?",
            (diem, thach_dau_id),
        )
        await self._conn.commit()

    async def ket_thuc_thach_dau(self, thach_dau_id: int, mon_phai_thang: int, danh_hieu_giay: int):
        await self._conn.execute(
            "UPDATE tong_mon_chien SET da_ket_thuc = 1 WHERE id = ?", (thach_dau_id,)
        )
        await self._conn.execute(
            "UPDATE mon_phai SET danh_hieu = ?, danh_hieu_het_han = ? WHERE id = ?",
            ("🏆 Chiến Thắng Tông Môn Chiến", int(time.time()) + danh_hieu_giay, mon_phai_thang),
        )
        await self._conn.commit()

    # ---------- Thiên kiếp ----------

    async def tao_thien_kiep(self, thoi_gian_cho_giay: int) -> int:
        now = int(time.time())
        cursor = await self._conn.execute(
            "INSERT INTO thien_kiep (bat_dau, ket_thuc) VALUES (?, ?)",
            (now, now + thoi_gian_cho_giay),
        )
        await self._conn.commit()
        return cursor.lastrowid

    async def get_thien_kiep_dang_dien_ra(self) -> aiosqlite.Row | None:
        now = int(time.time())
        cursor = await self._conn.execute(
            """SELECT * FROM thien_kiep
               WHERE ket_thuc >= ? AND da_co_nguoi_thang = 0
               ORDER BY id DESC LIMIT 1""",
            (now,),
        )
        return await cursor.fetchone()

    async def danh_dau_thien_kiep_thang(self, thien_kiep_id: int, user_id: int):
        await self._conn.execute(
            "UPDATE thien_kiep SET da_co_nguoi_thang = 1, nguoi_thang_id = ? WHERE id = ?",
            (user_id, thien_kiep_id),
        )
        await self._conn.commit()

    # ---------- Broadcast (danh sách chat để nhắn thiên kiếp / thông báo chung) ----------

    async def ghi_nhan_broadcast_chat(self, chat_id: int):
        await self._conn.execute(
            "INSERT OR REPLACE INTO broadcast_chat (chat_id, updated_at) VALUES (?, ?)",
            (chat_id, int(time.time())),
        )
        await self._conn.commit()

    async def get_tat_ca_broadcast_chat(self) -> list[int]:
        cursor = await self._conn.execute("SELECT chat_id FROM broadcast_chat")
        rows = await cursor.fetchall()
        return [row["chat_id"] for row in rows]

    # ---------- Sự kiện (admin tạo, áp dụng hệ số nhân tu vi/linh thạch) ----------

    async def tao_su_kien(
        self, ten: str, mo_ta: str, he_so_tuvi: float, he_so_linhthach: float,
        thoi_luong_giay: int, admin_id: int,
    ) -> int:
        now = int(time.time())
        cursor = await self._conn.execute(
            """INSERT INTO su_kien (ten, mo_ta, he_so_tuvi, he_so_linhthach, bat_dau, ket_thuc, tao_boi)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (ten, mo_ta, he_so_tuvi, he_so_linhthach, now, now + thoi_luong_giay, admin_id),
        )
        await self._conn.commit()
        return cursor.lastrowid

    async def get_su_kien_dang_dien_ra(self) -> aiosqlite.Row | None:
        now = int(time.time())
        cursor = await self._conn.execute(
            "SELECT * FROM su_kien WHERE ket_thuc > ? ORDER BY id DESC LIMIT 1", (now,)
        )
        return await cursor.fetchone()

    async def ket_thuc_su_kien_dang_dien_ra(self) -> aiosqlite.Row | None:
        su_kien = await self.get_su_kien_dang_dien_ra()
        if su_kien is None:
            return None
        await self._conn.execute(
            "UPDATE su_kien SET ket_thuc = ? WHERE id = ?", (int(time.time()), su_kien["id"])
        )
        await self._conn.commit()
        return su_kien

    async def get_lich_su_su_kien(self, limit: int = 5) -> list[aiosqlite.Row]:
        cursor = await self._conn.execute(
            "SELECT * FROM su_kien ORDER BY id DESC LIMIT ?", (limit,)
        )
        return await cursor.fetchall()

    # ---------- Túi đồ / trang bị ----------

    async def get_dinh_nghia_vat_pham(self, key: str) -> aiosqlite.Row | None:
        cursor = await self._conn.execute(
            "SELECT * FROM vat_pham_dinh_nghia WHERE key = ?", (key,)
        )
        return await cursor.fetchone()

    async def get_tat_ca_dinh_nghia_vat_pham(self) -> list[aiosqlite.Row]:
        cursor = await self._conn.execute(
            "SELECT * FROM vat_pham_dinh_nghia ORDER BY loai, canh_gioi_yeu_cau, id_so"
        )
        return await cursor.fetchall()

    async def them_vat_pham(self, user_id: int, vat_pham_key: str, so_luong: int = 1) -> int:
        dn = await self.get_dinh_nghia_vat_pham(vat_pham_key)
        # Trang bị có state riêng (cường hóa) nên không stack; vật phẩm thường stack.
        la_trang_bi = bool(dn and dn["loai"] in config.SLOT_TEN_HIEN_THI)
        if not la_trang_bi:
            cur = await self._conn.execute(
                "SELECT id FROM vat_pham_so_huu WHERE user_id=? AND vat_pham_key=? AND da_trang_bi=0 AND cuong_hoa_cap=0",
                (user_id, vat_pham_key),
            )
            row = await cur.fetchone()
            if row:
                await self._conn.execute("UPDATE vat_pham_so_huu SET so_luong=so_luong+? WHERE id=?", (max(1, so_luong), row["id"]))
                await self._conn.commit()
                return row["id"]
        cursor = await self._conn.execute(
            "INSERT INTO vat_pham_so_huu (user_id, vat_pham_key, nhan_luc, so_luong) VALUES (?, ?, ?, ?)",
            (user_id, vat_pham_key, int(time.time()), max(1, so_luong)),
        )
        await self._conn.commit()
        return cursor.lastrowid

    async def get_tui_do(self, user_id: int) -> list[aiosqlite.Row]:
        cursor = await self._conn.execute(
            "SELECT * FROM vat_pham_so_huu WHERE user_id = ? ORDER BY da_trang_bi DESC, id DESC",
            (user_id,),
        )
        return await cursor.fetchall()

    async def get_vat_pham_so_huu(self, item_id: int) -> aiosqlite.Row | None:
        cursor = await self._conn.execute(
            "SELECT * FROM vat_pham_so_huu WHERE id = ?", (item_id,)
        )
        return await cursor.fetchone()

    async def get_dang_trang_bi(self, user_id: int) -> dict:
        """Trả về dict {loai: (row_so_huu, dinh_nghia_trang_bi)} cho các slot đang mặc."""
        cursor = await self._conn.execute(
            "SELECT * FROM vat_pham_so_huu WHERE user_id = ? AND da_trang_bi = 1", (user_id,)
        )
        rows = await cursor.fetchall()
        ket_qua = {}
        for row in rows:
            dinh_nghia = await self.get_dinh_nghia_vat_pham(row["vat_pham_key"])
            if dinh_nghia:
                ket_qua[dinh_nghia["loai"]] = (row, dinh_nghia)
        return ket_qua

    async def tinh_bonus_trang_bi(self, user_id: int) -> tuple[int, int, int]:
        """Tổng bonus trang bị đang mặc, có tính cấp cường hóa.

        Mỗi cấp cường hóa tăng 10% bonus gốc của món. Đây là modifier dùng cho
        ATK/DEF combat; HP được cộng ngay vào hp_max khi cường hóa món đang mặc.
        """
        dang_trang_bi = await self.get_dang_trang_bi(user_id)
        atk_bonus = def_bonus = hp_bonus = 0
        for row, dn in dang_trang_bi.values():
            cap = int(row["cuong_hoa_cap"] or 0)
            he_so = 1.0 + 0.10 * cap
            atk_bonus += round(float(dn["atk_bonus"]) * he_so)
            def_bonus += round(float(dn["def_bonus"]) * he_so)
            hp_bonus += round(float(dn["hp_bonus"]) * he_so)
        return atk_bonus, def_bonus, hp_bonus

    async def trang_bi_vat_pham(self, user_id: int, item_id: int) -> str | None:
        """Mặc vật phẩm (id trong túi đồ của user_id này). Trả về None nếu thành công,
        hoặc chuỗi lý do lỗi nếu thất bại."""
        item_row = await self.get_vat_pham_so_huu(item_id)
        if item_row is None or item_row["user_id"] != user_id:
            return "Không tìm thấy vật phẩm này trong túi đồ."

        dinh_nghia = await self.get_dinh_nghia_vat_pham(item_row["vat_pham_key"])
        if dinh_nghia is None:
            return "Vật phẩm không hợp lệ."

        if item_row["da_trang_bi"]:
            return "Vật phẩm này đang được mặc rồi."
        player = await self.get_player(user_id)
        if player["canh_gioi_idx"] < dinh_nghia["canh_gioi_yeu_cau"]:
            return f"Cảnh giới hiện tại chưa đủ. Cần {config.CANH_GIOI[dinh_nghia['canh_gioi_yeu_cau']]['ten']}."

        dang_trang_bi = await self.get_dang_trang_bi(user_id)
        hp_bonus_cu = 0
        item_cu_cung_loai = dang_trang_bi.get(dinh_nghia["loai"])
        if item_cu_cung_loai:
            row_cu, dn_cu = item_cu_cung_loai
            hp_bonus_cu = dn_cu["hp_bonus"]
            await self._conn.execute(
                "UPDATE vat_pham_so_huu SET da_trang_bi = 0 WHERE id = ?", (row_cu["id"],)
            )

        await self._conn.execute(
            "UPDATE vat_pham_so_huu SET da_trang_bi = 1 WHERE id = ?", (item_id,)
        )

        delta_hp = dinh_nghia["hp_bonus"] - hp_bonus_cu
        if delta_hp != 0:
            player = await self.get_player(user_id)
            hp_max_moi = max(1, player["hp_max"] + delta_hp)
            hp_moi = min(hp_max_moi, max(1, player["hp"] + delta_hp)) if delta_hp > 0 else min(player["hp"], hp_max_moi)
            await self._conn.execute(
                "UPDATE nguoi_choi SET hp_max = ?, hp = ? WHERE user_id = ?",
                (hp_max_moi, hp_moi, user_id),
            )

        await self._conn.commit()
        return None

    async def thao_trang_bi(self, user_id: int, loai: str) -> str | None:
        dang_trang_bi = await self.get_dang_trang_bi(user_id)
        item = dang_trang_bi.get(loai)
        if item is None:
            return "Đạo hữu chưa mặc gì ở vị trí này."

        row, dinh_nghia = item
        await self._conn.execute(
            "UPDATE vat_pham_so_huu SET da_trang_bi = 0 WHERE id = ?", (row["id"],)
        )

        if dinh_nghia["hp_bonus"] > 0:
            player = await self.get_player(user_id)
            hp_max_moi = max(1, player["hp_max"] - dinh_nghia["hp_bonus"])
            hp_moi = min(player["hp"], hp_max_moi)
            await self._conn.execute(
                "UPDATE nguoi_choi SET hp_max = ?, hp = ? WHERE user_id = ?",
                (hp_max_moi, hp_moi, user_id),
            )

        await self._conn.commit()
        return None

    async def ban_vat_pham(self, user_id: int, item_id: int) -> tuple[str | None, int]:
        """Bán vật phẩm chưa mặc, trả về (lỗi hoặc None, linh thạch nhận được)."""
        item_row = await self.get_vat_pham_so_huu(item_id)
        if item_row is None or item_row["user_id"] != user_id:
            return "Không tìm thấy vật phẩm này trong túi đồ.", 0
        if item_row["da_trang_bi"]:
            return "Phải tháo trang bị trước khi bán.", 0

        dinh_nghia = await self.get_dinh_nghia_vat_pham(item_row["vat_pham_key"])
        gia_ban = dinh_nghia["gia_ban"] if dinh_nghia else 0

        await self._conn.execute("DELETE FROM vat_pham_so_huu WHERE id = ?", (item_id,))
        await self._conn.execute(
            "UPDATE nguoi_choi SET linh_thach = linh_thach + ? WHERE user_id = ?",
            (gia_ban, user_id),
        )
        await self._conn.commit()
        return None, gia_ban

    async def trang_bi_danh_hieu(self, user_id: int, key: str) -> str | None:
        p = await self.get_player(user_id)
        da_dat = set(filter(None, p["danh_hieu_dat_duoc"].split(",")))
        if key not in da_dat:
            return "Đạo hữu chưa mở khóa danh hiệu này."
        cur = await self._conn.execute("SELECT key FROM danh_hieu_dinh_nghia WHERE key=? AND enabled=1", (key,))
        if await cur.fetchone() is None:
            return "Danh hiệu không tồn tại hoặc đã bị vô hiệu hóa."
        await self._conn.execute("UPDATE nguoi_choi SET danh_hieu_dang_dung=? WHERE user_id=?", (key, user_id))
        await self._conn.commit()
        return None

    async def thao_danh_hieu(self, user_id: int):
        await self._conn.execute("UPDATE nguoi_choi SET danh_hieu_dang_dung='' WHERE user_id=?", (user_id,))
        await self._conn.commit()

    async def get_danh_hieu_dang_dung(self, user_id: int):
        p=await self.get_player(user_id)
        if not p["danh_hieu_dang_dung"]: return None
        cur=await self._conn.execute("SELECT * FROM danh_hieu_dinh_nghia WHERE key=? AND enabled=1", (p["danh_hieu_dang_dung"],))
        return await cur.fetchone()

    async def get_chi_so_danh_hieu(self, user_id: int) -> dict:
        """Trả về toàn bộ modifier của danh hiệu đang dùng.
        atk/def/hp là hệ số phần trăm; stat_json cho phép mở rộng các stat/effect riêng.
        """
        row = await self.get_danh_hieu_dang_dung(user_id)
        result = {
            "atk": 0.0, "def": 0.0, "hp": 0.0,
            "crit_rate": 0.0, "crit_damage": 0.0,
            "damage_bonus": 0.0, "damage_reduction": 0.0,
            "lifesteal": 0.0, "dodge": 0.0,
            "armor_penetration": 0.0, "boss_damage": 0.0,
        }
        if not row:
            return result
        result["atk"] = float(row["atk"] or 0)
        result["def"] = float(row["def"] or 0)
        result["hp"] = float(row["hp"] or 0)
        try:
            extra = json.loads(row["stat_json"] or "{}")
            if isinstance(extra, dict):
                for k, v in extra.items():
                    try:
                        result[k] = float(v)
                    except (TypeError, ValueError):
                        continue
        except (TypeError, ValueError, json.JSONDecodeError):
            pass
        return result

    async def cap_nhat_stat_danh_hieu(self, key: str, atk: float, df: float, hp: float, stat_json: str):
        await self._conn.execute(
            "UPDATE danh_hieu_dinh_nghia SET atk=?,def=?,hp=?,stat_json=? WHERE key=?",
            (float(atk), float(df), float(hp), stat_json or "{}", key),
        )
        await self._conn.commit()

    async def cuong_hoa_thong_tin(self, user_id: int, item_id: int) -> tuple[dict | None, str | None]:
        """Trả về thông tin cường hóa + lỗi nếu item không hợp lệ."""
        row = await self.get_vat_pham_so_huu(item_id)
        if row is None or row["user_id"] != user_id:
            return None, "Không tìm thấy vật phẩm."
        dn = await self.get_dinh_nghia_vat_pham(row["vat_pham_key"])
        if not dn or dn["loai"] not in config.SLOT_TEN_HIEN_THI:
            return None, "Chỉ có trang bị mới được cường hóa."
        cap = int(row["cuong_hoa_cap"] or 0)
        if cap >= config.CUONG_HOA_MAX_CAP:
            return {"row": row, "dn": dn, "cap": cap, "next_cap": cap, "rate": 0.0, "cost": 0, "max": True}, None
        next_cap = cap + 1
        rate = max(0.0, min(1.0, await self.get_cau_hinh_float(
            f"cuonghoa_rate_{next_cap}", max(0.10, 0.95 - cap * 0.08)
        )))
        cost = max(1, next_cap)
        cur = await self._conn.execute(
            "SELECT COALESCE(SUM(so_luong),0) AS n FROM vat_pham_so_huu WHERE user_id=? AND vat_pham_key='da_cuong_hoa' AND da_trang_bi=0",
            (user_id,),
        )
        have = int((await cur.fetchone())["n"])
        return {
            "row": row, "dn": dn, "cap": cap, "next_cap": next_cap,
            "rate": rate, "cost": cost, "have": have, "max": False,
        }, None

    async def cuong_hoa_vat_pham(self, user_id: int, item_id: int) -> tuple[bool, str]:
        info, loi = await self.cuong_hoa_thong_tin(user_id, item_id)
        if loi:
            return False, loi
        if info["max"]:
            return False, f"Trang bị đã đạt cường hóa tối đa +{config.CUONG_HOA_MAX_CAP}."
        if info["have"] < info["cost"]:
            return False, f"Không đủ Đá Cường Hóa. Cần {info['cost']}, đang có {info['have']}."

        # Vật liệu được tiêu hao ngay khi bấm cường hóa, kể cả thất bại.
        if not await self.tieu_hao_vat_pham(user_id, "da_cuong_hoa", info["cost"]):
            return False, "Không thể tiêu hao Đá Cường Hóa, vui lòng thử lại."

        cap = info["cap"]
        rate = info["rate"]
        if random.random() > rate:
            return False, f"Cường hóa thất bại (+{cap} → +{cap+1}), tỷ lệ {rate*100:.1f}%. Đã tiêu hao {info['cost']} Đá Cường Hóa."

        new_cap = cap + 1
        await self._conn.execute(
            "UPDATE vat_pham_so_huu SET cuong_hoa_cap=? WHERE id=? AND user_id=?",
            (new_cap, item_id, user_id),
        )

        # Nếu đang mặc: cập nhật phần HP tăng thêm ngay vào nhân vật.
        if info["row"]["da_trang_bi"] and info["dn"]["hp_bonus"]:
            hp_delta = round(float(info["dn"]["hp_bonus"]) * 0.10)
            if hp_delta:
                player = await self.get_player(user_id)
                hp_max_moi = max(1, int(player["hp_max"]) + hp_delta)
                hp_moi = min(hp_max_moi, int(player["hp"]) + hp_delta)
                await self._conn.execute(
                    "UPDATE nguoi_choi SET hp_max=?, hp=? WHERE user_id=?",
                    (hp_max_moi, hp_moi, user_id),
                )
        await self._conn.commit()
        return True, f"Cường hóa thành công lên +{new_cap}. Tỷ lệ {rate*100:.1f}%, tiêu hao {info['cost']} Đá Cường Hóa."

    async def ban_vat_pham_all(self, user_id:int, loai:str|None=None, key:str|None=None) -> tuple[int,int]:
        sql="SELECT v.id,v.vat_pham_key,v.so_luong,d.gia_ban,d.loai FROM vat_pham_so_huu v LEFT JOIN vat_pham_dinh_nghia d ON d.key=v.vat_pham_key WHERE v.user_id=? AND v.da_trang_bi=0"
        args=[user_id]
        if loai: sql+=" AND d.loai=?"; args.append(loai)
        if key: sql+=" AND v.vat_pham_key=?"; args.append(key)
        cur=await self._conn.execute(sql,args); rows=await cur.fetchall(); total=0; count=0
        for r in rows:
            total += int(r["gia_ban"] or 0)*int(r["so_luong"] or 1); count += int(r["so_luong"] or 1)
        if rows:
            ids=[r["id"] for r in rows]; ph=','.join('?'*len(ids)); await self._conn.execute(f"DELETE FROM vat_pham_so_huu WHERE id IN ({ph})",ids)
            await self._conn.execute("UPDATE nguoi_choi SET linh_thach=linh_thach+? WHERE user_id=?",(total,user_id))
        await self._conn.commit(); return count,total

    async def tieu_hao_vat_pham(self,user_id:int,key:str,so_luong:int=1)->bool:
        cur=await self._conn.execute("SELECT id,so_luong FROM vat_pham_so_huu WHERE user_id=? AND vat_pham_key=? AND da_trang_bi=0 LIMIT 1",(user_id,key)); r=await cur.fetchone()
        if not r or r["so_luong"]<so_luong: return False
        if r["so_luong"]==so_luong: await self._conn.execute("DELETE FROM vat_pham_so_huu WHERE id=?",(r["id"],))
        else: await self._conn.execute("UPDATE vat_pham_so_huu SET so_luong=so_luong-? WHERE id=?",(so_luong,r["id"]))
        await self._conn.commit(); return True

    # ---------- Shop ----------

    async def mua_trang_bi_shop(self, user_id: int, vat_pham_key: str) -> str | None:
        """Mua trang bị từ shop bằng linh thạch. Trả về None nếu thành công, lỗi nếu thất bại."""
        dinh_nghia = await self.get_dinh_nghia_vat_pham(vat_pham_key)
        if dinh_nghia is None:
            return "Vật phẩm không tồn tại."
        if dinh_nghia["admin_only"]:
            return "Vật phẩm này chỉ dành cho admin."

        gia = round(dinh_nghia["gia_ban"] * config.SHOP_GIA_HE_SO)
        if not await self.tru_linh_thach(user_id, gia):
            return f"Không đủ linh thạch (cần {gia})."

        await self.them_vat_pham(user_id, vat_pham_key)
        return None

    async def mua_hoi_mau_dan(self, user_id: int) -> str | None:
        """Mua và dùng ngay Hồi Máu Đan. Trả về None nếu thành công, lỗi nếu thất bại."""
        if not await self.tru_linh_thach(user_id, config.HOI_MAU_DAN_GIA):
            return f"Không đủ linh thạch (cần {config.HOI_MAU_DAN_GIA})."

        player = await self.get_player(user_id)
        hoi = round(player["hp_max"] * config.HOI_MAU_DAN_HOI_PHAN_TRAM)
        await self.heal_them(user_id, hoi)
        return None

    # ---------- Kỹ năng ----------

    async def them_diem_ky_nang(self, user_id: int, so_diem: int = 1):
        await self._conn.execute(
            "UPDATE nguoi_choi SET diem_ky_nang = diem_ky_nang + ? WHERE user_id = ?",
            (so_diem, user_id),
        )
        await self._conn.commit()

    async def get_cap_do_tat_ca_ky_nang(self, user_id: int) -> dict:
        cursor = await self._conn.execute(
            "SELECT ky_nang_key, cap_do FROM ky_nang_nguoi_choi WHERE user_id = ?", (user_id,)
        )
        rows = await cursor.fetchall()
        ket_qua = {key: 0 for key in KY_NANG}
        for row in rows:
            ket_qua[row["ky_nang_key"]] = row["cap_do"]
        return ket_qua

    async def hoc_ky_nang(self, user_id: int, ky_nang_key: str) -> str | None:
        """Nâng 1 cấp kỹ năng nếu còn điểm và chưa max cấp. Trả về None nếu thành công,
        chuỗi lý do lỗi nếu thất bại."""
        if ky_nang_key not in KY_NANG:
            return "Kỹ năng không tồn tại."

        player = await self.get_player(user_id)
        if player["diem_ky_nang"] <= 0:
            return "Không đủ điểm kỹ năng. Đột phá cảnh giới thành công để nhận thêm điểm."

        cap_hien_tai = (await self.get_cap_do_tat_ca_ky_nang(user_id))[ky_nang_key]
        if cap_hien_tai >= KY_NANG_CAP_TOI_DA:
            return f"Kỹ năng này đã đạt cấp tối đa ({KY_NANG_CAP_TOI_DA})."

        await self._conn.execute(
            """INSERT INTO ky_nang_nguoi_choi (user_id, ky_nang_key, cap_do) VALUES (?, ?, 1)
               ON CONFLICT (user_id, ky_nang_key) DO UPDATE SET cap_do = cap_do + 1""",
            (user_id, ky_nang_key),
        )
        await self._conn.execute(
            "UPDATE nguoi_choi SET diem_ky_nang = diem_ky_nang - 1 WHERE user_id = ?",
            (user_id,),
        )
        await self._conn.commit()
        return None

    async def tinh_hieu_ung_ky_nang(self, user_id: int) -> dict:
        """Tổng hợp % hiệu ứng combat từ toàn bộ kỹ năng đã học, dùng trực tiếp trong mô phỏng chiến đấu."""
        cap_do = await self.get_cap_do_tat_ca_ky_nang(user_id)
        hieu_ung = {}
        for key, dinh_nghia in KY_NANG.items():
            gia_tri = cap_do.get(key, 0) * dinh_nghia["gia_tri_moi_cap"]
            hieu_ung[dinh_nghia["hieu_ung"]] = gia_tri
        return hieu_ung

    async def get_danh_sach_ky_nang_dinh_nghia(self, chi_hien_thi_bat: bool = True) -> list[aiosqlite.Row]:
        """Lấy toàn bộ kỹ năng được lưu trong DB."""
        sql = "SELECT * FROM ky_nang_dinh_nghia"
        params = ()
        if chi_hien_thi_bat:
            sql += " WHERE enabled = 1"
        sql += " ORDER BY canh_gioi_yeu_cau ASC, ten ASC"
        cursor = await self._conn.execute(sql, params)
        return await cursor.fetchall()

    async def get_ky_nang_dinh_nghia(self, ky_nang_key: str) -> aiosqlite.Row | None:
        cursor = await self._conn.execute(
            "SELECT * FROM ky_nang_dinh_nghia WHERE key = ?", (ky_nang_key,)
        )
        return await cursor.fetchone()

    async def get_hoi_chieu_ky_nang(self, user_id: int, ky_nang_key: str) -> dict:
        """Trả về trạng thái hồi chiêu của kỹ năng đối với một người chơi."""
        cursor = await self._conn.execute(
            """SELECT d.hoi_chieu, COALESCE(n.last_su_dung, 0) AS last_su_dung
               FROM ky_nang_dinh_nghia d
               LEFT JOIN ky_nang_nguoi_choi n
                 ON n.ky_nang_key = d.key AND n.user_id = ?
               WHERE d.key = ?""",
            (user_id, ky_nang_key),
        )
        row = await cursor.fetchone()
        if row is None:
            return {"ton_tai": False, "san_sang": False, "con_lai": 0}
        now = int(time.time())
        con_lai = max(0, int(row["hoi_chieu"]) - (now - int(row["last_su_dung"])))
        return {"ton_tai": True, "san_sang": con_lai == 0, "con_lai": con_lai}

    async def danh_dau_da_dung_ky_nang(self, user_id: int, ky_nang_key: str) -> bool:
        """Ghi thời điểm dùng kỹ năng; chỉ thành công nếu người chơi đã học kỹ năng đó."""
        cursor = await self._conn.execute(
            "UPDATE ky_nang_nguoi_choi SET last_su_dung = ? WHERE user_id = ? AND ky_nang_key = ?",
            (int(time.time()), user_id, ky_nang_key),
        )
        await self._conn.commit()
        return cursor.rowcount > 0

    async def luu_ky_nang_dinh_nghia(
        self, ky_nang_key: str, ten: str, kha_nang: int, chi_so_su_dung: str,
        thong_so: float, canh_gioi_yeu_cau: int, hoi_chieu: int,
        mo_ta: str = "", enabled: bool = True,
    ) -> str | None:
        """Thêm/cập nhật định nghĩa kỹ năng. Trả về chuỗi lỗi nếu dữ liệu không hợp lệ."""
        ky_nang_key = (ky_nang_key or "").strip()
        ten = (ten or "").strip()
        chi_so_su_dung = (chi_so_su_dung or "").strip().lower()
        if not ky_nang_key or not ten:
            return "Key và tên kỹ năng không được để trống."
        if kha_nang not in (0, 1, 2, 3, 4):
            return "Khả năng phải nằm trong khoảng 0-4."
        if not chi_so_su_dung:
            return "Chỉ số sử dụng không được để trống."
        if thong_so < 0:
            return "Thông số kỹ năng không được âm."
        if canh_gioi_yeu_cau < 0:
            return "Cảnh giới yêu cầu không được âm."
        if hoi_chieu < 0:
            return "Hồi chiêu không được âm."

        await self._conn.execute(
            """INSERT INTO ky_nang_dinh_nghia
               (key, ten, kha_nang, chi_so_su_dung, thong_so, canh_gioi_yeu_cau, hoi_chieu, mo_ta, enabled, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(key) DO UPDATE SET
                   ten=excluded.ten,
                   kha_nang=excluded.kha_nang,
                   chi_so_su_dung=excluded.chi_so_su_dung,
                   thong_so=excluded.thong_so,
                   canh_gioi_yeu_cau=excluded.canh_gioi_yeu_cau,
                   hoi_chieu=excluded.hoi_chieu,
                   mo_ta=excluded.mo_ta,
                   enabled=excluded.enabled""",
            (
                ky_nang_key, ten, kha_nang, chi_so_su_dung, float(thong_so),
                int(canh_gioi_yeu_cau), int(hoi_chieu), mo_ta or "",
                1 if enabled else 0, int(time.time()),
            ),
        )
        await self._conn.commit()
        return None

    async def xoa_ky_nang_dinh_nghia(self, ky_nang_key: str) -> bool:
        """Xóa kỹ năng khỏi bảng định nghĩa; không tự xóa kỹ năng người chơi đã học."""
        cursor = await self._conn.execute(
            "DELETE FROM ky_nang_dinh_nghia WHERE key = ?", (ky_nang_key,)
        )
        await self._conn.commit()
        return cursor.rowcount > 0

    @staticmethod
    def tinh_gia_tri_ky_nang(ky_nang, chi_so_nguoi_dung: dict) -> float:
        """
        Tính lượng hiệu ứng từ định nghĩa kỹ năng trong DB.

        Công thức: giá trị = chỉ_số_được_chọn * thông_số.
        Ví dụ:
        - kha_nang=0, chi_so_su_dung='atk', thong_so=1.5 -> gây 150% ATK.
        - kha_nang=1, chi_so_su_dung='hp',  thong_so=0.2 -> hồi 20% HP.
        - kha_nang=3, chi_so_su_dung='atk', thong_so=0.3 -> tăng 30% ATK.
        """
        if ky_nang is None:
            return 0.0
        try:
            chi_so = str(ky_nang["chi_so_su_dung"]).lower()
            he_so = float(ky_nang["thong_so"])
            gia_tri_goc = float(chi_so_nguoi_dung.get(chi_so, 0))
            return max(0.0, gia_tri_goc * he_so)
        except (KeyError, TypeError, ValueError):
            return 0.0

    # ---------- Cấu hình chung (bảo trì / chặn DM / rate) ----------

    async def get_cau_hinh(self, key: str, default: str = "") -> str:
        cursor = await self._conn.execute("SELECT value FROM cau_hinh WHERE key = ?", (key,))
        row = await cursor.fetchone()
        return row["value"] if row else default

    async def set_cau_hinh(self, key: str, value: str):
        await self._conn.execute(
            "INSERT INTO cau_hinh (key, value) VALUES (?, ?) "
            "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        await self._conn.commit()

    async def get_cau_hinh_bool(self, key: str, default: bool = False) -> bool:
        gia_tri = await self.get_cau_hinh(key, "1" if default else "0")
        return gia_tri == "1"

    async def set_cau_hinh_bool(self, key: str, value: bool):
        await self.set_cau_hinh(key, "1" if value else "0")

    async def get_cau_hinh_float(self, key: str, default: float = 1.0) -> float:
        gia_tri = await self.get_cau_hinh(key, str(default))
        try:
            return float(gia_tri)
        except ValueError:
            return default

    # ---------- Admin: tặng / buff trang bị cho người chơi khác (test) ----------

    async def admin_tang_vat_pham(self, user_id: int, vat_pham_key: str) -> int:
        """Tặng thẳng 1 vật phẩm vào túi đồ người chơi, không tốn linh thạch, không kiểm tra gì."""
        return await self.them_vat_pham(user_id, vat_pham_key)

    async def admin_buff_trang_bi(self, user_id: int, vat_pham_key: str) -> str | None:
        """Tặng và MẶC LUÔN vật phẩm cho người chơi (dùng để test build). Trả về None nếu
        thành công, chuỗi lỗi nếu thất bại."""
        item_id = await self.them_vat_pham(user_id, vat_pham_key)
        return await self.trang_bi_vat_pham(user_id, item_id)

    # ---------- Bí Cảnh (dungeon nhiều tầng) ----------

    @staticmethod
    def _ngay_hien_tai() -> str:
        return time.strftime("%Y-%m-%d")

    async def get_trang_thai_bicanh(self, user_id: int) -> dict:
        """Trả về {tang_hien_tai, luot_con_lai, tu_vi_tich_luy, linhthach_tich_luy}.
        Tự reset số lượt nếu đã sang ngày mới."""
        player = await self.get_player(user_id)
        hom_nay = self._ngay_hien_tai()

        if player["bicanh_ngay"] != hom_nay:
            await self._conn.execute(
                """UPDATE nguoi_choi
                   SET bicanh_ngay = ?, bicanh_luot_da_dung = 0,
                       bicanh_tang_hien_tai = 0, bicanh_tu_vi_tich_luy = 0, bicanh_linhthach_tich_luy = 0
                   WHERE user_id = ?""",
                (hom_nay, user_id),
            )
            await self._conn.commit()
            player = await self.get_player(user_id)

        return {
            "tang_hien_tai": player["bicanh_tang_hien_tai"],
            "luot_con_lai": max(0, config.BICANH_LUOT_MOI_NGAY - player["bicanh_luot_da_dung"]),
            "tu_vi_tich_luy": player["bicanh_tu_vi_tich_luy"],
            "linhthach_tich_luy": player["bicanh_linhthach_tich_luy"],
        }

    async def bat_dau_luot_bicanh(self, user_id: int):
        await self.get_trang_thai_bicanh(user_id)  # đảm bảo đã reset đúng ngày trước khi trừ lượt
        await self._conn.execute(
            """UPDATE nguoi_choi
               SET bicanh_luot_da_dung = bicanh_luot_da_dung + 1, bicanh_tang_hien_tai = 1,
                   bicanh_tu_vi_tich_luy = 0, bicanh_linhthach_tich_luy = 0
               WHERE user_id = ?""",
            (user_id,),
        )
        await self._conn.commit()

    async def qua_tang_bicanh(self, user_id: int, tu_vi_them: int, linhthach_them: int):
        await self._conn.execute(
            """UPDATE nguoi_choi
               SET bicanh_tang_hien_tai = bicanh_tang_hien_tai + 1,
                   bicanh_tu_vi_tich_luy = bicanh_tu_vi_tich_luy + ?,
                   bicanh_linhthach_tich_luy = bicanh_linhthach_tich_luy + ?,
                   tu_vi = tu_vi + ?, linh_thach = linh_thach + ?
               WHERE user_id = ?""",
            (tu_vi_them, linhthach_them, tu_vi_them, linhthach_them, user_id),
        )
        await self._conn.commit()

    async def ket_thuc_luot_bicanh(self, user_id: int):
        await self._conn.execute(
            "UPDATE nguoi_choi SET bicanh_tang_hien_tai = 0 WHERE user_id = ?", (user_id,)
        )
        await self._conn.commit()

    # ---------- Bí Cảnh state ----------
    async def bicanh_get_state(self, user_id: int) -> dict:
        cur=await self._conn.execute("SELECT * FROM bicanh_state WHERE user_id=?",(user_id,)); r=await cur.fetchone()
        if r is None:
            await self._conn.execute("INSERT INTO bicanh_state(user_id,updated_at) VALUES(?,?)",(user_id,int(time.time()))); await self._conn.commit()
            return {"tang":0,"quai":0,"quai_hp":0,"quai_hp_max":0,"player_hp":0,"buff":[],"tu_vi":0,"linhthach":0,"buff_options":[],"buff_floor":0}
        try: buffs=json.loads(r["buff_json"] or '[]')
        except Exception: buffs=[]
        try:
            inv=json.loads(r["inventory_json"] or '{}')
            opts=inv.get("buff_options",[]) or []
            buff_floor=int(inv.get("buff_floor",0) or 0)
            has_continue_flag = "cho_di_tiep" in inv
            cho_di_tiep=bool(inv.get("cho_di_tiep",False))
            bao_menh_da_dung=bool(inv.get("bao_menh_da_dung",False))
        except Exception:
            opts=[]; buff_floor=0; has_continue_flag=False; cho_di_tiep=False; bao_menh_da_dung=False
        # Tương thích state cũ: nếu state cũ chưa có cờ cho_di_tiep và buff đã nhận ở tầng chẵn,
        # ép sang trạng thái chờ Đi tiếp đúng một lần. State mới luôn có cờ để không chặn đánh.
        if (not has_continue_flag and r["tang"] and r["tang"] % 2 == 0
                and buff_floor == r["tang"] and not opts):
            cho_di_tiep = True
        p=await self.get_player(user_id)
        return {"tang":r["tang"],"quai":r["quai"],"quai_hp":r["quai_hp"],"quai_hp_max":r["quai_hp_max"],"player_hp":r["player_hp"] or p["hp"],"buff":buffs,"buff_options":opts,"buff_floor":buff_floor,"cho_di_tiep":cho_di_tiep,"bao_menh_da_dung":bao_menh_da_dung,"tu_vi":p["bicanh_tu_vi_tich_luy"],"linhthach":p["bicanh_linhthach_tich_luy"]}

    async def bicanh_start(self,user_id:int):
        p=await self.get_player(user_id)
        inv_json = json.dumps({"cho_di_tiep": False, "bao_menh_da_dung": False}, ensure_ascii=False)
        await self._conn.execute("UPDATE bicanh_state SET tang=1,quai=1,player_hp=?,buff_json='[]',inventory_json=?,updated_at=? WHERE user_id=?", (p["hp"], inv_json, int(time.time()), user_id)); await self._conn.commit()

    async def bicanh_set_combat(self,user_id:int,player_hp:int,quai_hp:int):
        await self._conn.execute("UPDATE bicanh_state SET player_hp=?,quai_hp=?,updated_at=? WHERE user_id=?",(player_hp,quai_hp,int(time.time()),user_id)); await self._conn.commit()

    async def bicanh_next_enemy(self,user_id:int,player_hp:int,tv:int,lt:int):
        await self._conn.execute("UPDATE nguoi_choi SET bicanh_tu_vi_tich_luy=bicanh_tu_vi_tich_luy+?,bicanh_linhthach_tich_luy=bicanh_linhthach_tich_luy+? WHERE user_id=?",(tv,lt,user_id))
        await self._conn.execute("UPDATE bicanh_state SET quai=quai+1,player_hp=?,quai_hp=0,quai_hp_max=0,updated_at=? WHERE user_id=?",(player_hp,int(time.time()),user_id)); await self._conn.commit()

    async def bicanh_complete_floor(self,user_id:int,player_hp:int,tv:int,lt:int):
        await self._conn.execute("UPDATE nguoi_choi SET bicanh_tu_vi_tich_luy=bicanh_tu_vi_tich_luy+?,bicanh_linhthach_tich_luy=bicanh_linhthach_tich_luy+?,tu_vi=tu_vi+?,linh_thach=linh_thach+? WHERE user_id=?",(tv,lt,tv,lt,user_id))
        await self._conn.execute("UPDATE bicanh_state SET tang=tang+1,quai=1,player_hp=?,quai_hp=0,quai_hp_max=0,updated_at=? WHERE user_id=?",(player_hp,int(time.time()),user_id)); await self._conn.commit()

    async def bicanh_set_buff_options(self,user_id:int,opts:list[str]):
        cur=await self._conn.execute("SELECT buff_json,inventory_json FROM bicanh_state WHERE user_id=?",(user_id,)); r=await cur.fetchone()
        if r is None: await self.bicanh_get_state(user_id); r={"buff_json":'[]','inventory_json':'{}'}
        try: inv=json.loads(r["inventory_json"] or '{}')
        except Exception: inv={}
        inv["buff_options"]=opts
        cur2=await self._conn.execute("SELECT tang FROM bicanh_state WHERE user_id=?",(user_id,)); sr2=await cur2.fetchone()
        inv["buff_floor"]=int(sr2["tang"]) if sr2 else 0
        await self._conn.execute("UPDATE bicanh_state SET inventory_json=? WHERE user_id=?",(json.dumps(inv,ensure_ascii=False),user_id)); await self._conn.commit()

    async def bicanh_choose_buff(self,user_id:int,key:str) -> bool:
        cur=await self._conn.execute("SELECT buff_json,inventory_json FROM bicanh_state WHERE user_id=?",(user_id,)); r=await cur.fetchone()
        if r is None:
            return False
        try: buffs=json.loads(r["buff_json"] or '[]'); inv=json.loads(r["inventory_json"] or '{}')
        except Exception: buffs=[]; inv={}
        opts=inv.get("buff_options",[]) or []
        if key not in opts:
            return False
        buffs.append(key); inv["buff_options"]=[]
        cur2=await self._conn.execute("SELECT tang FROM bicanh_state WHERE user_id=?",(user_id,)); sr2=await cur2.fetchone()
        inv["buff_floor"]=int(sr2["tang"]) if sr2 else int(inv.get("buff_floor",0) or 0)
        await self._conn.execute("UPDATE bicanh_state SET buff_json=?,inventory_json=? WHERE user_id=?",(json.dumps(buffs,ensure_ascii=False),json.dumps(inv,ensure_ascii=False),user_id)); await self._conn.commit()
        return True

    async def _bicanh_update_inv_flag(self, user_id:int, key:str, value):
        cur=await self._conn.execute("SELECT inventory_json FROM bicanh_state WHERE user_id=?",(user_id,))
        r=await cur.fetchone()
        try: inv=json.loads(r["inventory_json"] or '{}') if r else {}
        except Exception: inv={}
        inv[key]=value
        await self._conn.execute("UPDATE bicanh_state SET inventory_json=?,updated_at=? WHERE user_id=?",(json.dumps(inv,ensure_ascii=False),int(time.time()),user_id))
        await self._conn.commit()

    async def bicanh_set_continue(self,user_id:int, value:bool):
        await self._bicanh_update_inv_flag(user_id,"cho_di_tiep",bool(value))

    async def bicanh_set_flag(self,user_id:int,key:str,value):
        await self._bicanh_update_inv_flag(user_id,key,value)

    async def bicanh_dung_hoi_mau_dan(self,user_id:int) -> tuple[bool,str]:
        """Dùng 1 Hồi Máu Đan trong Bí Cảnh; chỉ thay đổi HP của lượt Bí Cảnh."""
        s=await self.bicanh_get_state(user_id)
        if not s["tang"]:
            return False, "Không ở trong Bí Cảnh."
        cur=await self._conn.execute(
            "SELECT id,so_luong FROM vat_pham_so_huu WHERE user_id=? AND vat_pham_key='hoi_mau_dan' AND da_trang_bi=0 ORDER BY id LIMIT 1",
            (user_id,),
        )
        row=await cur.fetchone()
        if not row:
            return False, "Đạo hữu không có Hồi Máu Đan."
        p=await self.get_player(user_id)
        hoi=max(1,round(int(p["hp_max"]) * config.HOI_MAU_DAN_HOI_PHAN_TRAM))
        hp_moi=min(int(p["hp_max"]), int(s["player_hp"])+hoi)
        if int(row["so_luong"])<=1:
            await self._conn.execute("DELETE FROM vat_pham_so_huu WHERE id=?",(row["id"],))
        else:
            await self._conn.execute("UPDATE vat_pham_so_huu SET so_luong=so_luong-1 WHERE id=?",(row["id"],))
        await self._conn.execute("UPDATE bicanh_state SET player_hp=?,updated_at=? WHERE user_id=?",(hp_moi,int(time.time()),user_id))
        await self._conn.commit()
        return True, f"Đã dùng 1 Hồi Máu Đan, hồi +{hp_moi-int(s['player_hp']):,} HP."

    async def bicanh_end(self,user_id:int):
        await self._conn.execute("UPDATE bicanh_state SET tang=0,quai=0,quai_hp=0,quai_hp_max=0,player_hp=0,buff_json='[]',inventory_json='{}' WHERE user_id=?",(user_id,)); await self._conn.commit()

    # ---------- Debuff tẩu hỏa nhập ma ----------

    async def ap_debuff_tau_hoa(self, user_id: int, phan_tram_giam_atk: float, thoi_gian_giay: int):
        await self._conn.execute(
            "UPDATE nguoi_choi SET debuff_atk_phan_tram = ?, debuff_het_han = ? WHERE user_id = ?",
            (phan_tram_giam_atk, int(time.time()) + thoi_gian_giay, user_id),
        )
        await self._conn.commit()

    def debuff_con_hieu_luc(self, player) -> bool:
        return player["debuff_het_han"] > int(time.time())

    # ---------- Tông môn: chế độ xét duyệt gia nhập ----------

    async def dat_yeu_cau_duyet(self, mon_phai_id: int, bat: bool):
        await self._conn.execute(
            "UPDATE mon_phai SET yeu_cau_duyet = ? WHERE id = ?", (1 if bat else 0, mon_phai_id)
        )
        await self._conn.commit()

    async def tao_don_xin_gia_nhap(self, mon_phai_id: int, user_id: int):
        await self._conn.execute(
            "INSERT OR IGNORE INTO mon_phai_don_xin (mon_phai_id, user_id, created_at) VALUES (?, ?, ?)",
            (mon_phai_id, user_id, int(time.time())),
        )
        await self._conn.commit()

    async def huy_don_xin_gia_nhap(self, mon_phai_id: int, user_id: int):
        await self._conn.execute(
            "DELETE FROM mon_phai_don_xin WHERE mon_phai_id = ? AND user_id = ?",
            (mon_phai_id, user_id),
        )
        await self._conn.commit()

    async def get_don_xin_cua_nguoi_choi(self, user_id: int) -> aiosqlite.Row | None:
        cursor = await self._conn.execute(
            "SELECT * FROM mon_phai_don_xin WHERE user_id = ?", (user_id,)
        )
        return await cursor.fetchone()

    async def get_don_xin_theo_mon_phai(self, mon_phai_id: int) -> list[aiosqlite.Row]:
        cursor = await self._conn.execute(
            "SELECT * FROM mon_phai_don_xin WHERE mon_phai_id = ? ORDER BY created_at", (mon_phai_id,)
        )
        return await cursor.fetchall()

    # ---------- Admin ----------

    async def reset_cooldown(self, user_id: int):
        await self._conn.execute(
            "UPDATE nguoi_choi SET last_tuluyen = 0, last_danhquai = 0 WHERE user_id = ?",
            (user_id,),
        )
        await self._conn.commit()

    async def doi_ten(self, user_id: int, ten_moi: str):
        await self._conn.execute(
            "UPDATE nguoi_choi SET ten = ? WHERE user_id = ?", (ten_moi, user_id)
        )
        await self._conn.commit()

    async def get_player_by_ten(self, ten: str) -> aiosqlite.Row | None:
        cursor = await self._conn.execute(
            "SELECT * FROM nguoi_choi WHERE ten = ? ORDER BY tu_vi DESC LIMIT 1", (ten,)
        )
        return await cursor.fetchone()

    async def thong_ke_tong(self) -> dict:
        cursor = await self._conn.execute(
            """SELECT COUNT(*) AS so_nguoi_choi,
                      COALESCE(SUM(tu_vi), 0) AS tong_tu_vi,
                      COALESCE(SUM(linh_thach), 0) AS tong_linh_thach
               FROM nguoi_choi"""
        )
        hang_nguoi_choi = await cursor.fetchone()

        cursor2 = await self._conn.execute("SELECT COUNT(*) AS so_mon_phai FROM mon_phai")
        hang_mon_phai = await cursor2.fetchone()

        cursor3 = await self._conn.execute(
            "SELECT COUNT(*) AS so_dang_thach_dau FROM tong_mon_chien WHERE da_ket_thuc = 0"
        )
        hang_thach_dau = await cursor3.fetchone()

        cursor4 = await self._conn.execute("SELECT COUNT(*) AS so_broadcast_chat FROM broadcast_chat")
        hang_broadcast = await cursor4.fetchone()

        return {
            "so_nguoi_choi": hang_nguoi_choi["so_nguoi_choi"],
            "tong_tu_vi": hang_nguoi_choi["tong_tu_vi"],
            "tong_linh_thach": hang_nguoi_choi["tong_linh_thach"],
            "so_mon_phai": hang_mon_phai["so_mon_phai"],
            "so_dang_thach_dau": hang_thach_dau["so_dang_thach_dau"],
            "so_broadcast_chat": hang_broadcast["so_broadcast_chat"],
        }

    async def xoa_toan_bo_du_lieu_game(self):
        """Xóa sạch toàn bộ dữ liệu người chơi/tông môn/nhiệm vụ/sự kiện.
        Giữ lại bảng broadcast_chat (danh sách chat để thông báo)."""
        await self._conn.executescript(
            """
            DELETE FROM nguoi_choi;
            DELETE FROM mon_phai;
            DELETE FROM nhiem_vu_ngay;
            DELETE FROM nhiem_vu_tuan;
            DELETE FROM doi_lu_de_nghi;
            DELETE FROM tong_mon_chien;
            DELETE FROM thien_kiep;
            """
        )
        await self._conn.commit()
        # Reset auto-increment counters (mon_phai.id, tong_mon_chien.id, thien_kiep.id)
        try:
            await self._conn.execute(
                "DELETE FROM sqlite_sequence WHERE name IN ('mon_phai', 'tong_mon_chien', 'thien_kiep')"
            )
            await self._conn.commit()
        except aiosqlite.OperationalError:
            pass  # sqlite_sequence chưa tồn tại (database chưa từng có bản ghi autoincrement)


def get_canh_gioi_info(idx: int) -> dict:
    idx = max(0, min(idx, len(CANH_GIOI) - 1))
    return CANH_GIOI[idx]


def get_next_canh_gioi_info(idx: int) -> dict | None:
    if idx + 1 >= len(CANH_GIOI):
        return None
    return CANH_GIOI[idx + 1]
