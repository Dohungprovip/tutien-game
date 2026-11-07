"""Bảo hộ tân thủ: người mới không bị người khác cướp tài nguyên.

Một nhân vật được bảo hộ khi CẢ HAI điều kiện còn đúng:
- tạo nhân vật chưa quá `bao_ho_tan_thu_so_ngay` ngày (mặc định 3), và
- cảnh giới thấp hơn `bao_ho_tan_thu_canh_gioi` (realm_order, mặc định 3 = Khí Động).
Hết một trong hai là hết bảo hộ, nên không thể đứng yên ở cảnh giới thấp để được bảo hộ mãi.

Trong thời gian bảo hộ:
- Đối Chiến: chỉ ghép trận với người cũng đang được bảo hộ; không bị/không thể khiêu chiến người ngoài
  bảo hộ ở Chiến Trường; thua không bị cướp tiền tệ hay tu vi.
- Đột Kích Động Phủ: Động Phủ không thể bị đột kích khi Bế Quan.
Hai giá trị trên chỉnh trong bảng cau_hinh, không cần sửa code.
"""
from __future__ import annotations

import time

DEFAULT_DAYS = 3
DEFAULT_REALM = 3


async def _settings(db) -> tuple[int, int]:
    days = max(0, int(await db.get_cau_hinh_float('bao_ho_tan_thu_so_ngay', DEFAULT_DAYS)))
    realm = max(1, int(await db.get_cau_hinh_float('bao_ho_tan_thu_canh_gioi', DEFAULT_REALM)))
    return days, realm


async def bao_ho_status(db, player, now: int | None = None) -> dict:
    """{'active', 'remaining' (giây), 'het_han' (unix), 'canh_gioi_ket_thuc' (tên)}."""
    if not player:
        return {'active': False, 'remaining': 0, 'het_han': 0, 'canh_gioi_ket_thuc': ''}
    now = int(time.time()) if now is None else int(now)
    days, realm = await _settings(db)
    created = int(player['created_at'] or 0) if 'created_at' in player.keys() else 0
    het_han = created + days * 86400 if created else 0
    r = await db.def_fetchone('SELECT realm_order FROM cultivation_realm WHERE id=?', (int(player['cultivation_realm_id'] or 1),))
    order = int(r['realm_order']) if r else 1
    end_realm = await db.def_fetchone('SELECT name FROM cultivation_realm WHERE realm_order=?', (realm,))
    active = bool(days and het_han > now and order < realm)
    return {'active': active, 'remaining': max(0, het_han - now) if active else 0, 'het_han': het_han if active else 0,
            'canh_gioi_ket_thuc': str(end_realm['name']) if end_realm else ''}


async def is_protected(db, user_id_or_player) -> bool:
    p = user_id_or_player
    if isinstance(p, int):
        p = await db.get_player(int(p))
    return bool((await bao_ho_status(db, p))['active'])
