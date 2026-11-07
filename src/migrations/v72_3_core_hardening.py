from __future__ import annotations

import time

VERSION = 723


async def _safe_index(c, sql: str) -> None:
    try:
        await c.execute(sql)
    except Exception:
        # DB legacy có thể thiếu cột; index tối ưu không được làm hỏng startup.
        pass


async def init_v72_3(db):
    """V72.3 Core Hardening.

    Schema thay đổi rất nhẹ; phần chính của bản này nằm ở runtime/session/hot-path.
    Migration chỉ bổ sung index cho các lookup vận hành thường xuyên và ghi version.
    """
    c = db._conn
    await _safe_index(c, "CREATE INDEX IF NOT EXISTS idx_web_tai_khoan_last_ip ON web_tai_khoan(last_ip)")
    await _safe_index(c, "CREATE INDEX IF NOT EXISTS idx_nguoi_choi_last_online ON nguoi_choi(last_online DESC,user_id)")
    await _safe_index(c, "CREATE INDEX IF NOT EXISTS idx_nguoi_choi_retreating ON nguoi_choi(is_retreating,user_id)")
    await c.execute(
        'INSERT OR REPLACE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)',
        (VERSION, 'v72_3_core_hardening', int(time.time())),
    )
    await c.commit()
    return {'version': VERSION}
