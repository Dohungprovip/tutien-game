"""V120 · Vận hành: ghi IP lúc đăng ký để giới hạn tạo tài khoản hàng loạt. Chạy lại nhiều lần vẫn an toàn."""
import time

VERSION = 120


async def init_v120(db):
    c = db._conn
    cols = {r['name'] for r in await (await c.execute('PRAGMA table_info(web_tai_khoan)')).fetchall()}
    if 'reg_ip' not in cols:
        await c.execute("ALTER TABLE web_tai_khoan ADD COLUMN reg_ip TEXT NOT NULL DEFAULT ''")
        # Tài khoản cũ chưa ghi IP đăng ký: lấy IP đăng nhập gần nhất làm gần đúng.
        await c.execute("UPDATE web_tai_khoan SET reg_ip=COALESCE(last_ip,'') WHERE reg_ip=''")
    await c.execute('CREATE INDEX IF NOT EXISTS idx_web_tai_khoan_reg_ip ON web_tai_khoan(reg_ip, created_at)')
    await c.execute('CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY,name TEXT NOT NULL,applied_at INTEGER NOT NULL)')
    await c.execute('INSERT OR IGNORE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)', (VERSION, 'van_hanh', int(time.time())))
    await c.commit()
