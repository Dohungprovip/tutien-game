from __future__ import annotations

import asyncio
import logging
import time
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

LOGGER = logging.getLogger("tutien.realtime")

WS_RATE = 25.0        # tin/giây được phép trung bình
WS_BURST = 40         # dồn tối đa
WS_DROP_LIMIT = 200   # số tin bị bỏ trong 10 giây trước khi đóng kết nối


def build_realtime_router(session_store, hub, handlers=None, on_disconnect=None):
    """`handlers`: {loai_tin: async fn(user_id, msg)} cho tin client gửi lên (V104 Chiến Trường).
    `on_disconnect`: async fn(user_id) khi người chơi không còn socket nào mở."""
    router = APIRouter()
    handlers = handlers or {}

    @router.websocket('/ws/realtime')
    async def realtime_socket(websocket: WebSocket):
        await websocket.accept()
        user_id = 0
        try:
            # Không truyền session token trên URL để tránh token xuất hiện trong access log.
            first = await asyncio.wait_for(websocket.receive_json(), timeout=6)
            if str(first.get('type') or '') != 'auth':
                await websocket.send_json({'type': 'error', 'message': 'Thiếu xác thực.'})
                await websocket.close(code=4401)
                return
            token = str(first.get('token') or '')
            session = session_store.get(token)
            if not session:
                await websocket.send_json({'type': 'error', 'message': 'Phiên đăng nhập không hợp lệ.'})
                await websocket.close(code=4401)
                return
            user_id = int(session['user_id'])
            await hub.connect(user_id, websocket)
            await websocket.send_json({'type': 'ready', 'user_id': user_id})

            # V108: token bucket mỗi kết nối: ~25 tin/giây, dồn tối đa 40 (client thật gửi vị trí ~11 lần/giây).
            # Tin vượt mức bị bỏ qua; vượt liên tục 200 tin trong 10 giây thì đóng kết nối.
            tokens, last, dropped, drop_since = float(WS_BURST), time.monotonic(), 0, time.monotonic()
            while True:
                msg = await websocket.receive_json()
                now = time.monotonic()
                tokens = min(float(WS_BURST), tokens + (now - last) * WS_RATE)
                last = now
                if tokens < 1.0:
                    if now - drop_since > 10:
                        dropped, drop_since = 0, now
                    dropped += 1
                    if dropped > WS_DROP_LIMIT:
                        LOGGER.warning('Đóng WebSocket vì gửi tin quá nhanh (user_id=%s)', user_id)
                        await websocket.close(code=4429)
                        return
                    continue
                tokens -= 1.0
                if not isinstance(msg, dict):
                    continue
                msg_type = str(msg.get('type') or '')
                if msg_type == 'ping':
                    await websocket.send_json({'type': 'pong'})
                elif msg_type in handlers:
                    try:
                        await handlers[msg_type](user_id, msg)
                    except Exception:
                        LOGGER.exception('Xử lý tin realtime %s lỗi (user_id=%s)', msg_type, user_id)
        except (WebSocketDisconnect, asyncio.TimeoutError):
            pass
        except Exception:
            try:
                await websocket.close(code=1011)
            except Exception:
                pass
        finally:
            if user_id:
                await hub.disconnect(user_id, websocket)
                if on_disconnect and not await hub.has_user(user_id):
                    try:
                        await on_disconnect(user_id)
                    except Exception:
                        LOGGER.exception('on_disconnect lỗi (user_id=%s)', user_id)

    return router
