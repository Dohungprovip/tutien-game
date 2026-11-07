"""Seed data for the Thể Chất system.

The table stores the roll weight per constitution so balance can be changed in DB
without touching gameplay code. Total default weight = 1,000,000:
- Hạ phẩm: 65.0%
- Thường phẩm: 30.0%
- Trung phẩm: 4.9%
- Thượng phẩm: 0.1%
"""
from __future__ import annotations

import json
import re
import unicodedata

from src.features.thien_phu.skills import THE_CHAT_SKILLS

GRADE_META = {
    "ha": {"name": "Hạ phẩm", "rank": 1, "total_weight": 650_000},
    "thuong": {"name": "Thường phẩm", "rank": 2, "total_weight": 300_000},
    "trung": {"name": "Trung phẩm", "rank": 3, "total_weight": 49_000},
    "thuong_pham": {"name": "Thượng phẩm", "rank": 4, "total_weight": 1_000},
}

HA_NAMES = [
    "Tạp Linh Phàm Thể", "Hàn Mạch Tàn Thể", "Hỏa Độc Tạp Thể", "Mộc Khô Phàm Thể",
    "Kim Mạch Khuyết Thể", "Thủy Mạch Nhược Thể", "Thổ Mạch Trệ Thể", "Âm Hàn Bệnh Thể",
    "Dương Hư Phàm Thể", "Kinh Mạch Bế Tắc Thể", "Khí Hải Nứt Thể", "Linh Khiếu Tạp Thể",
    "Huyết Khí Suy Thể", "Cốt Mạch Yếu Thể", "Thần Hồn Nhược Thể", "Ngũ Tạng Tạp Thể",
    "Hàn Độc Phàm Thể", "Hỏa Sát Phàm Thể", "Phong Thực Tàn Thể", "Lôi Thương Phàm Thể",
    "Mộc Độc Phàm Thể", "Thổ Sát Tạp Thể", "Kim Sát Tàn Thể", "Thủy Ách Phàm Thể",
    "Âm Sát Tạp Thể", "Dương Suy Tàn Thể", "Tạp Huyết Phàm Thể", "Linh Cốt Khuyết Thể",
    "Khí Huyết Bất Túc Thể", "Đan Điền Hẹp Thể", "Kinh Mạch Mỏng Thể", "Thần Thức Mờ Thể",
    "Linh Khí Bài Xích Thể", "Huyết Mạch Hỗn Tạp Thể", "Căn Cốt Trì Trệ Thể", "Phàm Thai Trọc Thể",
    "Tiên Thiên Hư Nhược Thể", "Hậu Thiên Tổn Mạch Thể", "Ngũ Hành Xung Khắc Thể", "Linh Mạch Rối Loạn Thể",
]

THUONG_NAMES = [
    "Thanh Mộc Chi Thể", "Xích Hỏa Chi Thể", "Huyền Thủy Chi Thể", "Canh Kim Chi Thể", "Hậu Thổ Chi Thể",
    "Phong Linh Chi Thể", "Lôi Linh Chi Thể", "Hàn Ngọc Chi Thể", "Viêm Dương Chi Thể", "Âm Nhu Chi Thể",
    "Thiết Cốt Chi Thể", "Ngọc Cốt Chi Thể", "Huyết Khí Chi Thể", "Linh Mạch Chi Thể", "Khí Hải Chi Thể",
    "Thanh Phong Chi Thể", "Hỏa Mạch Chi Thể", "Thủy Mạch Chi Thể", "Kim Cốt Chi Thể", "Thổ Linh Chi Thể",
    "Mộc Linh Chi Thể", "Tinh Huyết Chi Thể", "Ngưng Thần Chi Thể", "Dưỡng Khí Chi Thể", "Cường Cốt Chi Thể",
    "Linh Huyết Chi Thể", "Huyền Âm Chi Thể", "Thuần Dương Chi Thể", "Ngũ Hành Tiểu Thể", "Phong Lôi Chi Thể",
    "Băng Hỏa Chi Thể", "Kim Mộc Chi Thể", "Thủy Hỏa Chi Thể", "Sơn Hải Chi Thể", "Tinh Nguyệt Chi Thể",
]

TRUNG_NAMES = [
    "Thanh Liên Linh Thể", "Xích Viêm Linh Thể", "Huyền Băng Linh Thể", "Canh Kim Linh Thể", "Hậu Thổ Linh Thể",
    "Phong Lôi Linh Thể", "Nhật Nguyệt Linh Thể", "Tinh Thần Linh Thể", "Ngọc Cốt Linh Thể", "Long Huyết Linh Thể",
    "Phượng Tủy Linh Thể", "Huyền Âm Linh Thể", "Thuần Dương Linh Thể", "Ngũ Hành Linh Thể", "Vạn Mộc Linh Thể",
    "Thiên Hỏa Linh Thể", "Hải Tâm Linh Thể", "Kim Cang Linh Thể", "Địa Mạch Linh Thể", "Không Linh Linh Thể",
]

THUONG_PHAM_NAMES = [
    "Hoang Cổ Thánh Thể",
    "Tiên Thiên Đạo Thể",
    "Hỗn Độn Thần Thể",
    "Ngũ Hành Thánh Thể",
    "Thái Sơ Vô Cực Thể",
]

HA_EFFECTS = [
    {"hp_percent": -10, "cultivation_exp_percent": -5},
    {"atk_percent": -8, "def_percent": -6},
    {"noi_nang_percent": -10, "speed_percent": -5},
    {"hp_percent": -6, "atk_percent": -6, "luck_flat": -3},
    {"def_percent": -9, "crit_rate_percent": -3},
    {"cultivation_exp_percent": -8, "noi_nang_percent": -5},
    {"speed_percent": -8, "hp_percent": -5},
    {"atk_percent": -5, "def_percent": -5, "cultivation_exp_percent": -4},
]

THUONG_EFFECTS = [
    {"hp_percent": 8, "speed_percent": -4},
    {"atk_percent": 7, "def_percent": -5},
    {"noi_nang_percent": 10, "hp_percent": -5},
    {"cultivation_exp_percent": 6, "atk_percent": -4},
    {"luck_flat": 6, "hp_percent": -4},
    {"def_percent": 8, "speed_percent": -4},
    {"crit_rate_percent": 4, "def_percent": -4},
]

TRUNG_EFFECTS = [
    {"hp_percent": 12, "def_percent": 8},
    {"atk_percent": 12, "crit_damage_percent": 10},
    {"noi_nang_percent": 15, "cultivation_exp_percent": 6},
    {"speed_percent": 10, "crit_rate_percent": 4},
    {"cultivation_exp_percent": 10, "luck_flat": 8},
]

THUONG_PHAM_EFFECTS = [
    {"hp_percent": 22, "atk_percent": 16, "def_percent": 14, "cultivation_exp_percent": 10},
    {"cultivation_exp_percent": 18, "noi_nang_percent": 25, "speed_percent": 12, "luck_flat": 15},
    {"atk_percent": 22, "hp_percent": 18, "crit_rate_percent": 8, "crit_damage_percent": 25},
    {"hp_percent": 18, "atk_percent": 15, "def_percent": 15, "noi_nang_percent": 18, "luck_flat": 20},
    {"cultivation_exp_percent": 20, "atk_percent": 18, "hp_percent": 20, "speed_percent": 15, "crit_rate_percent": 6, "luck_flat": 25},
]

LABELS = {
    "hp_percent": "Khí huyết",
    "atk_percent": "Chiến lực",
    "def_percent": "Phòng ngự",
    "noi_nang_percent": "Nội năng",
    "speed_percent": "Thân pháp",
    "crit_rate_percent": "Tỷ lệ bạo kích",
    "crit_damage_percent": "Sát thương bạo kích",
    "luck_flat": "Khí vận",
    "cultivation_exp_percent": "EXP tu luyện",
}


def _key(name: str) -> str:
    s = ''.join(c for c in unicodedata.normalize('NFD', name.lower()) if unicodedata.category(c) != 'Mn')
    s = s.replace('đ', 'd')
    return re.sub(r'[^a-z0-9]+', '_', s).strip('_')


def _split_weight(total: int, count: int) -> list[int]:
    base, rem = divmod(total, count)
    return [base + (1 if i < rem else 0) for i in range(count)]


def _describe(effects: dict[str, float]) -> str:
    parts = []
    for k, v in effects.items():
        n = LABELS.get(k, k)
        if k == "luck_flat":
            parts.append(f"{n} {v:+g}")
        else:
            parts.append(f"{n} {v:+g}%")
    return " · ".join(parts)


def build_default_constitutions() -> list[dict]:
    groups = [
        ("ha", HA_NAMES, HA_EFFECTS),
        ("thuong", THUONG_NAMES, THUONG_EFFECTS),
        ("trung", TRUNG_NAMES, TRUNG_EFFECTS),
        ("thuong_pham", THUONG_PHAM_NAMES, THUONG_PHAM_EFFECTS),
    ]
    rows: list[dict] = []
    next_id = 1
    for grade_key, names, templates in groups:
        meta = GRADE_META[grade_key]
        weights = _split_weight(int(meta["total_weight"]), len(names))
        for i, name in enumerate(names):
            effects = dict(templates[i % len(templates)])
            key = _key(name)
            special = THE_CHAT_SKILLS.get(key)   # nội tại chiến đấu của Thượng phẩm ghi luôn vào mô tả
            mo_ta = _describe(effects) + (f" · Nội tại {special['name']}: {special['desc']}" if special else "")
            rows.append({
                "id": next_id,
                "key": key,
                "ten": name,
                "pham_chat": grade_key,
                "ten_pham_chat": meta["name"],
                "cap_bac": int(meta["rank"]),
                "trong_so": int(weights[i]),
                "hieu_ung_json": json.dumps(effects, ensure_ascii=False, separators=(",", ":")),
                "mo_ta": mo_ta,
            })
            next_id += 1
    assert len(rows) == 100
    assert sum(int(x["trong_so"]) for x in rows) == 1_000_000
    return rows


DEFAULT_CONSTITUTIONS = build_default_constitutions()
