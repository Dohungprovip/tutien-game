"""Công thức chiến đấu dùng chung cho PvE, PvP, Bí Cảnh."""
from __future__ import annotations


def giam_theo_phong_thu(raw: float, defense: float) -> int:
    """Sát thương còn lại sau phòng thủ, tính theo tỉ lệ: raw² / (raw + def).

    Thay cho cách cũ `max(1, raw - def)`: trước đây phòng thủ chỉ cần bằng sát thương là đòn chỉ còn 1.
    Giờ phòng thủ bằng sát thương thì còn 50%, gấp đôi thì còn 33%, gấp bốn thì còn 20% — không bao giờ miễn nhiễm.
    Khi phòng thủ nhỏ so với sát thương, kết quả gần như cách cũ (def = 30% raw: cũ 70%, mới 77%).
    """
    raw = max(0.0, float(raw or 0))
    d = max(0.0, float(defense or 0))
    if raw <= 0:
        return 1
    return max(1, int(raw * raw / (raw + d)))
