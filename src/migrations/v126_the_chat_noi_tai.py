"""V126 · Ghi nội tại chiến đấu của Thể Chất Thượng phẩm vào mô tả Thể Chất. Chạy lại an toàn."""
import time

VERSION = 126
MARK = 'Nội tại'


def noi_tai_text(special: dict) -> str:
    return f" · {MARK} {special['name']}: {special['desc']}"


async def init_v126(db):
    from src.features.thien_phu.skills import THE_CHAT_SKILLS
    c = db._conn
    cols = {str(r['name']) for r in await (await c.execute('PRAGMA table_info(the_chat)')).fetchall()}
    if 'mo_ta' not in cols:
        return {'version': VERSION, 'skipped': True}
    changed = 0
    for key, special in THE_CHAT_SKILLS.items():
        row = await (await c.execute('SELECT id,mo_ta FROM the_chat WHERE key=?', (key,))).fetchone()
        if not row or MARK in str(row['mo_ta'] or ''):
            continue
        await c.execute('UPDATE the_chat SET mo_ta=? WHERE id=?', (str(row['mo_ta'] or '').rstrip() + noi_tai_text(special), int(row['id'])))
        changed += 1
    await c.execute('INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)', (VERSION, 'the_chat_noi_tai', int(time.time())))
    await c.commit()
    return {'version': VERSION, 'changed': changed}
