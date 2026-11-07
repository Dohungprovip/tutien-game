"""V125 · Chuẩn hóa văn bản trong DB (chạy một lần, cờ trong cau_hinh).

- Thuật ngữ chỉ số thống nhất với giao diện: Chiến lực / Phòng ngự / Khí huyết / Thân pháp / Khí vận
  (DB cũ lẫn ATK, DEF, HP, Tốc độ, May mắn).
- Mô tả kỹ năng: câu chữ yêu cầu thống nhất, Nội năng và Hồi chiêu khớp số thật, bị động có dòng Hồi chiêu,
  kỹ năng khống chế không hiện hệ số vô nghĩa.
- Mô tả Bí Tịch đồng bộ lại từ chính kỹ năng (trước đó hệ số/nội năng trong sách lệch số thật).
- Sửa tên thiếu dấu: "Thien Dao" -> "Thiên Đạo".
"""
from __future__ import annotations

import re
import time

VERSION = 125
FLAG_KEY = 'v125_chuan_hoa_van_ban'

TERMS = (
    (r'\bATK\b', 'Chiến lực'),
    (r'\bDEF\b', 'Phòng ngự'),
    (r'\bHP\b', 'Khí huyết'),
    (r'Tốc độ', 'Thân pháp'),
    (r'May mắn', 'Khí vận'),
)

# (bảng, cột) chứa mô tả hiển thị cho người chơi.
TEXT_COLUMNS = (
    ('vat_pham_dinh_nghia', 'mo_ta'),
    ('ky_nang_dinh_nghia', 'mo_ta'),
    ('the_chat', 'mo_ta'),
    ('bicanh_buff_dinh_nghia', 'mo_ta'),
    ('linh_thu_ky_nang', 'mo_ta'),
    ('cau_hinh_gia_shop_chi_so', 'mo_ta'),
    ('su_kien_server', 'mo_ta'),
    ('hieu_ung_chien_dau', 'mo_ta'),
    ('vat_pham_chi_so', 'mo_ta'),
    ('dan_duoc_cong_thuc', 'mo_ta'),
)


def fix_terms(text: str) -> str:
    text = re.sub(r'([Kk]hí huyết)/HP', r'\1', text)
    for pat, rep in TERMS:
        text = re.sub(pat, rep, text)
    return text


def fix_wording(text: str) -> str:
    text = text.replace('Linh Căn cần: Không yêu cầu Linh Căn để học', 'Linh Căn cần: Không yêu cầu')
    text = re.sub(r'Linh Căn cần: Cần (.+?) để học', r'Linh Căn cần: \1', text)
    text = text.replace('Cảnh giới cần:', 'Cảnh giới học:')
    # Kỹ năng khống chế luôn làm đối thủ mất lượt, hệ số không có tác dụng nên không hiển thị.
    text = re.sub(r'Dùng [^\n×]+×[\d.,]+ để khống chế đối thủ', 'Khống chế đối thủ 1 lượt', text)
    return text


async def _tables(db) -> set[str]:
    rows = await (await db._conn.execute("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()
    return {str(r['name']) for r in rows}


async def _columns(db, table: str) -> set[str]:
    return {str(r['name']) for r in await (await db._conn.execute(f'PRAGMA table_info({table})')).fetchall()}


async def _normalize_terms(db, tables: set[str]) -> int:
    changed = 0
    for table, col in TEXT_COLUMNS:
        if table not in tables or col not in await _columns(db, table):
            continue
        rows = await (await db._conn.execute(f'SELECT rowid AS rid,{col} AS v FROM {table} WHERE {col} IS NOT NULL')).fetchall()
        for r in rows:
            old = str(r['v'])
            new = fix_terms(old)
            if new != old:
                await db._conn.execute(f'UPDATE {table} SET {col}=? WHERE rowid=?', (new, r['rid']))
                changed += 1
    return changed


async def _fix_skills(db) -> int:
    changed = 0
    rows = await (await db._conn.execute(
        'SELECT key,mo_ta,noinang,hoi_chieu,loai_kn FROM ky_nang_dinh_nghia')).fetchall()
    for r in rows:
        old = str(r['mo_ta'] or '')
        text = fix_wording(fix_terms(old))
        # Nội năng và Hồi chiêu phải khớp số thật dùng trong chiến đấu.
        text = re.sub(r'(Nội năng tiêu hao: )\d[\d.,]*', lambda m: f"{m.group(1)}{int(r['noinang'] or 0)}", text)
        if 'Hồi chiêu:' in text:
            text = re.sub(r'(Hồi chiêu: )\d+', lambda m: f"{m.group(1)}{int(r['hoi_chieu'] or 0)}", text)
        elif int(r['loai_kn'] or 0) == 1 and int(r['hoi_chieu'] or 0) > 0 and 'Kích hoạt:' in text:
            text = text.replace('Kích hoạt:', f"Hồi chiêu: {int(r['hoi_chieu'])} lượt\nKích hoạt:", 1)
        if text != old:
            await db._conn.execute('UPDATE ky_nang_dinh_nghia SET mo_ta=? WHERE key=?', (text, r['key']))
            changed += 1
    return changed


async def _fix_names(db) -> int:
    changed = 0
    for table, col, old, new in (
        ('ky_nang_dinh_nghia', 'ten', 'Thien Dao', 'Thiên Đạo'),
        ('vat_pham_dinh_nghia', 'ten', 'Võ Kinh Thien Dao', 'Võ Kinh Thiên Đạo'),
    ):
        cur = await db._conn.execute(f'UPDATE {table} SET {col}=? WHERE {col}=?', (new, old))
        changed += int(cur.rowcount or 0)
    return changed


async def _sync_books(db) -> int:
    """Mô tả Bí Tịch = "Dùng để học: <tên kỹ năng>" + mô tả hiện tại của kỹ năng."""
    changed = 0
    rows = await (await db._conn.execute(
        '''SELECT v.id_vp,v.mo_ta AS bm,k.ten AS kt,k.mo_ta AS km
           FROM vat_pham_dinh_nghia v JOIN ky_nang_dinh_nghia k ON k.key=v.ky_nang_key''')).fetchall()
    for r in rows:
        old = str(r['bm'] or '')
        if old.startswith('Dùng để học:') or old.startswith('Linh Căn cần:'):
            new = f"Dùng để học: {r['kt']}\n{r['km']}"
        else:
            new = fix_wording(old)          # sách nhiệm vụ có phần chữ riêng: chỉ sửa câu chữ
        if new != old:
            await db._conn.execute('UPDATE vat_pham_dinh_nghia SET mo_ta=? WHERE id_vp=?', (new, r['id_vp']))
            changed += 1
    return changed


async def init_v125(db):
    c = db._conn
    flag = await (await c.execute('SELECT value FROM cau_hinh WHERE key=?', (FLAG_KEY,))).fetchone()
    if flag and str(flag['value']) == '1':
        return {'version': VERSION, 'skipped': True}
    tables = await _tables(db)
    stats = {}
    if 'ky_nang_dinh_nghia' in tables:
        stats['ten'] = await _fix_names(db)
    stats['thuat_ngu'] = await _normalize_terms(db, tables)
    if 'ky_nang_dinh_nghia' in tables:
        stats['ky_nang'] = await _fix_skills(db)
        if 'vat_pham_dinh_nghia' in tables:
            stats['sach'] = await _sync_books(db)
    await c.execute('INSERT INTO cau_hinh(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (FLAG_KEY, '1'))
    await c.execute('INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)',
                    (VERSION, 'chuan_hoa_van_ban', int(time.time())))
    await c.commit()
    return {'version': VERSION, **stats}
