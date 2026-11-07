from fastapi import APIRouter

from src.core import config


def build_system_router(db, hub):
    router = APIRouter()

    @router.get('/health')
    async def health():
        return {'ok': True, 'service': 'tutien'}

    @router.get('/ready')
    async def ready():
        row = await (await db._conn.execute('SELECT 1 AS ok')).fetchone()
        return {
            'ok': bool(row and int(row['ok']) == 1),
            'database': 'ok',
            'journal_mode': str(getattr(db, 'journal_mode', 'unknown')),
            'realtime_users': await hub.online_users(),
            'realtime_connections': await hub.online_connections(),
        }

    @router.get('/api/tra-cuu')
    async def tra_cuu():
        # V108: link bảng tra cứu cho nút trong game (rỗng thì ẩn nút).
        url = str(getattr(config, 'TRA_CUU_URL', '') or '')
        return {'url': url if url.startswith('https://') else ''}

    return router
