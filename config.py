"""
Cấu hình toàn bộ hệ thống cảnh giới, tu vi, và các hằng số gameplay.
Chỉnh sửa file này để cân bằng (balance) game mà không cần đụng vào logic.
"""

# ============================================================
# CẢNH GIỚI — sinh tự động theo công thức, có tiểu cảnh giới
# (Sơ Kỳ / Trung Kỳ / Hậu Kỳ / Đỉnh Phong) như trong tiểu thuyết tu tiên.
# idx 0 luôn là Phàm Nhân. Mỗi đại cảnh giới sau đó chia làm 4 tiểu cảnh giới.
# ============================================================

# (tên đại cảnh giới, tu_vi_can của Đỉnh Phong — mốc để đột phá lên đại cảnh giới kế tiếp)
_DAI_CANH_GIOI = [
    ("Luyện Khí", 100),
    ("Trúc Cơ", 500),
    ("Kim Đan", 2000),
    ("Nguyên Anh", 8000),
    ("Hóa Thần", 30000),
    ("Luyện Hư", 100000),
    ("Hợp Thể", 350000),
    ("Đại Thừa", 1000000),
    ("Độ Kiếp", 3000000),
    ("Tiên Nhân", 10000000),
]
_TIEU_CANH_GIOI = ["Sơ Kỳ", "Trung Kỳ", "Hậu Kỳ", "Đỉnh Phong"]

# Cảnh giới được coi là "đột phá lớn" -> gửi thông báo riêng cho cả nhóm/topic
# (chỉ áp dụng cho mốc Đỉnh Phong của mỗi đại cảnh giới quan trọng)
CANH_GIOI_THONG_BAO_LON_TEN_DAI = {
    "Kim Đan", "Nguyên Anh", "Hóa Thần", "Luyện Hư",
    "Hợp Thể", "Đại Thừa", "Độ Kiếp", "Tiên Nhân",
}


def _sinh_canh_gioi() -> list[dict]:
    """
    Sinh danh sách cảnh giới đầy đủ (idx 0..40) từ _DAI_CANH_GIOI.
    Mỗi đại cảnh giới có 4 tiểu cảnh giới, tu_vi_can nội suy theo hàm mũ
    giữa mốc Đỉnh Phong của đại cảnh giới trước và đại cảnh giới hiện tại.
    ty_le_thanh_cong và hinh_phat giảm/tăng dần theo từng đại cảnh giới,
    có chênh lệch nhỏ giữa các tiểu cảnh giới trong cùng 1 đại cảnh giới.
    atk_bonus/def_bonus/hp_bonus: cộng dồn vào chỉ số chiến đấu hiệu dụng
    của người chơi khi đạt mốc này (dùng trong đánh quái / PK / boss).
    """
    danh_sach = [
        {
            "ten": "Phàm Nhân", "tu_vi_can": 0,
            "ty_le_thanh_cong": 1.00, "hinh_phat": 0.00,
            "atk_bonus": 0, "def_bonus": 0, "hp_bonus": 0,
        }
    ]

    tu_vi_moc_truoc = 0
    # Suy giảm theo hàm mũ mỗi đại cảnh giới — khớp mốc tham chiếu:
    # Luyện Khí→Trúc Cơ ~95%, Trúc Cơ→Kim Đan ~85%, Kim Đan→Nguyên Anh ~72%, Nguyên Anh→Hóa Thần ~58%
    ty_le_dai_idx0 = 0.95
    ty_le_he_so_suy_giam = 0.87
    hinh_phat_dai_idx0 = 0.05
    hinh_phat_he_so_tang = 1.16

    # Chỉ số ATK/DEF/HP cộng dồn — mỗi đại cảnh giới có 1 mốc NỀN tăng vọt theo cấp số nhân
    # so với đại cảnh giới trước (bước nhảy LỚN khi phá đại cảnh giới), 4 tiểu cảnh giới bên
    # trong chỉ cộng thêm % nhỏ trên nền đó (bước nhảy NHẸ). Kết quả: atk_bonus/def_bonus/
    # hp_bonus là giá trị CỘNG DỒN tuyệt đối tính từ Phàm Nhân — cộng thẳng vào chỉ số nhân
    # vật mỗi khi đột phá thành công.
    atk_dai0, atk_he_so, atk_tieu_ty_le = 8, 2.0, 0.10
    def_dai0, def_he_so, def_tieu_ty_le = 4, 1.9, 0.10
    hp_dai0, hp_he_so, hp_tieu_ty_le = 30, 2.1, 0.12

    for dai_idx, (ten_dai, tu_vi_dinh_phong) in enumerate(_DAI_CANH_GIOI):
        ty_le_dai = max(0.08, ty_le_dai_idx0 * (ty_le_he_so_suy_giam ** dai_idx))
        hinh_phat_dai = min(0.60, hinh_phat_dai_idx0 * (hinh_phat_he_so_tang ** dai_idx))

        atk_nen = atk_dai0 * (atk_he_so ** dai_idx)
        def_nen = def_dai0 * (def_he_so ** dai_idx)
        hp_nen = hp_dai0 * (hp_he_so ** dai_idx)

        for tieu_idx, ten_tieu in enumerate(_TIEU_CANH_GIOI):
            # Nội suy tu_vi_can theo hàm mũ, tiểu cảnh giới cuối (Đỉnh Phong)
            # luôn khớp đúng mốc tu_vi_dinh_phong gốc.
            ty_trong = ((tieu_idx + 1) / len(_TIEU_CANH_GIOI)) ** 1.3
            tu_vi_can = round(
                tu_vi_moc_truoc + (tu_vi_dinh_phong - tu_vi_moc_truoc) * ty_trong
            )

            atk_bonus = round(atk_nen * (1 + tieu_idx * atk_tieu_ty_le))
            def_bonus = round(def_nen * (1 + tieu_idx * def_tieu_ty_le))
            hp_bonus = round(hp_nen * (1 + tieu_idx * hp_tieu_ty_le))

            danh_sach.append(
                {
                    "ten": f"{ten_dai} {ten_tieu}",
                    "tu_vi_can": tu_vi_can,
                    "ty_le_thanh_cong": round(max(0.05, ty_le_dai - tieu_idx * 0.025), 3),
                    "hinh_phat": round(min(0.60, hinh_phat_dai + tieu_idx * 0.015), 3),
                    "atk_bonus": atk_bonus,
                    "def_bonus": def_bonus,
                    "hp_bonus": hp_bonus,
                }
            )

        tu_vi_moc_truoc = tu_vi_dinh_phong

    return danh_sach


CANH_GIOI = _sinh_canh_gioi()

# Tên đại cảnh giới lớn -> dùng để so khớp khi cần biết "vừa đột phá lớn"
CANH_GIOI_THONG_BAO_LON = {
    f"{ten} Đỉnh Phong" for ten in CANH_GIOI_THONG_BAO_LON_TEN_DAI
}

# Tu luyện
TULUYEN_COOLDOWN_GIAY = 600           # 10 phút / lần
TULUYEN_TUVI_MIN = 10
TULUYEN_TUVI_MAX = 50
TULUYEN_LINHTHACH_MIN = 5
TULUYEN_LINHTHACH_MAX = 20

# Tỷ lệ ngộ đạo (bonus hiếm khi tu luyện) - x3 tu vi nhận được
TY_LE_NGO_DAO = 0.05

# Tẩu hỏa nhập ma khi đột phá thất bại nặng (hiếm)
TY_LE_TAU_HOA = 0.03   # trong số các lần thất bại
TAU_HOA_MAT_HP_PHAN_TRAM = 0.30
TAU_HOA_DEBUFF_ATK_PHAN_TRAM = 0.30   # giảm 30% ATK hiệu dụng tạm thời
TAU_HOA_DEBUFF_GIAY = 21600            # debuff kéo dài 6 tiếng

# ============================================================
# ĐÁNH QUÁI — quái vật sinh theo công thức tăng dần theo idx cảnh giới
# yêu cầu, phủ toàn bộ 41 mốc cảnh giới mới.
# ============================================================
DANHQUAI_COOLDOWN_GIAY = 600   # 10 phút / lần
DANHQUAI_HP_MAT_KHI_THUA = 0.15  # % hp_max mất khi thua

# ---------- Hồi phục HP tự động (thụ động, luôn chạy nền) ----------
HOI_PHUC_HP_MOI_PHUT = 5

_TEN_QUAI = [
    "Dã Lang", "Hắc Hùng Yêu", "Yêu Hồ Tam Vĩ", "Thạch Cự Nhân",
    "Huyết Yêu Điểu", "Lôi Giác Ngưu", "Băng Yêu Tôn", "Xích Diễm Giao Long",
    "U Minh Cổ Ma", "Cửu U Âm Hồn", "Huyền Vũ Thú", "Kim Sí Đại Bàng",
    "Thiên Lang Vương", "Huyết Sắc Ma Hồ", "Cự Thạch Ma Thần",
    "Tuyệt Băng Tuyết Sư", "Viêm Diễm Xà Vương", "Hắc Ám Ma Long",
    "Thái Cổ Hung Thú", "Diệt Thế Ma Điểu", "Cửu Thiên Huyền Long",
]


def _sinh_quai_vat() -> list[dict]:
    """
    Sinh danh sách quái vật theo công thức tăng trưởng hàm mũ dựa trên
    canh_gioi_yeu_cau (idx trong CANH_GIOI). Mỗi quái cách nhau 2 idx,
    phủ đều từ Phàm Nhân đến gần Tiên Nhân.
    """
    danh_sach = []
    tong_so_moc = len(CANH_GIOI)
    for i, ten in enumerate(_TEN_QUAI):
        idx_yeu_cau = min(i * 2, tong_so_moc - 2)
        danh_sach.append(
            {
                "ten": ten,
                "canh_gioi_yeu_cau": idx_yeu_cau,
                "hp": round(40 * (1.28 ** idx_yeu_cau)),
                "atk": round(8 * (1.24 ** idx_yeu_cau)),
                "def": round(2 * (1.26 ** idx_yeu_cau)),
                "tu_vi_thuong": round(15 * (1.30 ** idx_yeu_cau)),
                "linh_thach_thuong": round(8 * (1.27 ** idx_yeu_cau)),
            }
        )
    return danh_sach


QUAI_VAT = _sinh_quai_vat()

# ---------- Nhiệm vụ hằng ngày ----------
# loai: "tuluyen" hoặc "danhquai" — khớp với cột đếm tương ứng trong nhiem_vu_ngay
NHIEM_VU_HANG_NGAY = [
    {
        "id": "tuluyen_3",
        "mo_ta": "Tu luyện 3 lần trong ngày",
        "loai": "tuluyen",
        "muc_tieu": 3,
        "thuong_tu_vi": 50,
        "thuong_linh_thach": 30,
    },
    {
        "id": "danhquai_3",
        "mo_ta": "Đánh thắng quái vật 3 lần trong ngày",
        "loai": "danhquai",
        "muc_tieu": 3,
        "thuong_tu_vi": 100,
        "thuong_linh_thach": 50,
    },
]

# ---------- Nhiệm vụ hằng tuần ----------
NHIEM_VU_HANG_TUAN = [
    {
        "id": "danhquai_tuan_20",
        "mo_ta": "Đánh thắng quái vật 20 lần trong tuần",
        "loai": "danhquai",
        "muc_tieu": 20,
        "thuong_tu_vi": 500,
        "thuong_linh_thach": 200,
    },
    {
        "id": "tuluyen_tuan_20",
        "mo_ta": "Tu luyện 20 lần trong tuần",
        "loai": "tuluyen",
        "muc_tieu": 20,
        "thuong_tu_vi": 400,
        "thuong_linh_thach": 250,
    },
]

# ---------- Tông môn ----------
TAO_TONG_MON_PHI = 200   # linh thạch để tạo tông môn mới
GOP_QUY_MUC_TIEU = 2000
GOP_QUY_BUFF_PHAN_TRAM = 0.10
GOP_QUY_BUFF_GIAY = 86400

# ---------- Thiên phú (linh căn) ----------
LINH_CAN = {
    "kim": {"ten": "Kim Linh Căn", "emoji": "⚔️", "mo_ta": "+12% ATK cơ bản", "atk_bonus": 0.12},
    "moc": {"ten": "Mộc Linh Căn", "emoji": "🌳", "mo_ta": "+15% HP tối đa", "hp_bonus": 0.15},
    "thuy": {"ten": "Thủy Linh Căn", "emoji": "💧", "mo_ta": "+15% tu vi khi tu luyện & đả tọa", "tuluyen_mult": 0.15},
    "hoa": {"ten": "Hỏa Linh Căn", "emoji": "🔥", "mo_ta": "+18% ATK cơ bản", "atk_bonus": 0.18},
    "tho": {"ten": "Thổ Linh Căn", "emoji": "⛰️", "mo_ta": "+10% HP tối đa, +12% DEF cơ bản", "hp_bonus": 0.10, "def_bonus": 0.12},
}

# ---------- Đả tọa (tu luyện thụ động khi offline) ----------
DAOTOA_TUVI_MOI_PHUT = 0.6
DAOTOA_LINHTHACH_MOI_PHUT = 0.15
DAOTOA_GIO_TOI_DA = 8

# ---------- Đan dược hỗ trợ đột phá ----------
PHA_CANH_DAN_GIA = 80
PHA_CANH_DAN_BONUS = 0.12
PHA_CANH_DAN_BONUS_TOI_DA = 0.30

# ============================================================
# NHIỆM VỤ CHÍNH TUYẾN — 40 nhiệm vụ theo cốt truyện, tuần tự.
# loai "diet": tiến độ tăng mỗi lần thắng /danhquai (đếm chung, không phân biệt loài).
# loai "boss": phải dùng /chinhtuyen để khiêu chiến boss riêng của nhiệm vụ.
# Phần thưởng sinh theo công thức tăng dần theo độ khó (idx nhiệm vụ).
# ============================================================
_NHIEM_VU_CHINH_TUYEN_THO = [
    # (mã, tên nhiệm vụ, mô tả, loại, số lượng, tên boss, tên quái diệt)
    ("NV01", "Rèn Luyện Thể Phách", "Diệt 5 Thỏ Sát Khí tại bờ suối.", "diet", 5, None, "Thỏ Sát Khí", None),
    ("NV02", "Bảo Vệ Dân Làng", "Diệt 10 Sói Hoang Sương Mù.", "diet", 10, None, "Sói Hoang Sương Mù", None),
    ("NV03", "Trừ Hại Cho Sư Môn", "Diệt 15 Heo Rừng Gai Sắt.", "diet", 15, None, "Heo Rừng Gai Sắt", None),
    ("NV04", "Dịch Bệnh Sơn Sát", "Tiêu diệt Boss Lang Vương Phong Huyết, trùm Phù Lạc Sơn.", "boss", None, "Lang Vương Phong Huyết", None, None),
    ("NV05", "Thu Thập Linh Thảo", "Diệt 20 Mộc Tinh Trút Thần.", "diet", 20, None, "Mộc Tinh Trút Thần", None),
    ("NV06", "Thanh Lọc Yêu Sào", "Diệt 25 Rắn Độc Hắc Ám.", "diet", 25, None, "Rắn Độc Hắc Ám", None),
    ("NV07", "Khảo Hạch Nhập Môn", "Đánh bại Boss Giám Khảo Tông Môn (Hư Ảnh Luyện Khí Đỉnh Phong).", "boss", None, "Giám Khảo Tông Môn", None, None),
    ("NV08", "Thử Thách Nội Môn", "Diệt 30 Bào Ngư Linh Sương.", "diet", 30, None, "Bào Ngư Linh Sương", None),
    ("NV09", "Dẹp Sạn Cảnh Giới", "Diệt 35 Ma Nhện Động Sâu.", "diet", 35, None, "Ma Nhện Động Sâu", None),
    ("NV10", "Thuẫn Khí Viêm Ma", "Đánh bại Boss Xương Khô Cổ Lão, đoạt Trúc Cơ Đan.", "boss", None, "Xương Khô Cổ Lão", None, 5),
    ("NV11", "Xuất Sơn Luyện Tập", "Diệt 40 Thổ Phỉ Bán Yêu.", "diet", 40, None, "Thổ Phỉ Bán Yêu", None),
    ("NV12", "Truy Tìm Dấu Huyết Ma", "Diệt 50 Huyết Đáp Tinh.", "diet", 50, None, "Huyết Đáp Tinh", None),
    ("NV13", "Trảm Yêu Tế Môn", "Tiêu diệt Boss Huyết Ma Giáo Sứ tại Hắc Ma Miếu.", "boss", None, "Huyết Ma Giáo Sứ", None, None),
    ("NV14", "Điều Tra Cổ Tích", "Diệt 60 Bốt Đá Linh Cơ.", "diet", 60, None, "Bốt Đá Linh Cơ", None),
    ("NV15", "Bảo Vệ Mỏ Linh Thạch", "Diệt 70 Chuột Độc Đào Địa.", "diet", 70, None, "Chuột Độc Đào Địa", None),
    ("NV16", "Thú Tộc Bạo Động", "Tiêu diệt Boss Báo Thiết Yêu Vương, thủ lĩnh vùng cấm.", "boss", None, "Báo Thiết Yêu Vương", None, None),
    ("NV17", "Tiến Vào Đầm Lầy", "Diệt 80 Mãng Tộc Thủy Độc.", "diet", 80, None, "Mãng Tộc Thủy Độc", None),
    ("NV18", "Thu Phục Hỏa Địa", "Diệt 90 Nham Thạch Yêu.", "diet", 90, None, "Nham Thạch Yêu", None),
    ("NV19", "Dọn Đường Khảo Hạch", "Diệt 100 Ngạc Doanh Linh Lầy.", "diet", 100, None, "Ngạc Doanh Linh Lầy", None),
    ("NV20", "Thiên Kiếp Giáng Lâm", "Đánh bại Boss Hư Ảnh Hào Quang Kiếp Ma để ngưng tụ Kim Đan.", "boss", None, "Hư Ảnh Hào Quang Kiếp Ma", None, 9),
    ("NV21", "Tiêu Diệt Tiên Phong Ma Tộc", "Diệt 120 Ma Binh Xương Cổ.", "diet", 120, None, "Ma Binh Xương Cổ", None),
    ("NV22", "Giải Phong Bí Cảnh", "Diệt 140 Tàn Giới Oan Hồn.", "diet", 140, None, "Tàn Giới Oan Hồn", None),
    ("NV23", "Quả Trận Khống Chế", "Đánh bại Boss Trận Pháp Yêu Linh giữ cổng Cổ Thành.", "boss", None, "Trận Pháp Yêu Linh", None, None),
    ("NV24", "Hộ Tống Tông Soái", "Diệt 160 Cuồng Đao Huyết Sĩ.", "diet", 160, None, "Cuồng Đao Huyết Sĩ", None),
    ("NV25", "Đoạt Bảo Sơn Cốc", "Diệt 180 Độc Nhãn Cự Ma.", "diet", 180, None, "Độc Nhãn Cự Ma", None),
    ("NV26", "Trấn Giữ Tranh Đoạt", "Tiêu diệt Boss Huyết Lân Cổ Thú, tranh đoạt Bồ Đề Tâm.", "boss", None, "Huyết Lân Cổ Thú", None, None),
    ("NV27", "Phá Hủy Tế Đàn Ma Tộc", "Diệt 200 Ma Tế Đàn Vệ.", "diet", 200, None, "Ma Tế Đàn Vệ", None),
    ("NV28", "Hộ Pháp Trầm Hương", "Diệt 220 Cuồng Nham Trọng Sĩ.", "diet", 220, None, "Cuồng Nham Trọng Sĩ", None),
    ("NV29", "Truy Kích Ma Tông", "Diệt 240 Yêu Huyết Hộ Pháp.", "diet", 240, None, "Yêu Huyết Hộ Pháp", None),
    ("NV30", "Tâm Ma Kiếp Phược", "Đánh bại Boss Bản Thể Tâm Ma — chiến đấu với chính cái bóng của bản thân.", "boss", None, "Bản Thể Tâm Ma", None, 13),
    ("NV31", "Bình Định Vùng Cấm Địa", "Diệt 300 Thiên Cấm Luân Sĩ.", "diet", 300, None, "Thiên Cấm Luân Sĩ", None),
    ("NV32", "Thanh Giới Vùng Biên", "Diệt 350 Cổ Thần Thi Tộc.", "diet", 350, None, "Cổ Thần Thi Tộc", None),
    ("NV33", "Sát Mệnh Trảm Ma", "Tiêu diệt Boss Ma Hoàng Huyết Tịnh, tướng ma tộc xâm lược.", "boss", None, "Ma Hoàng Huyết Tịnh", None, None),
    ("NV34", "Thu Thập Tinh Hoa Hư Không", "Diệt 400 Hư Không Yêu Trùng.", "diet", 400, None, "Hư Không Yêu Trùng", None),
    ("NV35", "Phong Ấn Vết Nứt Không Gian", "Diệt 450 Ma Thần Dịch Sĩ.", "diet", 450, None, "Ma Thần Dịch Sĩ", None),
    ("NV36", "Thử Thách Vô Cực", "Tiêu diệt Boss Cổ Thú Thôn Thiên, hung thú nuốt chửng linh khí.", "boss", None, "Cổ Thú Thôn Thiên", None, None),
    ("NV37", "Tiêu Diệt Tàn Tích Ma Giới", "Diệt 500 Vực Thẩm Lạc Vương.", "diet", 500, None, "Vực Thẩm Lạc Vương", None),
    ("NV38", "Viễn Chinh Vô Không", "Diệt 550 Thiên Ma Đạo Sĩ.", "diet", 550, None, "Thiên Ma Đạo Sĩ", None),
    ("NV39", "Bảo Vệ Trụ Thiên Đàn", "Diệt 600 Ma Tông Đỉnh Phong Binh.", "diet", 600, None, "Ma Tông Đỉnh Phong Binh", None),
    ("NV40", "Độ Kiếp Thành Tiên", "Tiêu diệt Boss Thượng Cổ Cửu Thiên Trọng Kiếp / Cửu Tội Ma Thần — vượt đại kiếp cuối cùng, mở cổng Phi Thăng Thượng Giới!", "boss", None, "Thượng Cổ Cửu Thiên Trọng Kiếp", None, 33),
]


def _sinh_nhiem_vu_chinh_tuyen() -> list[dict]:
    danh_sach = []
    for idx, (ma, ten, mo_ta, loai, so_luong, boss_ten, quai_ten, canh_gioi_yeu_cau) in enumerate(_NHIEM_VU_CHINH_TUYEN_THO):
        he_so_boss = 1.6 if loai == "boss" else 1.0
        danh_sach.append(
            {
                "id": ma,
                "ten": ten,
                "mo_ta": mo_ta,
                "loai": loai,
                "so_luong": so_luong,
                "boss_ten": boss_ten,
                "quai_ten": quai_ten,
                "canh_gioi_yeu_cau": canh_gioi_yeu_cau,
                "thuong_tu_vi": round(30 * ((idx + 1) ** 2.05) * he_so_boss),
                "thuong_linh_thach": round(15 * ((idx + 1) ** 1.95) * he_so_boss),
            }
        )
    return danh_sach


NHIEM_VU_CHINH_TUYEN = _sinh_nhiem_vu_chinh_tuyen()

# Chỉ số boss chính tuyến sinh theo công thức dựa trên idx nhiệm vụ (0-based)
CHINHTUYEN_BOSS_HP_GOC = 180
CHINHTUYEN_BOSS_HP_HE_SO = 1.28
CHINHTUYEN_BOSS_ATK_GOC = 14
CHINHTUYEN_BOSS_ATK_HE_SO = 1.24
CHINHTUYEN_BOSS_DEF_GOC = 7
CHINHTUYEN_BOSS_DEF_HE_SO = 1.22
CHINHTUYEN_BOSS_HP_MAT_KHI_THUA = 0.20   # % hp_max mất khi thua boss chính tuyến

# ============================================================
# ĐẠO LỮ (kết đôi tu luyện)
# ============================================================
DOILU_BUFF_TUVI_PHAN_TRAM = 0.12     # +12% tu vi khi cả 2 cùng tu luyện gần giờ nhau
DOILU_KHUNG_GIO_GIAY = 1800           # trong vòng 30 phút kể từ lần tu luyện của đạo lữ

# ============================================================
# TÔNG MÔN CHIẾN
# ============================================================
TONGMONCHIEN_THOI_LUONG_GIAY = 3600     # trận kéo dài 1 tiếng
TONGMONCHIEN_DIEM_MOI_THANG_DANHQUAI = 10
TONGMONCHIEN_THUONG_TU_VI = 300
TONGMONCHIEN_THUONG_LINHTHACH = 150
TONGMONCHIEN_DANH_HIEU_GIAY = 43200     # danh hiệu "Chiến Thắng" giữ 12 tiếng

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
# NHẮC COOLDOWN TỰ ĐỘNG
# ============================================================
NHACNHO_TULUYEN_TEXT = "🧘 Đạo hữu đã có thể tu luyện tiếp! Gõ /tuluyen ngay để không lãng phí thời gian."
NHACNHO_DANHQUAI_TEXT = "⚔️ Thể lực đã hồi phục! Gõ /danhquai để tiếp tục săn yêu thú."

# ============================================================
# BXH THEO TUẦN
# ============================================================
# (không cần hằng số riêng — reset lazy theo tuần ISO, xem database.py)

# ============================================================
# THIÊN KIẾP NGẪU NHIÊN TOÀN SERVER
# ============================================================
THIENKIEP_TY_LE_MOI_GIO = 0.04           # ~ trung bình hơn 1 lần / ngày
THIENKIEP_THOI_GIAN_CHO_GIAY = 300        # 5 phút để ai đó gõ /thienkiep đầu tiên
THIENKIEP_THUONG_TU_VI = 800
THIENKIEP_THUONG_LINHTHACH = 400

# ============================================================
# RƯƠNG MAY MẮN (gacha nhẹ)
# ============================================================
RUONG_GIA = 100   # linh thạch / lần mở
# loai: "tuvi", "linhthach", "dan" (Phá Cảnh Đan), "dai_thuong" (jackpot hiếm)
RUONG_TY_LE = [
    {"loai": "tuvi", "trong_so": 45, "tu_vi_min": 20, "tu_vi_max": 80},
    {"loai": "linhthach", "trong_so": 35, "linhthach_min": 30, "linhthach_max": 120},
    {"loai": "dan", "trong_so": 15, "dan_bonus": 0.10},
    {"loai": "dai_thuong", "trong_so": 5, "tu_vi_min": 400, "tu_vi_max": 900, "linhthach_min": 200, "linhthach_max": 400},
]

# ============================================================
# ADMIN
# ============================================================
# Điền Telegram user_id (số, không phải username) của chủ bot vào đây.
# Lấy user_id bằng cách nhắn @userinfobot trên Telegram.
# Ví dụ: ADMIN_USER_IDS = [123456789]
ADMIN_USER_IDS: list[int] = []

# ============================================================
# TRANG BỊ — 6 slot × 6 mốc cảnh giới × 3 biến thể build = 108 món
# Sinh bằng công thức (không gõ tay từng dòng số) để dễ cân bằng lại sau này.
# ============================================================
DO_HIEM_THU_TU = ["Phàm", "Linh", "Tiên", "Thần"]
DO_HIEM_EMOJI = {"Phàm": "⚪", "Linh": "🔵", "Tiên": "🟣", "Thần": "🟠"}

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
SLOT_TEN_HIEN_THI = dict(_SLOT_LIST)

DROP_TY_LE_SAU_KHI_THANG = 0.18   # 18% mỗi lần thắng /danhquai có cơ hội rơi 1 món

# ---------- Chỉ số quái thường (đánh quái) — công thức theo ĐÚNG idx cảnh giới người chơi ----------
# Trước đây quái tra từ 1 danh sách 21 con cố định, thưa (cách nhau 2 mốc cảnh giới), dẫn tới
# việc quái "đầu game" (chỉ số rất yếu) vẫn có thể xuất hiện ngang hàng người chơi cảnh giới
# cao nếu vô tình rơi trúng, hoặc ngược lại quái ở mốc cao nhảy vọt bất thường so với người
# chơi. Công thức mới tính chỉ số quái theo ĐÚNG idx cảnh giới hiện tại của người chơi mỗi lần
# — luôn bám sát, không còn lệch pha.
QUAI_HP_GOC = 35
QUAI_HP_HE_SO = 1.13
QUAI_ATK_GOC = 6
QUAI_ATK_HE_SO = 1.11
QUAI_DEF_GOC = 2
QUAI_DEF_HE_SO = 1.12
QUAI_TUVI_GOC = 12
QUAI_TUVI_HE_SO = 1.14
QUAI_LINHTHACH_GOC = 6
QUAI_LINHTHACH_HE_SO = 1.13

# ---------- Shop ----------
# Chỉ bán trang bị tier 0 (Phàm/Trắng) và tier 1 (Linh Hạ Giai/Xanh Lá) — tier cao hơn
# chỉ có thể có được qua rơi đồ khi đánh quái, giữ giá trị cho việc cày.
SHOP_CANHGIOI_YEU_CAU_TOI_DA = 5   # chỉ bán món có canh_gioi_yeu_cau <= 5 (Phàm Phẩm + Linh Phẩm Hạ Giai)
SHOP_GIA_HE_SO = 3.0   # giá mua = gia_ban gốc (giá bán lại) × hệ số này

HOI_MAU_DAN_GIA = 40
HOI_MAU_DAN_HOI_PHAN_TRAM = 0.35   # hồi ngay 35% HP tối đa khi mua

# ============================================================
# KỸ NĂNG — 3 Đạo (Công/Thể/Tốc), mỗi Đạo 4 kỹ năng, tối đa 5 cấp/kỹ năng.
# Nhận 1 điểm kỹ năng mỗi lần /dotpha thành công. Tổng 40 lần đột phá cả game
# = 40 điểm, không đủ để max hết 3 Đạo (60 điểm) — buộc phải chọn hướng build.
# ============================================================
DAO_TEN = {"cong": "Công Đạo", "the": "Thể Đạo", "toc": "Tốc Đạo"}
KY_NANG_CAP_TOI_DA = 5

KY_NANG = {
    # Công Đạo — sát thương, xuyên giáp, dồn lực
    "cuong_bao": {"ten": "Cuồng Bạo", "dao": "cong", "hieu_ung": "atk_percent",
                  "gia_tri_moi_cap": 0.04, "mo_ta": "+{v} ATK hiệu dụng"},
    "bao_kich": {"ten": "Bạo Kích", "dao": "cong", "hieu_ung": "crit_ty_le",
                 "gia_tri_moi_cap": 0.05, "mo_ta": "+{v} tỷ lệ chí mạng (x2 sát thương)"},
    "pha_giap": {"ten": "Phá Giáp", "dao": "cong", "hieu_ung": "phagap_ty_le",
                 "gia_tri_moi_cap": 0.05, "mo_ta": "Bỏ qua +{v} DEF của địch"},
    "tuyet_the": {"ten": "Tuyệt Thế Nhất Kích", "dao": "cong", "hieu_ung": "tuyetthe_ty_le",
                  "gia_tri_moi_cap": 0.06, "mo_ta": "+{v} sát thương khi HP bản thân dưới 30%"},

    # Thể Đạo — trâu bò, sinh tồn, phản đòn
    "thiet_cot": {"ten": "Thiết Cốt", "dao": "the", "hieu_ung": "hp_percent",
                  "gia_tri_moi_cap": 0.04, "mo_ta": "+{v} HP tối đa"},
    "ho_the": {"ten": "Hộ Thể", "dao": "the", "hieu_ung": "def_percent",
               "gia_tri_moi_cap": 0.04, "mo_ta": "+{v} DEF hiệu dụng"},
    "nghich_lan": {"ten": "Nghịch Lân", "dao": "the", "hieu_ung": "nghichlan_ty_le",
                   "gia_tri_moi_cap": 0.04, "mo_ta": "Phản {v} sát thương nhận lại cho địch"},
    "tu_phuc": {"ten": "Tự Phục", "dao": "the", "hieu_ung": "tuphuc_ty_le",
                "gia_tri_moi_cap": 0.03, "mo_ta": "Hồi thêm {v} HP tối đa sau mỗi trận thắng"},

    # Tốc Đạo — nhanh, né, hút máu, hồi chiêu
    "lien_kich": {"ten": "Liên Kích", "dao": "toc", "hieu_ung": "lienkich_ty_le",
                  "gia_tri_moi_cap": 0.04, "mo_ta": "+{v} cơ hội đánh thêm 1 đòn mỗi hiệp"},
    "ne_tranh": {"ten": "Né Tránh", "dao": "toc", "hieu_ung": "netranh_ty_le",
                 "gia_tri_moi_cap": 0.04, "mo_ta": "+{v} cơ hội né hoàn toàn đòn địch"},
    "hap_huyet": {"ten": "Hấp Huyết", "dao": "toc", "hieu_ung": "haphuyet_ty_le",
                  "gia_tri_moi_cap": 0.04, "mo_ta": "Hút {v} sát thương gây ra thành HP hồi phục"},
    "giam_hoi": {"ten": "Giảm Hồi", "dao": "toc", "hieu_ung": "giamhoi_ty_le",
                 "gia_tri_moi_cap": 0.03, "mo_ta": "Giảm {v} thời gian hồi chiêu đánh quái sau khi thắng"},
}

# ============================================================
# WEB ADMIN PANEL (http.server thuần, không Flask)
# ============================================================
PANEL_HOST = "127.0.0.1"
PANEL_PORT = 8080
PANEL_MAT_KHAU_MAC_DINH = "10102003"   # đổi được từ chính panel, lưu vào bảng cau_hinh
PANEL_BACKUP_DIR = "backups"

DATABASE_PATH = "tutien.db"

# ============================================================
# BÍ CẢNH — dungeon nhiều tầng, chơi liên tục không cooldown giữa các tầng,
# giới hạn số lượt/ngày. Quái mỗi tầng mạnh dần trên nền chỉ số quái ở đúng
# cảnh giới người chơi. Rơi đồ HIẾM (không rơi Phàm Phẩm) + linh thạch tăng theo tầng.
# ============================================================
BICANH_SO_TANG_TOI_DA = 10
BICANH_LUOT_MOI_NGAY = 2
BICANH_HE_SO_KHO_MOI_TANG = 0.18       # mỗi tầng quái mạnh hơn tầng trước 18%
BICANH_LINHTHACH_GOC_MOI_TANG = 25
BICANH_LINHTHACH_HE_SO_TANG = 1.30
BICANH_TU_VI_GOC_MOI_TANG = 40
BICANH_TU_VI_HE_SO_TANG = 1.30
BICANH_TY_LE_ROI_DO_HIEM_GOC = 0.25     # tầng 1
BICANH_TY_LE_ROI_DO_HIEM_TANG_MOI_TANG = 0.04
BICANH_TIER_TOI_THIEU_DO_ROI = 1        # chỉ rơi từ Linh Phẩm trở lên (bỏ qua Phàm Phẩm tier 0)
BICANH_THUONG_HOAN_THANH_TU_VI = 800    # thưởng thêm nếu vượt hết tầng cuối
BICANH_THUONG_HOAN_THANH_LINHTHACH = 400

# ---------- Nâng cấp mở rộng v2 ----------
LINH_CAN_LOAI_RATE_DEFAULT = {"don": 0.80, "song": 0.18, "tam": 0.02}
LINH_CAN_RATE_DEFAULT = {k: 0.20 for k in ("kim","moc","thuy","hoa","tho")}
BICANH_SO_QUAI_MOI_TANG = 10
CUONG_HOA_MAX_CAP = 20
