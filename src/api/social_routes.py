from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import JSONResponse

from src.api.schemas import (
    EnemyBody, PrivateChatBody, RemoveRelationBody, SocialActionBody, SocialRequestBody,
    TradeEscrowBody, TradeItemBody, TradeRequestBody, WorldChatBody,
)
from src.services.social_service import (
    accept_request, chat_list, create_trade_request, mark_enemy, pending_requests,
    private_chat_contacts, private_chat_messages, reject_request, relationship_list,
    remove_relationship, respond_trade_request, search_players, send_chat,
    send_private_chat, send_request, trade_add_item, trade_cancel_session,
    trade_confirm, trade_inventory, trade_remove_item, trade_session_state, trade_sessions,
)


def build_social_router(db, session_resolver, quest_progress, realtime_hub):
    router = APIRouter()

    @router.get('/api/social/search')
    async def api_social_search(q: str = '', authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        return {'rows': await search_players(db, s['user_id'], q)}

    @router.get('/api/social/list/{loai}')
    async def api_social_list(loai: int, authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        if loai not in (0, 1, 2):
            raise HTTPException(400, 'Loại quan hệ không hợp lệ')
        return {
            'rows': await relationship_list(db, s['user_id'], loai),
            'requests': await pending_requests(db, s['user_id']),
        }

    @router.post('/api/social/request')
    async def api_social_request(body: SocialRequestBody, authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        ok, msg = await send_request(db, s['user_id'], body.target_id, body.loai_quan_he)
        if not ok:
            raise HTTPException(400, msg)
        await realtime_hub.send_user(int(body.target_id), {'type': 'social_update'})
        return {'ok': True, 'message': msg}

    @router.post('/api/social/accept')
    async def api_social_accept(body: SocialActionBody, authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        ok, msg = await accept_request(db, s['user_id'], body.request_id)
        if not ok:
            raise HTTPException(400, msg)
        await quest_progress(s['user_id'], 'ket_ban')
        return {'ok': True, 'message': msg}

    @router.post('/api/social/reject')
    async def api_social_reject(body: SocialActionBody, authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        await reject_request(db, s['user_id'], body.request_id)
        return {'ok': True, 'message': 'Đã từ chối yêu cầu.'}

    @router.post('/api/social/enemy')
    async def api_social_enemy(body: EnemyBody, authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        ok, msg = await mark_enemy(db, s['user_id'], body.target_id)
        if not ok:
            raise HTTPException(400, msg)
        return {'ok': True, 'message': msg}

    @router.post('/api/social/remove')
    async def api_social_remove(body: RemoveRelationBody, authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        ok, msg = await remove_relationship(db, s['user_id'], body.target_id, body.loai_quan_he)
        if not ok:
            raise HTTPException(400, msg)
        return {'ok': True, 'message': msg}

    @router.get('/api/chat/private/contacts')
    async def api_private_chat_contacts(authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        return {'rows': await private_chat_contacts(db, s['user_id'])}

    @router.get('/api/chat/private/{target_id}')
    async def api_private_chat_messages(target_id: int, after_id: int = 0, authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        try:
            return await private_chat_messages(db, s['user_id'], target_id, after_id)
        except ValueError as e:
            raise HTTPException(400, str(e))

    @router.post('/api/chat/private/{target_id}')
    async def api_private_chat_send(target_id: int, body: PrivateChatBody, authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        try:
            row = await send_private_chat(db, s['user_id'], target_id, body.noi_dung)
            await realtime_hub.send_user(int(target_id), {
                'type': 'private_chat_new',
                'from_user_id': int(s['user_id']),
                'from_name': str(s.get('name') or 'Đạo Hữu'),
                'row': row,
            })
            return {'ok': True, 'row': row}
        except ValueError as e:
            raise HTTPException(400, str(e))

    @router.get('/api/trade/inventory')
    async def api_trade_inventory(authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        return {'rows': await trade_inventory(db, s['user_id'])}

    @router.post('/api/trade/request')
    async def api_trade_request(body: TradeRequestBody, authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        try:
            sid = await create_trade_request(db, s['user_id'], body.target_id)
        except ValueError as e:
            raise HTTPException(400, str(e))
        await realtime_hub.send_user(int(body.target_id), {'type': 'trade_update', 'session_id': int(sid)})
        return {'ok': True, 'session_id': sid, 'message': 'Đã gửi yêu cầu giao dịch. Chờ đối phương chấp nhận.'}

    @router.get('/api/trade/sessions')
    async def api_trade_sessions(authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        return {'rows': await trade_sessions(db, s['user_id'])}

    @router.post('/api/trade/{session_id}/accept')
    async def api_trade_request_accept(session_id: int, authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        try:
            await respond_trade_request(db, s['user_id'], session_id, True)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {'ok': True, 'message': 'Đã chấp nhận. Phòng giao dịch đã mở.'}

    @router.post('/api/trade/{session_id}/reject')
    async def api_trade_request_reject(session_id: int, authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        try:
            await respond_trade_request(db, s['user_id'], session_id, False)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {'ok': True, 'message': 'Đã từ chối yêu cầu giao dịch.'}

    @router.get('/api/trade/session/{session_id}')
    async def api_trade_session(session_id: int, authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        state = await trade_session_state(db, s['user_id'], session_id)
        if not state:
            raise HTTPException(404, 'Không tìm thấy phiên giao dịch.')
        return {'ok': True, 'session': state}

    @router.post('/api/trade/session/{session_id}/item')
    async def api_trade_add_item(session_id: int, body: TradeItemBody, authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        try:
            await trade_add_item(db, s['user_id'], session_id, body.vp_key, body.quantity)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {'ok': True, 'message': 'Đã đặt vật phẩm vào ô giao dịch.'}

    @router.post('/api/trade/session/{session_id}/item/remove')
    async def api_trade_remove_item(session_id: int, body: TradeEscrowBody, authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        try:
            await trade_remove_item(db, s['user_id'], session_id, body.escrow_id)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {'ok': True, 'message': 'Đã lấy vật phẩm trở lại Giới Chỉ.'}

    @router.post('/api/trade/session/{session_id}/confirm')
    async def api_trade_confirm(session_id: int, authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        try:
            r = await trade_confirm(db, s['user_id'], session_id)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {'ok': True, **r, 'message': 'Giao dịch hoàn tất.' if r.get('completed') else 'Bạn đã xác nhận. Đang chờ đối phương.'}

    @router.post('/api/trade/session/{session_id}/leave')
    async def api_trade_leave(session_id: int, authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        try:
            await trade_cancel_session(db, s['user_id'], session_id)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return {'ok': True, 'message': 'Đã thoát giao dịch. Toàn bộ vật phẩm ký gửi đã được trả về Giới Chỉ.'}

    @router.get('/api/chat/world')
    async def api_world_chat(after_id: int = 0, authorization: str | None = Header(default=None)):
        session_resolver(authorization)
        rows = await chat_list(db, after_id=max(0, int(after_id or 0)), limit=60)
        latest_id = max([int(x.get('id', 0)) for x in rows], default=after_id)
        return JSONResponse(
            {'rows': rows, 'latest_id': latest_id},
            headers={'Cache-Control': 'no-store, no-cache, must-revalidate'},
        )

    @router.post('/api/chat/world')
    async def api_world_chat_send(body: WorldChatBody, authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        ok, msg = await send_chat(db, s['user_id'], body.noi_dung)
        if not ok:
            raise HTTPException(400, msg)
        await realtime_hub.broadcast({'type': 'world_chat_new', 'from_user_id': int(s['user_id'])})
        # Không trả lại cả 60 tin nhắn sau mỗi lần gửi; frontend chỉ lấy delta cần thiết.
        return {'ok': True, 'message': msg}

    return router
