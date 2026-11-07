"""Cải thiện Linh Căn: nâng phẩm (Hạ -> Trung -> Thượng -> Cực) và đổi hệ NGẪU NHIÊN cho từng Linh Căn.

- Nâng phẩm: độ tinh khiết nhảy lên đầu phẩm kế tiếp (Trung 40-49, Thượng 70-79, Cực 101-110).
- Đổi hệ: random sang một hệ mình chưa có, giữ nguyên độ tinh khiết và số lượng Linh Căn
  (Thiên Linh Căn đủ 5 hệ nên không đổi được).
Phí tính theo Linh Thạch nhưng trả được bằng mọi loại tiền (quy đổi như shop), chỉnh trong cau_hinh:
  linh_can_gia_ha_trung (500.000), linh_can_gia_trung_thuong (5.000.000), linh_can_gia_thuong_cuc (500.000.000),
  linh_can_gia_doi_he (100.000).
Nâng phẩm còn cần 1 vật phẩm cùng hệ, cùng bậc với phẩm hiện tại (Hạ/Trung/Thượng) của Linh Căn đó.
20 vật phẩm (5 hệ x 4 bậc), id 980001-980020, rơi 0.2% từ quái Thủ Lĩnh (cau_hinh linh_can_ti_le_roi, đơn vị %).
"""
from __future__ import annotations

import json
import random

from src.core.player_locks import player_lock


def _vn(n) -> str:
    """Số kiểu Việt: 20000 -> '20.000' (chỉ đổi dấu trong con số, không đụng dấu phẩy của câu)."""
    return f'{int(n):,}'.replace(',', '.')

ELEMENTS = {'kim': 'Kim', 'moc': 'Mộc', 'thuy': 'Thủy', 'hoa': 'Hỏa', 'tho': 'Thổ'}
# (phẩm hiện tại, phẩm kế tiếp, khoảng tinh khiết mới, khóa cấu hình giá, giá mặc định)
UPGRADES = {
    'ha': ('trung', (40, 49), 'linh_can_gia_ha_trung', 500000),
    'trung': ('thuong', (70, 79), 'linh_can_gia_trung_thuong', 5000000),
    'thuong': ('cuc', (101, 110), 'linh_can_gia_thuong_cuc', 500000000),
}
CHANGE_KEY, CHANGE_DEFAULT = 'linh_can_gia_doi_he', 100000

TIERS = ('ha', 'trung', 'thuong', 'cuc')
TIER_NAMES = {'ha': 'Hạ phẩm', 'trung': 'Trung phẩm', 'thuong': 'Thượng phẩm', 'cuc': 'Cực phẩm'}
ITEM_BASE = 980000
DROP_KEY, DROP_DEFAULT_PCT = 'linh_can_ti_le_roi', 0.2


def item_id(he: str, tier: str) -> int:
    return ITEM_BASE + TIERS.index(tier) * len(ELEMENTS) + list(ELEMENTS).index(he) + 1


def item_name(he: str, tier: str) -> str:
    return f'Linh Căn Tinh {ELEMENTS[he]} · {TIER_NAMES[tier]}'


def tier_for_realm(realm: int) -> str:
    """Quái càng cao cảnh giới càng rơi bậc cao: 1-4 Hạ, 5-8 Trung, 9-12 Thượng, 13+ Cực."""
    r = int(realm or 1)
    return 'ha' if r <= 4 else 'trung' if r <= 8 else 'thuong' if r <= 12 else 'cuc'


async def roll_drop(db, user_id: int, q) -> list[dict]:
    """Hạ Thủ Lĩnh (quai.type = 2) có 0.2% rơi 1 Linh Căn Tinh: hệ ngẫu nhiên, bậc theo cảnh giới quái."""
    try:
        if not q or int(q['type'] or 0) != 2:
            return []
        pct = float(await db.get_cau_hinh_float(DROP_KEY, DROP_DEFAULT_PCT))
        if pct <= 0 or random.random() * 100.0 >= pct:
            return []
        he = random.choice(list(ELEMENTS))
        tier = tier_for_realm(q['canh_gioi'])
        await db.them_vat_pham(int(user_id), item_id(he, tier), 1)
        return [{'id': item_id(he, tier), 'ten': item_name(he, tier), 'so_luong': 1}]
    except Exception:
        return []


async def _price(db, key: str, default: int) -> int:
    return max(0, int(await db.get_cau_hinh_float(key, default)))


async def linh_can_options(db, user_id: int) -> dict:
    """Từng Linh Căn kèm lựa chọn nâng phẩm / đổi hệ và giá; dùng cho giao diện."""
    p = await db.get_player(int(user_id))
    rows = await db.get_linh_can_player(int(user_id))
    owned = {str(x['he']) for x in rows}
    change_price = await _price(db, CHANGE_KEY, CHANGE_DEFAULT)
    can_change = len(owned) < len(ELEMENTS)
    out = []
    for i, x in enumerate(rows):
        up = UPGRADES.get(str(x['pham_chat']))
        need = None
        if up and str(x['he']) in ELEMENTS:
            iid = item_id(str(x['he']), str(x['pham_chat']))
            need = {'id': iid, 'ten': item_name(str(x['he']), str(x['pham_chat'])), 'co': int(await db.dem_vat_pham(int(user_id), iid))}
        out.append({
            **x, 'slot': i, 'he_ten': ELEMENTS.get(str(x['he']), str(x['he'])),
            'nang_cap': {'den': up[0], 'gia': await _price(db, up[2], up[3]), 'vat_pham': need} if up else None,
            'doi_he': {'gia': change_price} if can_change else None,
        })
    return {'da_thuc_tinh': bool(p and int(p['linh_can_da_thuc_tinh'] or 0)), 'linh_thach': await _total_lt(db, user_id),
            'linh_can': out}


async def _total_lt(db, user_id: int) -> int:
    """Tổng tài sản quy ra Linh Thạch (mọi loại tiền)."""
    from src.services.city_service import _currency_total
    p = await db.get_player(int(user_id))
    inv = await db._get_player_items(int(user_id), 'nhan_khong_gian')
    return int(_currency_total(inv, int(p['linh_thach'] or 0))) if p else 0


async def _pay(db, user_id: int, cost: int) -> bool:
    """Trừ phí quy ra Linh Thạch, trả được bằng mọi loại tiền như shop. Không commit."""
    if cost <= 0:
        return True
    from src.services.city_service import _spend_currency_without_auto_upgrade
    p = await db.get_player(int(user_id))
    inv = await db._get_player_items(int(user_id), 'nhan_khong_gian')
    try:
        work, new_lt, _qty = _spend_currency_without_auto_upgrade(inv, int(p['linh_thach'] or 0), int(cost))
    except ValueError:
        return False
    await db._save_json_items(int(user_id), 'nhan_khong_gian', work, commit=False)
    await db._conn.execute('UPDATE nguoi_choi SET linh_thach=? WHERE user_id=?', (int(new_lt), int(user_id)))
    return True


async def _save(db, user_id: int, details: list[dict]):
    await db._conn.execute('UPDATE nguoi_choi SET linh_can=?,linh_can_chi_tiet_json=? WHERE user_id=?',
                           ('+'.join(d['he'] for d in details), json.dumps(details, ensure_ascii=False, separators=(',', ':')), int(user_id)))


async def _load(db, user_id: int) -> list[dict] | None:
    p = await db.get_player(int(user_id))
    if not p or not int(p['linh_can_da_thuc_tinh'] or 0):
        return None
    raw = db._json_list(p['linh_can_chi_tiet_json'])
    return [{'he': str(x.get('he', '')).lower(), 'do_tinh_khiet': int(x.get('do_tinh_khiet', 0) or 0)} for x in raw if isinstance(x, dict)]


async def nang_cap_linh_can(db, user_id: int, slot: int) -> tuple[bool, str]:
    async with player_lock(int(user_id)):
        details = await _load(db, user_id)
        if details is None:
            return False, 'Cần thức tỉnh Linh Căn trước.'
        if not 0 <= int(slot) < len(details):
            return False, 'Linh Căn không hợp lệ.'
        current = next((x for x in await db.get_linh_can_player(int(user_id)) if x['he'] == details[slot]['he']), None)
        up = UPGRADES.get(str(current['pham_chat'])) if current else None
        if not up:
            return False, 'Linh Căn này đã đạt Cực phẩm, không thể nâng thêm.'
        iid = item_id(details[slot]['he'], str(current['pham_chat']))
        if await db.dem_vat_pham(int(user_id), iid) < 1:
            return False, f"Cần 1 {item_name(details[slot]['he'], str(current['pham_chat']))} (rơi từ quái Thủ Lĩnh) để nâng phẩm."
        cost = await _price(db, up[2], up[3])
        if not await _pay(db, user_id, cost):
            await db._conn.rollback()
            return False, f'Cần {_vn(cost)} Linh Thạch (hoặc tiền tệ khác quy đổi) để nâng phẩm.'
        if not await db.tieu_hao_vat_pham(int(user_id), iid, 1):   # commit cả phí đã trừ
            await db._conn.rollback()
            return False, 'Không trừ được vật phẩm thăng bậc.'
        details[slot]['do_tinh_khiet'] = random.randint(*up[1])
        await _save(db, user_id, details)
        await db._conn.commit()
    await db.dong_bo_linh_thach_inventory(int(user_id))
    after = next((x for x in await db.get_linh_can_player(int(user_id)) if x['he'] == details[slot]['he']), {})
    return True, (f"Linh Căn {ELEMENTS.get(details[slot]['he'])} lên {after.get('pham_chat_ten', '')} "
                  f"(tinh khiết {details[slot]['do_tinh_khiet']}%), tốn {_vn(cost)} Linh Thạch.")


async def doi_he_linh_can(db, user_id: int, slot: int) -> tuple[bool, str]:
    async with player_lock(int(user_id)):
        details = await _load(db, user_id)
        if details is None:
            return False, 'Cần thức tỉnh Linh Căn trước.'
        if not 0 <= int(slot) < len(details):
            return False, 'Linh Căn không hợp lệ.'
        pool = [k for k in ELEMENTS if k not in {x['he'] for x in details}]
        if not pool:
            return False, 'Bạn đã đủ cả 5 hệ Linh Căn, không thể đổi hệ.'
        cost = await _price(db, CHANGE_KEY, CHANGE_DEFAULT)
        if not await _pay(db, user_id, cost):
            return False, f'Cần {_vn(cost)} Linh Thạch (hoặc tiền tệ khác quy đổi) để đổi hệ.'
        old = details[slot]['he']
        he_moi = random.choice(pool)
        details[slot]['he'] = he_moi
        await _save(db, user_id, details)
        await db._conn.commit()
    await db.dong_bo_linh_thach_inventory(int(user_id))
    return True, f'Linh Căn {ELEMENTS.get(old, old)} đã chuyển ngẫu nhiên thành {ELEMENTS[he_moi]}, tốn {_vn(cost)} Linh Thạch.'
