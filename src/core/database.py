"""
Lớp truy cập SQLite dùng chung cho web game tu tiên.
Dùng aiosqlite để tránh block event loop khi đọc/ghi.
"""

import time
import random
import math
import json
import uuid
import unicodedata
import re
import os
import stat
import logging
import contextvars
from pathlib import Path
try:
    import aiosqlite  # dùng package thật khi đã cài từ requirements.txt
except ImportError:  # fallback cho môi trường cũ/offline
    from . import aiosqlite
from . import config
from src.seeds.catalog_seed import seed_v32_catalog
from src.seeds.world_skill_seed import seed_v33_world_skills
from src.core.player_locks import inventory_lock
from src.core.sqlite_guard import SerializedConnection
LOGGER = logging.getLogger("tutien.database")

from .config import (
    PHA_CANH_DAN_BONUS_TOI_DA,
    THANH_TUU, TRANG_BI, KY_NANG,
)


# Cache get_player theo từng request HTTP. Middleware gọi begin_request_player_cache() ở đầu request;
# ngoài request (tác vụ nền, WebSocket, test) biến này là None nên không cache gì cả.
_REQ_PLAYER_CACHE: contextvars.ContextVar = contextvars.ContextVar("req_player_cache", default=None)


def begin_request_player_cache():
    _REQ_PLAYER_CACHE.set({})


class Database:
    def __init__(self, path: str | None = None):
        if not path:
            from src.core.paths import db_path
            path = str(db_path())
        self.path = path
        self._conn: aiosqlite.Connection | None = None
        self._player_columns_cache: set[str] | None = None
        self._config_cache: dict[str, tuple[float, str]] = {}
        self._def_cache: dict = {}

    _DEF_CACHE_MAX = 20000
    _DEF_MISS = object()

    async def _def_read(self, kind: str, sql: str, params: tuple):
        """Đọc bảng định nghĩa (ít đổi) có cache. Cache gắn với def_gen của kết nối nên mọi lệnh ghi vào
        các bảng định nghĩa (xem sqlite_guard._DEF_TABLES) làm cache mất hiệu lực ngay; đang có ghi chưa
        commit thì bỏ qua cache để không đọc/lưu dữ liệu chưa chốt."""
        conn = self._conn
        gen, dirty = conn.def_gen, conn.def_dirty
        key = (kind, sql, params)
        if not dirty:
            hit = self._def_cache.get(key)
            if hit is not None and hit[0] == gen:
                return hit[1]
        cur = await conn.execute(sql, params)
        val = await (cur.fetchone() if kind == "one" else cur.fetchall())
        if kind == "all":
            val = tuple(val)
        if not dirty and gen == conn.def_gen and not conn.def_dirty:
            if len(self._def_cache) >= self._DEF_CACHE_MAX:
                self._def_cache.clear()
            self._def_cache[key] = (gen, val)
        return val

    async def def_fetchone(self, sql: str, params: tuple = ()):
        return await self._def_read("one", sql, tuple(params))

    async def def_fetchall(self, sql: str, params: tuple = ()):
        return list(await self._def_read("all", sql, tuple(params)))

    async def connect(self):
        """Mở SQLite ổn định trên cả Windows VPS và local.

        Ưu tiên WAL để tăng khả năng đọc/ghi đồng thời. Nếu Windows/antivirus chặn
        tạo file -wal/-shm thì tự rơi về DELETE/TRUNCATE và cuối cùng MEMORY thay
        vì làm server chết lúc startup.
        """
        raw_path = Path(self.path).expanduser()
        project_root = Path(__file__).resolve().parents[2]
        db_path = raw_path if raw_path.is_absolute() else (project_root / raw_path)
        db_path = db_path.resolve()
        db_path.parent.mkdir(parents=True, exist_ok=True)

        if db_path.exists():
            try:
                current_mode = db_path.stat().st_mode
                os.chmod(db_path, current_mode | stat.S_IWRITE | stat.S_IREAD)
            except OSError:
                pass
            self._backup_database_once_per_day(db_path)

        self.path = str(db_path)
        raw_conn = await aiosqlite.connect(self.path, timeout=30)
        raw_conn.row_factory = aiosqlite.Row
        self._conn = SerializedConnection(raw_conn)
        await self._conn.execute('PRAGMA busy_timeout=30000')
        await self._conn.execute('PRAGMA foreign_keys=ON')
        await self._conn.execute('PRAGMA temp_store=MEMORY')
        await self._conn.execute('PRAGMA synchronous=NORMAL')
        # V96: cache SQLite khoảng 32 MiB và mmap tối đa 64 MiB để giảm disk I/O.
        await self._conn.execute('PRAGMA cache_size=-32768')
        try:
            await self._conn.execute('PRAGMA mmap_size=67108864')
        except Exception:
            pass
        await self._configure_journal_mode()
        await self._create_tables()
        await self._open_readers()

    async def _open_readers(self):
        """Mở N kết nối chỉ-đọc khi DB chạy WAL, để các SELECT không phải xếp hàng sau kết nối ghi.
        TU_TIEN_DB_READERS=0 tắt tính năng (mọi truy vấn quay về một kết nối như cũ)."""
        if str(getattr(self, 'journal_mode', '')).upper() != 'WAL':
            return
        try:
            count = max(0, min(8, int(os.getenv('TU_TIEN_DB_READERS', '3'))))
        except ValueError:
            count = 3
        readers = []
        try:
            for _ in range(count):
                r = await aiosqlite.connect(self.path, timeout=30)
                r.row_factory = aiosqlite.Row
                for pragma in ('PRAGMA busy_timeout=30000', 'PRAGMA query_only=ON', 'PRAGMA temp_store=MEMORY',
                               'PRAGMA cache_size=-16384', 'PRAGMA mmap_size=67108864'):
                    try:
                        await r.execute(pragma)
                    except Exception:
                        pass
                readers.append(r)
        except Exception as e:
            LOGGER.warning('Không mở được kết nối đọc SQLite, dùng một kết nối: %s', e)
            for r in readers:
                try:
                    await r.close()
                except Exception:
                    pass
            return
        self._conn.attach_readers(readers)

    def _backup_database_once_per_day(self, db_path: Path):
        """Sao lưu trước migration (backup API, gồm cả phần còn trong WAL); lỗi sao lưu không được chặn server."""
        try:
            from src.core.db_backup import backup_now
            backup_now(db_path, db_path.parent / '.backups', config.BACKUP_KEEP_DAYS, config.BACKUP_MIRROR_DIR or None)
        except Exception as e:
            LOGGER.warning('Sao lưu DB lúc khởi động thất bại: %s', e)

    async def _configure_journal_mode(self):
        """Chọn journal tốt nhất mà filesystem hiện tại thực sự cho phép."""
        selected = None
        for candidate in ('WAL', 'DELETE', 'TRUNCATE', 'MEMORY'):
            try:
                cur = await self._conn.execute(f'PRAGMA journal_mode={candidate}')
                row = await cur.fetchone()
                actual = str(row[0] if row else candidate).upper()
                # WAL chỉ được coi là thành công khi SQLite trả đúng WAL.
                if candidate == 'WAL' and actual != 'WAL':
                    continue
                selected = actual
                break
            except Exception:
                try:
                    await self._conn.rollback()
                except Exception:
                    pass
        self.journal_mode = selected or 'MEMORY'

    async def close(self):
        if self._conn:
            await self._conn.close()

    async def _create_tables(self):
        await self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS web_tai_khoan (
                username        TEXT PRIMARY KEY COLLATE NOCASE,
                user_id         INTEGER NOT NULL UNIQUE,
                salt            TEXT NOT NULL,
                password_hash   TEXT NOT NULL,
                created_at      INTEGER NOT NULL DEFAULT (strftime('%s','now'))
            );

            CREATE TABLE IF NOT EXISTS nguoi_choi (
                user_id         INTEGER PRIMARY KEY,
                cultivation_realm_id INTEGER NOT NULL DEFAULT 1,
                cultivation_stage INTEGER NOT NULL DEFAULT 1,
                cultivation_exp INTEGER NOT NULL DEFAULT 0,
                ten             TEXT NOT NULL,
                linh_thach      INTEGER NOT NULL DEFAULT 0,
                hp              INTEGER NOT NULL DEFAULT 10000,
                hp_max          INTEGER NOT NULL DEFAULT 10000,
                atk             INTEGER NOT NULL DEFAULT 100,
                def             INTEGER NOT NULL DEFAULT 700,
                toc_do          INTEGER NOT NULL DEFAULT 100,
                ti_le_bao_kich  REAL NOT NULL DEFAULT 0.10,
                sat_thuong_bao_kich REAL NOT NULL DEFAULT 1.50,
                may_man         INTEGER NOT NULL DEFAULT 0,
                noi_nang        INTEGER NOT NULL DEFAULT 5000,
                noi_nang_max    INTEGER NOT NULL DEFAULT 5000,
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

            CREATE TABLE IF NOT EXISTS bicanh_buff_dinh_nghia (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                buff_key        TEXT NOT NULL UNIQUE,
                ten             TEXT NOT NULL,
                nhom            TEXT NOT NULL DEFAULT 'cong',
                mo_ta           TEXT NOT NULL DEFAULT '',
                hieu_ung_json   TEXT NOT NULL DEFAULT '[]',
                kich_hoat       INTEGER NOT NULL DEFAULT 1,
                thu_tu          INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS danh_hieu_dinh_nghia (
                key TEXT PRIMARY KEY, ten TEXT NOT NULL, mo_ta TEXT NOT NULL DEFAULT '',
                atk REAL NOT NULL DEFAULT 0, def REAL NOT NULL DEFAULT 0, hp REAL NOT NULL DEFAULT 0,
                stat_json TEXT NOT NULL DEFAULT '{}', enabled INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS ky_nang_dinh_nghia (
                key                 TEXT PRIMARY KEY,
                ten                 TEXT NOT NULL,
                kha_nang            INTEGER NOT NULL CHECK (kha_nang BETWEEN 0 AND 4),
                chi_so_su_dung      TEXT NOT NULL,
                thong_so            REAL NOT NULL DEFAULT 1,
                canh_gioi_yeu_cau   INTEGER NOT NULL DEFAULT 0,
                hoi_chieu           INTEGER NOT NULL DEFAULT 0,
                noinang              INTEGER NOT NULL DEFAULT 0,
                loai_kn             INTEGER NOT NULL DEFAULT 0 CHECK (loai_kn IN (0,1)),
                mo_ta               TEXT NOT NULL DEFAULT '',
                enabled             INTEGER NOT NULL DEFAULT 1,
                created_at          INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS linh_can (
                id INTEGER PRIMARY KEY, ten TEXT NOT NULL, ma TEXT NOT NULL UNIQUE, so_luong INTEGER NOT NULL,
                ti_le INTEGER NOT NULL, he_so_exp INTEGER NOT NULL, ti_le_ha INTEGER NOT NULL, ti_le_trung INTEGER NOT NULL,
                ti_le_thuong INTEGER NOT NULL, ti_le_cuc INTEGER NOT NULL, trang_thai INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS pham_chat_linh_can (
                id INTEGER PRIMARY KEY, ma TEXT NOT NULL UNIQUE, ten TEXT NOT NULL, min_tinh_khiet INTEGER NOT NULL,
                max_tinh_khiet INTEGER NOT NULL, he_so_uy_luc INTEGER NOT NULL, trang_thai INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS chien_dau_state (
                user_id INTEGER PRIMARY KEY,
                monster_name TEXT NOT NULL,
                monster_hp INTEGER NOT NULL,
                monster_hp_max INTEGER NOT NULL,
                monster_atk INTEGER NOT NULL,
                monster_def INTEGER NOT NULL,
                monster_speed INTEGER NOT NULL DEFAULT 10,
                monster_realm INTEGER NOT NULL DEFAULT 0,
                player_hp INTEGER NOT NULL,
                buff_atk REAL NOT NULL DEFAULT 0,
                buff_def REAL NOT NULL DEFAULT 0,
                buff_speed REAL NOT NULL DEFAULT 0,
                monster_stunned INTEGER NOT NULL DEFAULT 0,
                turn_no INTEGER NOT NULL DEFAULT 1,
                log_json TEXT NOT NULL DEFAULT '[]',
                started_at INTEGER NOT NULL DEFAULT 0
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
                id_vp               INTEGER PRIMARY KEY AUTOINCREMENT,
                key                 TEXT NOT NULL UNIQUE,
                ten                 TEXT NOT NULL,
                type                INTEGER NOT NULL DEFAULT 7,
                do_tinh_khiet       INTEGER NOT NULL DEFAULT 100,
                canh_gioi_yeu_cau   INTEGER NOT NULL DEFAULT 0,
                tao_boi_admin       INTEGER NOT NULL DEFAULT 0,
                drop_rate           REAL NOT NULL DEFAULT 1.0,
                admin_only          INTEGER NOT NULL DEFAULT 0,
                hidden              INTEGER NOT NULL DEFAULT 0,
                cho_phep_stack      INTEGER NOT NULL DEFAULT 1,
                mo_ta               TEXT NOT NULL DEFAULT '',
                pham_cap_id         INTEGER NOT NULL DEFAULT 1,
                do_tinh_khiet_id    INTEGER NOT NULL DEFAULT 3,
                tran_phap_id        INTEGER,
                ky_nang_key         TEXT,
                cong_thuc_id        INTEGER,
                cong_thuc_luyen_khi_id INTEGER,
                trung_linh_thu_id   INTEGER,
                thoi_gian_ap        INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY(type) REFERENCES type_vp(id_type),
                FOREIGN KEY(pham_cap_id) REFERENCES pham_cap_vat_pham(id)
            );
            """
        )

        await self._conn.commit()
        await self._migrate_them_cot()
        await self._init_item_system()
        await self._init_alchemy_system()
        await seed_v32_catalog(self._conn)
        await self._init_linh_can_system()
        await self._init_cultivation_system()
        await self._migrate_player_schema_v28()
        await self._init_name_guard_v28()
        await self._init_map_system()
        await seed_v33_world_skills(self._conn)
        await self._seed_bicanh_buff_dinh_nghia()

    async def _seed_bicanh_buff_dinh_nghia(self):
        """Chèn sẵn bộ buff mặc định cho Bí Cảnh nếu bảng đang trống, để có ngay dữ liệu
        chơi được. Không đụng vào dữ liệu đã có (admin có thể sửa/thêm buff trực tiếp
        trong bảng bicanh_buff_dinh_nghia bất kỳ lúc nào, không cần sửa code).

        hieu_ung_json là danh sách {"stat": <tên_stat>, "values": [v1, v2, v3, ...]}.
        v1 áp dụng cho lần chọn đầu (stack 1), v2 cho lần thứ 2 cùng buff_key, v.v.
        (diminishing returns theo đúng thứ tự). Nếu chọn nhiều lần hơn độ dài values,
        giá trị cuối cùng trong mảng được lặp lại.

        Các stat hỗ trợ: atk_percent, hp_percent (âm = trừ HP tối đa), crit_percent
        (cộng thẳng vào tỉ lệ bạo kích, đơn vị %), xuyen_giap_percent (giảm def quái
        trong Bí Cảnh), giam_st_percent (giảm sát thương nhận trong Bí Cảnh),
        hoi_moi_tang_percent (hồi % HP tối đa mỗi khi qua tầng).
        """
        cur = await self._conn.execute("SELECT COUNT(*) c FROM bicanh_buff_dinh_nghia")
        row = await cur.fetchone()
        if row and int(row["c"]) > 0:
            return
        mac_dinh = [
            # ---- Nhóm Công: sát thương thuần ----
            ("cong_atk", "Kiếm Ý Băng Sơn", "cong", "Tăng sát thương công kích trong Bí Cảnh.",
             [{"stat": "atk_percent", "values": [15, 10, 6, 4]}]),
            ("cong_bao_kich", "Sát Cơ Tiềm Long", "cong", "Tăng tỉ lệ bạo kích trong Bí Cảnh.",
             [{"stat": "crit_percent", "values": [8, 5, 3, 2]}]),
            ("cong_xuyen_giap", "Phá Giáp Chân Quyết", "cong", "Xuyên một phần phòng ngự của Huyễn Thú.",
             [{"stat": "xuyen_giap_percent", "values": [12, 8, 5, 3]}]),
            # ---- Nhóm Thủ: sinh tồn ----
            ("thu_hp", "Kim Cang Bất Hoại", "thu", "Tăng Khí huyết tối đa trong Bí Cảnh.",
             [{"stat": "hp_percent", "values": [15, 10, 6, 4]}]),
            ("thu_giam_st", "Huyền Giáp Hộ Thân", "thu", "Giảm sát thương nhận vào trong Bí Cảnh.",
             [{"stat": "giam_st_percent", "values": [10, 7, 4, 2]}]),
            ("thu_hoi_phuc", "Sinh Cơ Tuần Hoàn", "thu", "Hồi % Khí huyết tối đa mỗi khi vượt qua một tầng.",
             [{"stat": "hoi_moi_tang_percent", "values": [8, 5, 3, 2]}]),
            # ---- Nhóm Đặc biệt: rủi ro cao, đổi lối chơi, KHÔNG an toàn tuyệt đối ----
            ("db_cuong_bao", "Cuồng Bạo Chi Lực", "dac_biet",
             "Bùng nổ sát thương nhưng tự hủy hoại thân thể: +40% Chiến lực, -20% Khí huyết tối đa.",
             [{"stat": "atk_percent", "values": [40, 25]}, {"stat": "hp_percent", "values": [-20, -12]}]),
            ("db_huyet_te", "Huyết Tế Chi Đạo", "dac_biet",
             "Dùng máu tươi ép ra sát cơ: +25% tỉ lệ bạo kích, nhưng -10% giảm sát thương (chịu đau hơn).",
             [{"stat": "crit_percent", "values": [25, 15]}, {"stat": "giam_st_percent", "values": [-10, -6]}]),
            ("db_pha_phong", "Phá Phong Nhất Kích", "dac_biet",
             "Dồn toàn lực xuyên phá: +20% xuyên giáp, nhưng -15% Khí huyết tối đa.",
             [{"stat": "xuyen_giap_percent", "values": [20, 12]}, {"stat": "hp_percent", "values": [-15, -9]}]),
        ]
        for i, (key, ten, nhom, mota, hieu_ung) in enumerate(mac_dinh):
            await self._conn.execute(
                "INSERT OR IGNORE INTO bicanh_buff_dinh_nghia(buff_key,ten,nhom,mo_ta,hieu_ung_json,kich_hoat,thu_tu) VALUES(?,?,?,?,?,1,?)",
                (key, ten, nhom, mota, json.dumps(hieu_ung, ensure_ascii=False), i),
            )
        await self._conn.commit()

    async def get_nguoi_choi_columns(self, refresh: bool = False) -> set[str]:
        """Cache schema nguoi_choi để hot-path không PRAGMA table_info mỗi request."""
        if refresh or self._player_columns_cache is None:
            cur = await self._conn.execute("PRAGMA table_info(nguoi_choi)")
            self._player_columns_cache = {str(row["name"]) for row in await cur.fetchall()}
        return set(self._player_columns_cache)

    async def ensure_nguoi_choi_columns(self, additions: dict[str, str]):
        """Bảo đảm các cột trạng thái nhân vật tồn tại trong bảng nguoi_choi.

        Nâng cấp dạng một giá trị / một JSON thuộc trực tiếp một nhân vật nên lưu tại
        nguoi_choi. Lịch sử, log và quan hệ nhiều dòng vẫn tách bảng để truy vấn tốt.
        """
        cols = await self.get_nguoi_choi_columns(refresh=True)
        for name, definition in additions.items():
            if name not in cols:
                await self._conn.execute(f"ALTER TABLE nguoi_choi ADD COLUMN {name} {definition}")
                cols.add(name)
        self._player_columns_cache = set(cols)
        return cols


    async def _migrate_player_core_legacy(self):
        """Gom dữ liệu 1:1 cũ vào nguoi_choi rồi loại bỏ các bảng player legacy."""
        await self.ensure_nguoi_choi_columns({
            "linh_can_chi_tiet_json": "TEXT NOT NULL DEFAULT '[]'",
            "diem_danh_ngay_hien_tai": "INTEGER NOT NULL DEFAULT 1",
            "diem_danh_lan_cuoi_ngay": "TEXT NOT NULL DEFAULT ''",
            "diem_danh_tong_lan": "INTEGER NOT NULL DEFAULT 0",
            "diem_danh_updated_at": "INTEGER NOT NULL DEFAULT 0",
            "hanh_trinh_khoi_dao_started_at": "INTEGER NOT NULL DEFAULT 0",
            "hanh_trinh_khoi_dao_claimed_json": "TEXT NOT NULL DEFAULT '[]'",
            "hanh_trinh_khoi_dao_updated_at": "INTEGER NOT NULL DEFAULT 0",
            "inventory_version": "INTEGER NOT NULL DEFAULT 0",
        })

        exists = await (await self._conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='player_linh_can'"
        )).fetchone()
        if exists:
            rows = await (await self._conn.execute(
                "SELECT player_id,he,do_tinh_khiet FROM player_linh_can ORDER BY player_id,id"
            )).fetchall()
            grouped = {}
            for r in rows:
                grouped.setdefault(int(r['player_id']), []).append({
                    'he': str(r['he']), 'do_tinh_khiet': int(r['do_tinh_khiet'] or 0)
                })
            for uid, details in grouped.items():
                cur = await (await self._conn.execute(
                    "SELECT linh_can_chi_tiet_json FROM nguoi_choi WHERE user_id=?", (uid,)
                )).fetchone()
                current = self._json_list(cur['linh_can_chi_tiet_json']) if cur else []
                if not current:
                    await self._conn.execute(
                        "UPDATE nguoi_choi SET linh_can_chi_tiet_json=? WHERE user_id=?",
                        (json.dumps(details, ensure_ascii=False, separators=(',', ':')), uid)
                    )
            await self._conn.execute("DROP TABLE player_linh_can")

        exists = await (await self._conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='player_diem_danh'"
        )).fetchone()
        if exists:
            sql = (
                "UPDATE nguoi_choi SET "
                "diem_danh_ngay_hien_tai=COALESCE((SELECT p.ngay_hien_tai FROM player_diem_danh p WHERE p.player_id=nguoi_choi.user_id),diem_danh_ngay_hien_tai),"
                "diem_danh_lan_cuoi_ngay=COALESCE((SELECT p.lan_cuoi_ngay FROM player_diem_danh p WHERE p.player_id=nguoi_choi.user_id),diem_danh_lan_cuoi_ngay),"
                "diem_danh_tong_lan=COALESCE((SELECT p.tong_lan FROM player_diem_danh p WHERE p.player_id=nguoi_choi.user_id),diem_danh_tong_lan),"
                "diem_danh_updated_at=COALESCE((SELECT p.updated_at FROM player_diem_danh p WHERE p.player_id=nguoi_choi.user_id),diem_danh_updated_at) "
                "WHERE EXISTS(SELECT 1 FROM player_diem_danh p WHERE p.player_id=nguoi_choi.user_id)"
            )
            await self._conn.execute(sql)
            await self._conn.execute("DROP TABLE player_diem_danh")

        exists = await (await self._conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='hanh_trinh_khoi_dao'"
        )).fetchone()
        if exists:
            sql = (
                "UPDATE nguoi_choi SET "
                "hanh_trinh_khoi_dao_started_at=COALESCE((SELECT h.started_at FROM hanh_trinh_khoi_dao h WHERE h.user_id=nguoi_choi.user_id),hanh_trinh_khoi_dao_started_at),"
                "hanh_trinh_khoi_dao_claimed_json=COALESCE((SELECT h.claimed_json FROM hanh_trinh_khoi_dao h WHERE h.user_id=nguoi_choi.user_id),hanh_trinh_khoi_dao_claimed_json),"
                "hanh_trinh_khoi_dao_updated_at=COALESCE((SELECT h.updated_at FROM hanh_trinh_khoi_dao h WHERE h.user_id=nguoi_choi.user_id),hanh_trinh_khoi_dao_updated_at) "
                "WHERE EXISTS(SELECT 1 FROM hanh_trinh_khoi_dao h WHERE h.user_id=nguoi_choi.user_id)"
            )
            await self._conn.execute(sql)
            await self._conn.execute("DROP TABLE hanh_trinh_khoi_dao")

        await self._conn.commit()

    async def _migrate_them_cot(self):
        """Thêm cột mới vào database cũ (tạo trước khi có tính năng đánh quái/tông môn)."""
        cursor = await self._conn.execute("PRAGMA table_info(nguoi_choi)")
        cols = {row["name"] for row in await cursor.fetchall()}

        # V72: gom dữ liệu 1:1 của player vào bảng trung tâm nguoi_choi.
        await self._migrate_player_core_legacy()
        cursor = await self._conn.execute("PRAGMA table_info(nguoi_choi)")
        cols = {row["name"] for row in await cursor.fetchall()}

        # V25: kỹ năng người chơi được lưu thẳng trong nguoi_choi bằng JSON.
        # kn_nguoi_choi = [[key,0|1], ...], kn_da_trang_bi = [[key,hoi_chieu_con_lai], ...].
        if "kn_nguoi_choi" not in cols:
            await self._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN kn_nguoi_choi TEXT NOT NULL DEFAULT '[]'")
            cols.add("kn_nguoi_choi")
        if "kn_da_trang_bi" not in cols:
            await self._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN kn_da_trang_bi TEXT NOT NULL DEFAULT '[]'")
            cols.add("kn_da_trang_bi")

        old_kn = await self._conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='ky_nang_nguoi_choi'")
        if await old_kn.fetchone():
            kn_cols={row['name'] for row in await (await self._conn.execute('PRAGMA table_info(ky_nang_nguoi_choi)')).fetchall()}
            rows=await (await self._conn.execute('SELECT * FROM ky_nang_nguoi_choi ORDER BY user_id,ky_nang_key')).fetchall()
            grouped={}
            for r in rows:
                if int(r['cap_do'] or 0)<=0: continue
                uid=int(r['user_id']); key=str(r['ky_nang_key'])
                eq=1 if 'da_trang_bi' in kn_cols and int(r['da_trang_bi'] or 0) else 0
                cd=max(0,int(r['hoi_chieu_con_lai'] or 0)) if 'hoi_chieu_con_lai' in kn_cols else 0
                grouped.setdefault(uid,[]).append((key,eq,cd))
            for uid,entries in grouped.items():
                learned=[[k,e] for k,e,c in entries]
                equipped=[[k,c] for k,e,c in entries if e]
                await self._conn.execute('UPDATE nguoi_choi SET kn_nguoi_choi=?,kn_da_trang_bi=? WHERE user_id=?',(json.dumps(learned,ensure_ascii=False,separators=(',',':')),json.dumps(equipped,ensure_ascii=False,separators=(',',':')),uid))
            await self._conn.executescript('DROP TRIGGER IF EXISTS trg_kn_trang_bi_limit_update; DROP TRIGGER IF EXISTS trg_kn_trang_bi_limit_insert; DROP TABLE ky_nang_nguoi_choi;')

        old_cd=await self._conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='ky_nang_hoi_chieu_luot'")
        if await old_cd.fetchone():
            await self._conn.execute('DROP TABLE ky_nang_hoi_chieu_luot')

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
        if "linh_can_da_thuc_tinh" not in cols:
            await self._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN linh_can_da_thuc_tinh INTEGER NOT NULL DEFAULT 0")
        if "linh_can_loai_id" not in cols:
            await self._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN linh_can_loai_id INTEGER")
        if "last_daotoa" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN last_daotoa INTEGER NOT NULL DEFAULT 0"
            )
        if "dot_pha_bonus" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN dot_pha_bonus REAL NOT NULL DEFAULT 0"
            )
        if "dot_pha_bonus_muc_tieu" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN dot_pha_bonus_muc_tieu INTEGER NOT NULL DEFAULT 0"
            )
        if "tong_tuluyen" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN tong_tuluyen INTEGER NOT NULL DEFAULT 0"
            )
        if "tong_danhquai_thang" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN tong_danhquai_thang INTEGER NOT NULL DEFAULT 0"
            )
        if "diem_ky_nang" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN diem_ky_nang INTEGER NOT NULL DEFAULT 0"
            )
        if "bicanh_tang_hien_tai" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN bicanh_tang_hien_tai INTEGER NOT NULL DEFAULT 0"
            )
        if "bicanh_tang_cao_nhat" not in cols:
            await self._conn.execute(
                "ALTER TABLE nguoi_choi ADD COLUMN bicanh_tang_cao_nhat INTEGER NOT NULL DEFAULT 0"
            )
        await self._conn.execute(
            "UPDATE nguoi_choi SET bicanh_tang_cao_nhat=MAX(COALESCE(bicanh_tang_cao_nhat,0),COALESCE(bicanh_tang_hien_tai,0))"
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
        if "toc_do" not in cols:
            await self._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN toc_do INTEGER NOT NULL DEFAULT 10")
        if "ti_le_bao_kich" not in cols:
            await self._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN ti_le_bao_kich REAL NOT NULL DEFAULT 0.10")
        if "sat_thuong_bao_kich" not in cols:
            await self._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN sat_thuong_bao_kich REAL NOT NULL DEFAULT 1.50")
        if "may_man" not in cols:
            await self._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN may_man INTEGER NOT NULL DEFAULT 0")
        if "noi_nang" not in cols:
            await self._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN noi_nang INTEGER NOT NULL DEFAULT 50")
        if "noi_nang_max" not in cols:
            await self._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN noi_nang_max INTEGER NOT NULL DEFAULT 50")
        if "nhan_khong_gian" not in cols:
            await self._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN nhan_khong_gian TEXT NOT NULL DEFAULT '[]'")
        if "da_trang_bi" not in cols:
            await self._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN da_trang_bi TEXT NOT NULL DEFAULT '[]'")
        # Migration danh hiệu: bảo đảm các cột stat riêng tồn tại cả với DB tạo từ bản cũ.
        cur_dh = await self._conn.execute("PRAGMA table_info(danh_hieu_dinh_nghia)")
        cols_dh = {row[1] for row in await cur_dh.fetchall()}
        for col, definition in (("atk", "REAL NOT NULL DEFAULT 0"), ("def", "REAL NOT NULL DEFAULT 0"), ("hp", "REAL NOT NULL DEFAULT 0"), ("stat_json", "TEXT NOT NULL DEFAULT '{}'"), ("enabled", "INTEGER NOT NULL DEFAULT 1")):
            if col not in cols_dh:
                await self._conn.execute(f"ALTER TABLE danh_hieu_dinh_nghia ADD COLUMN {col} {definition}")
        cursor_knd = await self._conn.execute("PRAGMA table_info(ky_nang_dinh_nghia)")
        cols_knd = {row["name"] for row in await cursor_knd.fetchall()}
        if "noinang" not in cols_knd:
            await self._conn.execute("ALTER TABLE ky_nang_dinh_nghia ADD COLUMN noinang INTEGER NOT NULL DEFAULT 0")
        if "loai_kn" not in cols_knd:
            await self._conn.execute("ALTER TABLE ky_nang_dinh_nghia ADD COLUMN loai_kn INTEGER NOT NULL DEFAULT 0")
        if "linh_can_can" not in cols_knd:
            await self._conn.execute("ALTER TABLE ky_nang_dinh_nghia ADD COLUMN linh_can_can TEXT NOT NULL DEFAULT 'vo'")
        if "he_ky_nang" not in cols_knd:
            await self._conn.execute("ALTER TABLE ky_nang_dinh_nghia ADD COLUMN he_ky_nang TEXT NOT NULL DEFAULT 'vo'")

        cur_cd = await self._conn.execute("PRAGMA table_info(chien_dau_state)")
        cols_cd = {row["name"] for row in await cur_cd.fetchall()}
        if "log_json" not in cols_cd:
            await self._conn.execute("ALTER TABLE chien_dau_state ADD COLUMN log_json TEXT NOT NULL DEFAULT '[]'")
        if "reward_claimed" not in cols_cd:
            await self._conn.execute("ALTER TABLE chien_dau_state ADD COLUMN reward_claimed INTEGER NOT NULL DEFAULT 0")
        if "monster_skill_state" not in cols_cd:
            await self._conn.execute("ALTER TABLE chien_dau_state ADD COLUMN monster_skill_state TEXT NOT NULL DEFAULT '{}'")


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

        # Người chơi cũ chưa thức tỉnh Linh Căn: giữ nguyên, không tự random khi đăng nhập.

        # V28: hệ cảnh giới cũ đã được loại bỏ. Bonus hiện lấy từ cultivation_*.
        cursor_co = await self._conn.execute("SELECT value FROM cau_hinh WHERE key='da_bu_chi_so_dot_pha_v1'")
        if await cursor_co.fetchone() is None:
            await self._conn.execute("INSERT INTO cau_hinh(key,value) VALUES('da_bu_chi_so_dot_pha_v1','1')")
            await self._conn.commit()

        for tt in THANH_TUU:
            await self._conn.execute("INSERT OR IGNORE INTO danh_hieu_dinh_nghia(key,ten,mo_ta) VALUES(?,?,?)",(tt["id"],tt["ten"],f"Thành tựu: {tt['muc_tieu']} {tt['loai']}"))
        await self._conn.commit()


    async def _migrate_player_schema_v28(self):
        """V28: loại bỏ tu_vi/canh_gioi_idx và đưa 3 cột cultivation lên đầu bảng."""
        info=await (await self._conn.execute("PRAGMA table_info(nguoi_choi)")).fetchall()
        names=[r["name"] for r in info]
        desired_prefix=["user_id","cultivation_realm_id","cultivation_stage","cultivation_exp","ten"]
        needs=("tu_vi" in names or "canh_gioi_idx" in names or names[:5]!=desired_prefix)
        if not needs:
            return
        # Đồng bộ lần cuối từ schema cũ nếu còn tồn tại.
        if "tu_vi" in names and "cultivation_exp" in names:
            await self._conn.execute("UPDATE nguoi_choi SET cultivation_exp=CASE WHEN cultivation_exp=0 AND tu_vi>0 THEN tu_vi ELSE cultivation_exp END")
        if "canh_gioi_idx" in names and "cultivation_realm_id" in names:
            await self._conn.execute("UPDATE nguoi_choi SET cultivation_realm_id=CASE WHEN cultivation_realm_id=1 AND canh_gioi_idx>0 THEN MIN(15,canh_gioi_idx+1) ELSE cultivation_realm_id END")
        await self._conn.commit()
        info=await (await self._conn.execute("PRAGMA table_info(nguoi_choi)")).fetchall()
        keep=[r for r in info if r["name"] not in ("tu_vi","canh_gioi_idx")]
        by={r["name"]:r for r in keep}
        ordered=[by[n] for n in desired_prefix if n in by] + [r for r in keep if r["name"] not in desired_prefix]
        defs=[]
        for r in ordered:
            name='"'+str(r["name"]).replace('"','""')+'"'
            typ=str(r["type"] or "TEXT")
            d=f"{name} {typ}"
            if int(r["pk"] or 0): d+=" PRIMARY KEY"
            if int(r["notnull"] or 0): d+=" NOT NULL"
            if r["dflt_value"] is not None: d+=f" DEFAULT {r['dflt_value']}"
            defs.append(d)
        cols=", ".join('"'+str(r["name"]).replace('"','""')+'"' for r in ordered)
        await self._conn.execute("PRAGMA foreign_keys=OFF")
        try:
            await self._conn.execute("DROP TABLE IF EXISTS nguoi_choi_v28")
            await self._conn.execute("CREATE TABLE nguoi_choi_v28("+",".join(defs)+")")
            await self._conn.execute(f"INSERT INTO nguoi_choi_v28({cols}) SELECT {cols} FROM nguoi_choi")
            await self._conn.execute("DROP TABLE nguoi_choi")
            await self._conn.execute("ALTER TABLE nguoi_choi_v28 RENAME TO nguoi_choi")
            await self._conn.commit()
        finally:
            await self._conn.execute("PRAGMA foreign_keys=ON")
        bad=await (await self._conn.execute("PRAGMA foreign_key_check")).fetchall()
        if bad:
            raise RuntimeError(f"V28 migration foreign_key_check failed: {len(bad)} lỗi")

    @staticmethod
    def _name_key_v28(value: str) -> tuple[str,str]:
        raw=unicodedata.normalize("NFKC", " ".join(str(value or "").strip().split())).casefold()
        no_acc=''.join(c for c in unicodedata.normalize("NFD",raw) if unicodedata.category(c)!="Mn")
        normalized=' '.join(re.findall(r"[a-z0-9]+",no_acc))
        compact=''.join(re.findall(r"[a-z0-9]+",no_acc))
        return normalized, compact

    async def _init_name_guard_v28(self):
        await self._conn.executescript("""
        CREATE TABLE IF NOT EXISTS ten_dinh_danh(
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          loai TEXT NOT NULL,
          owner_id INTEGER NOT NULL,
          ten_goc TEXT NOT NULL,
          ten_chuan TEXT NOT NULL,
          ten_rut_gon TEXT NOT NULL,
          created_at INTEGER NOT NULL,
          UNIQUE(loai,owner_id),
          UNIQUE(loai,ten_chuan)
        );
        CREATE INDEX IF NOT EXISTS idx_ten_dinh_danh_rut_gon ON ten_dinh_danh(loai,ten_rut_gon);
        """)
        await self._conn.execute("INSERT OR IGNORE INTO cau_hinh(key,value) VALUES('ten_gan_giong_nguong','0.88')")
        now=int(time.time())
        for r in await (await self._conn.execute("SELECT user_id,ten FROM nguoi_choi")).fetchall():
            n,c=self._name_key_v28(r["ten"])
            await self._conn.execute("""INSERT OR REPLACE INTO ten_dinh_danh(loai,owner_id,ten_goc,ten_chuan,ten_rut_gon,created_at)
              VALUES('dao_hieu',?,?,?,?,?)""",(int(r["user_id"]),r["ten"],n,c,now))
        for r in await (await self._conn.execute("SELECT id,ten FROM mon_phai")).fetchall():
            n,c=self._name_key_v28(r["ten"])
            await self._conn.execute("""INSERT OR REPLACE INTO ten_dinh_danh(loai,owner_id,ten_goc,ten_chuan,ten_rut_gon,created_at)
              VALUES('tong_mon',?,?,?,?,?)""",(int(r["id"]),r["ten"],n,c,now))
        await self._conn.commit()

    async def _init_item_system(self):
        """Khởi tạo/migrate hệ thống vật phẩm dùng PHẨM CẤP làm nguồn độ hiếm duy nhất."""
        await self._conn.executescript("""
        CREATE TABLE IF NOT EXISTS npc_template(
            id_npc INTEGER PRIMARY KEY AUTOINCREMENT,
            ten_npc TEXT NOT NULL UNIQUE
        );
        CREATE TABLE IF NOT EXISTS tab_shop(
            id_tab_shop INTEGER PRIMARY KEY AUTOINCREMENT,
            ten_tab_shop TEXT NOT NULL UNIQUE
        );
        CREATE TABLE IF NOT EXISTS vat_pham_chi_so(
            id_chi_so INTEGER PRIMARY KEY,
            tac_dung TEXT NOT NULL UNIQUE,
            mo_ta TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS type_vp(
            id_type INTEGER PRIMARY KEY,
            ten_type TEXT NOT NULL UNIQUE,
            mo_ta TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS pham_cap_vat_pham(
            id INTEGER PRIMARY KEY,
            key TEXT NOT NULL UNIQUE,
            ten TEXT NOT NULL UNIQUE,
            thu_tu INTEGER NOT NULL UNIQUE,
            mo_ta TEXT NOT NULL DEFAULT '',
            ti_le_xuat_hien INTEGER NOT NULL DEFAULT 0,
            he_so_suc_manh REAL NOT NULL DEFAULT 1,
            ma_mau TEXT NOT NULL DEFAULT '#d6d6d6'
        );
        CREATE TABLE IF NOT EXISTS do_tinh_khiet_vat_pham(
            id INTEGER PRIMARY KEY,
            key TEXT NOT NULL UNIQUE,
            ten TEXT NOT NULL UNIQUE,
            ti_le_chi_so REAL NOT NULL DEFAULT 0,
            bonus_luyen_dan REAL NOT NULL DEFAULT 0,
            thu_tu INTEGER NOT NULL UNIQUE,
            mo_ta TEXT NOT NULL DEFAULT '',
            ma_mau TEXT NOT NULL DEFAULT '#f4f4f4',
            min_percent INTEGER NOT NULL DEFAULT 1,
            max_percent INTEGER NOT NULL DEFAULT 120
        );
        CREATE TABLE IF NOT EXISTS type_ki_nang(
            id_type INTEGER PRIMARY KEY,
            ten_type TEXT NOT NULL UNIQUE,
            mo_ta TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS loai_ky_nang(
            id_loai INTEGER PRIMARY KEY,
            ten_loai TEXT NOT NULL UNIQUE,
            mo_ta TEXT NOT NULL DEFAULT ''
        );
        """)

        pham_caps=[
            (1,'pham_cap','Phàm cấp',1,500000,1.00,'#b8b8b8'),(2,'dia_cap','Địa cấp',2,220000,1.12,'#8fd36b'),
            (3,'thien_cap','Thiên cấp',3,120000,1.25,'#73b7ff'),(4,'huyen_cap','Huyền cấp',4,70000,1.40,'#a88cff'),
            (5,'linh_cap','Linh cấp',5,40000,1.60,'#58dfca'),(6,'thanh_cap','Thánh cấp',6,22000,1.85,'#ffd166'),
            (7,'thanh_vuong_cap','Thánh Vương cấp',7,14000,2.15,'#ff9f43'),(8,'phan_hu_cap','Phản Hư cấp',8,8000,2.50,'#ff6b81'),
            (9,'hu_vuong_cap','Hư Vương cấp',9,4000,2.90,'#e056fd'),(10,'dao_nguyen_cap','Đạo Nguyên cấp',10,1800,3.40,'#f368e0'),
            (11,'de_cap','Đế cấp',11,200,4.00,'#ff4757')]
        for i,key,ten,thu,rate,power,color in pham_caps:
            await self._conn.execute("""INSERT INTO pham_cap_vat_pham(id,key,ten,thu_tu,ti_le_xuat_hien,he_so_suc_manh,ma_mau,mo_ta)
                VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET key=excluded.key,ten=excluded.ten,thu_tu=excluded.thu_tu,
                ti_le_xuat_hien=excluded.ti_le_xuat_hien,he_so_suc_manh=excluded.he_so_suc_manh,ma_mau=excluded.ma_mau""",
                (i,key,ten,thu,rate,power,color,f'Phẩm cấp {ten}'))

        for row in [
            (1,'ha','Hạ phẩm',20,0,1,'Tăng 20% base option; không cộng bonus luyện đan','#f4f4f4',1,39),
            (2,'trung','Trung phẩm',40,2,2,'Tăng 40% base option; +2 luyện đan','#4da3ff',40,69),
            (3,'thuong','Thượng phẩm',80,5,3,'Tăng 80% base option; +5 luyện đan','#b56cff',70,100),
            (4,'cuc','Cực phẩm',100,10,4,'Tăng 100% base option; +10 luyện đan','#ff9f43',101,120)]:
            await self._conn.execute("INSERT OR IGNORE INTO do_tinh_khiet_vat_pham(id,key,ten,ti_le_chi_so,bonus_luyen_dan,thu_tu,mo_ta,ma_mau,min_percent,max_percent) VALUES(?,?,?,?,?,?,?,?,?,?)",row)

        options=[(1,'hp','Tăng Khí huyết cố định'),(2,'hp_percent','Tăng Khí huyết theo phần trăm'),(3,'atk','Tăng Chiến lực cố định'),
                 (4,'atk_percent','Tăng Chiến lực theo phần trăm'),(5,'def','Tăng Phòng ngự cố định'),(6,'def_percent','Tăng Phòng ngự theo phần trăm'),
                 (7,'speed','Tăng Thân pháp cố định'),(8,'speed_percent','Tăng Thân pháp theo phần trăm'),(9,'ti_le_bao_kich','Tăng tỉ lệ bạo kích'),
                 (10,'sat_thuong_bao_kich','Tăng sát thương bạo kích'),(11,'cap_cuong_hoa','Cấp cường hóa'),
                 (12,'ti_le_thanh_dan','Tăng tỷ lệ luyện thành đan'),(13,'giam_ti_le_no_lo','Giảm tỷ lệ nổ lò'),
                 (14,'tang_so_luong_dan','Tăng số lượng đan nhận được'),(15,'tang_pham_chat_dan','Tăng phẩm chất đan thành phẩm'),
                 (16,'hut_noi_nang','Hút Nội năng bằng % sát thương thực tế gây ra'),
                 (17,'hut_mau','Hút Khí huyết bằng % sát thương thực tế gây ra'),
                 (18,'lien_kich','Tỷ lệ % tung thêm đòn đánh thường thứ hai'),
                 (19,'phan_don','Phản lại sát thương bằng % Phòng ngự hiện tại khi bị đánh'),
                 (20,'bat_tu','Tỷ lệ % sống sót ở 1 Khí huyết khi nhận đòn chí tử'),
                 (21,'tuvi','Tăng % EXP tu luyện nhận được'),
                 (22,'may_man','Tăng điểm Khí vận; mỗi điểm +0,001 điểm % cho lần kiểm tra có lợi'),
                 (23,'sat_thuong_chuan','Sát thương chuẩn cộng thêm, bỏ qua hoàn toàn Phòng ngự')]
        for row in options:
            await self._conn.execute("""INSERT INTO vat_pham_chi_so(id_chi_so,tac_dung,mo_ta) VALUES(?,?,?)
                ON CONFLICT(id_chi_so) DO UPDATE SET tac_dung=excluded.tac_dung,mo_ta=excluded.mo_ta""",row)
        type_rows=[
            (1,'vu_khi','Vũ Khí'),(2,'dau_khoi','Đầu Khôi'),(3,'giap','Giáp'),(4,'ho_uyen','Hộ Uyển'),(5,'hai','Hài'),
            (6,'phap_bao','Pháp Bảo'),(7,'vat_pham','Vật phẩm tiêu hao/nguyên liệu'),(8,'tien_te','Vật phẩm tiền tệ'),
            (9,'thao_duoc','Thảo dược dùng cho luyện đan'),(10,'dan_duoc','Đan dược thành phẩm'),
            (11,'lo_luyen_dan','Lò luyện đan'),(12,'tran_phap','Trận pháp/vật phẩm trận pháp'),
            (13,'khoang_vat','Khoáng vật'),(14,'dan_phuong','Đan phương'),(15,'sach_ky_nang','Sách kỹ năng'),
            (16,'lo_luyen_khi','Lò luyện khí dùng để rèn pháp bảo'),(17,'ban_ve','Bản vẽ Luyện Khí'),
            (18,'trung_linh_thu','Trứng Linh Thú')]
        for row in type_rows: await self._conn.execute("INSERT OR IGNORE INTO type_vp(id_type,ten_type,mo_ta) VALUES(?,?,?)",row)
        skill_types=[(0,'tan_cong','Gây sát thương'),(1,'hoi_phuc','Hồi phục'),(2,'phong_thu','Tăng phòng thủ/lá chắn'),(3,'tang_cuong','Tăng cường chỉ số'),(4,'khong_che','Khống chế đối thủ')]
        for row in skill_types: await self._conn.execute("INSERT OR IGNORE INTO type_ki_nang(id_type,ten_type,mo_ta) VALUES(?,?,?)",row)
        for row in [(0,'chu_dong','Kỹ năng cần người chơi chủ động sử dụng'),(1,'bi_dong','Kỹ năng tự động thi triển khi đủ điều kiện')]:
            await self._conn.execute("INSERT OR IGNORE INTO loai_ky_nang(id_loai,ten_loai,mo_ta) VALUES(?,?,?)",row)
        for name in ('Trang bị','Đan dược','Nguyên liệu','Bí tịch'):
            await self._conn.execute("INSERT OR IGNORE INTO tab_shop(ten_tab_shop) VALUES(?)",(name,))
        await self._conn.execute("INSERT OR IGNORE INTO npc_template(id_npc,ten_npc) VALUES(1,'Vạn Bảo Các Chưởng Quầy')")
        await self._conn.commit()

        # Migrate/rebuild bảng vật phẩm: bỏ hoàn toàn id_do_hiem và mọi FK tới do_hiem_vat_pham.
        cur=await self._conn.execute("PRAGMA table_info(vat_pham_dinh_nghia)"); cols={r['name'] for r in await cur.fetchall()}
        legacy=('id_so' in cols or 'atk_bonus' in cols or 'loai' in cols)
        if legacy:
            await self._conn.execute("PRAGMA foreign_keys=OFF"); await self._conn.execute("PRAGMA legacy_alter_table=ON")
            await self._conn.execute("ALTER TABLE vat_pham_dinh_nghia RENAME TO vat_pham_dinh_nghia_cu")
            await self._conn.execute("""CREATE TABLE vat_pham_dinh_nghia(
                id_vp INTEGER PRIMARY KEY AUTOINCREMENT,key TEXT NOT NULL UNIQUE,ten TEXT NOT NULL,type INTEGER NOT NULL DEFAULT 7,
                do_tinh_khiet INTEGER NOT NULL DEFAULT 100,canh_gioi_yeu_cau INTEGER NOT NULL DEFAULT 0,tao_boi_admin INTEGER NOT NULL DEFAULT 0,
                drop_rate REAL NOT NULL DEFAULT 1.0,admin_only INTEGER NOT NULL DEFAULT 0,hidden INTEGER NOT NULL DEFAULT 0,
                cho_phep_stack INTEGER NOT NULL DEFAULT 1,mo_ta TEXT NOT NULL DEFAULT '',pham_cap_id INTEGER NOT NULL DEFAULT 1,
                do_tinh_khiet_id INTEGER NOT NULL DEFAULT 3,tran_phap_id INTEGER,ky_nang_key TEXT,cong_thuc_id INTEGER,
                FOREIGN KEY(type) REFERENCES type_vp(id_type),FOREIGN KEY(pham_cap_id) REFERENCES pham_cap_vat_pham(id))""")
            rows=await (await self._conn.execute("SELECT * FROM vat_pham_dinh_nghia_cu ORDER BY id_so")).fetchall(); type_map={r[1]:r[0] for r in type_rows}
            old_pc={'Phàm':1,'Linh':5,'Tiên':9,'Thần':11}; old_prices={}
            for r in rows:
                d=dict(r); tid=type_map.get(d.get('loai'),7); pc=old_pc.get(d.get('do_hiem'),1); stack=0 if tid in (1,2,3,4,5,6) else 1
                await self._conn.execute("""INSERT INTO vat_pham_dinh_nghia(id_vp,key,ten,type,do_tinh_khiet,canh_gioi_yeu_cau,tao_boi_admin,drop_rate,admin_only,hidden,cho_phep_stack,pham_cap_id)
                    VALUES(?,?,?,?,100,?,?,?,?,?,?,?)""",(d['id_so'],d['key'],d['ten'],tid,int(d.get('canh_gioi_yeu_cau') or 0),int(d.get('tao_boi_admin') or 0),float(d.get('drop_rate') or 1),int(d.get('admin_only') or 0),int(d.get('hidden') or 0),stack,pc))
                old_prices[d['id_so']]=max(1,int(round(float(d.get('gia_ban') or 20)*float(getattr(config,'SHOP_GIA_HE_SO',3)))))
            await self._conn.execute("DROP TABLE vat_pham_dinh_nghia_cu"); await self._conn.execute("PRAGMA legacy_alter_table=OFF"); await self._conn.execute("PRAGMA foreign_keys=ON")
        elif 'id_do_hiem' in cols:
            await self._conn.commit(); await self._conn.execute("PRAGMA foreign_keys=OFF"); await self._conn.execute("PRAGMA legacy_alter_table=ON")
            await self._conn.execute("ALTER TABLE vat_pham_dinh_nghia RENAME TO vat_pham_dinh_nghia_v7")
            await self._conn.execute("""CREATE TABLE vat_pham_dinh_nghia(
                id_vp INTEGER PRIMARY KEY AUTOINCREMENT,key TEXT NOT NULL UNIQUE,ten TEXT NOT NULL,type INTEGER NOT NULL DEFAULT 7,
                do_tinh_khiet INTEGER NOT NULL DEFAULT 100,canh_gioi_yeu_cau INTEGER NOT NULL DEFAULT 0,tao_boi_admin INTEGER NOT NULL DEFAULT 0,
                drop_rate REAL NOT NULL DEFAULT 1.0,admin_only INTEGER NOT NULL DEFAULT 0,hidden INTEGER NOT NULL DEFAULT 0,
                cho_phep_stack INTEGER NOT NULL DEFAULT 1,mo_ta TEXT NOT NULL DEFAULT '',pham_cap_id INTEGER NOT NULL DEFAULT 1,
                do_tinh_khiet_id INTEGER NOT NULL DEFAULT 3,tran_phap_id INTEGER,ky_nang_key TEXT,cong_thuc_id INTEGER,
                FOREIGN KEY(type) REFERENCES type_vp(id_type),FOREIGN KEY(pham_cap_id) REFERENCES pham_cap_vat_pham(id))""")
            oldcols={r['name'] for r in await (await self._conn.execute("PRAGMA table_info(vat_pham_dinh_nghia_v7)")).fetchall()}
            def expr(name,default='NULL'): return name if name in oldcols else default
            sql=f"""INSERT INTO vat_pham_dinh_nghia(id_vp,key,ten,type,do_tinh_khiet,canh_gioi_yeu_cau,tao_boi_admin,drop_rate,admin_only,hidden,cho_phep_stack,mo_ta,pham_cap_id,do_tinh_khiet_id,tran_phap_id,ky_nang_key,cong_thuc_id)
                SELECT id_vp,key,ten,type,do_tinh_khiet,canh_gioi_yeu_cau,tao_boi_admin,drop_rate,admin_only,hidden,cho_phep_stack,mo_ta,
                COALESCE({expr('pham_cap_id','id_do_hiem')},1),COALESCE({expr('do_tinh_khiet_id','3')},3),{expr('tran_phap_id')},{expr('ky_nang_key')},{expr('cong_thuc_id')} FROM vat_pham_dinh_nghia_v7"""
            await self._conn.execute(sql); await self._conn.execute("DROP TABLE vat_pham_dinh_nghia_v7")
            await self._conn.execute("PRAGMA legacy_alter_table=OFF"); await self._conn.execute("PRAGMA foreign_keys=ON")
        else:
            if 'pham_cap_id' not in cols: await self._conn.execute("ALTER TABLE vat_pham_dinh_nghia ADD COLUMN pham_cap_id INTEGER NOT NULL DEFAULT 1")

        await self._conn.executescript("""
        CREATE TABLE IF NOT EXISTS itemshop(
            id INTEGER PRIMARY KEY AUTOINCREMENT,tab_id INTEGER NOT NULL,temp_id INTEGER NOT NULL,cost INTEGER NOT NULL DEFAULT 1,
            vp_mua INTEGER NOT NULL,trang_thai INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY(tab_id) REFERENCES tab_shop(id_tab_shop),FOREIGN KEY(temp_id) REFERENCES vat_pham_dinh_nghia(id_vp),FOREIGN KEY(vp_mua) REFERENCES vat_pham_dinh_nghia(id_vp));
        CREATE TABLE IF NOT EXISTS vat_pham_option_mac_dinh(
            temp_id INTEGER NOT NULL,id_chi_so INTEGER NOT NULL,gia_tri REAL NOT NULL DEFAULT 0,PRIMARY KEY(temp_id,id_chi_so),
            FOREIGN KEY(temp_id) REFERENCES vat_pham_dinh_nghia(id_vp),FOREIGN KEY(id_chi_so) REFERENCES vat_pham_chi_so(id_chi_so));
        """)
        await self._conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_itemshop_tab_temp ON itemshop(tab_id,temp_id)")
        await self._repair_v6_item_relations()

        # Currency + dữ liệu cơ bản dùng phẩm cấp trực tiếp.
        await self._conn.execute("""INSERT OR IGNORE INTO vat_pham_dinh_nghia(id_vp,key,ten,type,do_tinh_khiet,pham_cap_id,cho_phep_stack,mo_ta)
            VALUES(900001,'linh_thach_tien_te','Linh Thạch',8,100,1,1,'Tiền tệ chuẩn')""")
        count=int((await (await self._conn.execute("SELECT COUNT(*) n FROM vat_pham_dinh_nghia WHERE type BETWEEN 1 AND 6")).fetchone())['n'])
        if count==0:
            type_map={r[1]:r[0] for r in type_rows}; old_pc={'Phàm':1,'Linh':5,'Tiên':9,'Thần':11}
            tab=(await (await self._conn.execute("SELECT id_tab_shop FROM tab_shop WHERE ten_tab_shop='Trang bị'")).fetchone())['id_tab_shop']
            for t in TRANG_BI:
                tid=type_map.get(t['loai'],7); pc=old_pc.get(t.get('do_hiem'),1)
                c2=await self._conn.execute("INSERT INTO vat_pham_dinh_nghia(key,ten,type,do_tinh_khiet,pham_cap_id,canh_gioi_yeu_cau,cho_phep_stack) VALUES(?,?,?,100,?,?,0)",(t['key'],t['ten'],tid,pc,t['canh_gioi_yeu_cau']))
                temp_id=c2.lastrowid
                for oid,val in ((3,t['atk_bonus']),(5,t['def_bonus']),(1,t['hp_bonus'])):
                    if val: await self._conn.execute("INSERT OR REPLACE INTO vat_pham_option_mac_dinh(temp_id,id_chi_so,gia_tri) VALUES(?,?,?)",(temp_id,oid,val))
                await self._conn.execute("INSERT OR IGNORE INTO itemshop(tab_id,temp_id,cost,vp_mua,trang_thai) VALUES(?,?,?,?,1)",(tab,temp_id,max(1,int(t['gia_ban']*getattr(config,'SHOP_GIA_HE_SO',3))),900001))
        # ID 110/111 là ID chuẩn đã được gameplay, nhiệm vụ và dữ liệu cũ tham chiếu trực tiếp.
        # DB mới phải giữ đúng hai ID này thay vì phụ thuộc AUTOINCREMENT.
        for preferred_id,key,ten in [(110,'da_cuong_hoa','Đá Cường Hóa'),(111,'hoi_mau_dan','Hồi Máu Đan')]:
            existing=await self.def_fetchone("SELECT id_vp FROM vat_pham_dinh_nghia WHERE key=?",(key,))
            if existing:
                continue
            occupied=await self.def_fetchone("SELECT key FROM vat_pham_dinh_nghia WHERE id_vp=?",(preferred_id,))
            if occupied:
                # Chỉ dùng fallback cho DB legacy bất thường; không ghi đè vật phẩm đang chiếm ID.
                await self._conn.execute("INSERT INTO vat_pham_dinh_nghia(key,ten,type,do_tinh_khiet,pham_cap_id,cho_phep_stack) VALUES(?,?,7,100,1,1)",(key,ten))
            else:
                await self._conn.execute("INSERT INTO vat_pham_dinh_nghia(id_vp,key,ten,type,do_tinh_khiet,pham_cap_id,cho_phep_stack) VALUES(?,?,?,7,100,1,1)",(preferred_id,key,ten))
        for key,tab_name,cost in [('hoi_mau_dan','Đan dược',max(1,int(getattr(config,'HOI_MAU_DAN_GIA',50)))),('da_cuong_hoa','Nguyên liệu',100)]:
            d=await self.get_dinh_nghia_vat_pham(key); tabr=await (await self._conn.execute("SELECT id_tab_shop FROM tab_shop WHERE ten_tab_shop=?",(tab_name,))).fetchone()
            if d and tabr: await self._conn.execute("INSERT OR IGNORE INTO itemshop(tab_id,temp_id,cost,vp_mua,trang_thai) VALUES(?,?,?,?,1)",(tabr['id_tab_shop'],d['id_vp'],cost,900001))

        # Migrate inventory cũ nếu còn tồn tại.
        if await (await self._conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='vat_pham_so_huu'")).fetchone():
            rows=await (await self._conn.execute("SELECT * FROM vat_pham_so_huu ORDER BY user_id,id")).fetchall(); grouped={}
            for r in rows: grouped.setdefault(int(r['user_id']),[]).append(r)
            for uid,rs in grouped.items():
                pr=await (await self._conn.execute("SELECT nhan_khong_gian,da_trang_bi FROM nguoi_choi WHERE user_id=?",(uid,))).fetchone()
                if not pr: continue
                inv=self._json_list(pr['nhan_khong_gian']); eq=self._json_list(pr['da_trang_bi']); existing={x.get('legacy_id') for x in inv+eq if isinstance(x,dict)}
                for r in rs:
                    if int(r['id']) in existing: continue
                    d=await self.get_dinh_nghia_vat_pham(str(r['vat_pham_key']));
                    if not d: continue
                    opts=await self.get_option_mac_dinh(int(d['id_vp'])); cap=int(r['cuong_hoa_cap'] or 0)
                    if cap: opts=self._set_opt(opts,11,cap)
                    item={'vp_key':f"legacy_{uid}_{r['id']}",'id_vp':int(d['id_vp']),'so_luong':int(r['so_luong'] or 1),'opts':opts,'legacy_id':int(r['id']),'pham_cap_id':int(d['pham_cap_id'] or 1)}
                    (eq if int(r['da_trang_bi']) else inv).append(item)
                await self._save_json_items(uid,'nhan_khong_gian',inv,commit=False); await self._save_json_items(uid,'da_trang_bi',eq,commit=False)
            await self._conn.execute("DROP TABLE vat_pham_so_huu")
        cur=await self._conn.execute("SELECT user_id,linh_thach,nhan_khong_gian FROM nguoi_choi")
        for p in await cur.fetchall():
            inv=self._set_currency_quantity(self._json_list(p['nhan_khong_gian']),900001,int(p['linh_thach'] or 0)); await self._save_json_items(int(p['user_id']),'nhan_khong_gian',inv,commit=False)
        # Bảng độ hiếm cũ bị loại bỏ hoàn toàn sau khi mọi dữ liệu đã có pham_cap_id.
        await self._conn.execute("DROP TABLE IF EXISTS do_hiem_vat_pham")
        await self._conn.commit()

    async def _repair_v6_item_relations(self):
        """Sửa quan hệ FK bị SQLite đổi sang bảng *_cu khi rebuild template cũ.

        SQLite tự cập nhật foreign-key target khi một bảng được RENAME. Ở migration
        vật phẩm cũ, itemshop/vat_pham_option_mac_dinh có thể vì thế bị trỏ tới
        vat_pham_dinh_nghia_cu rồi bảng tạm bị DROP. Hàm này rebuild hai bảng
        phụ thuộc, giữ lại toàn bộ row hợp lệ và khôi phục quan hệ về bảng chính.
        """
        await self._conn.commit()
        fk_item = await (await self._conn.execute("PRAGMA foreign_key_list(itemshop)")).fetchall()
        fk_opt = await (await self._conn.execute("PRAGMA foreign_key_list(vat_pham_option_mac_dinh)")).fetchall()
        broken_item = any(str(r['table']) != 'tab_shop' and str(r['table']) != 'vat_pham_dinh_nghia' for r in fk_item)
        broken_opt = any(str(r['table']) not in ('vat_pham_dinh_nghia','vat_pham_chi_so') for r in fk_opt)
        if not broken_item and not broken_opt:
            await self._ensure_v6_skill_integrity_triggers()
            return

        await self._conn.execute("PRAGMA foreign_keys=OFF")
        if broken_item:
            await self._conn.executescript("""
            DROP TABLE IF EXISTS itemshop_v6;
            CREATE TABLE itemshop_v6(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tab_id INTEGER NOT NULL,
                temp_id INTEGER NOT NULL,
                cost INTEGER NOT NULL DEFAULT 1,
                vp_mua INTEGER NOT NULL,
                trang_thai INTEGER NOT NULL DEFAULT 1,
                FOREIGN KEY(tab_id) REFERENCES tab_shop(id_tab_shop),
                FOREIGN KEY(temp_id) REFERENCES vat_pham_dinh_nghia(id_vp),
                FOREIGN KEY(vp_mua) REFERENCES vat_pham_dinh_nghia(id_vp)
            );
            INSERT INTO itemshop_v6(id,tab_id,temp_id,cost,vp_mua,trang_thai)
            SELECT i.id,i.tab_id,i.temp_id,i.cost,i.vp_mua,i.trang_thai
            FROM itemshop i
            JOIN tab_shop t ON t.id_tab_shop=i.tab_id
            JOIN vat_pham_dinh_nghia v ON v.id_vp=i.temp_id
            JOIN vat_pham_dinh_nghia c ON c.id_vp=i.vp_mua;
            DROP TABLE itemshop;
            ALTER TABLE itemshop_v6 RENAME TO itemshop;
            CREATE UNIQUE INDEX IF NOT EXISTS ux_itemshop_tab_temp ON itemshop(tab_id,temp_id);
            """)
        if broken_opt:
            await self._conn.executescript("""
            DROP TABLE IF EXISTS vat_pham_option_mac_dinh_v6;
            CREATE TABLE vat_pham_option_mac_dinh_v6(
                temp_id INTEGER NOT NULL,
                id_chi_so INTEGER NOT NULL,
                gia_tri REAL NOT NULL DEFAULT 0,
                PRIMARY KEY(temp_id,id_chi_so),
                FOREIGN KEY(temp_id) REFERENCES vat_pham_dinh_nghia(id_vp),
                FOREIGN KEY(id_chi_so) REFERENCES vat_pham_chi_so(id_chi_so)
            );
            INSERT INTO vat_pham_option_mac_dinh_v6(temp_id,id_chi_so,gia_tri)
            SELECT o.temp_id,o.id_chi_so,o.gia_tri
            FROM vat_pham_option_mac_dinh o
            JOIN vat_pham_dinh_nghia v ON v.id_vp=o.temp_id
            JOIN vat_pham_chi_so c ON c.id_chi_so=o.id_chi_so;
            DROP TABLE vat_pham_option_mac_dinh;
            ALTER TABLE vat_pham_option_mac_dinh_v6 RENAME TO vat_pham_option_mac_dinh;
            """)
        await self._conn.commit()
        await self._conn.execute("PRAGMA foreign_keys=ON")
        await self._ensure_v6_skill_integrity_triggers()

    async def _ensure_v6_skill_integrity_triggers(self):
        """Ràng buộc kha_nang/loai_kn với các bảng type mà không rebuild bảng kỹ năng."""
        await self._conn.executescript("""
        CREATE TRIGGER IF NOT EXISTS trg_ky_nang_type_insert
        BEFORE INSERT ON ky_nang_dinh_nghia
        WHEN NOT EXISTS(SELECT 1 FROM type_ki_nang WHERE id_type=NEW.kha_nang)
        BEGIN SELECT RAISE(ABORT,'kha_nang khong ton tai trong type_ki_nang'); END;

        CREATE TRIGGER IF NOT EXISTS trg_ky_nang_type_update
        BEFORE UPDATE OF kha_nang ON ky_nang_dinh_nghia
        WHEN NOT EXISTS(SELECT 1 FROM type_ki_nang WHERE id_type=NEW.kha_nang)
        BEGIN SELECT RAISE(ABORT,'kha_nang khong ton tai trong type_ki_nang'); END;

        CREATE TRIGGER IF NOT EXISTS trg_ky_nang_loai_insert
        BEFORE INSERT ON ky_nang_dinh_nghia
        WHEN NOT EXISTS(SELECT 1 FROM loai_ky_nang WHERE id_loai=NEW.loai_kn)
        BEGIN SELECT RAISE(ABORT,'loai_kn khong ton tai trong loai_ky_nang'); END;

        CREATE TRIGGER IF NOT EXISTS trg_ky_nang_loai_update
        BEFORE UPDATE OF loai_kn ON ky_nang_dinh_nghia
        WHEN NOT EXISTS(SELECT 1 FROM loai_ky_nang WHERE id_loai=NEW.loai_kn)
        BEGIN SELECT RAISE(ABORT,'loai_kn khong ton tai trong loai_ky_nang'); END;
        """)
        await self._conn.commit()

    async def _init_alchemy_system(self):
        """Phẩm cấp - độ tinh khiết vật phẩm - thảo dược - lò - trận pháp - luyện đan.

        ID type/option mới được lấy từ DB hiện tại, không giả định số cố định.
        """
        await self._conn.executescript("""
        CREATE TABLE IF NOT EXISTS pham_cap_vat_pham(
            id INTEGER PRIMARY KEY,
            key TEXT NOT NULL UNIQUE,
            ten TEXT NOT NULL UNIQUE,
            thu_tu INTEGER NOT NULL UNIQUE,
            mo_ta TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS do_tinh_khiet_vat_pham(
            id INTEGER PRIMARY KEY,
            key TEXT NOT NULL UNIQUE,
            ten TEXT NOT NULL UNIQUE,
            ti_le_chi_so REAL NOT NULL DEFAULT 0,
            bonus_luyen_dan REAL NOT NULL DEFAULT 0,
            thu_tu INTEGER NOT NULL UNIQUE,
            mo_ta TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS tran_phap(
            id_tran_phap INTEGER PRIMARY KEY AUTOINCREMENT,
            key TEXT NOT NULL UNIQUE,
            ten_tran_phap TEXT NOT NULL,
            pham_cap_id INTEGER NOT NULL DEFAULT 1,
            yeu_cau TEXT NOT NULL DEFAULT '{}',
            opts TEXT NOT NULL DEFAULT '[]',
            mo_ta TEXT NOT NULL DEFAULT '',
            trang_thai INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY(pham_cap_id) REFERENCES pham_cap_vat_pham(id)
        );
        CREATE TABLE IF NOT EXISTS dan_duoc_cong_thuc(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key TEXT NOT NULL UNIQUE,
            ten_cong_thuc TEXT NOT NULL,
            pham_cap_id INTEGER NOT NULL,
            nguyen_lieu TEXT NOT NULL DEFAULT '[]',
            dan_id INTEGER NOT NULL,
            ti_le_thanh_cong REAL NOT NULL DEFAULT 50,
            ti_le_no_lo REAL NOT NULL DEFAULT 50,
            so_dan_min INTEGER NOT NULL DEFAULT 1,
            so_dan_max INTEGER NOT NULL DEFAULT 1,
            mo_ta TEXT NOT NULL DEFAULT '',
            trang_thai INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY(pham_cap_id) REFERENCES pham_cap_vat_pham(id),
            FOREIGN KEY(dan_id) REFERENCES vat_pham_dinh_nghia(id_vp)
        );
        CREATE TABLE IF NOT EXISTS lich_su_luyen_dan(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            player_id INTEGER NOT NULL,
            session_key TEXT NOT NULL,
            cong_thuc_id INTEGER NOT NULL,
            lo_vp_key TEXT NOT NULL,
            tran_phap_id INTEGER,
            nguyen_lieu_json TEXT NOT NULL DEFAULT '[]',
            ti_le_thanh_dan REAL NOT NULL DEFAULT 0,
            ti_le_no_lo REAL NOT NULL DEFAULT 0,
            ket_qua TEXT NOT NULL,
            dan_id INTEGER,
            so_luong_nhan INTEGER NOT NULL DEFAULT 0,
            do_tinh_khiet_dan INTEGER NOT NULL DEFAULT 0,
            created_at INTEGER NOT NULL,
            FOREIGN KEY(player_id) REFERENCES nguoi_choi(user_id),
            FOREIGN KEY(cong_thuc_id) REFERENCES dan_duoc_cong_thuc(id),
            FOREIGN KEY(tran_phap_id) REFERENCES tran_phap(id_tran_phap)
        );
        CREATE UNIQUE INDEX IF NOT EXISTS ux_luyen_dan_session ON lich_su_luyen_dan(player_id,session_key);
        """)

        # V5: cho phép log cả lần thử không nhận diện được công thức (cong_thuc_id = NULL).
        c = await self._conn.execute("PRAGMA table_info(lich_su_luyen_dan)")
        _log_cols = {r['name']: r for r in await c.fetchall()}
        if 'cong_thuc_id' in _log_cols and int(_log_cols['cong_thuc_id']['notnull'] or 0) == 1:
            await self._conn.executescript("""
            DROP INDEX IF EXISTS ux_luyen_dan_session;
            ALTER TABLE lich_su_luyen_dan RENAME TO lich_su_luyen_dan_cu;
            CREATE TABLE lich_su_luyen_dan(
                id INTEGER PRIMARY KEY AUTOINCREMENT, player_id INTEGER NOT NULL, session_key TEXT NOT NULL,
                cong_thuc_id INTEGER, lo_vp_key TEXT NOT NULL, tran_phap_id INTEGER,
                nguyen_lieu_json TEXT NOT NULL DEFAULT '[]', ti_le_thanh_dan REAL NOT NULL DEFAULT 0,
                ti_le_no_lo REAL NOT NULL DEFAULT 0, ket_qua TEXT NOT NULL, dan_id INTEGER,
                so_luong_nhan INTEGER NOT NULL DEFAULT 0, do_tinh_khiet_dan INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL,
                FOREIGN KEY(player_id) REFERENCES nguoi_choi(user_id),
                FOREIGN KEY(cong_thuc_id) REFERENCES dan_duoc_cong_thuc(id),
                FOREIGN KEY(tran_phap_id) REFERENCES tran_phap(id_tran_phap)
            );
            INSERT INTO lich_su_luyen_dan(id,player_id,session_key,cong_thuc_id,lo_vp_key,tran_phap_id,nguyen_lieu_json,
                ti_le_thanh_dan,ti_le_no_lo,ket_qua,dan_id,so_luong_nhan,do_tinh_khiet_dan,created_at)
            SELECT id,player_id,session_key,cong_thuc_id,lo_vp_key,tran_phap_id,nguyen_lieu_json,
                ti_le_thanh_dan,ti_le_no_lo,ket_qua,dan_id,so_luong_nhan,do_tinh_khiet_dan,created_at
            FROM lich_su_luyen_dan_cu;
            DROP TABLE lich_su_luyen_dan_cu;
            CREATE UNIQUE INDEX ux_luyen_dan_session ON lich_su_luyen_dan(player_id,session_key);
            """)

        for row in [
            (1,'pham_cap','Phàm cấp',1,''),(2,'dia_cap','Địa cấp',2,''),(3,'thien_cap','Thiên cấp',3,''),
            (4,'huyen_cap','Huyền cấp',4,''),(5,'linh_cap','Linh cấp',5,''),(6,'thanh_cap','Thánh cấp',6,''),
            (7,'thanh_vuong_cap','Thánh Vương cấp',7,''),(8,'phan_hu_cap','Phản Hư cấp',8,''),
            (9,'hu_vuong_cap','Hư Vương cấp',9,''),(10,'dao_nguyen_cap','Đạo Nguyên cấp',10,''),(11,'de_cap','Đế cấp',11,'')]:
            await self._conn.execute("INSERT OR IGNORE INTO pham_cap_vat_pham(id,key,ten,thu_tu,mo_ta) VALUES(?,?,?,?,?)",row)
        for row in [
            (1,'ha','Hạ phẩm',20,0,1,'Tăng 20% base option; không cộng bonus luyện đan'),
            (2,'trung','Trung phẩm',40,2,2,'Tăng 40% base option; +2 luyện đan'),
            (3,'thuong','Thượng phẩm',80,5,3,'Tăng 80% base option; +5 luyện đan'),
            (4,'cuc','Cực phẩm',100,10,4,'Tăng 100% base option; +10 luyện đan')]:
            await self._conn.execute("INSERT OR IGNORE INTO do_tinh_khiet_vat_pham(id,key,ten,ti_le_chi_so,bonus_luyen_dan,thu_tu,mo_ta) VALUES(?,?,?,?,?,?,?)",row)

        # Bổ sung cột cho định nghĩa vật phẩm nhưng giữ cột cũ để tương thích API/source đang chạy.
        c=await self._conn.execute("PRAGMA table_info(vat_pham_dinh_nghia)"); cols={r['name'] for r in await c.fetchall()}
        if 'pham_cap_id' not in cols:
            await self._conn.execute("ALTER TABLE vat_pham_dinh_nghia ADD COLUMN pham_cap_id INTEGER NOT NULL DEFAULT 1")
        if 'do_tinh_khiet_id' not in cols:
            await self._conn.execute("ALTER TABLE vat_pham_dinh_nghia ADD COLUMN do_tinh_khiet_id INTEGER NOT NULL DEFAULT 3")
        if 'tran_phap_id' not in cols:
            await self._conn.execute("ALTER TABLE vat_pham_dinh_nghia ADD COLUMN tran_phap_id INTEGER")
        # Migrate dữ liệu cũ đúng MỘT LẦN; sau đó admin tự chỉnh DB sẽ không bị source ghi đè ở lần restart sau.
        cur=await self._conn.execute("SELECT value FROM cau_hinh WHERE key='alchemy_v4_item_grade_migrated'"); migrated=await cur.fetchone()
        if not migrated:
            await self._conn.execute("""UPDATE vat_pham_dinh_nghia SET do_tinh_khiet_id=CASE
                WHEN do_tinh_khiet<=39 THEN 1 WHEN do_tinh_khiet<=69 THEN 2 WHEN do_tinh_khiet<=100 THEN 3 ELSE 4 END""")
            await self._conn.execute("INSERT INTO cau_hinh(key,value) VALUES('alchemy_v4_item_grade_migrated','1')")

        c=await self._conn.execute("PRAGMA table_info(nguoi_choi)"); pcols={r['name'] for r in await c.fetchall()}
        if 'cong_thuc_da_hoc' not in pcols:
            await self._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN cong_thuc_da_hoc TEXT NOT NULL DEFAULT '[]'")
            pcols.add('cong_thuc_da_hoc')
        # Công thức đan do chính người chơi thử nghiệm/ghi nhớ. Mỗi entry lưu tên đan + thứ tự thảo dược.
        if 'cong_thuc_dan_da_biet' not in pcols:
            await self._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN cong_thuc_dan_da_biet TEXT NOT NULL DEFAULT '[]'")

        # Type mới: luôn lấy MAX+1 tại database thực tế để không phá ID cũ.
        for ten,mo_ta in [
            ('thao_duoc','Thảo dược dùng cho luyện đan'),('dan_duoc','Đan dược thành phẩm'),
            ('lo_luyen_dan','Lò luyện đan'),('tran_phap','Trận pháp/vật phẩm trận pháp')]:
            cur=await self._conn.execute("SELECT id_type FROM type_vp WHERE ten_type=?",(ten,)); row=await cur.fetchone()
            if not row:
                cur=await self._conn.execute("SELECT COALESCE(MAX(id_type),0)+1 AS id FROM type_vp"); nid=int((await cur.fetchone())['id'])
                await self._conn.execute("INSERT INTO type_vp(id_type,ten_type,mo_ta) VALUES(?,?,?)",(nid,ten,mo_ta))

        # Option luyện đan: cũng cấp ID động theo DB hiện tại.
        for tac,mo_ta in [
            ('ti_le_thanh_dan','Tăng tỷ lệ luyện thành đan'),('giam_ti_le_no_lo','Giảm tỷ lệ nổ lò'),
            ('tang_so_luong_dan','Tăng số lượng đan nhận được'),('tang_pham_chat_dan','Tăng phẩm chất đan thành phẩm')]:
            cur=await self._conn.execute("SELECT id_chi_so FROM vat_pham_chi_so WHERE tac_dung=?",(tac,)); row=await cur.fetchone()
            if not row:
                cur=await self._conn.execute("SELECT COALESCE(MAX(id_chi_so),0)+1 AS id FROM vat_pham_chi_so"); nid=int((await cur.fetchone())['id'])
                await self._conn.execute("INSERT INTO vat_pham_chi_so(id_chi_so,tac_dung,mo_ta) VALUES(?,?,?)",(nid,tac,mo_ta))

        # Cấu hình luyện đan mặc định, toàn bộ có thể sửa trực tiếp trong cau_hinh.
        defaults={
            'luyen_dan_bonus_dung_cong_thuc':50,'luyen_dan_giam_thanh_dan_moi_cap':5,'luyen_dan_tang_no_lo_moi_cap':5,
            'luyen_dan_bonus_thao_duoc_moi_cap':0.5,'luyen_dan_diem_pham_cap_nguyen_lieu':0.25,
            'luyen_dan_chat_luong_trung':1.6,'luyen_dan_chat_luong_thuong':2.5,'luyen_dan_chat_luong_cuc':3.4,
            'luyen_dan_so_o_thao_duoc':10,'luyen_dan_sai_cong_thuc_no_lo':1
        }
        for k,v in defaults.items():
            await self._conn.execute("INSERT OR IGNORE INTO cau_hinh(key,value) VALUES(?,?)",(k,str(v)))

        type_ids=await self.get_type_vp_ids()
        opt_ids={}
        cur=await self._conn.execute("SELECT id_chi_so,tac_dung FROM vat_pham_chi_so")
        for r in await cur.fetchall(): opt_ids[str(r['tac_dung'])]=int(r['id_chi_so'])

        # Dữ liệu mẫu để có thể test ngay; ID vật phẩm tự tăng và tham chiếu bằng key.
        async def ensure_item(key,ten,type_name,pham=1,purity=2,stack=1,mo_ta='',tran_phap_id=None):
            cur=await self._conn.execute("SELECT id_vp FROM vat_pham_dinh_nghia WHERE key=?",(key,)); r=await cur.fetchone()
            if r:return int(r['id_vp'])
            await self._conn.execute("""INSERT INTO vat_pham_dinh_nghia
                (key,ten,type,do_tinh_khiet,do_tinh_khiet_id,pham_cap_id,canh_gioi_yeu_cau,tao_boi_admin,drop_rate,admin_only,hidden,cho_phep_stack,mo_ta,tran_phap_id)
                VALUES(?,?,?,100,?,?,0,0,1,0,0,?,?,?)""",
                (key,ten,int(type_ids[type_name]),int(purity),int(pham),int(stack),mo_ta,tran_phap_id))
            cur=await self._conn.execute("SELECT id_vp FROM vat_pham_dinh_nghia WHERE key=?",(key,)); return int((await cur.fetchone())['id_vp'])

        hoa=await ensure_item('hoa_linh_thao','Hỏa Linh Thảo','thao_duoc',1,2,1,'Thảo dược tính Hỏa, dùng trong luyện đan.')
        bang=await ensure_item('bang_tam_hoa','Băng Tâm Hoa','thao_duoc',1,2,1,'Thảo dược tính Hàn, dùng trong luyện đan.')
        thanh=await ensure_item('thanh_linh_diep','Thanh Linh Diệp','thao_duoc',1,2,1,'Linh diệp điều hòa dược lực.')
        dan=await ensure_item('hoi_nguyen_dan','Hồi Nguyên Đan','dan_duoc',1,2,1,'Đan dược mẫu thành phẩm từ hệ thống luyện đan.')
        lo=await ensure_item('thanh_dong_dan_lo','Thanh Đồng Đan Lô','lo_luyen_dan',1,2,0,'Lò luyện đan nhập môn.')
        if opt_ids.get('ti_le_thanh_dan'):
            await self._conn.execute("INSERT OR IGNORE INTO vat_pham_option_mac_dinh(temp_id,id_chi_so,gia_tri) VALUES(?,?,?)",(lo,opt_ids['ti_le_thanh_dan'],5))
        if opt_ids.get('giam_ti_le_no_lo'):
            await self._conn.execute("INSERT OR IGNORE INTO vat_pham_option_mac_dinh(temp_id,id_chi_so,gia_tri) VALUES(?,?,?)",(lo,opt_ids['giam_ti_le_no_lo'],3))

        cur=await self._conn.execute("SELECT id_tran_phap FROM tran_phap WHERE key='tu_linh_tran'"); tr=await cur.fetchone()
        if not tr:
            opts=[]
            if opt_ids.get('ti_le_thanh_dan'):opts.append({'id':opt_ids['ti_le_thanh_dan'],'value':10})
            if opt_ids.get('giam_ti_le_no_lo'):opts.append({'id':opt_ids['giam_ti_le_no_lo'],'value':5})
            await self._conn.execute("INSERT INTO tran_phap(key,ten_tran_phap,pham_cap_id,yeu_cau,opts,mo_ta) VALUES(?,?,?,?,?,?)",
                ('tu_linh_tran','Tụ Linh Trận',1,json.dumps({'pham_cap_lo_toi_thieu':1,'pham_cap_dan_toi_da':4},ensure_ascii=False),json.dumps(opts,ensure_ascii=False),'Tụ linh khí quanh đan lô, tăng xác suất thành đan.'))
            cur=await self._conn.execute("SELECT id_tran_phap FROM tran_phap WHERE key='tu_linh_tran'"); tr=await cur.fetchone()
        tran_item=await ensure_item('tu_linh_tran_ban','Tụ Linh Trận Bàn','tran_phap',1,2,0,'Trận bàn dùng khi luyện đan.',int(tr['id_tran_phap']))

        cur=await self._conn.execute("SELECT id FROM dan_duoc_cong_thuc WHERE key='hoi_nguyen_dan_ct'"); formula=await cur.fetchone()
        if not formula:
            ingredients=[
                {'thu_tu':1,'thao_duoc_id':hoa,'so_luong':2,'pham_cap_toi_thieu':1,'do_tinh_khiet_toi_thieu':1},
                {'thu_tu':2,'thao_duoc_id':bang,'so_luong':1,'pham_cap_toi_thieu':1,'do_tinh_khiet_toi_thieu':1},
                {'thu_tu':3,'thao_duoc_id':thanh,'so_luong':1,'pham_cap_toi_thieu':1,'do_tinh_khiet_toi_thieu':1},
            ]
            await self._conn.execute("""INSERT INTO dan_duoc_cong_thuc(key,ten_cong_thuc,pham_cap_id,nguyen_lieu,dan_id,ti_le_thanh_cong,ti_le_no_lo,so_dan_min,so_dan_max,mo_ta)
                VALUES(?,?,?,?,?,50,50,1,3,?)""",('hoi_nguyen_dan_ct','Hồi Nguyên Đan',1,json.dumps(ingredients,ensure_ascii=False),dan,'Công thức nhập môn. Đưa Hỏa Linh Thảo → Băng Tâm Hoa → Thanh Linh Diệp để nhận bonus đúng thứ tự.'))

        # Cho phép test qua Shop; vẫn dùng itemshop + vp_mua hiện tại.
        await self._conn.execute("INSERT OR IGNORE INTO tab_shop(ten_tab_shop) VALUES('Luyện đan')")
        cur=await self._conn.execute("SELECT id_tab_shop FROM tab_shop WHERE ten_tab_shop='Luyện đan'"); tab=int((await cur.fetchone())['id_tab_shop'])
        for temp,cost in ((hoa,15),(bang,20),(thanh,10),(lo,250),(tran_item,400)):
            await self._conn.execute("INSERT OR IGNORE INTO itemshop(tab_id,temp_id,cost,vp_mua,trang_thai) VALUES(?,?,?,?,1)",(tab,temp,cost,900001))

        # Bổ sung metadata phẩm cấp/độ tinh khiết cho item instance cũ mà không làm mất opts/vp_key.
        cur=await self._conn.execute("SELECT user_id,nhan_khong_gian,da_trang_bi FROM nguoi_choi")
        for pr in await cur.fetchall():
            changed=False
            values={}
            for col in ('nhan_khong_gian','da_trang_bi'):
                arr=self._json_list(pr[col])
                for item in arr:
                    if not isinstance(item,dict):continue
                    dn=await self.get_dinh_nghia_vat_pham(int(item.get('id_vp',-1)))
                    if not dn:continue
                    if 'pham_cap_id' not in item:item['pham_cap_id']=int(dn['pham_cap_id'] or 1);changed=True
                    if 'do_tinh_khiet_id' not in item:item['do_tinh_khiet_id']=int(dn['do_tinh_khiet_id'] or 1);changed=True
                    if 'base_opts' not in item:item['base_opts']=[dict(x) for x in await self.get_option_mac_dinh(int(dn['id_vp']))];changed=True
                    if 'random_opts' not in item:item['random_opts']=[];changed=True
                values[col]=arr
            if changed:
                await self._save_json_items(int(pr['user_id']),'nhan_khong_gian',values['nhan_khong_gian'],commit=False)
                await self._save_json_items(int(pr['user_id']),'da_trang_bi',values['da_trang_bi'],commit=False)
        await self._conn.commit()

    async def get_type_vp_ids(self):
        c=await self._conn.execute("SELECT id_type,ten_type FROM type_vp")
        return {str(r['ten_type']):int(r['id_type']) for r in await c.fetchall()}

    @staticmethod
    def _json_list(raw):
        try:
            v=json.loads(raw or '[]') if isinstance(raw,str) else raw
            return v if isinstance(v,list) else []
        except Exception:
            return []

    @staticmethod
    def _set_opt(opts, opt_id:int, value):
        out=[dict(x) for x in (opts or []) if isinstance(x,dict)]
        for x in out:
            if int(x.get('id',-1))==int(opt_id): x['value']=value; return out
        out.append({'id':int(opt_id),'value':value}); return out

    @staticmethod
    def _opt_value(item, opt_id:int, default=0):
        for x in item.get('opts',[]) or []:
            try:
                if int(x.get('id'))==int(opt_id): return float(x.get('value',default))
            except Exception: pass
        return default

    async def _save_json_items(self,user_id:int,column:str,items:list,commit=True):
        if column not in ('nhan_khong_gian','da_trang_bi'):
            raise ValueError('Cột inventory không hợp lệ')
        payload=json.dumps(items,ensure_ascii=False,separators=(',',':'))
        cur=await self._conn.execute(
            f"UPDATE nguoi_choi SET {column}=?,inventory_version=COALESCE(inventory_version,0)+1 WHERE user_id=? AND COALESCE({column},'')<>?",
            (payload,int(user_id),payload)
        )
        if commit:
            await self._conn.commit()
        return bool(getattr(cur,'rowcount',0))

    async def _get_player_items(self,user_id:int,column:str):
        c=await self._conn.execute(f"SELECT {column} FROM nguoi_choi WHERE user_id=?",(int(user_id),)); r=await c.fetchone()
        return self._json_list(r[column]) if r else []


    async def get_option_mac_dinh(self,temp_id:int):
        rows=await self.def_fetchall("SELECT id_chi_so,gia_tri FROM vat_pham_option_mac_dinh WHERE temp_id=? ORDER BY id_chi_so",(temp_id,))
        return [{'id':int(r['id_chi_so']),'value':float(r['gia_tri'])} for r in rows]

    def _set_currency_quantity(self,inv:list,temp_id:int,amount:int):
        inv=[dict(x) for x in inv if isinstance(x,dict)]
        found=None
        for x in inv:
            if int(x.get('id_vp',-1))==temp_id and not (x.get('opts') or []): found=x; break
        if amount<=0:
            return [x for x in inv if x is not found]
        if found: found['so_luong']=amount
        else: inv.append({'vp_key':f'currency_{temp_id}','id_vp':temp_id,'so_luong':amount,'opts':[]})
        return inv

    async def dong_bo_linh_thach_inventory(self,user_id:int,commit:bool=True):
        """Đồng bộ item mirror 900001 nhưng không ghi DB khi dữ liệu đã đúng.

        Các service legacy vẫn có thể gọi hàm này sau giao dịch; hot-path đọc inventory
        không còn bắt buộc ghi SQLite chỉ để hiển thị Linh Thạch.
        """
        async with inventory_lock(int(user_id)):
            c=await self._conn.execute("SELECT linh_thach,nhan_khong_gian FROM nguoi_choi WHERE user_id=?",(int(user_id),)); p=await c.fetchone()
            if not p:
                return False
            current=self._json_list(p['nhan_khong_gian'])
            inv=self._set_currency_quantity(current,900001,int(p['linh_thach'] or 0))
            if inv == current:
                return False
            changed=await self._save_json_items(int(user_id),'nhan_khong_gian',inv,commit=False)
            if commit and changed:
                await self._conn.commit()
            return bool(changed)

    # ---------- Người chơi ----------

    async def get_player(self, user_id: int) -> aiosqlite.Row | None:
        cache = _REQ_PLAYER_CACHE.get()
        conn = self._conn
        gen, dirty = conn.player_gen, conn.player_dirty
        if cache is not None and not dirty:
            hit = cache.get(user_id)
            if hit is not None and hit[0] == gen:
                return hit[1]
        cursor = await conn.execute(
            "SELECT * FROM nguoi_choi WHERE user_id = ?", (user_id,)
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        if cache is not None and not dirty and gen == conn.player_gen and not conn.player_dirty:
            cache[user_id] = (gen, row)
        # VIP theo thời hạn: tự tắt ngay khi hết vip_until.
        if "isvip" in row.keys() and "vip_until" in row.keys() and int(row["isvip"] or 0)==1 and int(row["vip_until"] or 0)>0 and int(row["vip_until"] or 0)<=int(time.time()):
            await self._conn.execute("UPDATE nguoi_choi SET isvip=0,vip_until=0 WHERE user_id=?",(user_id,))
            await self._conn.commit()
            row=await (await self._conn.execute("SELECT * FROM nguoi_choi WHERE user_id=?",(user_id,))).fetchone()
        return row

    async def get_player_core(self, user_id: int, extra_columns: tuple[str, ...] = ()) -> aiosqlite.Row | None:
        """Đọc phần lõi player thay vì SELECT * cho các luồng nóng.

        Dữ liệu vẫn nằm trong nguoi_choi; hàm này chỉ giảm lượng JSON/cột phải copy.
        VIP hết hạn vẫn được xử lý giống get_player().
        """
        base = [
            'user_id','ten','cultivation_realm_id','cultivation_stage','cultivation_exp','cultivation_fate',
            'linh_thach','hp','hp_max','atk','def','toc_do','may_man','noi_nang','noi_nang_max',
            'tribulation_bonus','is_demonized','demonized_original_realm','dot_pha_bonus','dot_pha_bonus_muc_tieu',
            'dao_tam','dao_tam_toi_da','khi_van','nghiep_luc','tam_ma_da_thang','thien_kiep_da_thang',
            'nguyen_than_cap','nguyen_than_exp','than_thuc','than_thuc_toi_da','last_luyen_than','last_than_thuc_regen',
            'thien_loi_phan_phe_started_at','thien_loi_phan_phe_until',
            'than_thuc_tham_do_lan','the_chat_id','cong_phap_chinh_id','ban_do_hien_tai_id','is_retreating'
        ]
        cols = await self.get_nguoi_choi_columns()
        selected=[]
        for name in base + list(extra_columns or ()):
            if name in cols and name not in selected:
                selected.append(name)
        cursor=await self._conn.execute('SELECT '+','.join(selected)+' FROM nguoi_choi WHERE user_id=?',(int(user_id),))
        row=await cursor.fetchone()
        if row is None:
            return None
        if 'isvip' in row.keys() and 'vip_until' in row.keys() and int(row['isvip'] or 0)==1 and int(row['vip_until'] or 0)>0 and int(row['vip_until'] or 0)<=int(time.time()):
            await self._conn.execute('UPDATE nguoi_choi SET isvip=0,vip_until=0 WHERE user_id=?',(int(user_id),))
            await self._conn.commit()
            cursor=await self._conn.execute('SELECT '+','.join(selected)+' FROM nguoi_choi WHERE user_id=?',(int(user_id),))
            row=await cursor.fetchone()
        return row

    async def get_or_create_player_core(self, user_id: int, ten: str, extra_columns: tuple[str, ...] = ()) -> aiosqlite.Row:
        player = await self.get_player_core(user_id, extra_columns)
        if player is None:
            await self.create_player(user_id, ten)
            player = await self.get_player_core(user_id, extra_columns)
        if player is None:
            raise RuntimeError(f'Không thể tạo player user_id={int(user_id)}')
        try:
            if 'ban_do_hien_tai_id' in player.keys() and not player['ban_do_hien_tai_id']:
                first=await (await self._conn.execute("SELECT id FROM ban_do WHERE the_gioi_id=1 AND ten='Lăng Tiêu Các' LIMIT 1")).fetchone()
                if first:
                    await self._conn.execute('UPDATE nguoi_choi SET ban_do_hien_tai_id=? WHERE user_id=?',(first['id'],int(user_id)))
                    await self._conn.commit()
                    player=await self.get_player_core(user_id, extra_columns)
        except Exception:
            LOGGER.exception('Không thể gán bản đồ khởi đầu cho user_id=%s', int(user_id))
        return player

    async def ap_dung_exp_toan_server(self, amount:int) -> int:
        from src.services.admin_service import apply_server_exp
        return await apply_server_exp(self, amount)


    async def create_player(self, user_id: int, ten: str) -> aiosqlite.Row:
        now = int(time.time())
        await self._conn.execute("""INSERT INTO nguoi_choi
            (user_id,ten,created_at,linh_can,linh_can_da_thuc_tinh,last_daotoa,
             atk,def,hp,hp_max,toc_do,noi_nang,noi_nang_max)
            VALUES(?,?,?,NULL,0,?,1000,700,10000,10000,100,5000,5000)""",
            (user_id,ten,now,now))
        # V68: nhân vật tạo sau khi hệ Kỹ Năng đã khởi tạo không cần quy đổi điểm legacy ở lần restart kế tiếp.
        try:
            cols={str(r['name']) for r in await (await self._conn.execute('PRAGMA table_info(nguoi_choi)')).fetchall()}
            if 'diem_linh_ngo_da_khoi_tao' in cols:
                await self._conn.execute('UPDATE nguoi_choi SET diem_linh_ngo_da_khoi_tao=1 WHERE user_id=?',(int(user_id),))
        except Exception:
            LOGGER.exception('Không thể đánh dấu điểm linh ngộ khởi tạo cho user_id=%s', int(user_id))
        await self._conn.commit()
        return await self.get_player(user_id)


    async def get_top_tu_vi(self, limit: int = 10) -> list[aiosqlite.Row]:
        # V66: không loại Admin khỏi dữ liệu BXH.
        # Rank #0 sẽ được xác định ở API dựa trên web_tai_khoan.is_admin
        # và config.ADMIN_USER_IDS để tương thích admin cũ.
        cursor = await self._conn.execute("""
            SELECT n.*,
                   r.name AS cultivation_realm_name,
                   r.realm_order AS cultivation_realm_order
            FROM nguoi_choi n
            JOIN cultivation_realm r ON r.id = n.cultivation_realm_id
            ORDER BY r.realm_order DESC,
                     n.cultivation_stage DESC,
                     n.cultivation_exp DESC,
                     n.user_id ASC
            LIMIT ?
        """, (int(limit),))
        return await cursor.fetchall()

    # ---------- Đánh quái ----------


    async def cong_thuong_danhquai(self, user_id: int, tu_vi_them: int, linh_thach_them: int, commit: bool = True):
        """Cộng EXP Lịch Luyện trực tiếp vào cultivation_exp.
        EXP dừng ở required_exp của tầng hiện tại để giữ cơ chế thăng tầng/đột phá.
        """
        p = await self.get_player(user_id)
        if not p:
            return 0
        st = await (await self._conn.execute(
            'SELECT required_exp FROM cultivation_stage WHERE realm_id=? AND stage=?',
            (int(p['cultivation_realm_id'] or 1), int(p['cultivation_stage'] or 1))
        )).fetchone()
        req = max(0, int(st['required_exp'] or 0)) if st else 0
        old = max(0, int(p['cultivation_exp'] or 0)); raw = max(0, int(tu_vi_them or 0)); raw = await self.ap_dung_bonus_tuvi_trang_bi(user_id, raw); raw = await self.ap_dung_exp_toan_server(raw)
        new_exp = (old if old >= req else min(req, old + raw)) if req > 0 else old + raw
        actual = max(0, new_exp - old)
        await self._conn.execute(
            'UPDATE nguoi_choi SET cultivation_exp=?,linh_thach=MAX(0,linh_thach+?),last_danhquai=? WHERE user_id=?',
            (new_exp, max(0, int(linh_thach_them or 0)), int(time.time()), user_id)
        )
        if commit:
            await self._conn.commit()
        return actual

    # ---------- Đả tọa ----------


    # ---------- Đan dược (Phá Cảnh Đan) ----------

    async def dung_them_dan(self, user_id: int, bonus: float, target_realm_order: int = 0):
        """Lưu hiệu lực đan hỗ trợ Đột Phá. Đan theo cảnh giới không cộng dồn quá một viên."""
        target_realm_order = max(0, int(target_realm_order or 0))
        bonus = max(0.0, min(float(bonus or 0), PHA_CANH_DAN_BONUS_TOI_DA))
        if target_realm_order > 0:
            await self._conn.execute(
                "UPDATE nguoi_choi SET dot_pha_bonus=?, dot_pha_bonus_muc_tieu=? WHERE user_id=?",
                (bonus, target_realm_order, user_id),
            )
        else:
            await self._conn.execute(
                "UPDATE nguoi_choi SET dot_pha_bonus = MIN(dot_pha_bonus + ?, ?), dot_pha_bonus_muc_tieu=0 WHERE user_id = ?",
                (bonus, PHA_CANH_DAN_BONUS_TOI_DA, user_id),
            )
        await self._conn.commit()

    async def reset_dot_pha_bonus(self, user_id: int, commit: bool = True):
        await self._conn.execute(
            "UPDATE nguoi_choi SET dot_pha_bonus = 0, dot_pha_bonus_muc_tieu = 0 WHERE user_id = ?", (int(user_id),)
        )
        if commit:
            await self._conn.commit()

    # ---------- Nhiệm vụ hằng ngày ----------


    # ---------- Nhiệm vụ hằng tuần ----------


    # ---------- Tông môn ----------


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
        row = await (await self._conn.execute(
            "SELECT mon_phai_id FROM nguoi_choi WHERE user_id = ?", (user_id,)
        )).fetchone()
        old_mon_phai_id = row["mon_phai_id"] if row else None
        await self._conn.execute(
            "UPDATE nguoi_choi SET mon_phai_id = NULL, dong_gop = 0 WHERE user_id = ?",
            (user_id,),
        )
        if old_mon_phai_id:
            await self._conn.execute(
                "DELETE FROM tong_mon_thanh_vien WHERE mon_phai_id = ? AND user_id = ?",
                (old_mon_phai_id, user_id),
            )
        await self._conn.commit()


    async def top_thanh_vien_mon_phai(self, mon_phai_id: int, limit: int = 10) -> list[aiosqlite.Row]:
        cursor = await self._conn.execute(
            """SELECT * FROM nguoi_choi WHERE mon_phai_id = ?
               ORDER BY dong_gop DESC LIMIT ?""",
            (mon_phai_id, limit),
        )
        return await cursor.fetchall()


    # ---------- Nhiệm vụ chính tuyến ----------


    # ---------- Đạo lữ ----------


    # ---------- Tông môn: kho / buff / danh hiệu ----------


    # ---------- Tông môn chiến ----------


    # ---------- Thiên kiếp ----------


    # ---------- Broadcast (danh sách chat để nhắn thiên kiếp / thông báo chung) ----------


    # ---------- Sự kiện (admin tạo, áp dụng hệ số nhân tu vi/linh thạch) ----------


    # ---------- Túi đồ / trang bị JSON ----------

    async def get_dinh_nghia_vat_pham(self, key_or_id) -> aiosqlite.Row | None:
        if isinstance(key_or_id,int) or (isinstance(key_or_id,str) and key_or_id.isdigit()):
            where="v.id_vp=?"; arg=int(key_or_id)
        else:
            where="v.key=?"; arg=str(key_or_id)
        return await self.def_fetchone(f"""SELECT v.*,t.ten_type AS loai,t.mo_ta AS loai_hien_thi,
            pc.ten AS pham_cap_ten,pc.thu_tu AS pham_cap_thu_tu,pc.ti_le_xuat_hien AS pham_cap_ti_le_xuat_hien,
            pc.he_so_suc_manh AS pham_cap_he_so_suc_manh,pc.ma_mau AS pham_cap_mau,
            dtk.ten AS do_tinh_khiet_ten,dtk.ma_mau AS do_tinh_khiet_mau
            FROM vat_pham_dinh_nghia v LEFT JOIN type_vp t ON t.id_type=v.type
            LEFT JOIN pham_cap_vat_pham pc ON pc.id=v.pham_cap_id
            LEFT JOIN do_tinh_khiet_vat_pham dtk ON dtk.id=v.do_tinh_khiet_id WHERE {where}""",(arg,))


    async def them_vat_pham(self,user_id:int,vat_pham_key:str,so_luong:int=1,opts:list|None=None,do_tinh_khiet_id:int|None=None,do_tinh_khiet:int|None=None,pham_cap_id:int|None=None,commit:bool=True):
        """Thêm vật phẩm trong critical-section riêng của player để tránh mất item do ghi đè JSON."""
        async with inventory_lock(int(user_id)):
            dn=await self.get_dinh_nghia_vat_pham(vat_pham_key)
            if not dn:
                raise ValueError('Vật phẩm không tồn tại')
            qty=max(1,int(so_luong))
            inv=await self._get_player_items(int(user_id),'nhan_khong_gian')
            final_opts=[dict(x) for x in (opts if opts is not None else await self.get_option_mac_dinh(int(dn['id_vp'])))]
            grade_id=max(1,int(pham_cap_id if pham_cap_id is not None else (dn['pham_cap_id'] or 1)))
            purity_id=max(1,min(4,int(do_tinh_khiet_id if do_tinh_khiet_id is not None else (dn['do_tinh_khiet_id'] or 1))))
            pr=await (await self._conn.execute('SELECT min_percent,max_percent FROM do_tinh_khiet_vat_pham WHERE id=?',(purity_id,))).fetchone()
            pmin=int(pr['min_percent'] if pr else (1 if purity_id==1 else 40 if purity_id==2 else 70 if purity_id==3 else 101))
            pmax=int(pr['max_percent'] if pr else (39 if purity_id==1 else 69 if purity_id==2 else 100 if purity_id==3 else 120))
            raw_purity=int(do_tinh_khiet if do_tinh_khiet is not None else (dn['do_tinh_khiet'] or ((pmin+pmax)//2)))
            purity_pct=raw_purity if pmin<=raw_purity<=pmax else (pmin+pmax)//2
            stack=bool(int(dn['cho_phep_stack'] or 0))
            if stack:
                normalized=json.dumps(final_opts,sort_keys=True,separators=(',',':'))
                for item in inv:
                    if (int(item.get('id_vp',-1))==int(dn['id_vp'])
                        and json.dumps(item.get('opts',[]),sort_keys=True,separators=(',',':'))==normalized
                        and int(item.get('pham_cap_id') or dn['pham_cap_id'] or 1)==grade_id
                        and int(item.get('do_tinh_khiet_id') or dn['do_tinh_khiet_id'] or 1)==purity_id
                        and int(item.get('do_tinh_khiet') or purity_pct)==purity_pct):
                        item['so_luong']=int(item.get('so_luong',1))+qty
                        await self._save_json_items(int(user_id),'nhan_khong_gian',inv,commit=False)
                        if commit:
                            await self._conn.commit()
                        return item['vp_key']
            vp_key='vp_'+uuid.uuid4().hex
            base_instance={
                'id_vp':int(dn['id_vp']),'opts':final_opts,
                'base_opts':[dict(x) for x in await self.get_option_mac_dinh(int(dn['id_vp']))],
                'random_opts':[],'pham_cap_id':grade_id,'do_tinh_khiet_id':purity_id,'do_tinh_khiet':purity_pct
            }
            inv.append(dict(base_instance,vp_key=vp_key,so_luong=qty if stack else 1))
            if not stack and qty>1:
                for _ in range(qty-1):
                    inv.append(dict(base_instance,vp_key='vp_'+uuid.uuid4().hex,so_luong=1))
            await self._save_json_items(int(user_id),'nhan_khong_gian',inv,commit=False)
            if commit:
                await self._conn.commit()
            return vp_key

    async def get_tui_do(self,user_id:int):
        # Read-only hot path: Linh Thạch được materialize trên payload, không UPDATE chỉ vì mở túi đồ.
        c=await self._conn.execute('SELECT linh_thach,nhan_khong_gian,da_trang_bi FROM nguoi_choi WHERE user_id=?',(int(user_id),))
        p=await c.fetchone()
        if not p:
            return []
        inv=self._set_currency_quantity(self._json_list(p['nhan_khong_gian']),900001,int(p['linh_thach'] or 0))
        eq=self._json_list(p['da_trang_bi'])
        return [dict(x,da_trang_bi=0) for x in inv]+[dict(x,da_trang_bi=1) for x in eq]

    async def get_vat_pham_so_huu(self,vp_key, user_id:int|None=None):
        if isinstance(vp_key,int): vp_key=str(vp_key)
        if user_id is None:
            # Chỉ dùng compatibility; quét player khi không biết owner. API mới luôn truyền user_id.
            c=await self._conn.execute("SELECT user_id,nhan_khong_gian,da_trang_bi FROM nguoi_choi")
            players=await c.fetchall()
        else:
            c=await self._conn.execute("SELECT user_id,nhan_khong_gian,da_trang_bi FROM nguoi_choi WHERE user_id=?",(user_id,)); players=await c.fetchall()
        for p in players:
            for col,eq in (('nhan_khong_gian',0),('da_trang_bi',1)):
                for x in self._json_list(p[col]):
                    if str(x.get('vp_key'))==str(vp_key) or str(x.get('legacy_id',''))==str(vp_key):
                        d=await self.get_dinh_nghia_vat_pham(int(x['id_vp']))
                        return {'id':x.get('vp_key'),'vp_key':x.get('vp_key'),'user_id':int(p['user_id']),'vat_pham_key':d['key'] if d else '',
                                'id_vp':int(x['id_vp']),'da_trang_bi':eq,'so_luong':int(x.get('so_luong',1)),
                                'pham_cap_id':int(x.get('pham_cap_id') or (d['pham_cap_id'] if d else 1) or 1),
                                'do_tinh_khiet_id':int(x.get('do_tinh_khiet_id') or (d['do_tinh_khiet_id'] if d else 1) or 1),
                                'do_tinh_khiet':int(x.get('do_tinh_khiet') or (d['do_tinh_khiet'] if d else 20) or 20),
                                'cuong_hoa_cap':int(self._opt_value(x,11,0)),'opts':x.get('opts',[])}
        return None


    async def tinh_bonus_trang_bi(self,user_id:int)->dict:
        """Tính option trang bị từ đầu.

        Độ tinh khiết chỉ nhân base option của template; random option không bị nhân theo độ tinh khiết.
        Cường hóa vẫn áp dụng lên tổng option của chính trang bị như cơ chế hiện tại.
        """
        names={}
        for r in await self.def_fetchall("SELECT id_chi_so,tac_dung FROM vat_pham_chi_so"): names[int(r['id_chi_so'])]=str(r['tac_dung'])
        out={'hp':0.0,'hp_percent':0.0,'atk':0.0,'atk_percent':0.0,'def':0.0,'def_percent':0.0,
             'speed':0.0,'speed_percent':0.0,'ti_le_bao_kich':0.0,'sat_thuong_bao_kich':0.0,'cap_cuong_hoa':0.0}
        eq=await self._get_player_items(user_id,'da_trang_bi')
        for item in eq:
            dn=await self.get_dinh_nghia_vat_pham(int(item.get('id_vp',-1)))
            if not dn: continue
            purity_id=int(item.get('do_tinh_khiet_id') or dn['do_tinh_khiet_id'] or 1)
            # V34: độ tinh khiết là % thật theo từng instance (1..120), không còn dùng màu phẩm cấp.
            # Item legacy chưa có % instance thì dùng % của template.
            purity_percent=max(1,min(120,int(item.get('do_tinh_khiet') or dn['do_tinh_khiet'] or 20)))
            purity_mult=1.0+purity_percent/100.0
            base_opts=item.get('base_opts')
            if not isinstance(base_opts,list): base_opts=await self.get_option_mac_dinh(int(dn['id_vp']))
            random_opts=item.get('random_opts') if isinstance(item.get('random_opts'),list) else []
            # Legacy item chỉ có opts: tách phần trùng default thành base, phần dư thành random để không mất chỉ số.
            if not random_opts and item.get('opts'):
                base_map={int(x['id']):float(x['value']) for x in base_opts}
                random_opts=[]
                for x in item.get('opts',[]) or []:
                    try:
                        oid=int(x.get('id')); val=float(x.get('value',0)); extra=val-base_map.get(oid,0.0)
                        if abs(extra)>1e-9: random_opts.append({'id':oid,'value':extra})
                    except Exception: pass
            cap=min(15,max(0,int(self._opt_value(item,11,0))))
            grade_id=int(item.get('pham_cap_id') or dn['pham_cap_id'] or 1)
            if cap>0:
                ecfg=await (await self._conn.execute("SELECT he_so_tang_chi_so FROM cau_hinh_cuong_hoa WHERE cap=? AND pham_cap_id=?",(cap,grade_id))).fetchone()
                base_enhance_mult=float(ecfg['he_so_tang_chi_so']) if ecfg else (1.0+cap*0.03)
            else:
                base_enhance_mult=1.0
            # V34: random option của Thượng/Cực chỉ tăng đúng 1% mỗi cấp cường hóa.
            random_enhance_mult=(1.0+cap*0.01) if purity_id>=3 else 1.0
            for opt,is_base in [(x,True) for x in base_opts]+[(x,False) for x in random_opts]:
                try: oid=int(opt.get('id')); val=float(opt.get('value',0)); name=names.get(oid)
                except Exception: continue
                if not name or name=='cap_cuong_hoa': continue
                if is_base:
                    # V62: phẩm chất/tinh khiết và Cường Hóa cộng trên cùng chỉ số GỐC,
                    # không nhân chồng lên nhau. Ví dụ purity x2 và +10 x1.30 => base x2.30.
                    val*=purity_mult + max(0.0,base_enhance_mult-1.0)
                else:
                    val*=random_enhance_mult
                out[name]=out.get(name,0.0)+val
            out['cap_cuong_hoa']+=cap
        return out

    async def _trang_bi_vat_pham_unlocked(self,user_id:int,vp_key:str)->str|None:
        inv=await self._get_player_items(user_id,'nhan_khong_gian'); idx=next((i for i,x in enumerate(inv) if str(x.get('vp_key'))==str(vp_key)),None)
        if idx is None:return 'Không tìm thấy vật phẩm này trong Nhẫn Không Gian.'
        item=inv[idx]; dn=await self.get_dinh_nghia_vat_pham(int(item['id_vp']))
        if not dn or int(dn['type']) not in (1,2,3,4,5,6):return 'Vật phẩm này không phải trang bị.'
        p=await self.get_player(user_id)
        rr=await self.def_fetchone("SELECT realm_order,name FROM cultivation_realm WHERE id=?",(int(p['cultivation_realm_id']),))
        from src.services.city_service import max_grade_for_realm_order, required_realm_order_for_grade
        realm_order=int(rr['realm_order'] if rr else 1)
        item_grade=int(item.get('pham_cap_id') or dn['pham_cap_id'] or 1)
        if item_grade>max_grade_for_realm_order(realm_order):
            need=required_realm_order_for_grade(item_grade)
            nr=await self.def_fetchone("SELECT name FROM cultivation_realm WHERE realm_order=?",(need,))
            return f"Cảnh giới hiện tại chưa đủ để trang bị. Cần tối thiểu {nr['name'] if nr else 'cảnh giới cao hơn'}."
        eq=await self._get_player_items(user_id,'da_trang_bi'); slot=int(dn['type']); old_idx=None
        for i,x in enumerate(eq):
            d=await self.get_dinh_nghia_vat_pham(int(x['id_vp']))
            if d and int(d['type'])==slot: old_idx=i; break
        if old_idx is not None: inv.append(eq.pop(old_idx))
        eq.append(inv.pop(idx))
        await self._save_json_items(user_id,'nhan_khong_gian',inv,commit=False); await self._save_json_items(user_id,'da_trang_bi',eq,commit=False); await self._conn.commit()
        return None

    async def trang_bi_vat_pham(self,user_id:int,vp_key:str)->str|None:
        async with inventory_lock(int(user_id)):
            return await self._trang_bi_vat_pham_unlocked(user_id,vp_key)

    async def _thao_trang_bi_unlocked(self,user_id:int,loai:str)->str|None:
        inv=await self._get_player_items(user_id,'nhan_khong_gian'); eq=await self._get_player_items(user_id,'da_trang_bi')
        found=None
        for i,x in enumerate(eq):
            d=await self.get_dinh_nghia_vat_pham(int(x['id_vp']))
            if d and (str(d['loai'])==str(loai) or str(d['type'])==str(loai)): found=i; break
        if found is None:return 'Đạo hữu chưa mặc gì ở vị trí này.'
        inv.append(eq.pop(found)); await self._save_json_items(user_id,'nhan_khong_gian',inv,commit=False); await self._save_json_items(user_id,'da_trang_bi',eq,commit=False); await self._conn.commit(); return None

    async def thao_trang_bi(self,user_id:int,loai:str)->str|None:
        async with inventory_lock(int(user_id)):
            return await self._thao_trang_bi_unlocked(user_id,loai)

    async def ban_vat_pham(self,user_id:int,vp_key:str):
        return 'Hệ thống giá bán trực tiếp đã được loại bỏ; hãy dùng shop/trao đổi theo cấu hình mới.',0


    async def tieu_hao_vat_pham(self,user_id:int,key:str,so_luong:int=1)->bool:
        """Tiêu hao theo tổng nhiều stack và khóa inventory để tránh ghi đè JSON."""
        async with inventory_lock(int(user_id)):
            dn=await self.get_dinh_nghia_vat_pham(key)
            if not dn:return False
            need=max(1,int(so_luong))
            inv=await self._get_player_items(user_id,'nhan_khong_gian')
            target_id=int(dn['id_vp'])
            total=sum(max(0,int(x.get('so_luong',1))) for x in inv if int(x.get('id_vp',-1))==target_id)
            if target_id==900001:
                row=await (await self._conn.execute('SELECT linh_thach FROM nguoi_choi WHERE user_id=?',(int(user_id),))).fetchone()
                total=max(total,int(row['linh_thach'] or 0) if row else 0)
                inv=self._set_currency_quantity(inv,900001,int(row['linh_thach'] or 0) if row else 0)
            if total<need:return False
            remain=need
            for item in list(inv):
                if remain<=0:break
                if int(item.get('id_vp',-1))!=target_id:continue
                qty=max(0,int(item.get('so_luong',1)))
                take=min(qty,remain); qty-=take; remain-=take
                if qty<=0:inv.remove(item)
                else:item['so_luong']=qty
            if remain>0:return False
            await self._save_json_items(user_id,'nhan_khong_gian',inv,commit=False)
            if target_id==900001:
                await self._conn.execute('UPDATE nguoi_choi SET linh_thach=MAX(0,linh_thach-?) WHERE user_id=?',(need,user_id))
            await self._conn.commit()
            return True

    async def dem_vat_pham(self,user_id:int,temp_id:int)->int:
        if int(temp_id)==900001:
            c=await self._conn.execute("SELECT linh_thach FROM nguoi_choi WHERE user_id=?",(user_id,)); r=await c.fetchone(); return int(r['linh_thach'] or 0) if r else 0
        return sum(int(x.get('so_luong',1)) for x in await self._get_player_items(user_id,'nhan_khong_gian') if int(x.get('id_vp',-1))==int(temp_id))

    async def cuong_hoa_thong_tin(self,user_id:int,vp_key:str):
        own=await self.get_vat_pham_so_huu(vp_key,user_id)
        if not own or own['da_trang_bi']: return None,'Hãy tháo trang bị trước khi cường hóa.'
        dn=await self.get_dinh_nghia_vat_pham(own['id_vp'])
        if not dn or int(dn['type']) not in (1,2,3,4,5,6):return None,'Chỉ có trang bị mới được cường hóa.'
        cap=int(own['cuong_hoa_cap']); maxcap=int(config.CUONG_HOA_MAX_CAP)
        if cap>=maxcap:return {'row':own,'dn':dn,'cap':cap,'next_cap':cap,'rate':0,'cost':0,'have':0,'recipe_materials':[],'max':True},None
        next_cap=cap+1
        grade=max(1,int(own.get('pham_cap_id') or dn['pham_cap_id'] or 1))
        cfg=await (await self._conn.execute('SELECT * FROM cau_hinh_cuong_hoa WHERE cap=? AND pham_cap_id=?',(next_cap,grade))).fetchone()
        if not cfg:
            return None,f'Không có cấu hình Cường Hóa +{next_cap}. Giới hạn hiện tại là +{maxcap}.'
        # V62: tỷ lệ đã giảm 20 điểm %, sàn 1%.
        rate=max(0.01,min(1.0,float(cfg['ti_le_thanh_cong'])/100.0))
        cost=max(1,int(cfg['so_luong_chi_phi']))
        cost_item=await self.get_dinh_nghia_vat_pham(int(cfg['vp_chi_phi_id']))
        have=await self.dem_vat_pham(user_id,int(cost_item['id_vp'])) if cost_item else 0

        # V63: mỗi lần Cường Hóa phải nộp thêm 1/2 bộ nguyên liệu của công thức Luyện Khí gốc,
        # tính trên tổng số lượng của từng loại rồi làm tròn lên.
        formula=await (await self._conn.execute(
            'SELECT nguyen_lieu FROM luyen_khi_cong_thuc WHERE thanh_pham_id=? AND trang_thai=1 ORDER BY id LIMIT 1',
            (int(dn['id_vp']),)
        )).fetchone()
        if not formula:
            return None,'Trang bị này chưa có công thức Luyện Khí gốc nên không thể Cường Hóa.'
        try:
            raw_recipe=json.loads(formula['nguyen_lieu'] or '[]')
        except Exception:
            raw_recipe=[]
        recipe_totals={}
        for req in raw_recipe if isinstance(raw_recipe,list) else []:
            try:
                iid=int(req.get('vat_pham_id') or 0); qty=max(0,int(req.get('so_luong') or 0))
            except Exception:
                continue
            if iid>0 and qty>0: recipe_totals[iid]=recipe_totals.get(iid,0)+qty
        if not recipe_totals:
            return None,'Công thức Luyện Khí gốc không có nguyên liệu hợp lệ để Cường Hóa.'
        recipe_materials=[]
        for iid,total_qty in recipe_totals.items():
            need=max(1,int(math.ceil(total_qty/2.0)))
            md=await self.get_dinh_nghia_vat_pham(iid)
            owned_qty=await self.dem_vat_pham(user_id,iid)
            recipe_materials.append({'id_vp':iid,'ten':md['ten'] if md else f'Vật phẩm #{iid}','so_luong':need,'dang_co':owned_qty})

        luck=await self.get_may_man_hieu_luc(user_id); effective_rate=min(1.0,rate+luck*0.00001)
        enough_recipe=all(int(x['dang_co'])>=int(x['so_luong']) for x in recipe_materials)
        return {'row':own,'dn':dn,'cap':cap,'next_cap':next_cap,'rate':effective_rate,'base_rate':rate,'luck_bonus_percent':luck*0.001,
                'cost':cost,'have':have,'cost_id':int(cost_item['id_vp']) if cost_item else 0,
                'cost_key':cost_item['key'] if cost_item else 'da_cuong_hoa','cost_name':cost_item['ten'] if cost_item else 'Đá Cường Hóa',
                'recipe_materials':recipe_materials,'can_afford':bool(have>=cost and enough_recipe),'max':False},None

    async def _cuong_hoa_vat_pham_unlocked(self,user_id:int,vp_key:str):
        info,loi=await self.cuong_hoa_thong_tin(user_id,vp_key)
        if loi:return False,loi
        if info['max']:return False,f"Trang bị đã đạt +{info['cap']}."
        if info['have']<info['cost']:return False,f"Không đủ {info.get('cost_name','Đá Cường Hóa')}. Cần {info['cost']}."
        for m in info.get('recipe_materials',[]):
            if int(m.get('dang_co',0))<int(m.get('so_luong',0)):
                return False,f"Không đủ {m.get('ten','nguyên liệu chế tạo')}: cần {m.get('so_luong',0)}, đang có {m.get('dang_co',0)}."

        # Trừ Đá Cường Hóa + nguyên liệu chế tạo trong cùng một lần ghi inventory,
        # hỗ trợ một loại nguyên liệu nằm trên nhiều stack khác nhau.
        inv=await self._get_player_items(user_id,'nhan_khong_gian')
        requirements={}
        stone_id=int(info.get('cost_id') or 0)
        if stone_id>0: requirements[stone_id]=requirements.get(stone_id,0)+int(info['cost'])
        for m in info.get('recipe_materials',[]):
            iid=int(m['id_vp']); requirements[iid]=requirements.get(iid,0)+int(m['so_luong'])
        for iid,need in requirements.items():
            total=sum(max(0,int(x.get('so_luong',1))) for x in inv if int(x.get('id_vp',-1))==iid)
            if total<need:
                md=await self.get_dinh_nghia_vat_pham(iid)
                return False,f"Không đủ {md['ten'] if md else f'vật phẩm #{iid}'}: cần {need}, đang có {total}."
        for iid,need in requirements.items():
            remain=need
            for item in list(inv):
                if remain<=0: break
                if int(item.get('id_vp',-1))!=iid: continue
                qty=max(0,int(item.get('so_luong',1))); take=min(qty,remain)
                qty-=take; remain-=take
                if qty<=0: inv.remove(item)
                else: item['so_luong']=qty
        await self._save_json_items(user_id,'nhan_khong_gian',inv)

        material_text=', '.join(f"{m['ten']} x{m['so_luong']}" for m in info.get('recipe_materials',[]))
        spent=f"{info['cost']} {info.get('cost_name','Đá Cường Hóa')}"+(f" + {material_text}" if material_text else '')
        if random.random()>info['rate']:return False,f"Cường hóa thất bại, đã tiêu hao {spent}."
        inv=await self._get_player_items(user_id,'nhan_khong_gian')
        for item in inv:
            if str(item.get('vp_key'))==str(vp_key): item['opts']=self._set_opt(item.get('opts',[]),11,info['next_cap']); break
        await self._save_json_items(user_id,'nhan_khong_gian',inv)
        return True,f"Cường hóa thành công lên +{info['next_cap']}. Đã dùng {spent}."

    async def cuong_hoa_vat_pham(self,user_id:int,vp_key:str):
        async with inventory_lock(int(user_id)):
            return await self._cuong_hoa_vat_pham_unlocked(user_id,vp_key)


    # ---------- Kỹ năng ----------


    def _parse_kn_nguoi_choi(self, raw) -> list[list]:
        try:
            data = json.loads(raw or '[]')
        except Exception:
            data = []
        out, seen = [], set()
        if isinstance(data, list):
            for x in data:
                if isinstance(x, (list, tuple)) and x:
                    key = str(x[0]).strip()
                    flag = 1 if len(x) > 1 and int(x[1] or 0) == 1 else 0
                elif isinstance(x, dict):
                    key = str(x.get('key') or x.get('ky_nang_key') or '').strip()
                    flag = 1 if int(x.get('trang_bi', x.get('equipped', 0)) or 0) == 1 else 0
                else:
                    continue
                if key and key not in seen:
                    out.append([key, flag]); seen.add(key)
        return out

    def _parse_kn_da_trang_bi(self, raw) -> list[list]:
        try:
            data = json.loads(raw or '[]')
        except Exception:
            data = []
        out, seen = [], set()
        if isinstance(data, list):
            for x in data:
                if isinstance(x, (list, tuple)) and x:
                    key = str(x[0]).strip(); cd = max(0, int(x[1] or 0)) if len(x) > 1 else 0
                elif isinstance(x, dict):
                    key = str(x.get('key') or x.get('ky_nang_key') or '').strip(); cd = max(0, int(x.get('hoi_chieu_con_lai', x.get('cooldown', 0)) or 0))
                else:
                    continue
                if key and key not in seen:
                    out.append([key, cd]); seen.add(key)
        return out

    async def _get_kn_state(self, user_id: int):
        r = await (await self._conn.execute('SELECT kn_nguoi_choi,kn_da_trang_bi FROM nguoi_choi WHERE user_id=?', (user_id,))).fetchone()
        if not r: return [], []
        learned = self._parse_kn_nguoi_choi(r['kn_nguoi_choi'])
        equipped_raw = self._parse_kn_da_trang_bi(r['kn_da_trang_bi'])
        # kn_nguoi_choi là nguồn sự thật cho trạng thái trang bị: 0=chưa trang bị, 1=đang trang bị.
        # kn_da_trang_bi CHỈ lưu [key, cooldown còn lại]. Không được dùng cooldown để tự đổi cờ 0 -> 1.
        flags = {str(x[0]): int(x[1] or 0) for x in learned}
        cds = {str(x[0]): max(0,int(x[1] or 0)) for x in equipped_raw}
        equipped = [[key, cds.get(key,0)] for key,flag in flags.items() if flag==1]
        return learned, equipped

    async def _save_kn_state(self, user_id: int, learned: list, equipped: list, commit: bool = True):
        learned_keys = {str(x[0]) for x in learned if isinstance(x, (list, tuple)) and x}
        clean_eq = []
        for x in equipped:
            if not isinstance(x, (list, tuple)) or not x: continue
            key = str(x[0])
            if key not in learned_keys: continue
            d = await self.get_ky_nang_dinh_nghia(key)
            if not d: continue
            # V68: giới hạn theo 4 nhóm được kiểm tra ở set_ky_nang_trang_bi; tại đây chỉ làm sạch dữ liệu.
            clean_eq.append([key, max(0, int(x[1] or 0)) if len(x) > 1 else 0])
        eqkeys = {x[0] for x in clean_eq}
        clean_learned, seen = [], set()
        for x in learned:
            if not isinstance(x, (list, tuple)) or not x: continue
            key = str(x[0])
            if not key or key in seen: continue
            clean_learned.append([key, 1 if key in eqkeys else 0]); seen.add(key)
        await self._conn.execute('UPDATE nguoi_choi SET kn_nguoi_choi=?,kn_da_trang_bi=? WHERE user_id=?', (
            json.dumps(clean_learned, ensure_ascii=False, separators=(',', ':')),
            json.dumps(clean_eq, ensure_ascii=False, separators=(',', ':')), user_id))
        if commit: await self._conn.commit()


    async def hoc_ky_nang(self, user_id: int, ky_nang_key: str) -> str | None:
        skill_db = await self.get_ky_nang_dinh_nghia(ky_nang_key)

        if ky_nang_key not in KY_NANG and skill_db is None:
            return 'Kỹ năng không tồn tại.'

        from src.features.skill_system.service import bi_khoa_hoc, KHOA_HOC_MSG
        if bi_khoa_hoc(ky_nang_key) and ky_nang_key not in {x[0] for x in (await self._get_kn_state(user_id))[0]}:
            return KHOA_HOC_MSG

        if skill_db is not None and not await self.co_the_hoc_ky_nang_linh_can(
            user_id,
            skill_db
        ):
            return 'Linh căn của bạn không phù hợp với kỹ năng này.'

        learned, equipped = await self._get_kn_state(user_id)

        if ky_nang_key in {x[0] for x in learned}:
            return 'Bạn đã học kỹ năng này.'

        learned.append([ky_nang_key, 0])

        await self._save_kn_state(
            user_id,
            learned,
            equipped,
            commit=False
        )

        from src.features.skill_system.service import ensure_skill_progress, ensure_manual_for_skill
        await ensure_skill_progress(self,user_id,ky_nang_key,commit=False)
        await ensure_manual_for_skill(self,user_id,ky_nang_key,commit=False)
        await self._conn.commit()
        return None


    async def get_ky_nang_dinh_nghia(self, ky_nang_key: str) -> aiosqlite.Row | None:
        return await (await self._conn.execute('SELECT * FROM ky_nang_dinh_nghia WHERE key=?', (ky_nang_key,))).fetchone()

    async def get_hoi_chieu_ky_nang(self, user_id: int, ky_nang_key: str) -> dict:
        sk = self.get_ky_nang_dinh_nghia
        base = await sk(ky_nang_key)
        if not base: return {'ton_tai': False, 'san_sang': False, 'con_lai': 0, 'hoi_chieu': 0}
        learned, equipped = await self._get_kn_state(user_id)
        if ky_nang_key not in {x[0] for x in learned}: return {'ton_tai': False, 'san_sang': False, 'con_lai': 0, 'hoi_chieu': max(0, int(base['hoi_chieu'] or 0))}
        from src.features.skill_system.service import decorate_skill
        eff=await decorate_skill(self,int(user_id),base)
        effective_cd=max(0,int((eff or {}).get('hoi_chieu',base['hoi_chieu']) or 0))
        cd = next((max(0, int(x[1] or 0)) for x in equipped if x[0] == ky_nang_key), 0)
        return {'ton_tai': True, 'san_sang': cd == 0, 'con_lai': cd, 'hoi_chieu': effective_cd}

    async def danh_dau_da_dung_ky_nang(self, user_id: int, ky_nang_key: str, hoi_chieu: int | None = None) -> bool:
        info={'ton_tai':True,'hoi_chieu':int(hoi_chieu)} if hoi_chieu is not None else await self.get_hoi_chieu_ky_nang(user_id,ky_nang_key)
        if not info.get('ton_tai'): return False
        learned, equipped = await self._get_kn_state(user_id)
        found = False
        for x in equipped:
            if x[0] == ky_nang_key:
                x[1] = max(0, int(info.get('hoi_chieu',0) or 0)); found = True; break
        if not found: return False
        await self._save_kn_state(user_id, learned, equipped); return True

    async def giam_hoi_chieu_ky_nang_mot_luot(self, user_id: int) -> None:
        learned, equipped = await self._get_kn_state(user_id); changed = False
        for x in equipped:
            if int(x[1] or 0) > 0: x[1] = max(0, int(x[1]) - 1); changed = True
        if changed: await self._save_kn_state(user_id, learned, equipped)

    async def reset_hoi_chieu_ky_nang_luot(self, user_id: int) -> None:
        learned, equipped = await self._get_kn_state(user_id)
        for x in equipped: x[1] = 0
        await self._save_kn_state(user_id, learned, equipped)


    @staticmethod
    def tinh_gia_tri_ky_nang(ky_nang, chi_so_nguoi_dung: dict) -> float:
        """Tính uy lực kỹ năng từ thong_so.

        V56: kỹ năng tấn công (kha_nang=0) luôn có một ngưỡng uy lực theo Chiến lực
        để kỹ năng dùng DEF/Thân pháp không bị yếu hơn đòn đánh thường chỉ vì nguồn scale nhỏ.
        Kỹ năng chủ động có sàn 150% ATK, bị động có sàn 115% ATK.
        """
        if ky_nang is None:
            return 0.0
        try:
            stat_key=str(ky_nang['chi_so_su_dung'] or '').lower()
            coeff=max(0.0,float(ky_nang['thong_so'] or 0))
            source=max(0.0,float(chi_so_nguoi_dung.get(stat_key,0) or 0))
            value=source*coeff
            if int(ky_nang['kha_nang'] or 0)==0:
                atk=max(0.0,float(chi_so_nguoi_dung.get('atk',0) or 0))
                passive=int(ky_nang['loai_kn'] or 0)==1 if 'loai_kn' in ky_nang.keys() else False
                value=max(value,atk*(1.15 if passive else 1.50))
            return max(0.0,value)
        except (KeyError, TypeError, ValueError, AttributeError):
            return 0.0

    async def get_ky_nang_da_hoc_db(self, user_id: int, chi_trang_bi: bool = False) -> list[dict]:
        """Kỹ năng đã học, đã tính cấp/lĩnh ngộ/Công Pháp. chi_trang_bi=True: chỉ kỹ năng đang trang bị (dùng trong trận,
        tránh tính lại hàng chục kỹ năng không dùng tới)."""
        from src.features.skill_system.service import decorate_skill
        learned, equipped = await self._get_kn_state(user_id); eq = {x[0]: int(x[1] or 0) for x in equipped}; out = []
        for key, _flag in learned:
            if chi_trang_bi and key not in eq: continue
            d = await (await self._conn.execute('''SELECT d.*,COALESCE(t.ten_type,'khong_xac_dinh') ten_type_ky_nang,
              COALESCE(l.ten_loai,CASE WHEN d.loai_kn=1 THEN 'bi_dong' ELSE 'chu_dong' END) ten_loai_ky_nang
              FROM ky_nang_dinh_nghia d LEFT JOIN type_ki_nang t ON t.id_type=d.kha_nang
              LEFT JOIN loai_ky_nang l ON l.id_loai=d.loai_kn WHERE d.key=? AND d.enabled=1''', (key,))).fetchone()
            if not d: continue
            row = await decorate_skill(self, int(user_id), d)
            row.update({'last_su_dung':0,'hoi_chieu_con_lai':eq.get(key,0),'da_trang_bi':1 if key in eq else 0})
            out.append(row)
        out.sort(key=lambda x:(str(x.get('phan_loai','')),int(x.get('canh_gioi_yeu_cau',0)),str(x.get('ten','')))); return out

    async def migrate_skill_loadout_v21(self):
        return

    async def set_ky_nang_trang_bi(self, user_id: int, ky_nang_key: str, trang_bi: bool):
        from src.features.skill_system.service import get_slot_limits, classify_skill, category_name
        learned, equipped = await self._get_kn_state(user_id); learned_keys = {x[0] for x in learned}
        if ky_nang_key not in learned_keys: return False, 'Bạn chưa học kỹ năng này.'
        d = await self.get_ky_nang_dinh_nghia(ky_nang_key)
        if not d or not int(d['enabled'] or 0): return False, 'Kỹ năng không hợp lệ.'
        is_eq = ky_nang_key in {x[0] for x in equipped}
        if trang_bi and not is_eq:
            if not await self.co_the_hoc_ky_nang_linh_can(user_id,d):
                return False,'Linh căn của bạn không phù hợp với kỹ năng này nên không thể trang bị.'
            cat=str(d['phan_loai'] or classify_skill(d)) if 'phan_loai' in d.keys() else classify_skill(d)
            limits=await get_slot_limits(self,user_id); limit=max(0,int(limits.get(cat,0)))
            if limit<=0:return False,f'Cảnh giới hiện tại chưa mở ô {category_name(cat)}.'
            rows=await self.get_ky_nang_da_hoc_db(user_id)
            if sum(1 for r in rows if str(r.get('phan_loai') or classify_skill(r))==cat and int(r.get('da_trang_bi') or 0))>=limit:
                return False,f'Đã dùng hết {limit} ô {category_name(cat)}.'
            equipped.append([ky_nang_key,0])
        elif not trang_bi and is_eq:
            equipped=[x for x in equipped if x[0]!=ky_nang_key]
        await self._save_kn_state(user_id,learned,equipped)
        return True,('Đã trang bị ' if trang_bi else 'Đã tháo ')+str(d['ten'])

    async def tru_noi_nang(self, user_id: int, so_luong: int) -> bool:
        so_luong=max(0,int(so_luong))
        cur=await self._conn.execute(
            "UPDATE nguoi_choi SET noi_nang=noi_nang-? WHERE user_id=? AND noi_nang>=?",
            (so_luong,user_id,so_luong),
        )
        await self._conn.commit()
        return cur.rowcount>0

    async def _vital_limits(self, player) -> tuple[int, int]:
        """Khí huyết / Nội năng tối đa THẬT của người chơi.

        Dùng chung công thức với game_service.effective_stats (trang bị, tu vi, kiếp, ma hóa, đạo lữ, sự kiện,
        đan dược, thể chất, thần hồn, thiên phú, phản phệ) để trần HP/Nội năng khi ghi máu hay hồi đầy luôn
        khớp với số hiển thị. Trước đây chỗ này tự tính lại bằng công thức thiếu nhiều nguồn % nên bị lệch.
        """
        from src.services.game_service import effective_stats
        stats = await effective_stats(self, player)
        return int(stats['hp_max']), int(stats['noi_nang_max'])

    async def set_hp_noinang(self, user_id:int, hp:int|None=None, noi_nang:int|None=None):
        p=await self.get_player(user_id)
        if not p: return
        hp_limit,nn_limit=await self._vital_limits(p)
        hpv=int(min(int(p["hp"]),hp_limit) if hp is None else max(1,min(int(hp),hp_limit)))
        nv=int(min(int(p["noi_nang"]),nn_limit) if noi_nang is None else max(0,min(int(noi_nang),nn_limit)))
        await self._conn.execute("UPDATE nguoi_choi SET hp=?, noi_nang=? WHERE user_id=?",(hpv,nv,user_id))
        await self._conn.commit()

    async def get_chien_dau_state(self,user_id:int):
        cur=await self._conn.execute("SELECT * FROM chien_dau_state WHERE user_id=?",(user_id,))
        return await cur.fetchone()

    async def start_chien_dau(self,user_id:int,monster:dict,player_hp:int):
        await self._conn.execute(
            """INSERT INTO chien_dau_state(user_id,monster_name,monster_hp,monster_hp_max,monster_atk,monster_def,monster_speed,monster_realm,player_hp,log_json,started_at)
               VALUES(?,?,?,?,?,?,?,?,?,'[]',?)
               ON CONFLICT(user_id) DO UPDATE SET monster_name=excluded.monster_name,monster_hp=excluded.monster_hp,
               monster_hp_max=excluded.monster_hp_max,monster_atk=excluded.monster_atk,monster_def=excluded.monster_def,
               monster_speed=excluded.monster_speed,monster_realm=excluded.monster_realm,player_hp=excluded.player_hp,
               buff_atk=0,buff_def=0,buff_speed=0,buff_crit_rate=0,buff_crit_damage=0,monster_stunned=0,turn_no=1,log_json='[]',reward_claimed=0,monster_skill_state='{}',started_at=excluded.started_at""",
            (user_id,monster["ten"],monster["hp"],monster["hp"],monster["atk"],monster["def"],monster.get("speed",10),monster.get("realm",0),player_hp,int(time.time()))
        )
        await self._clear_tp_state(user_id)
        await self._conn.commit()
        return await self.get_chien_dau_state(user_id)

    async def _clear_tp_state(self,user_id:int):
        """Xóa trạng thái kỹ năng Thiên Phú của trận trước (nguoi_choi.tp_trang_thai); chưa có cột thì bỏ qua."""
        try: await self._conn.execute("UPDATE nguoi_choi SET tp_trang_thai='{}' WHERE user_id=?",(user_id,))
        except Exception: pass

    async def update_chien_dau(self,user_id:int,**values):
        allowed={"monster_hp","player_hp","buff_atk","buff_def","buff_speed","buff_crit_rate","buff_crit_damage","monster_stunned","turn_no","monster_skill_state"}
        pairs=[(k,v) for k,v in values.items() if k in allowed]
        if not pairs:return
        sql="UPDATE chien_dau_state SET "+",".join(f"{k}=?" for k,_ in pairs)+" WHERE user_id=?"
        await self._conn.execute(sql,[v for _,v in pairs]+[user_id]); await self._conn.commit()

    async def them_log_chien_dau(self,user_id:int,lines:list[str]):
        if not lines:return
        c=await self._conn.execute("SELECT log_json FROM chien_dau_state WHERE user_id=?",(user_id,)); r=await c.fetchone()
        if not r:return
        try: logs=json.loads(r["log_json"] or "[]")
        except Exception: logs=[]
        logs=(logs+[str(x) for x in lines])[-100:]
        await self._conn.execute("UPDATE chien_dau_state SET log_json=? WHERE user_id=?",(json.dumps(logs,ensure_ascii=False),user_id)); await self._conn.commit()

    async def end_chien_dau(self,user_id:int):
        await self._conn.execute("DELETE FROM chien_dau_state WHERE user_id=?",(user_id,)); await self._clear_tp_state(user_id); await self._conn.commit()

    # ---------- Cấu hình chung (bảo trì / chặn DM / rate) ----------

    async def get_cau_hinh(self, key: str, default: str = "") -> str:
        # Cấu hình chung được đọc rất nhiều nhưng thay đổi hiếm: TTL 5 giây giảm query nóng.
        now=time.monotonic()
        cached=self._config_cache.get(str(key))
        if cached and cached[0]>now:
            return cached[1]
        cursor = await self._conn.execute("SELECT value FROM cau_hinh WHERE key = ?", (key,))
        row = await cursor.fetchone()
        value=str(row["value"] if row else default)
        self._config_cache[str(key)]=(now+5.0,value)
        return value

    async def set_cau_hinh(self, key: str, value: str):
        await self._conn.execute(
            "INSERT INTO cau_hinh (key, value) VALUES (?, ?) "
            "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        await self._conn.commit()
        self._config_cache.pop(str(key),None)


    async def get_cau_hinh_float(self, key: str, default: float = 1.0) -> float:
        gia_tri = await self.get_cau_hinh(key, str(default))
        try:
            return float(gia_tri)
        except ValueError:
            return default

    # ---------- Admin: tặng / buff trang bị cho người chơi khác (test) ----------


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
            # V88: Sang ngày mới chỉ reset số lượt. Nếu người chơi đang ở giữa một
            # phiên Bí Cảnh thì giữ nguyên tầng/tích lũy để tránh state bị lệch:
            # bicanh_state.tang > 0 nhưng nguoi_choi.bicanh_tang_hien_tai = 0.
            sr = await (await self._conn.execute(
                "SELECT tang FROM bicanh_state WHERE user_id=?", (user_id,)
            )).fetchone()
            active_floor = int(sr["tang"] or 0) if sr else 0

            if active_floor > 0:
                await self._conn.execute(
                    """UPDATE nguoi_choi
                       SET bicanh_ngay = ?, bicanh_luot_da_dung = 0,
                           bicanh_tang_hien_tai = ?
                       WHERE user_id = ?""",
                    (hom_nay, active_floor, user_id),
                )
            else:
                await self._conn.execute(
                    """UPDATE nguoi_choi
                       SET bicanh_ngay = ?, bicanh_luot_da_dung = 0,
                           bicanh_tang_hien_tai = 0,
                           bicanh_tu_vi_tich_luy = 0,
                           bicanh_linhthach_tich_luy = 0
                       WHERE user_id = ?""",
                    (hom_nay, user_id),
                )
            await self._conn.commit()
            player = await self.get_player(user_id)

        return {
            "tang_hien_tai": player["bicanh_tang_hien_tai"],
            "luot_con_lai": max(0, (config.BICANH_LUOT_MOI_NGAY + (1 if int(player["isvip"] or 0)==1 else 0)) - player["bicanh_luot_da_dung"]),
            "tu_vi_tich_luy": player["bicanh_tu_vi_tich_luy"],
            "linhthach_tich_luy": player["bicanh_linhthach_tich_luy"],
        }

    async def bat_dau_luot_bicanh(self, user_id: int):
        await self.get_trang_thai_bicanh(user_id)  # đảm bảo đã reset đúng ngày trước khi trừ lượt
        await self._conn.execute(
            """UPDATE nguoi_choi
               SET bicanh_luot_da_dung = bicanh_luot_da_dung + 1, bicanh_tang_hien_tai = 1,
                   bicanh_tang_cao_nhat = MAX(COALESCE(bicanh_tang_cao_nhat,0),1),
                   bicanh_tu_vi_tich_luy = 0, bicanh_linhthach_tich_luy = 0
               WHERE user_id = ?""",
            (user_id,),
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

        # V88: Tự đồng bộ 2 nguồn trạng thái Bí Cảnh.
        # bicanh_state là nguồn thật của phiên chiến đấu đang chạy.
        state_floor = int(r["tang"] or 0)
        player_floor = int(p["bicanh_tang_hien_tai"] or 0)

        if state_floor > 0 and player_floor != state_floor:
            await self._conn.execute(
                "UPDATE nguoi_choi SET bicanh_tang_hien_tai=? WHERE user_id=?",
                (state_floor, user_id)
            )
            await self._conn.commit()
            p = await self.get_player(user_id)
        elif state_floor <= 0 and player_floor > 0:
            await self._conn.execute(
                "UPDATE nguoi_choi SET bicanh_tang_hien_tai=0 WHERE user_id=?",
                (user_id,)
            )
            await self._conn.commit()
            p = await self.get_player(user_id)

        return {"tang":r["tang"],"quai":r["quai"],"quai_hp":r["quai_hp"],"quai_hp_max":r["quai_hp_max"],"player_hp":int(r["player_hp"] if r["player_hp"] is not None else p["hp"]),"buff":buffs,"buff_options":opts,"buff_floor":buff_floor,"cho_di_tiep":cho_di_tiep,"bao_menh_da_dung":bao_menh_da_dung,"tu_vi":p["bicanh_tu_vi_tich_luy"],"linhthach":p["bicanh_linhthach_tich_luy"]}

    async def bicanh_start(self,user_id:int):
        p=await self.get_player(user_id)
        # Đảm bảo state tồn tại kể cả khi gọi trực tiếp bicanh_start.
        await self._conn.execute("INSERT OR IGNORE INTO bicanh_state(user_id,updated_at) VALUES(?,?)",(user_id,int(time.time())))
        # Giữ nguyên HP thực tế tại thời điểm bước vào Bí Cảnh. Buff tăng HP tối đa
        # trong Bí Cảnh KHÔNG được chữa miễn phí phần HP vừa tăng thêm.
        hp_vao=max(1,int(p["hp"] or 1))
        inv_json = json.dumps({"cho_di_tiep": False, "bao_menh_da_dung": False, "hp_vao_bi_canh": hp_vao}, ensure_ascii=False)
        await self._conn.execute("UPDATE bicanh_state SET tang=1,quai=1,player_hp=?,quai_hp=0,quai_hp_max=0,buff_json='[]',inventory_json=?,updated_at=? WHERE user_id=?", (hp_vao, inv_json, int(time.time()), user_id)); await self._conn.commit()

    async def bicanh_set_combat(self,user_id:int,player_hp:int,quai_hp:int):
        await self._conn.execute("UPDATE bicanh_state SET player_hp=?,quai_hp=?,updated_at=? WHERE user_id=?",(player_hp,quai_hp,int(time.time()),user_id)); await self._conn.commit()

    async def bicanh_next_enemy(self,user_id:int,player_hp:int,tv:int,lt:int):
        await self._conn.execute("UPDATE nguoi_choi SET bicanh_tu_vi_tich_luy=bicanh_tu_vi_tich_luy+?,bicanh_linhthach_tich_luy=bicanh_linhthach_tich_luy+? WHERE user_id=?",(tv,lt,user_id))
        await self._conn.execute("UPDATE bicanh_state SET quai=quai+1,player_hp=?,quai_hp=0,quai_hp_max=0,updated_at=? WHERE user_id=?",(player_hp,int(time.time()),user_id)); await self._conn.commit()

    async def bicanh_complete_floor(self,user_id:int,player_hp:int,tv:int,lt:int):
        tv=await self.ap_dung_exp_toan_server(tv)
        sr=await (await self._conn.execute("SELECT tang FROM bicanh_state WHERE user_id=?",(user_id,))).fetchone()
        next_floor=max(2,int(sr["tang"] or 1)+1) if sr else 2
        await self._conn.execute("""UPDATE nguoi_choi
            SET bicanh_tu_vi_tich_luy=bicanh_tu_vi_tich_luy+?,
                bicanh_linhthach_tich_luy=bicanh_linhthach_tich_luy+?,
                cultivation_exp=cultivation_exp+?,linh_thach=linh_thach+?,
                bicanh_tang_hien_tai=?,
                bicanh_tang_cao_nhat=MAX(COALESCE(bicanh_tang_cao_nhat,0),?)
            WHERE user_id=?""",(tv,lt,tv,lt,next_floor,next_floor,user_id))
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


    async def bicanh_end(self,user_id:int):
        await self._conn.execute("UPDATE bicanh_state SET tang=0,quai=0,quai_hp=0,quai_hp_max=0,player_hp=0,buff_json='[]',inventory_json='{}' WHERE user_id=?",(user_id,)); await self._conn.commit()

    # ---------- Bí Cảnh: hệ thống buff mỗi tầng chẵn ----------

    async def bicanh_get_buff_defs(self) -> list[dict]:
        """Toàn bộ buff đang bật, để admin có thể thêm/sửa trực tiếp trong bảng
        bicanh_buff_dinh_nghia mà không cần sửa code."""
        cur = await self._conn.execute(
            "SELECT * FROM bicanh_buff_dinh_nghia WHERE kich_hoat=1 ORDER BY thu_tu,id"
        )
        out = []
        for r in await cur.fetchall():
            try: hieu_ung = json.loads(r["hieu_ung_json"] or "[]")
            except Exception: hieu_ung = []
            out.append({"buff_key": r["buff_key"], "ten": r["ten"], "nhom": r["nhom"],
                        "mo_ta": r["mo_ta"], "hieu_ung": hieu_ung})
        return out

    async def bicanh_roll_buff_options(self, user_id: int, so_luong: int | None = None) -> list[str]:
        """Bốc ngẫu nhiên các buff_key để hiện cho người chơi chọn, chia đều theo 3
        nhóm (cong/thu/dac_biet) để tránh một nhóm nào đó luôn là lựa chọn tối ưu.
        Nếu một nhóm thiếu buff, những nhóm còn lại sẽ bù vào."""
        so_luong = int(so_luong or config.BICANH_BUFF_SO_LUA_CHON)
        defs = await self.bicanh_get_buff_defs()
        if not defs:
            return []
        # V39: ưu tiên truyền thừa chưa sở hữu để 400 buff thực sự tạo ra lựa chọn đa dạng.
        state = await self.bicanh_get_state(user_id)
        chosen = set(state.get("buff", []) or [])
        fresh = [d for d in defs if d["buff_key"] not in chosen]
        if fresh:
            defs = fresh
        by_group: dict[str, list[dict]] = {}
        for d in defs:
            by_group.setdefault(d["nhom"], []).append(d)
        groups = list(by_group.keys())
        random.shuffle(groups)
        picked: list[str] = []
        for g in groups:
            if len(picked) >= so_luong:
                break
            picked.append(random.choice(by_group[g])["buff_key"])
        # còn thiếu (ít nhóm hơn số lựa chọn cần) -> bốc thêm ngẫu nhiên từ toàn bộ pool, không trùng key đã có
        pool = [d["buff_key"] for d in defs if d["buff_key"] not in picked]
        random.shuffle(pool)
        while len(picked) < so_luong and pool:
            picked.append(pool.pop())
        return picked

    async def bicanh_effective_stat_bonus(self, user_id: int) -> dict:
        """Tính tổng % bonus các buff người chơi đã chọn trong lượt Bí Cảnh hiện tại,
        áp dụng diminishing returns theo số lần đã chọn CÙNG một buff_key."""
        state = await self.bicanh_get_state(user_id)
        chosen: list[str] = state.get("buff", []) or []
        if not chosen:
            return {}
        defs = {d["buff_key"]: d for d in await self.bicanh_get_buff_defs()}
        stack_count: dict[str, int] = {}
        out: dict[str, float] = {}
        for key in chosen:
            d = defs.get(key)
            stack_count[key] = stack_count.get(key, 0) + 1
            idx = stack_count[key] - 1
            if not d:
                continue
            for eff in d.get("hieu_ung", []):
                stat = eff.get("stat")
                values = eff.get("values") or []
                if not stat or not values:
                    continue
                val = values[idx] if idx < len(values) else values[-1]
                out[stat] = out.get(stat, 0.0) + float(val)
        return out

    # ---------- Bí Cảnh: điểm trang bị & buff cân bằng cho người thiếu đồ ----------

    async def tinh_diem_trang_bi(self, user_id: int) -> float:
        """Quy đổi bonus trang bị (đồ + pháp bảo đang mặc) thành một điểm số duy nhất
        để so sánh 'giàu/nghèo trang bị' giữa người chơi, dùng riêng cho buff cân bằng
        Bí Cảnh — không ảnh hưởng chỉ số thật của người chơi."""
        b = await self.tinh_bonus_trang_bi(user_id)
        return (
            float(b.get("atk", 0)) + float(b.get("atk_percent", 0)) * 5.0
            + float(b.get("def", 0)) + float(b.get("def_percent", 0)) * 5.0
            + float(b.get("hp", 0)) * 0.05 + float(b.get("hp_percent", 0)) * 5.0
            + float(b.get("ti_le_bao_kich", 0)) * 3.0 + float(b.get("sat_thuong_bao_kich", 0)) * 3.0
            + float(b.get("cap_cuong_hoa", 0)) * 10.0
        )

    async def tinh_diem_trang_bi_trung_binh_server(self) -> float:
        """Điểm trang bị trung bình toàn server, cache trong bảng cau_hinh để không
        phải quét lại toàn bộ người chơi mỗi lần vào Bí Cảnh."""
        now = int(time.time())
        try:
            cached_at = int(float(await self.get_cau_hinh("bicanh_diem_tb_thoi_gian", "0")))
        except Exception:
            cached_at = 0
        if now - cached_at < int(config.BICANH_CANBANG_CACHE_GIAY):
            return await self.get_cau_hinh_float("bicanh_diem_tb_gia_tri", 0.0)
        cur = await self._conn.execute("SELECT user_id FROM nguoi_choi")
        ids = [int(r["user_id"]) for r in await cur.fetchall()]
        if not ids:
            return 0.0
        tong = 0.0
        for uid in ids:
            tong += await self.tinh_diem_trang_bi(uid)
        trung_binh = tong / max(1, len(ids))
        await self.set_cau_hinh("bicanh_diem_tb_gia_tri", str(trung_binh))
        await self.set_cau_hinh("bicanh_diem_tb_thoi_gian", str(now))
        return trung_binh

    async def bicanh_buff_can_bang(self, user_id: int) -> dict:
        """Buff cân bằng CHỈ áp dụng trong Bí Cảnh: nếu điểm trang bị của người chơi
        thấp hơn ngưỡng % trung bình server, tự cộng % ATK/HP bù trừ (giảm dần khi
        điểm trang bị tiến gần ngưỡng, về 0 khi đạt ngưỡng)."""
        diem = await self.tinh_diem_trang_bi(user_id)
        trung_binh = await self.tinh_diem_trang_bi_trung_binh_server()
        nguong = trung_binh * float(config.BICANH_CANBANG_NGUONG_TY_LE)
        if trung_binh <= 0 or diem >= nguong:
            return {"atk_percent": 0.0, "hp_percent": 0.0, "deficit_ratio": 0.0}
        deficit_ratio = max(0.0, min(1.0, 1.0 - (diem / max(1e-9, nguong))))
        return {
            "atk_percent": round(float(config.BICANH_CANBANG_ATK_PERCENT_TOI_DA) * deficit_ratio, 2),
            "hp_percent": round(float(config.BICANH_CANBANG_HP_PERCENT_TOI_DA) * deficit_ratio, 2),
            "deficit_ratio": round(deficit_ratio, 3),
        }

    # ---------- Debuff tẩu hỏa nhập ma ----------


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


    # ---------- Admin ----------


    async def _init_linh_can_system(self):
        rows=[(1,'Đơn Linh Căn','don',1,900000,100,0,600000,350000,50000),(2,'Song Linh Căn','song',2,90000,85,200000,400000,360000,40000),(3,'Tam Linh Căn','tam',3,9000,75,400000,500000,99000,1000),(4,'Tứ Linh Căn','tu',4,990,65,600000,350000,49500,500),(5,'Thiên Linh Căn','thien',5,10,90,700000,270000,29990,10)]
        await self._conn.executemany('INSERT OR IGNORE INTO linh_can(id,ten,ma,so_luong,ti_le,he_so_exp,ti_le_ha,ti_le_trung,ti_le_thuong,ti_le_cuc) VALUES(?,?,?,?,?,?,?,?,?,?)',rows)
        await self._conn.executemany('INSERT OR IGNORE INTO pham_chat_linh_can(id,ma,ten,min_tinh_khiet,max_tinh_khiet,he_so_uy_luc) VALUES(?,?,?,?,?,?)',[(1,'ha','Hạ phẩm',1,39,70),(2,'trung','Trung phẩm',40,69,90),(3,'thuong','Thượng phẩm',70,100,100),(4,'cuc','Cực phẩm',101,120,120)])
        await self._conn.commit()

    async def get_linh_can_player(self,user_id:int):
        p = await self.get_player(int(user_id))
        if not p or 'linh_can_chi_tiet_json' not in p.keys():
            return []
        details = self._json_list(p['linh_can_chi_tiet_json'])
        pcs = await (await self._conn.execute(
            'SELECT ma,ten,min_tinh_khiet,max_tinh_khiet,he_so_uy_luc FROM pham_chat_linh_can WHERE trang_thai=1 ORDER BY min_tinh_khiet'
        )).fetchall()
        out=[]
        for item in details:
            if not isinstance(item,dict):
                continue
            he=str(item.get('he','')).strip().lower()
            purity=max(0,int(item.get('do_tinh_khiet',0) or 0))
            pc=next((x for x in pcs if int(x['min_tinh_khiet'])<=purity<=int(x['max_tinh_khiet'])),None)
            out.append({
                'he':he,
                'do_tinh_khiet':purity,
                'pham_chat':str(pc['ma']) if pc else '',
                'pham_chat_ten':str(pc['ten']) if pc else 'Chưa xác định',
                'he_so_uy_luc':int(pc['he_so_uy_luc'] or 100) if pc else 100,
            })
        return out

    async def thuc_tinh_linh_can(self,user_id:int):
        p=await self.get_player(user_id)
        if not p: return None,'Người chơi không tồn tại.'
        if int(p['linh_can_da_thuc_tinh'] or 0): return None,'Bạn đã thức tỉnh Linh Căn.'
        c=await self._conn.execute('SELECT * FROM linh_can WHERE trang_thai=1 ORDER BY id'); types=await c.fetchall(); roll=random.randint(1,sum(int(x['ti_le']) for x in types)); acc=0; loai=types[0]
        for x in types:
            acc+=int(x['ti_le'])
            if roll<=acc: loai=x; break
        elements=['kim','moc','thuy','hoa','tho']; chosen=elements if int(loai['so_luong'])==5 else random.sample(elements,int(loai['so_luong']))
        rates=[int(loai['ti_le_ha']),int(loai['ti_le_trung']),int(loai['ti_le_thuong']),int(loai['ti_le_cuc'])]; pcs=['ha','trung','thuong','cuc']
        details=[]
        for he in chosen:
            rr=random.randint(1,sum(rates)); a=0; pcm='ha'
            for m,w in zip(pcs,rates):
                a+=w
                if rr<=a: pcm=m; break
            cc=await self._conn.execute('SELECT * FROM pham_chat_linh_can WHERE ma=?',(pcm,)); pc=await cc.fetchone(); purity=random.randint(int(pc['min_tinh_khiet']),int(pc['max_tinh_khiet']))
            details.append({'he':he,'do_tinh_khiet':purity})
        await self._conn.execute(
            'UPDATE nguoi_choi SET linh_can_da_thuc_tinh=1,linh_can_loai_id=?,linh_can=?,linh_can_chi_tiet_json=? WHERE user_id=?',
            (int(loai['id']),'+'.join(chosen),json.dumps(details,ensure_ascii=False,separators=(',',':')),user_id)
        )
        await self._conn.commit(); return loai,None

    async def chi_tiet_he_so_tu_luyen_linh_can(self,user_id:int)->dict:
        c=await self._conn.execute('SELECT lc.he_so_exp FROM nguoi_choi n LEFT JOIN linh_can lc ON lc.id=n.linh_can_loai_id WHERE n.user_id=?',(user_id,))
        r=await c.fetchone(); base=int(r['he_so_exp']) if r and r['he_so_exp'] is not None else 100
        rows=await self.get_linh_can_player(user_id)
        best=None
        for x in rows:
            if best is None or int(x['he_so_uy_luc'] or 100)>int(best['he_so_uy_luc'] or 100) or (int(x['he_so_uy_luc'] or 100)==int(best['he_so_uy_luc'] or 100) and int(x['do_tinh_khiet'] or 0)>int(best['do_tinh_khiet'] or 0)):
                best=x
        quality=int(best['he_so_uy_luc'] or 100) if best else 100
        effective=max(1,int(round(base*quality/100.0)))
        return {'he_so_loai':base,'he_so_pham_chat_tot_nhat':quality,'he_so_hieu_luc':effective,'linh_can_tot_nhat':dict(best) if best else None}

    async def lay_he_so_tu_luyen_linh_can(self,user_id:int)->int:
        return int((await self.chi_tiet_he_so_tu_luyen_linh_can(user_id))['he_so_hieu_luc'])

    async def ap_dung_exp_linh_can(self,user_id:int,exp_goc:int)->int:
        return max(0,int(int(exp_goc)*await self.lay_he_so_tu_luyen_linh_can(user_id)/100))

    async def ap_dung_bonus_tuvi_trang_bi(self,user_id:int,exp_goc:int)->int:
        b=await self.tinh_bonus_trang_bi(user_id)
        return max(0,int(round(int(exp_goc)*(1.0+max(0.0,float(b.get('tuvi',0.0)))/100.0))))

    async def get_may_man_hieu_luc(self,user_id:int)->int:
        p=await self.get_player(user_id)
        b=await self.tinh_bonus_trang_bi(user_id)
        try:
            from src.services.dong_phu_service import get_dong_phu_bonuses
            home=await get_dong_phu_bonuses(self,user_id)
            home_luck=int(home.get('luck_flat',0) or 0)
        except Exception:
            home_luck=0
        try:
            from src.features.thien_phu.service import get_thien_phu_bonuses
            talent_luck=int(round(float((await get_thien_phu_bonuses(self,user_id)).get('luck_flat',0))))
        except Exception:
            talent_luck=0
        return max(0,int((p['may_man'] if p else 0) or 0)+int(round(float(b.get('may_man',0.0))))+home_luck+talent_luck)

    async def co_the_hoc_ky_nang_linh_can(self,user_id:int,skill)->bool:
        req=str(skill['linh_can_can'] or 'vo').strip().lower()
        if req in ('','vo'): return True
        p=await self.get_player(user_id)
        if not p or not int(p['linh_can_da_thuc_tinh'] or 0): return False
        owned={str(x['he']).lower() for x in await self.get_linh_can_player(user_id)}; return bool(owned.intersection({x for x in req.split('-') if x}))

    async def lay_he_so_uy_luc_linh_can(self,user_id:int,skill)->int:
        he=str(skill['he_ky_nang'] or 'vo').strip().lower()
        if he in ('','vo'): return 100
        rows=await self.get_linh_can_player(user_id)
        row=next((x for x in rows if str(x.get('he','')).lower()==he),None)
        return int(row.get('he_so_uy_luc',100)) if row else 100

    async def _init_cultivation_system(self):
        await self._conn.executescript("""
        CREATE TABLE IF NOT EXISTS cultivation_realm(
          id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, realm_order INTEGER NOT NULL UNIQUE, max_stage INTEGER NOT NULL,
          breakthrough_rate REAL NOT NULL, tribulation_rate REAL NOT NULL, cultivation_cooldown INTEGER NOT NULL DEFAULT 10,
          retreat_interval INTEGER NOT NULL DEFAULT 7, retreat_max_minutes INTEGER NOT NULL DEFAULT 480,
          fate_trigger_rate REAL NOT NULL DEFAULT 0.30, demonization_rate REAL NOT NULL DEFAULT 0.003,
          failure_exp_loss_percent REAL NOT NULL DEFAULT 0.90, failure_fate_loss INTEGER NOT NULL DEFAULT 0,
          tribulation_stat_bonus REAL NOT NULL DEFAULT 0.10, demon_exp_penalty REAL NOT NULL DEFAULT 0.10,
          demon_atk_penalty REAL NOT NULL DEFAULT 0.30, demon_hp_penalty REAL NOT NULL DEFAULT 0.30, demon_def_penalty REAL NOT NULL DEFAULT 0.30,
          stat_multiplier REAL NOT NULL DEFAULT 1.0,
          tieu_canh_gioi_stat_bonus REAL NOT NULL DEFAULT 0.05,
          dai_canh_gioi_stat_bonus REAL NOT NULL DEFAULT 0.12,
          tieu_hp_bonus REAL NOT NULL DEFAULT 0.05,
          tieu_noi_nang_bonus REAL NOT NULL DEFAULT 0.05,
          tieu_atk_bonus REAL NOT NULL DEFAULT 0.05,
          tieu_def_bonus REAL NOT NULL DEFAULT 0.05,
          tieu_spd_bonus INTEGER NOT NULL DEFAULT 1,
          dai_hp_bonus REAL NOT NULL DEFAULT 0.12,
          dai_noi_nang_bonus REAL NOT NULL DEFAULT 0.12,
          dai_atk_bonus REAL NOT NULL DEFAULT 0.12,
          dai_def_bonus REAL NOT NULL DEFAULT 0.12,
          dai_spd_bonus INTEGER NOT NULL DEFAULT 10
        );
        CREATE TABLE IF NOT EXISTS cultivation_stage(
          id INTEGER PRIMARY KEY AUTOINCREMENT, realm_id INTEGER NOT NULL, stage INTEGER NOT NULL, required_exp INTEGER NOT NULL,
          exp_min INTEGER NOT NULL, exp_max INTEGER NOT NULL, UNIQUE(realm_id,stage)
        );
        CREATE TABLE IF NOT EXISTS cultivation_fate_reward(
          id INTEGER PRIMARY KEY AUTOINCREMENT,min_value INTEGER NOT NULL,max_value INTEGER NOT NULL,weight REAL NOT NULL,active INTEGER NOT NULL DEFAULT 1
        );
        """)
        c=await self._conn.execute("PRAGMA table_info(nguoi_choi)"); cols={r['name'] for r in await c.fetchall()}
        additions={
          'cultivation_realm_id':'INTEGER NOT NULL DEFAULT 1','cultivation_stage':'INTEGER NOT NULL DEFAULT 1','cultivation_exp':'INTEGER NOT NULL DEFAULT 0',
          'cultivation_fate':'INTEGER NOT NULL DEFAULT 0','tribulation_bonus':'REAL NOT NULL DEFAULT 0','is_demonized':'INTEGER NOT NULL DEFAULT 0',
          'demonized_original_realm':'INTEGER','last_cultivation_time':'INTEGER NOT NULL DEFAULT 0','is_retreating':'INTEGER NOT NULL DEFAULT 0',
          'retreat_start_time':'INTEGER NOT NULL DEFAULT 0','retreat_end_time':'INTEGER NOT NULL DEFAULT 0','retreat_realm_id':'INTEGER','retreat_stage':'INTEGER',
          'retreat_claimed_until':'INTEGER NOT NULL DEFAULT 0','cultivation_stat_bonus':'REAL NOT NULL DEFAULT 0',
          'cultivation_speed_bonus':'INTEGER NOT NULL DEFAULT 0','cultivation_crit_rate_bonus':'REAL NOT NULL DEFAULT 0','last_natural_regen_time':'INTEGER NOT NULL DEFAULT 0'}
        for name,typ in additions.items():
            if name not in cols: await self._conn.execute(f"ALTER TABLE nguoi_choi ADD COLUMN {name} {typ}")
        c=await self._conn.execute("PRAGMA table_info(cultivation_realm)"); realm_cols={r['name'] for r in await c.fetchall()}
        if 'tieu_canh_gioi_stat_bonus' not in realm_cols:
            await self._conn.execute("ALTER TABLE cultivation_realm ADD COLUMN tieu_canh_gioi_stat_bonus REAL NOT NULL DEFAULT 0.05")
        if 'dai_canh_gioi_stat_bonus' not in realm_cols:
            await self._conn.execute("ALTER TABLE cultivation_realm ADD COLUMN dai_canh_gioi_stat_bonus REAL NOT NULL DEFAULT 0.12")
        # V29: bonus chỉ số riêng cho từng tiểu/đại cảnh giới.
        # Mặc định mirror cơ chế cũ để dữ liệu hiện tại không bị đổi sức mạnh sau migration.
        realm_bonus_cols = {
            'tieu_hp_bonus': "REAL NOT NULL DEFAULT 0.05",
            'tieu_noi_nang_bonus': "REAL NOT NULL DEFAULT 0.05",
            'tieu_atk_bonus': "REAL NOT NULL DEFAULT 0.05",
            'tieu_def_bonus': "REAL NOT NULL DEFAULT 0.05",
            'tieu_spd_bonus': "INTEGER NOT NULL DEFAULT 1",
            'dai_hp_bonus': "REAL NOT NULL DEFAULT 0.12",
            'dai_noi_nang_bonus': "REAL NOT NULL DEFAULT 0.12",
            'dai_atk_bonus': "REAL NOT NULL DEFAULT 0.12",
            'dai_def_bonus': "REAL NOT NULL DEFAULT 0.12",
            'dai_spd_bonus': "INTEGER NOT NULL DEFAULT 10",
        }
        for _name, _type in realm_bonus_cols.items():
            if _name not in realm_cols:
                await self._conn.execute(f"ALTER TABLE cultivation_realm ADD COLUMN {_name} {_type}")
        # Đồng bộ lần đầu từ hai cột bonus chung cũ và cấu hình SPD cũ.
        await self._conn.execute("""
            UPDATE cultivation_realm SET
              tieu_hp_bonus=tieu_canh_gioi_stat_bonus,
              tieu_noi_nang_bonus=tieu_canh_gioi_stat_bonus,
              tieu_atk_bonus=tieu_canh_gioi_stat_bonus,
              tieu_def_bonus=tieu_canh_gioi_stat_bonus,
              dai_hp_bonus=dai_canh_gioi_stat_bonus,
              dai_noi_nang_bonus=dai_canh_gioi_stat_bonus,
              dai_atk_bonus=dai_canh_gioi_stat_bonus,
              dai_def_bonus=dai_canh_gioi_stat_bonus
            WHERE NOT EXISTS(SELECT 1 FROM cau_hinh WHERE key='v29_realm_bonus_split_migrated')
        """)
        _tspd = int(await self.get_cau_hinh_float('tieu_canh_gioi_speed_gain',1))
        _dspd = int(await self.get_cau_hinh_float('dai_canh_gioi_speed_gain',10))
        await self._conn.execute("UPDATE cultivation_realm SET tieu_spd_bonus=?, dai_spd_bonus=? WHERE NOT EXISTS(SELECT 1 FROM cau_hinh WHERE key='v29_realm_bonus_split_migrated')", (_tspd,_dspd))
        await self._conn.execute("INSERT OR IGNORE INTO cau_hinh(key,value) VALUES('v29_realm_bonus_split_migrated','1')")
        realms=[('Thối Thể',9),('Khai Nguyên',9),('Khí Động',9),('Ly Hợp',9),('Chân Nguyên',9),('Thần Du',9),('Siêu Phàm',3),('Nhập Thánh',3),('Thánh Vương',3),('Phản Hư',3),('Hư Vương',3),('Đạo Nguyên',3),('Đế Tôn',3),('Ngụy Đế',1),('Đại Đế',1)]
        rates=[1.00,.90,.80,.70,.60,.50,.40,.30,.20,.15,.10,.095,.09,.085,0.08]
        for i,(name,maxstage) in enumerate(realms,1):
            br=rates[i-1]; tr=max(.01,br-.30)
            await self._conn.execute("""INSERT OR IGNORE INTO cultivation_realm(id,name,realm_order,max_stage,breakthrough_rate,tribulation_rate,stat_multiplier) VALUES(?,?,?,?,?,?,?)""",(i,name,i,maxstage,br,tr,1+(i-1)*.10))
            for st in range(1,maxstage+1):
                req=int(100*(2.0**(i-1))*(1+.35*(st-1))); mn=max(1,req//100); mx=max(mn+1,req//45)
                await self._conn.execute("INSERT OR IGNORE INTO cultivation_stage(realm_id,stage,required_exp,exp_min,exp_max) VALUES(?,?,?,?,?)",(i,st,req,mn,mx))
        c=await self._conn.execute('SELECT COUNT(*) n FROM cultivation_fate_reward'); row=await c.fetchone()
        if row['n']==0:
            await self._conn.executemany('INSERT INTO cultivation_fate_reward(min_value,max_value,weight,active) VALUES(?,?,?,1)',[(0,10,90),(11,40,50),(41,70,20),(71,80,10),(81,99,1),(100,100,.1)])
        # V28: nếu DB cũ vẫn còn hai cột legacy, đồng bộ lần cuối trước khi rebuild.
        _pc={r['name'] for r in await (await self._conn.execute("PRAGMA table_info(nguoi_choi)")).fetchall()}
        if 'canh_gioi_idx' in _pc and 'tu_vi' in _pc:
            await self._conn.execute("""UPDATE nguoi_choi SET cultivation_realm_id=MIN(15,MAX(1,canh_gioi_idx+1)), cultivation_exp=CASE WHEN cultivation_exp=0 THEN tu_vi ELSE cultivation_exp END WHERE cultivation_realm_id=1 AND cultivation_stage=1 AND cultivation_exp=0 AND (canh_gioi_idx>0 OR tu_vi>0)""")
        # Migration một lần: quy đổi tiến độ cũ thành bonus vĩnh viễn mới. Mặc định tiểu cảnh +5%, đại cảnh +12%.
        c=await self._conn.execute("SELECT value FROM cau_hinh WHERE key='da_migrate_cultivation_stat_bonus_v1'"); migrated=await c.fetchone()
        if not migrated:
            c=await self._conn.execute("SELECT user_id,cultivation_realm_id,cultivation_stage,cultivation_stat_bonus FROM nguoi_choi")
            for _p in await c.fetchall():
                if float(_p['cultivation_stat_bonus'] or 0)>0: continue
                rid=max(1,int(_p['cultivation_realm_id'] or 1)); st=max(1,int(_p['cultivation_stage'] or 1))
                c2=await self._conn.execute("SELECT COALESCE(SUM(max_stage-1),0) n FROM cultivation_realm WHERE realm_order<?",(rid,)); done_minor=int((await c2.fetchone())['n'])+(st-1)
                done_major=max(0,rid-1)
                total=done_minor*0.05+done_major*0.12
                if total>0: await self._conn.execute("UPDATE nguoi_choi SET cultivation_stat_bonus=? WHERE user_id=?",(total,_p['user_id']))
            await self._conn.execute("INSERT OR REPLACE INTO cau_hinh(key,value) VALUES('da_migrate_cultivation_stat_bonus_v1','1')")
        # V11 progression / Bế Quan / hồi tự nhiên đều lấy cấu hình từ DB.
        v11_cfg={
          'tieu_canh_gioi_speed_gain':'1','dai_canh_gioi_speed_gain':'10','dai_canh_gioi_crit_gain':'0.02',
          'retreat_min_minutes':'240','retreat_max_minutes_v11':'480','retreat_early_exit_threshold':'0.90',
          'retreat_early_exit_exp_penalty':'0.40','retreat_breakthrough_failure_bonus':'0.05',
          'retreat_failure_loss_multiplier':'0.50','natural_regen_interval_seconds':'360','natural_regen_percent':'0.10'
        }
        for k,v in v11_cfg.items():
            await self._conn.execute('INSERT OR IGNORE INTO cau_hinh(key,value) VALUES(?,?)',(k,v))
        # Backfill SPD/Bạo kích theo tiến độ đã đạt trước V11 đúng một lần.
        c=await self._conn.execute("SELECT value FROM cau_hinh WHERE key='da_migrate_progression_flat_v11'"); m=await c.fetchone()
        if not m:
            c=await self._conn.execute('SELECT user_id,cultivation_realm_id,cultivation_stage FROM nguoi_choi')
            for pp in await c.fetchall():
                rid=max(1,int(pp['cultivation_realm_id'] or 1)); st=max(1,int(pp['cultivation_stage'] or 1))
                c2=await self._conn.execute('SELECT COALESCE(SUM(max_stage-1),0) n FROM cultivation_realm WHERE realm_order<?',(rid,)); minor=int((await c2.fetchone())['n'])+(st-1)
                major=max(0,rid-1)
                await self._conn.execute('UPDATE nguoi_choi SET cultivation_speed_bonus=?,cultivation_crit_rate_bonus=? WHERE user_id=?',(minor+major*10,major*0.02,pp['user_id']))
            await self._conn.execute("INSERT OR REPLACE INTO cau_hinh(key,value) VALUES('da_migrate_progression_flat_v11','1')")
        # Không cho tài khoản cũ nhận bù nhiều giờ hồi tự nhiên ngay lần đầu.
        now=int(time.time())
        await self._conn.execute('UPDATE nguoi_choi SET last_natural_regen_time=? WHERE last_natural_regen_time=0',(now,))
        await self._conn.commit()

    async def _migrate_quai_v24(self):
        """V24: chuẩn hoá loại quái, phần thưởng item và kỹ năng quái theo DB."""
        await self._conn.executescript("""
        CREATE TABLE IF NOT EXISTS type_quai(
          id_type INTEGER PRIMARY KEY,
          ten_type TEXT NOT NULL UNIQUE,
          mo_ta TEXT NOT NULL DEFAULT ''
        );
        INSERT OR IGNORE INTO type_quai(id_type,ten_type,mo_ta) VALUES
          (0,'quai_thuong','Quái thường'),
          (1,'tinh_anh','Tinh anh'),
          (2,'thu_linh','Thủ lĩnh');
        """)
        c=await self._conn.execute("PRAGMA table_info(quai)"); cols={r['name'] for r in await c.fetchall()}
        if not cols:
            return
        need_rebuild = ('la_boss' in cols) or ('vang' in cols) or ('type' not in cols) or ('item_roi' not in cols) or ('ky_nang' not in cols)
        if need_rebuild:
            type_expr = "CASE WHEN COALESCE(la_boss,0)=1 THEN 2 ELSE 0 END" if 'la_boss' in cols else ("COALESCE(type,0)" if 'type' in cols else "0")
            if 'item_roi' in cols:
                item_expr="COALESCE(item_roi,'[]')"
            elif 'vang' in cols:
                item_expr="CASE WHEN COALESCE(vang,0)>0 THEN '[[900001,' || CAST(vang AS TEXT) || ']]' ELSE '[]' END"
            else:
                item_expr="'[]'"
            skill_expr="COALESCE(ky_nang,'[]')" if 'ky_nang' in cols else "'[]'"
            await self._conn.executescript("""
            DROP TABLE IF EXISTS quai_v24_tmp;
            CREATE TABLE quai_v24_tmp(
              id INTEGER PRIMARY KEY AUTOINCREMENT, ten TEXT NOT NULL, mo_ta TEXT NOT NULL DEFAULT '', anh TEXT NOT NULL DEFAULT '', anh_chibi TEXT NOT NULL DEFAULT '',
              loai INTEGER NOT NULL DEFAULT 0, cap INTEGER NOT NULL DEFAULT 1, canh_gioi INTEGER NOT NULL DEFAULT 1, tang INTEGER NOT NULL DEFAULT 1,
              hp INTEGER NOT NULL, noi_nang INTEGER NOT NULL DEFAULT 0, atk INTEGER NOT NULL, def INTEGER NOT NULL, toc_do INTEGER NOT NULL DEFAULT 10,
              chi_mang REAL NOT NULL DEFAULT 0.05, sat_thuong_chi_mang REAL NOT NULL DEFAULT 1.5, exp INTEGER NOT NULL DEFAULT 0,
              type INTEGER NOT NULL DEFAULT 0, item_roi TEXT NOT NULL DEFAULT '[]', ky_nang TEXT NOT NULL DEFAULT '[]', trang_thai INTEGER NOT NULL DEFAULT 1,
              FOREIGN KEY(type) REFERENCES type_quai(id_type)
            );
            """)
            select_cols=[]
            for name,default in [('id','NULL'),('ten',"''"),('mo_ta',"''"),('anh',"''"),('anh_chibi',"''"),('loai','0'),('cap','1'),('canh_gioi','1'),('tang','1'),('hp','1'),('noi_nang','0'),('atk','1'),('def','0'),('toc_do','10'),('chi_mang','0.05'),('sat_thuong_chi_mang','1.5'),('exp','0')]:
                select_cols.append(name if name in cols else default)
            select_sql=','.join(select_cols+[type_expr,item_expr,skill_expr,('trang_thai' if 'trang_thai' in cols else '1')])
            await self._conn.execute(f"INSERT INTO quai_v24_tmp(id,ten,mo_ta,anh,anh_chibi,loai,cap,canh_gioi,tang,hp,noi_nang,atk,def,toc_do,chi_mang,sat_thuong_chi_mang,exp,type,item_roi,ky_nang,trang_thai) SELECT {select_sql} FROM quai")
            await self._conn.execute("DROP TABLE quai")
            await self._conn.execute("ALTER TABLE quai_v24_tmp RENAME TO quai")
        await self._conn.execute("CREATE INDEX IF NOT EXISTS idx_quai_type ON quai(type)")
        # Đồng bộ cờ boss legacy ở bảng gắn map để source cũ/admin cũ không bị sai dữ liệu.
        qbd=await (await self._conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='quai_ban_do'")).fetchone()
        if qbd:
            await self._conn.execute("UPDATE quai_ban_do SET la_boss=CASE WHEN EXISTS(SELECT 1 FROM quai q WHERE q.id=quai_ban_do.quai_id AND q.type=2) THEN 1 ELSE 0 END")
        await self._conn.execute("INSERT OR IGNORE INTO cau_hinh(key,value) VALUES('quai_ky_nang_ty_le','0.35')")
        await self._conn.commit()

    async def _init_map_system(self):
        """Hệ thống Lịch Luyện/Map hoàn toàn data-driven. Tên DB dùng tiếng Việt không dấu."""
        await self._conn.executescript("""
        CREATE TABLE IF NOT EXISTS the_gioi(
          id INTEGER PRIMARY KEY, ten TEXT NOT NULL UNIQUE, mo_ta TEXT NOT NULL DEFAULT '', thu_tu INTEGER NOT NULL,
          anh TEXT NOT NULL DEFAULT '', canh_gioi_thap_nhat INTEGER NOT NULL DEFAULT 1, canh_gioi_cao_nhat INTEGER,
          dang_mo INTEGER NOT NULL DEFAULT 1, trang_thai INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS khu_vuc(
          id INTEGER PRIMARY KEY AUTOINCREMENT, the_gioi_id INTEGER NOT NULL, ten TEXT NOT NULL, mo_ta TEXT NOT NULL DEFAULT '', thu_tu INTEGER NOT NULL,
          anh TEXT NOT NULL DEFAULT '', canh_gioi_thap_nhat INTEGER NOT NULL DEFAULT 1, canh_gioi_cao_nhat INTEGER,
          dang_mo INTEGER NOT NULL DEFAULT 1, trang_thai INTEGER NOT NULL DEFAULT 1, UNIQUE(the_gioi_id,ten)
        );
        CREATE TABLE IF NOT EXISTS ban_do(
          id INTEGER PRIMARY KEY AUTOINCREMENT, the_gioi_id INTEGER NOT NULL, khu_vuc_id INTEGER, ten TEXT NOT NULL, mo_ta TEXT NOT NULL DEFAULT '', thu_tu INTEGER NOT NULL,
          anh TEXT NOT NULL DEFAULT '', canh_gioi_thap_nhat INTEGER NOT NULL DEFAULT 1, canh_gioi_cao_nhat INTEGER,
          loai_map INTEGER NOT NULL DEFAULT 1 CHECK (loai_map IN (0,1)),
          ban_do_truoc_id INTEGER, dang_mo INTEGER NOT NULL DEFAULT 1, trang_thai INTEGER NOT NULL DEFAULT 1
        );
        -- Lưu ý: KHÔNG dùng UNIQUE(the_gioi_id,khu_vuc_id,ten) trực tiếp trên bảng vì
        -- SQLite coi NULL != NULL, nên các map không thuộc khu_vực nào (khu_vuc_id NULL,
        -- ví dụ Thế giới 1 - Khởi Nguyên Giới) sẽ KHÔNG bị chặn trùng và bị insert lặp lại
        -- mỗi lần server khởi động lại (seed chạy nhiều lần). Dùng 2 UNIQUE INDEX từng phần
        -- để phủ đủ cả hai trường hợp khu_vuc_id NULL và NOT NULL.
        CREATE UNIQUE INDEX IF NOT EXISTS ux_ban_do_with_khu_vuc ON ban_do(the_gioi_id,khu_vuc_id,ten) WHERE khu_vuc_id IS NOT NULL;
        CREATE UNIQUE INDEX IF NOT EXISTS ux_ban_do_no_khu_vuc ON ban_do(the_gioi_id,ten) WHERE khu_vuc_id IS NULL;
        CREATE TABLE IF NOT EXISTS quai(
          id INTEGER PRIMARY KEY AUTOINCREMENT, ten TEXT NOT NULL UNIQUE, mo_ta TEXT NOT NULL DEFAULT '', anh TEXT NOT NULL DEFAULT '', anh_chibi TEXT NOT NULL DEFAULT '',
          loai INTEGER NOT NULL DEFAULT 0, cap INTEGER NOT NULL DEFAULT 1, canh_gioi INTEGER NOT NULL DEFAULT 1, tang INTEGER NOT NULL DEFAULT 1,
          hp INTEGER NOT NULL, noi_nang INTEGER NOT NULL DEFAULT 0, atk INTEGER NOT NULL, def INTEGER NOT NULL, toc_do INTEGER NOT NULL DEFAULT 10,
          chi_mang REAL NOT NULL DEFAULT 0.05, sat_thuong_chi_mang REAL NOT NULL DEFAULT 1.5, exp INTEGER NOT NULL DEFAULT 0, vang INTEGER NOT NULL DEFAULT 0,
          la_boss INTEGER NOT NULL DEFAULT 0, trang_thai INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS quai_ban_do(
          id INTEGER PRIMARY KEY AUTOINCREMENT, ban_do_id INTEGER NOT NULL, quai_id INTEGER NOT NULL, thu_tu INTEGER NOT NULL DEFAULT 1,
          ti_le_xuat_hien REAL NOT NULL DEFAULT 1, so_luong_toi_thieu INTEGER NOT NULL DEFAULT 1, so_luong_toi_da INTEGER NOT NULL DEFAULT 1,
          la_boss INTEGER NOT NULL DEFAULT 0, trang_thai INTEGER NOT NULL DEFAULT 1, UNIQUE(ban_do_id,quai_id)
        );
        """)
        # dieu_kien_ban_do / vat_pham_roi: bảng cũ không còn được code nào dùng nữa
        # (điều kiện mở map nay dùng canh_gioi_thap_nhat/canh_gioi_cao_nhat + nguoi_choi_ban_do,
        # rơi đồ nay dùng drop_rate trong vat_pham_dinh_nghia) -> dọn nếu còn sót từ DB cũ.
        await self._conn.execute("DROP TABLE IF EXISTS dieu_kien_ban_do")
        await self._conn.execute("DROP TABLE IF EXISTS vat_pham_roi")
        c=await self._conn.execute("PRAGMA table_info(nguoi_choi)"); cols={r['name'] for r in await c.fetchall()}
        if 'ban_do_hien_tai_id' not in cols:
            await self._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN ban_do_hien_tai_id INTEGER")
        await self._migrate_quai_v24()
        c=await self._conn.execute("PRAGMA table_info(ban_do)"); map_cols={r['name'] for r in await c.fetchall()}
        if 'loai_map' not in map_cols:
            await self._conn.execute("ALTER TABLE ban_do ADD COLUMN loai_map INTEGER NOT NULL DEFAULT 1")
        worlds=[(1,'Khởi Nguyên Giới',1,4),(2,'Thông Huyền Đại Lục',3,8),(3,'Hằng La Tinh Vực',6,12),(4,'Tinh Giới',10,15)]
        for wid,name,lo,hi in worlds:
            await self._conn.execute("INSERT OR IGNORE INTO the_gioi(id,ten,mo_ta,thu_tu,canh_gioi_thap_nhat,canh_gioi_cao_nhat) VALUES(?,?,?,?,?,?)",(wid,name,f'Thế giới {name}',wid,lo,hi))
        data={
          1:{None:['Lăng Tiêu Các','Hắc Phong Sơn','Cửu Âm Sơn Cốc','Truyền Thừa Động Thiên','Huyết Chiến Bang','Phong Vũ Lâu','Dị Địa','Dược Vương Cốc','Trung Đô','Chiến Thành','Thương Vân Tà Địa','Chiến Trường Cuối Cùng']},
          2:{'Nhân Lĩnh':['Đầm Lầy','Thiên Tiêu Tông','Phù Vân Thành','Thủy Thần Điện','Thiểm Điện Thành','Toái Tinh Thành','Băng Tông','Cửu Thiên Thánh Địa'],'Yêu Vực':['Vạn Thú Sơn Mạch','Vạn Thú Hải Lâm','Cổ Thụ Khu','Hóa Hình Trì','Yêu Tộc Bộ Lạc','Tam Đại Tôn Lãnh Địa'],'Ma Cương':['Ma Khí Hoang Nguyên','Ma Thú Lĩnh','Ma Thành','Ma Đô','Tứ Đại Ma Tướng','Ma Tôn Điện'],'Cổ Ma Tiểu Huyền Giới':['Cổ Ma Thôn','Cổ Ma Thành','Ma Thần Di Tích','Ma Thần Bí Điện'],'Trung Lập Khu':['Tam Tộc Biên Giới','Đăng Thiên Nhai'],'Endgame':['Cốt Tộc Di Tích','Bạch Cốt Hoang Nguyên','Cốt Mộ']},
          3:{'Loạn Tinh Uyên':['Tinh Không Ngoại Vi','Loạn Lưu Khu','Vẫn Thạch Đới','Hư Không Phong Bạo','Huyền Không Đại Lục'],'Thủy Nguyệt Tinh':['Tinh Cảng','Ngoại Thành','Thủy Nguyệt Thành','Hằng La Thương Hội','Luyện Đan Khu','Thương Hội Tổng Bộ'],'Vũ Bộc Tinh':['Hoang Nguyên','Sơn Cốc','Yêu Thú Sơn Mạch','Cổ Di Tích','Tinh Không Cảng'],'U Ám Tinh':['U Ám Thành','Long Huyệt Sơn','Lưu Viêm Sa Địa','Thi Địa','Đế Uyển Ngoại Vi','Đế Uyển','Lăng Tiêu Tông'],'Yêu Tinh Đế Thần':['Yêu Thú Sơn Mạch','Vạn Yêu Lâm','Hóa Hình Khu','Yêu Thành','Yêu Vương Điện','Đế Thần Cung'],'Tử Tinh':['Tử Tinh Thành','Tử Tinh Thương Khu','Tử Tinh Cấm Địa','Tử Tinh Mỏ','Tổng Bộ Tử Tinh'],'Kiếm Minh':['Kiếm Thành','Kiếm Cốc','Kiếm Trì','Kiếm Minh Tổng Đàn','Kiếm Chủ Điện'],'Tinh Không Bí Cảnh':['Tinh Hải','Cổ Tinh Mộ','Hư Không Hành Lang','Toái Tinh Khu','Cổ Đại Di Tích'],'Endgame Tinh Vực':['Tinh Chủ Chiến','Hư Vương Chiến Trường','Tinh Vực Biên Giới','Hư Không Thông Đạo']},
          4:{'Nam Vực':['Bích Vũ Tông','Phong Lâm Thành','Ngọc Thanh Sơn','Ngũ Sắc Bảo Tháp','Tứ Quý Chi Địa','Thanh Dương Thần Điện','Thiên Hà Cốc','Nam Vực Chiến Trường'],'Bắc Vực':['Băng Nguyên','Băng Tâm Cốc','Vấn Tình Tông','Hoang Thành','Lăng Tiêu Cung Ngoại Vi','Lăng Tiêu Cung','Bắc Vực Đại Chiến'],'Đông Vực':['Man Hoang Cổ Địa','Cổ Thụ Lâm','Yêu Vương Lãnh Địa','Thánh Linh Khu','Long Đảo Ngoại Vi','Long Đảo','Long Cốc','Linh Thú Đảo'],'Tây Vực':['Đại Sa Mạc','Ảnh Sát Điện Ngoại Vi','Ảnh Sát Điện','Hoang Cổ Chiến Trường','Lưỡng Giới Thông Đạo','Nhân Ma Chiến Tuyến'],'Ma Vực':['Ma Vực Biên Giới','Ma Khí Hoang Nguyên','Huyết Ma Đại Lục','Cốt Ma Đại Lục','Sa Ma Đại Lục','Ma Vương Lãnh Địa','Bán Thánh Chiến Trường','Ma Thánh Điện'],'Tinh Giới Đại Chiến':['Lưỡng Giới Chiến Trường','Nam Vực Phòng Tuyến','Bắc Vực Phòng Tuyến','Đông Vực Phòng Tuyến','Tây Vực Phòng Tuyến','Đại Đế Chiến Trường','Đại Ma Thần Chiến'],'Endgame Tinh Giới':['Hư Không Liệt Phùng','Thế Giới Bản Nguyên','Đại Đế Chiến Trường','Tinh Giới Chung Chiến']}
        }
        world_ranges={1:(1,4),2:(3,8),3:(6,12),4:(10,15)}
        for wid,groups in data.items():
            lo,hi=world_ranges[wid]; flat=sum(len(v) for v in groups.values()); pos=0; prev=None; region_order=0
            for region,maps in groups.items():
                region_id=None; region_order+=1
                if region is not None:
                    rlo=lo+round((hi-lo)*pos/max(1,flat-1)); rend=pos+len(maps)-1; rhi=lo+round((hi-lo)*rend/max(1,flat-1))
                    await self._conn.execute("INSERT OR IGNORE INTO khu_vuc(the_gioi_id,ten,mo_ta,thu_tu,canh_gioi_thap_nhat,canh_gioi_cao_nhat) VALUES(?,?,?,?,?,?)",(wid,region,f'Khu vực {region}',region_order,rlo,rhi))
                    c=await self._conn.execute("SELECT id FROM khu_vuc WHERE the_gioi_id=? AND ten=?",(wid,region)); region_id=(await c.fetchone())['id']
                for order,name in enumerate(maps,1):
                    mrealm=lo+round((hi-lo)*pos/max(1,flat-1)); maxrealm=min(15,mrealm+1)
                    await self._conn.execute("INSERT OR IGNORE INTO ban_do(the_gioi_id,khu_vuc_id,ten,mo_ta,thu_tu,canh_gioi_thap_nhat,canh_gioi_cao_nhat,ban_do_truoc_id) VALUES(?,?,?,?,?,?,?,?)",(wid,region_id,name,f'Bản đồ lịch luyện {name}',order,mrealm,maxrealm,prev))
                    c=await self._conn.execute("SELECT id FROM ban_do WHERE the_gioi_id=? AND ten=? AND ((khu_vuc_id=? ) OR (khu_vuc_id IS NULL AND ? IS NULL))",(wid,name,region_id,region_id)); row=await c.fetchone(); prev=row['id']; pos+=1
        # Phân loại map mặc định chỉ MỘT LẦN. Sau đó giá trị loai_map do DB quyết định, source không ghi đè.
        c=await self._conn.execute("SELECT value FROM cau_hinh WHERE key='da_phan_loai_map_v1'"); classified=await c.fetchone()
        if not classified:
            safe_tokens=('Lăng Tiêu Các','Thành','Tông','Cung','Điện','Thương Hội','Tổng Bộ','Tổng Đàn','Tinh Cảng','Cảng','Bộ Lạc')
            c=await self._conn.execute("SELECT id,ten FROM ban_do")
            for _m in await c.fetchall():
                loai=0 if any(tok in _m['ten'] for tok in safe_tokens) else 1
                await self._conn.execute("UPDATE ban_do SET loai_map=? WHERE id=?",(loai,_m['id']))
            await self._conn.execute("INSERT OR REPLACE INTO cau_hinh(key,value) VALUES('da_phan_loai_map_v1','1')")
        # Quái mẫu theo 15 cảnh giới; có thể sửa/thêm hoàn toàn từ DB.
        for realm in range(1,16):
            base=100*(2**(realm-1)); atk=max(8,int(base**0.55)); de=max(3,int(atk*.45)); reward=max(5,int(base*.08))
            for kind,suffix,mul,qtype in [(0,'Yêu Thú',1.0,0),(3,'Thủ Lĩnh',2.2,2)]:
                name=f'{suffix} Cảnh Giới {realm}'
                item_roi=json.dumps([[900001,max(1,realm*3*int(mul))]],ensure_ascii=False,separators=(',',':'))
                await self._conn.execute("INSERT OR IGNORE INTO quai(ten,mo_ta,loai,cap,canh_gioi,tang,hp,atk,def,toc_do,exp,type,item_roi,ky_nang) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(name,'Quái lịch luyện có thể chỉnh trong DB.',kind,realm,realm,1,int(base*mul),int(atk*mul),int(de*mul),8+realm,reward*int(mul),qtype,item_roi,'[]'))
        c=await self._conn.execute("SELECT id,canh_gioi_thap_nhat,canh_gioi_cao_nhat,loai_map FROM ban_do"); maps=await c.fetchall()
        for m in maps:
            if int(m['loai_map']) != 1:
                await self._conn.execute("DELETE FROM quai_ban_do WHERE ban_do_id=?",(m['id'],))
                continue
            realm=int(m['canh_gioi_thap_nhat']);
            for suffix,order,qtype in [('Yêu Thú',1,0),('Thủ Lĩnh',2,2)]:
                c2=await self._conn.execute("SELECT id FROM quai WHERE ten=?",(f'{suffix} Cảnh Giới {realm}',)); q=await c2.fetchone()
                if q: await self._conn.execute("INSERT OR IGNORE INTO quai_ban_do(ban_do_id,quai_id,thu_tu,la_boss) VALUES(?,?,?,?)",(m['id'],q['id'],order,1 if qtype==2 else 0))
        # Bỏ Thế Giới lớn Ma Vực cũ nếu từng được tạo; khu vực Ma Vực thuộc Tinh Giới không bị ảnh hưởng.
        await self._conn.execute("DELETE FROM the_gioi WHERE ten='Ma Vực' AND id<>4")
        # Player chưa có vị trí bắt đầu tại Lăng Tiêu Các.
        c=await self._conn.execute("SELECT id FROM ban_do WHERE the_gioi_id=1 AND ten='Lăng Tiêu Các' LIMIT 1"); first=await c.fetchone()
        if first:
            await self._conn.execute("UPDATE nguoi_choi SET ban_do_hien_tai_id=? WHERE ban_do_hien_tai_id IS NULL",(first['id'],))
        await self._conn.commit()

    async def get_lich_luyen(self,user_id:int):
        p=await self.get_player(user_id); realm=int(p['cultivation_realm_id'] or 1); current=p['ban_do_hien_tai_id']
        c=await self._conn.execute("SELECT * FROM the_gioi WHERE trang_thai=1 ORDER BY thu_tu,id"); worlds=[dict(r) for r in await c.fetchall()]
        for w in worlds:
            c=await self._conn.execute("SELECT * FROM khu_vuc WHERE the_gioi_id=? AND trang_thai=1 ORDER BY thu_tu,id",(w['id'],)); w['khu_vuc']=[dict(r) for r in await c.fetchall()]
            c=await self._conn.execute("SELECT * FROM ban_do WHERE the_gioi_id=? AND khu_vuc_id IS NULL AND trang_thai=1 ORDER BY thu_tu,id",(w['id'],)); w['ban_do']=[dict(r) for r in await c.fetchall()]
            for kv in w['khu_vuc']:
                c=await self._conn.execute("SELECT * FROM ban_do WHERE khu_vuc_id=? AND trang_thai=1 ORDER BY thu_tu,id",(kv['id'],)); kv['ban_do']=[dict(r) for r in await c.fetchall()]
            for m in w['ban_do']+sum((kv['ban_do'] for kv in w['khu_vuc']),[]):
                lo=int(m['canh_gioi_thap_nhat']); hi=m['canh_gioi_cao_nhat']; hi=int(hi) if hi is not None else None
                m['du_canh_gioi']=realm>=lo and (hi is None or realm<=hi); m['dang_o_day']=int(current or 0)==int(m['id'])
        return {'the_gioi':worlds,'canh_gioi_hien_tai':realm,'ban_do_hien_tai_id':current}

    async def get_ban_do(self,ban_do_id:int):
        c=await self._conn.execute("SELECT b.*,t.ten the_gioi_ten,k.ten khu_vuc_ten FROM ban_do b JOIN the_gioi t ON t.id=b.the_gioi_id LEFT JOIN khu_vuc k ON k.id=b.khu_vuc_id WHERE b.id=? AND b.trang_thai=1",(ban_do_id,)); return await c.fetchone()

    async def get_quai_ban_do(self,ban_do_id:int):
        c=await self._conn.execute("SELECT q.*,tq.ten_type AS type_ten,qb.thu_tu,qb.ti_le_xuat_hien,qb.la_boss AS boss_map FROM quai_ban_do qb JOIN quai q ON q.id=qb.quai_id LEFT JOIN type_quai tq ON tq.id_type=q.type WHERE qb.ban_do_id=? AND qb.trang_thai=1 AND q.trang_thai=1 ORDER BY qb.thu_tu,q.id",(ban_do_id,)); return await c.fetchall()

    async def di_chuyen_ban_do(self,user_id:int,ban_do_id:int):
        p=await self.get_player(user_id); m=await self.get_ban_do(ban_do_id)
        if not m: return False,'Bản đồ không tồn tại hoặc đang đóng.'
        realm=int(p['cultivation_realm_id'] or 1); lo=int(m['canh_gioi_thap_nhat']); hi=m['canh_gioi_cao_nhat']; hi=int(hi) if hi is not None else None
        if realm<lo: return False,f'Cần ít nhất cảnh giới {lo} để vào bản đồ này.'
        if hi is not None and realm>hi: return False,f'Bản đồ chỉ dành cho cảnh giới {lo} đến {hi}.'
        old_name='Không xác định'
        if p['ban_do_hien_tai_id']:
            old=await self.get_ban_do(int(p['ban_do_hien_tai_id']))
            if old: old_name=old['ten']
        await self._conn.execute("UPDATE nguoi_choi SET ban_do_hien_tai_id=? WHERE user_id=?",(ban_do_id,user_id))
        await self._conn.commit(); return True,f'Đã đi từ {old_name} tới {m["ten"]}.'


    async def kiem_tra_vi_tri_dot_pha(self,user_id:int,target_realm_order:int):
        """Chỉ cho phép phá cảnh nếu cảnh giới ĐÍCH còn phù hợp với map hiện tại.

        Kiểm tra ở DB layer để mọi luồng Đột Phá/Độ Kiếp đều dùng cùng một luật và
        không thể bỏ qua bằng cách gọi API trực tiếp.
        """
        p=await self.get_player(int(user_id))
        if not p or not p['ban_do_hien_tai_id']:
            return False,'Chưa xác định vị trí hiện tại. Hãy di chuyển tới khu vực phù hợp trước khi phá cảnh.',None
        m=await self.get_ban_do(int(p['ban_do_hien_tai_id']))
        if not m:
            return False,'Vị trí hiện tại không còn tồn tại. Hãy di chuyển tới khu vực phù hợp trước khi phá cảnh.',None
        target=max(1,int(target_realm_order or 1))
        lo=max(1,int(m['canh_gioi_thap_nhat'] or 1))
        hi=int(m['canh_gioi_cao_nhat']) if m['canh_gioi_cao_nhat'] is not None else None
        if target < lo or (hi is not None and target > hi):
            gioi_han=f'Cảnh giới {lo}+' if hi is None else (f'Cảnh giới {lo}' if lo==hi else f'Cảnh giới {lo} → {hi}')
            nr=await self.def_fetchone('SELECT name FROM cultivation_realm WHERE realm_order=?',(target,))
            dich=str(nr['name']) if nr else f'Cảnh giới {target}'
            return False,f'Không thể phá cảnh tại {m["ten"]}. Khu vực này chỉ phù hợp {gioi_han}; cảnh giới đích là {dich}. Hãy di chuyển tới khu vực có giới hạn cảnh giới phù hợp.',dict(m)
        return True,'',dict(m)

    async def get_loai_map_hien_tai(self,user_id:int):
        p=await self.get_player(user_id)
        if not p or not p['ban_do_hien_tai_id']: return None
        m=await self.get_ban_do(int(p['ban_do_hien_tai_id']))
        return int(m['loai_map']) if m else None

    async def hoi_day_hp_noi_nang_sau_tang_chi_so(self,user_id:int):
        p=await self.get_player(user_id)
        if not p:return
        hp_max,noi_nang_max=await self._vital_limits(p)
        await self._conn.execute("UPDATE nguoi_choi SET hp=?,noi_nang=? WHERE user_id=?",(hp_max,noi_nang_max,user_id))
        await self._conn.commit()

    async def get_cultivation_position_bonuses(self, realm_id:int, stage_no:int) -> dict:
        """Tổng bonus đã đạt theo vị trí tu luyện hiện tại.
        HP/Nội năng/ATK/DEF/SPD đều là điểm cộng thẳng vào chỉ số gốc (không nhân).
        Đọc trực tiếp cultivation_realm để chỉnh DB có hiệu lực ngay với mọi người chơi.
        """
        current = await self.get_cultivation_realm(int(realm_id))
        if not current:
            return {'hp':0.0,'noi_nang':0.0,'atk':0.0,'def':0.0,'spd':0}
        current_order=int(current['realm_order']); stage_no=max(1,int(stage_no or 1))
        total={'hp':0.0,'noi_nang':0.0,'atk':0.0,'def':0.0,'spd':0}
        rows=await self.def_fetchall('SELECT * FROM cultivation_realm WHERE realm_order<=? ORDER BY realm_order',(current_order,))
        for r in rows:
            ro=int(r['realm_order'])
            if ro < current_order:
                minor=max(0,int(r['max_stage'])-1)
                total['hp'] += minor*float(r['tieu_hp_bonus'] or 0) + float(r['dai_hp_bonus'] or 0)
                total['noi_nang'] += minor*float(r['tieu_noi_nang_bonus'] or 0) + float(r['dai_noi_nang_bonus'] or 0)
                total['atk'] += minor*float(r['tieu_atk_bonus'] or 0) + float(r['dai_atk_bonus'] or 0)
                total['def'] += minor*float(r['tieu_def_bonus'] or 0) + float(r['dai_def_bonus'] or 0)
                total['spd'] += minor*int(r['tieu_spd_bonus'] or 0) + int(r['dai_spd_bonus'] or 0)
            else:
                minor=max(0,min(stage_no,int(r['max_stage']))-1)
                total['hp'] += minor*float(r['tieu_hp_bonus'] or 0)
                total['noi_nang'] += minor*float(r['tieu_noi_nang_bonus'] or 0)
                total['atk'] += minor*float(r['tieu_atk_bonus'] or 0)
                total['def'] += minor*float(r['tieu_def_bonus'] or 0)
                total['spd'] += minor*int(r['tieu_spd_bonus'] or 0)
        return total

    async def get_cultivation_realm(self, realm_id:int):
        return await self.def_fetchone('SELECT * FROM cultivation_realm WHERE id=?',(realm_id,))


