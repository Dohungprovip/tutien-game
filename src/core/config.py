import os

# Trần chỉ số hiệu lực toàn game: 2 tỉ cho mọi chỉ số.
# Tu vi thuần Đại Đế (tầng 1, chưa buff/trang bị) vẫn đúng 1.000.000/100.000/70.000/50.000
# (xem progression_balance_service.TARGET_*); phần vượt lên đến trần là từ trang bị/buff/Thiên Phú/đan dược.
MAX_STAT = 2_000_000_000
MAX_HP = MAX_STAT
MAX_ATK = MAX_STAT
MAX_DEF = MAX_STAT
MAX_NOI_NANG = MAX_STAT

"""
Cấu hình toàn bộ hệ thống cảnh giới, tu vi, và các hằng số gameplay.
Chỉnh sửa file này để cân bằng (balance) game mà không cần đụng vào logic.
"""


# ============================================================
# ĐÁNH QUÁI — quái vật sinh theo công thức tăng dần theo idx cảnh giới
# yêu cầu, phủ toàn bộ 41 mốc cảnh giới mới.
# ============================================================
DANHQUAI_COOLDOWN_GIAY = 600   # 10 phút / lần


PHA_CANH_DAN_BONUS_TOI_DA = 0.25


# ============================================================
# DANH HIỆU / THÀNH TỰU — tự động đạt được, không cần claim
# ============================================================
THANH_TUU = [
    {"id": "tuluyen_10", "ten": "Sơ Nhập Đạo", "loai": "tong_tuluyen", "muc_tieu": 10},
    {"id": "tuluyen_100", "ten": "Kiên Trì Tu Luyện", "loai": "tong_tuluyen", "muc_tieu": 100},
    {"id": "tuluyen_500", "ten": "Đạo Tâm Kiên Định", "loai": "tong_tuluyen", "muc_tieu": 500},
    {"id": "danhquai_10", "ten": "Tân Thủ Diệt Yêu", "loai": "tong_danhquai_thang", "muc_tieu": 10},
    {"id": "danhquai_50", "ten": "Diệt Yêu Cao Thủ", "loai": "tong_danhquai_thang", "muc_tieu": 50},
    {"id": "danhquai_200", "ten": "Yêu Ma Tận Diệt", "loai": "tong_danhquai_thang", "muc_tieu": 200},
    {"id": "chinhtuyen_10", "ten": "Đệ Tử Có Danh", "loai": "chinhtuyen_hoan_thanh", "muc_tieu": 10},
    {"id": "chinhtuyen_40", "ten": "Phi Thăng Thượng Giới", "loai": "chinhtuyen_hoan_thanh", "muc_tieu": 40},
]


# ============================================================
# BXH THEO TUẦN
# ============================================================
# (không cần hằng số riêng — reset lazy theo tuần ISO, xem database.py)


# ============================================================
# ADMIN
# ============================================================
# Điền Telegram user_id (số, không phải username) của chủ bot vào đây.
# Lấy user_id bằng cách nhắn @userinfobot trên Telegram.
# Ví dụ: ADMIN_USER_IDS = [123456789]
ADMIN_USER_IDS: list[int] = []


# (slot_key, tên slot hiển thị)
_SLOT_LIST = [
    ("vu_khi", "Vũ Khí"),
    ("dau_khoi", "Đầu Khôi"),
    ("giap", "Giáp"),
    ("ho_uyen", "Hộ Uyển"),
    ("hai", "Hài"),
    ("phap_bao", "Pháp Bảo"),
]

# 6 mốc cảnh giới mở khóa, trùng đúng idx Sơ Kỳ của các đại cảnh giới quan trọng
_TIER_LIST = [
    (0, "Phàm Phẩm", "Phàm", 0),                 # Phàm Nhân
    (1, "Linh Phẩm Hạ Giai", "Linh", 5),          # Trúc Cơ Sơ Kỳ
    (2, "Linh Phẩm Thượng Giai", "Linh", 13),     # Nguyên Anh Sơ Kỳ
    (3, "Tiên Phẩm Hạ Giai", "Tiên", 21),         # Luyện Hư Sơ Kỳ
    (4, "Tiên Phẩm Thượng Giai", "Tiên", 29),     # Đại Thừa Sơ Kỳ
    (5, "Thần Phẩm", "Thần", 37),                 # Tiên Nhân Sơ Kỳ
]

# Tên gốc theo slot, 1 tên / mốc (6 tên mỗi slot, khớp thứ tự _TIER_LIST)
_TEN_GOC_THEO_SLOT = {
    "vu_khi": ["Sinh Thiết Kiếm", "Linh Kiếm", "Huyền Thiết Trọng Kiếm",
               "Tiên Kiếm Phá Vân", "Trảm Tiên Kiếm", "Long Vân Kiếm"],
    "dau_khoi": ["Thô Bố Mạo", "Ngưng Linh Quan", "Tử Kim Quan",
                 "Tiên Linh Mạo", "Cửu Thiên Quan", "Thượng Cổ Thần Quan"],
    "giap": ["Ma Bố Y", "Linh Giáp", "Huyền Vũ Giáp",
             "Tiên Giáp Hộ Thể", "Hộ Thiên Kim Giáp", "Cửu Long Giáp"],
    "ho_uyen": ["Da Thú Hộ Oản", "Phá Phong Hộ Oản", "Lôi Văn Hộ Oản",
                "Vân Long Hộ Oản", "Phệ Thần Hộ Oản", "Hỗn Độn Hộ Oản"],
    "hai": ["Thảo Biên Hài", "Phi Vân Hài", "Trục Nhật Hài",
            "Đạp Vân Ủng", "Càn Khôn Bộ Hài", "Độ Kiếp Vân Hài"],
    "phap_bao": ["Đồng Linh Phù", "Ngưng Thần Giới Chỉ", "Nguyên Anh Bảo Kính",
                 "Thái Ất Linh Phù", "Phù Thần Bí Ấn", "Hồng Mông Tử Khí Bình"],
}

# "Ngân sách" chỉ số gốc mỗi slot ở mốc 0, nhân theo _TANG_TRUONG_MOI_MOC mỗi mốc tiếp theo
_NGAN_SACH_GOC_THEO_SLOT = {
    "vu_khi": 10, "dau_khoi": 8, "giap": 14, "ho_uyen": 8, "hai": 10, "phap_bao": 16,
}
_TANG_TRUONG_MOI_MOC = 2.15

# 3 biến thể build: tỷ lệ (atk, def, hp) chia từ "ngân sách" — luôn cộng lại = 1.0
# Cương = thiên công kích, Kiên = thiên phòng ngự, Hòa = quân bình
_BIEN_THE_THEO_SLOT = {
    "vu_khi":   {"Cương": (0.90, 0.05, 0.05), "Kiên": (0.10, 0.50, 0.40), "Hòa": (0.45, 0.25, 0.30)},
    "dau_khoi": {"Cương": (0.45, 0.30, 0.25), "Kiên": (0.05, 0.55, 0.40), "Hòa": (0.20, 0.40, 0.40)},
    "giap":     {"Cương": (0.40, 0.30, 0.30), "Kiên": (0.05, 0.55, 0.40), "Hòa": (0.15, 0.40, 0.45)},
    "ho_uyen":  {"Cương": (0.70, 0.15, 0.15), "Kiên": (0.10, 0.55, 0.35), "Hòa": (0.35, 0.30, 0.35)},
    "hai":      {"Cương": (0.40, 0.30, 0.30), "Kiên": (0.05, 0.45, 0.50), "Hòa": (0.15, 0.35, 0.50)},
    "phap_bao": {"Cương": (0.60, 0.20, 0.20), "Kiên": (0.10, 0.45, 0.45), "Hòa": (0.35, 0.30, 0.35)},
}
_ATK_SCALE = 0.35
_DEF_SCALE = 0.35
_HP_SCALE = 1.4


def _sinh_trang_bi() -> list[dict]:
    danh_sach = []
    for slot_key, slot_ten in _SLOT_LIST:
        ten_goc_list = _TEN_GOC_THEO_SLOT[slot_key]
        ngan_sach_goc = _NGAN_SACH_GOC_THEO_SLOT[slot_key]

        for tier_idx, tier_ten, do_hiem, canh_gioi_yeu_cau in _TIER_LIST:
            ngan_sach = ngan_sach_goc * (_TANG_TRUONG_MOI_MOC ** tier_idx)
            ten_goc = ten_goc_list[tier_idx]

            for bien_the_ten, (ty_le_atk, ty_le_def, ty_le_hp) in _BIEN_THE_THEO_SLOT[slot_key].items():
                atk_bonus = round(ngan_sach * ty_le_atk * _ATK_SCALE)
                def_bonus = round(ngan_sach * ty_le_def * _DEF_SCALE)
                hp_bonus = round(ngan_sach * ty_le_hp * _HP_SCALE)

                bien_the_key = {"Cương": "cuong", "Kiên": "kien", "Hòa": "hoa"}[bien_the_ten]
                key = f"{slot_key}_{tier_idx}_{bien_the_key}"

                danh_sach.append(
                    {
                        "key": key,
                        "ten": f"{ten_goc} · {bien_the_ten}",
                        "loai": slot_key,
                        "bien_the": bien_the_ten,
                        "do_hiem": do_hiem,
                        "tier": tier_idx,
                        "atk_bonus": atk_bonus,
                        "def_bonus": def_bonus,
                        "hp_bonus": hp_bonus,
                        "trong_so": round(100 * (1.5 ** tier_idx)),
                        "canh_gioi_yeu_cau": canh_gioi_yeu_cau,
                        "gia_ban": round(ngan_sach * 2.5),
                    }
                )
    return danh_sach


TRANG_BI = _sinh_trang_bi()


SHOP_GIA_HE_SO = 3.0   # giá mua = gia_ban gốc (giá bán lại) × hệ số này

HOI_MAU_DAN_GIA = 40


KY_NANG = {
    # Công Đạo — sát thương, xuyên giáp, dồn lực
    "cuong_bao": {"ten": "Cuồng Bạo", "dao": "cong", "hieu_ung": "atk_percent",
                  "gia_tri_moi_cap": 0.04, "mo_ta": "+{v} Chiến lực hiệu dụng"},
    "bao_kich": {"ten": "Bạo Kích", "dao": "cong", "hieu_ung": "crit_ty_le",
                 "gia_tri_moi_cap": 0.05, "mo_ta": "+{v} tỷ lệ chí mạng (x2 sát thương)"},
    "pha_giap": {"ten": "Phá Giáp", "dao": "cong", "hieu_ung": "phagap_ty_le",
                 "gia_tri_moi_cap": 0.05, "mo_ta": "Bỏ qua +{v} Phòng ngự của địch"},
    "tuyet_the": {"ten": "Tuyệt Thế Nhất Kích", "dao": "cong", "hieu_ung": "tuyetthe_ty_le",
                  "gia_tri_moi_cap": 0.06, "mo_ta": "+{v} sát thương khi Khí huyết bản thân dưới 30%"},

    # Thể Đạo — trâu bò, sinh tồn, phản đòn
    "thiet_cot": {"ten": "Thiết Cốt", "dao": "the", "hieu_ung": "hp_percent",
                  "gia_tri_moi_cap": 0.04, "mo_ta": "+{v} Khí huyết tối đa"},
    "ho_the": {"ten": "Hộ Thể", "dao": "the", "hieu_ung": "def_percent",
               "gia_tri_moi_cap": 0.04, "mo_ta": "+{v} Phòng ngự hiệu dụng"},
    "nghich_lan": {"ten": "Nghịch Lân", "dao": "the", "hieu_ung": "nghichlan_ty_le",
                   "gia_tri_moi_cap": 0.04, "mo_ta": "Phản {v} sát thương nhận lại cho địch"},
    "tu_phuc": {"ten": "Tự Phục", "dao": "the", "hieu_ung": "tuphuc_ty_le",
                "gia_tri_moi_cap": 0.03, "mo_ta": "Hồi thêm {v} Khí huyết tối đa sau mỗi trận thắng"},

    # Tốc Đạo — nhanh, né, hút máu, hồi chiêu
    "lien_kich": {"ten": "Liên Kích", "dao": "toc", "hieu_ung": "lienkich_ty_le",
                  "gia_tri_moi_cap": 0.04, "mo_ta": "+{v} cơ hội đánh thêm 1 đòn mỗi hiệp"},
    "ne_tranh": {"ten": "Né Tránh", "dao": "toc", "hieu_ung": "netranh_ty_le",
                 "gia_tri_moi_cap": 0.04, "mo_ta": "+{v} cơ hội né hoàn toàn đòn địch"},
    "hap_huyet": {"ten": "Hấp Huyết", "dao": "toc", "hieu_ung": "haphuyet_ty_le",
                  "gia_tri_moi_cap": 0.04, "mo_ta": "Hút {v} sát thương gây ra thành Khí huyết hồi phục"},
    "giam_hoi": {"ten": "Giảm Hồi", "dao": "toc", "hieu_ung": "giamhoi_ty_le",
                 "gia_tri_moi_cap": 0.03, "mo_ta": "Giảm {v} thời gian hồi chiêu đánh quái sau khi thắng"},
}


# Dữ liệu runtime (DB, sao lưu, nhật ký). Trên VPS nên đặt TU_TIEN_DATA_DIR ra NGOÀI thư mục code, vd ../tsq_data,
# để thay thư mục code khi cập nhật không ghi đè dữ liệu người chơi. Xem src/core/paths.py.
DATA_DIR = os.getenv("TU_TIEN_DATA_DIR", "").strip()
# Chỉ định thẳng file DB (ưu tiên hơn DATA_DIR). Rỗng = <DATA_DIR>/tutien.db, hoặc tutien.db cạnh code.
DATABASE_PATH = os.getenv("TU_TIEN_DATABASE_PATH", "").strip()

# ============================================================
# BÍ CẢNH — dungeon nhiều tầng, chơi liên tục không cooldown giữa các tầng,
# giới hạn số lượt/ngày. Quái mỗi tầng mạnh dần trên nền chỉ số quái ở đúng
# cảnh giới người chơi. Rơi đồ HIẾM (không rơi Phàm Phẩm) + linh thạch tăng theo tầng.
#
# Cân bằng thưởng/độ khó (v22): hệ số thưởng tu vi/linh thạch đi theo CÙNG một
# đường cong tăng nhẹ như độ khó quái (không còn tăng cấp số nhân 1.30x/tầng),
# để người mạnh vẫn có động lực đi sâu nhưng không bỏ xa người yếu quá mức.
# ============================================================
BICANH_SO_TANG_TOI_DA = 10
BICANH_LUOT_MOI_NGAY = 2
BICANH_LINHTHACH_GOC_MOI_TANG = 50
BICANH_LINHTHACH_HE_SO_TANG = 1.16     # đồng bộ với độ khó quái (1.15-1.18x/tầng thay vì 1.30x)
BICANH_TU_VI_GOC_MOI_TANG = 80
BICANH_TU_VI_HE_SO_TANG = 1.16         # đồng bộ với độ khó quái (1.15-1.18x/tầng thay vì 1.30x)
BICANH_THUONG_HOAN_THANH_TU_VI = 1500    # thưởng thêm nếu vượt hết tầng cuối
BICANH_THUONG_HOAN_THANH_LINHTHACH = 800

# ---------- "Ai cũng chơi được": buff cân bằng cho người thiếu trang bị ----------
# So sánh điểm trang bị của người chơi với điểm trang bị trung bình server.
# Nếu thấp hơn ngưỡng, tự cộng thêm % ATK/HP CHỈ TRONG BÍ CẢNH (không ảnh hưởng
# chỉ số bên ngoài) để Bí Cảnh vẫn là sân chơi công bằng, tách biệt với cày trang bị.
BICANH_CANBANG_NGUONG_TY_LE = 0.85          # điểm trang bị < 85% trung bình server mới được bù
BICANH_CANBANG_ATK_PERCENT_TOI_DA = 25.0    # bù tối đa +25% ATK trong Bí Cảnh
BICANH_CANBANG_HP_PERCENT_TOI_DA = 20.0     # bù tối đa +20% HP tối đa trong Bí Cảnh
BICANH_CANBANG_CACHE_GIAY = 600             # cache điểm trang bị trung bình server 10 phút

# ---------- Buff mỗi tầng chẵn: 3 lựa chọn ngẫu nhiên (1 công / 1 thủ / 1 đặc biệt) ----------
BICANH_BUFF_MOI_TANG_CHAN = 1      # V39: mỗi tầng được chọn một Truyền Thừa
BICANH_BUFF_SO_LUA_CHON = 4
BICANH_STAT_CAP_MULTIPLIER = 1.60  # Buff Bí Cảnh có thể vượt trần thường tối đa 60% chỉ trong Bí Cảnh

BICANH_SO_QUAI_MOI_TANG = 10
CUONG_HOA_MAX_CAP = 15

# ---------- Bảo mật / session / reverse proxy ----------
def _env_int(name: str, default: int, minimum: int = 0) -> int:
    try:
        return max(minimum, int(os.getenv(name, str(default)).strip()))
    except (TypeError, ValueError):
        return max(minimum, int(default))


# Secret không còn hard-code trong source. Nếu chưa cấu hình, API Admin tương ứng bị vô hiệu.
# Xem .env.example / docs/changelog/README_V72_3_CORE_HARDENING.md để cấu hình trên VPS.
GIFTCODE_ADMIN_TOKEN = os.getenv("GIFTCODE_ADMIN_TOKEN", "").strip()

# V108: link Google Sheet tra cứu dữ liệu game (cảnh giới, Thể Chất, Linh Đan, Vũ Khí, Linh Căn).
# Đặt biến môi trường TRA_CUU_URL để đổi link mà không sửa code; đặt rỗng (TRA_CUU_URL=) thì nút Tra cứu bị ẩn.
TRA_CUU_URL = os.getenv("TRA_CUU_URL", "https://docs.google.com/spreadsheets/d/1QmbsG0H2xidrjXHd4VZuwjdevDshL25lDubiyg345Bg/edit").strip()

# Phiên game dùng sliding TTL: mỗi request hợp lệ gia hạn expires_at.
SESSION_TTL_SECONDS = _env_int("SESSION_TTL_SECONDS", 7 * 24 * 3600, 300)
ADMIN_SESSION_TTL_SECONDS = _env_int("ADMIN_SESSION_TTL_SECONDS", 8 * 3600, 300)
SESSION_MAX_ENTRIES = _env_int("SESSION_MAX_ENTRIES", 100_000, 100)

# Chỉ bật khi VPS thực sự nằm sau reverse proxy/Cloudflare đáng tin cậy.
TRUST_PROXY_HEADERS = os.getenv("TRUST_PROXY_HEADERS", "0").strip().lower() in {"1", "true", "yes", "on"}
IP_BAN_CACHE_SECONDS = _env_int("IP_BAN_CACHE_SECONDS", 30, 1)

# Chống tạo tài khoản hàng loạt: số tài khoản tối đa một IP được tạo trong 1 giờ / 24 giờ.
# Một số IP dùng chung nhiều người (iCloud Private Relay, mạng trường học...) nên không đặt quá thấp.
REGISTER_PER_IP_HOUR = _env_int("REGISTER_PER_IP_HOUR", 3, 1)
REGISTER_PER_IP_DAY = _env_int("REGISTER_PER_IP_DAY", 8, 1)

# Sao lưu DB tự động (src/core/db_backup.py): chu kỳ, số ngày giữ, và thư mục chép thêm bản thứ hai (tùy chọn).
BACKUP_INTERVAL_HOURS = _env_int("TU_TIEN_BACKUP_INTERVAL_HOURS", 24, 1)
BACKUP_KEEP_DAYS = _env_int("TU_TIEN_BACKUP_KEEP_DAYS", 14, 1)
BACKUP_MIRROR_DIR = os.getenv("TU_TIEN_BACKUP_MIRROR_DIR", "").strip()
