from __future__ import annotations
import time
from src.features.skill_system.service import init_skill_system
VERSION=68
async def init_v68(db):
    await init_skill_system(db)
    await db._conn.execute('CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY,name TEXT NOT NULL,applied_at INTEGER NOT NULL)')
    await db._conn.execute('INSERT OR REPLACE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)',(VERSION,'skill_system_toan_dien',int(time.time())))
    await db._conn.commit()
    return {'version':VERSION}
