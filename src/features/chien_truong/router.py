"""API Hành Tẩu: cây bản đồ Lịch Luyện, Truyền Tống, Chiến Trường, Tổ Đội."""
from __future__ import annotations

import math
import time

from fastapi import APIRouter, Header, HTTPException

from src.api.schemas import MapMoveBody, ChienTruongPosBody, ChienTruongAttackBody, TargetUserBody, PartyInviteIdBody
from src.services.game_service import player_payload
from src.services.pvp_service import start_direct_battle
from src.features.ky_ngo.service import maybe_trigger_ky_ngo
from src.features.chien_truong.service import (
    field_monsters as bf_field_monsters, teleport_status as bf_teleport_status, start_teleport as bf_start_teleport,
    finish_teleport as bf_finish_teleport, cancel_teleport as bf_cancel_teleport, party_of, party_invites_for,
    party_invite, party_accept, party_decline, party_leave, party_kick,
    presence_info as bf_presence_info, current_battlefield_map as bf_current_map,
    MAX_QUAI as BF_MAX_QUAI, RESPAWN_SECONDS as BF_RESPAWN_SECONDS, ATTACK_RANGE as BF_ATTACK_RANGE,
)
from src.features.combat.engine import _dang_bicanh
from src.features.chien_truong import engine as E
from src.features.chien_truong.engine import (
    BF_PRESENCE, _bf_config, _party_payload, _bf_join_presence, _bf_start_battle, _bf_respond, _bf_name,
    _bf_refresh_party_presence, _bf_send, _bf_public_map,
)

router = APIRouter()


# ------------------------------------------------------------------ phụ thuộc
# Gắn từ src/api/app.py lúc khởi động (bind_features) để module không import ngược app.py.
db = None
_session = None
_quest_progress = None


def bind(*, db, session, quest_progress):
    globals().update(db=db, _session=session, _quest_progress=quest_progress)


@router.get("/api/lich-luyen")
async def lich_luyen(authorization: str | None = Header(default=None)):
    s=_session(authorization); data=await db.get_lich_luyen(s["user_id"])
    data['truyen_tong']=await bf_teleport_status(db,s["user_id"])
    return data

@router.get("/api/lich-luyen/map/{ban_do_id}")
async def lich_luyen_map(ban_do_id:int, authorization: str | None = Header(default=None)):
    s=_session(authorization); m=await db.get_ban_do(ban_do_id)
    if not m: raise HTTPException(404,"Không tìm thấy bản đồ")
    ct=None
    if int(m['loai_map'])==1:
        # V104: quái dùng chung của Chiến Trường (tối đa 20 con, 1 Thủ Lĩnh cùng lúc).
        field=await bf_field_monsters(db,ban_do_id); alive=[x for x in field if x.get('alive')]
        counts={}
        for x in alive: counts[int(x['id'])]=counts.get(int(x['id']),0)+1
        kinds=[]
        for q in await db.get_quai_ban_do(ban_do_id):
            kinds.append({'id':int(q['id']),'ten':q['ten'],'type':int(q['type'] or 0),'canh_gioi':int(q['canh_gioi'] or 1),'tang':int(q['tang'] or 1),
                          'hp':int(q['hp'] or 0),'noi_nang':int(q['noi_nang'] or 0),'atk':int(q['atk'] or 0),'def':int(q['def'] or 0),'toc_do':int(q['toc_do'] or 0),
                          'dang_xuat_hien':counts.get(int(q['id']),0)})
        ct={'tong_o':BF_MAX_QUAI,'so_quai':len(alive),'dang_giao_chien':sum(1 for x in alive if x.get('busy')),
            'co_thu_linh':any(int(x.get('type') or 0)==2 for x in alive),'nguoi_choi':len(BF_PRESENCE.users(ban_do_id)),'loai_quai':kinds}
    return {"map":dict(m),"quai":[],"chien_truong":ct,"respawn_seconds":BF_RESPAWN_SECONDS,
            "dang_o_day":int((await db.get_player(s["user_id"]))["ban_do_hien_tai_id"] or 0)==ban_do_id,
            "truyen_tong":await bf_teleport_status(db,s["user_id"])}


@router.post("/api/di-chuyen")
async def di_chuyen(body:MapMoveBody, authorization: str | None = Header(default=None)):
    s=_session(authorization); p=await db.get_player(s["user_id"])
    if p and p["is_retreating"]: raise HTTPException(400,"Đang Bế Quan, không thể di chuyển.")
    if await db.get_chien_dau_state(s["user_id"]): raise HTTPException(400,"Đang chiến đấu, không thể di chuyển.")
    if await _dang_bicanh(s["user_id"]): raise HTTPException(400,"Đang ở trong Bí Cảnh, không thể di chuyển.")
    # V104: di chuyển giữa các bản đồ là Truyền Tống có thời gian chờ.
    try: tp=await bf_start_teleport(db,s["user_id"],body.ban_do_id)
    except ValueError as e: raise HTTPException(400,str(e))
    BF_PRESENCE.leave(s["user_id"])
    return {"ok":True,"teleporting":True,"truyen_tong":tp,"message":f"Trận pháp truyền tống khởi động · tới {tp['den_ten']} sau {tp['tong_giay']} giây."}

@router.get("/api/di-chuyen/trang-thai")
async def di_chuyen_trang_thai(authorization: str | None = Header(default=None)):
    s=_session(authorization); return {"truyen_tong":await bf_teleport_status(db,s["user_id"])}

@router.post("/api/di-chuyen/hoan-tat")
async def di_chuyen_hoan_tat(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try: ok,msg,tp=await bf_finish_teleport(db,s["user_id"])
    except ValueError as e: raise HTTPException(400,str(e))
    if not ok: raise HTTPException(400,msg)
    await _quest_progress(s["user_id"],"di_chuyen")
    return {"ok":True,"message":msg,"ban_do_id":tp['den_ban_do_id'],"den_loai_map":tp['den_loai_map'],"player":await player_payload(db,s["user_id"],s["name"]),"ky_ngo":await maybe_trigger_ky_ngo(db,s["user_id"],"di_chuyen")}

@router.post("/api/di-chuyen/huy")
async def di_chuyen_huy(authorization: str | None = Header(default=None)):
    s=_session(authorization); ok=await bf_cancel_teleport(db,s["user_id"])
    return {"ok":True,"message":"Đã hủy truyền tống." if ok else "Không có truyền tống nào."}


# ----- HTTP API Chiến Trường -----
@router.get('/api/chien-truong')
async def api_chien_truong(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    uid = int(s['user_id'])
    tp = await bf_teleport_status(db, uid)
    m = await bf_current_map(db, uid)
    base = {'config': _bf_config(), 'truyen_tong': tp, 'now': int(time.time()), **await _party_payload(uid)}
    if not m or tp:
        BF_PRESENCE.leave(uid)
        return {'ok': False, 'message': 'Đang truyền tống.' if tp else 'Bạn đang ở khu vực an toàn. Hãy di chuyển tới bản đồ chiến đấu.', **base}
    e = _bf_join_presence(uid, int(m['id']), await bf_presence_info(db, uid))
    await E._bf_heal_stale_state(uid)
    return {'ok': True, 'map': _bf_public_map(m), 'me': {'x': e['x'], 'y': e['y']}, 'players': BF_PRESENCE.snapshot(int(m['id'])),
            'monsters': await E.BF_RUNTIME.live_monsters(int(m['id'])), 'battle_active': bool(await db.get_chien_dau_state(uid)), **base}


@router.post('/api/chien-truong/vi-tri')
async def api_chien_truong_vi_tri(body: ChienTruongPosBody, authorization: str | None = Header(default=None)):
    """Dự phòng khi WebSocket không khả dụng."""
    s = _session(authorization)
    e, corrected = BF_PRESENCE.move(s['user_id'], body.x, body.y)
    if e is None:
        raise HTTPException(400, 'Bạn chưa ở trong Chiến Trường.')
    e['seen'] = time.monotonic()
    aggro = await E.BF_RUNTIME.check_aggro(s['user_id'])
    return {'ok': True, 'x': e['x'], 'y': e['y'], 'corrected': corrected, 'aggro': aggro}


@router.post('/api/chien-truong/tan-cong')
async def api_chien_truong_tan_cong(body: ChienTruongAttackBody, authorization: str | None = Header(default=None)):
    s = _session(authorization)
    tid, log = await _bf_start_battle(int(s['user_id']), int(body.slot_no))
    out = await _bf_respond(s, tid, log)
    out['message'] = log[0]
    return out


@router.post('/api/chien-truong/khieu-chien')
async def api_chien_truong_khieu_chien(body: TargetUserBody, authorization: str | None = Header(default=None)):
    s = _session(authorization)
    uid, target = int(s['user_id']), int(body.target_id)
    if uid == target:
        raise HTTPException(400, 'Không thể tự khiêu chiến chính mình.')
    m = await bf_current_map(db, uid)
    if not m:
        raise HTTPException(400, 'Chỉ có thể giao đấu trên bản đồ chiến đấu.')
    tp = await db.get_player(target)
    if not tp or int(tp['ban_do_hien_tai_id'] or 0) != int(m['id']):
        raise HTTPException(400, 'Đối phương không còn ở bản đồ này.')
    if await bf_teleport_status(db, uid) or await bf_teleport_status(db, target):
        raise HTTPException(400, 'Không thể ra tay khi đang truyền tống.')
    party = await party_of(db, uid)
    if party and any(int(x['user_id']) == target for x in party['members']):
        raise HTTPException(400, 'Không thể ra tay với đồng đội.')
    m1, p1 = BF_PRESENCE.get(uid)
    m2, p2 = BF_PRESENCE.get(target)
    if p1 is None or p2 is None or m1 != m2:
        raise HTTPException(400, 'Đối phương không còn trong tầm nhìn.')
    if math.hypot(float(p1['x']) - float(p2['x']), float(p1['y']) - float(p2['y'])) > BF_ATTACK_RANGE + 30:
        raise HTTPException(400, 'Còn quá xa đối phương, hãy tiến lại gần hơn.')
    try:
        battle = await start_direct_battle(db, uid, target)
    except ValueError as e:
        raise HTTPException(400, str(e))
    BF_PRESENCE.set_info(uid, busy='pvp')
    BF_PRESENCE.set_info(target, busy='pvp')
    await E.REALTIME.send_user(target, {'type': 'pvp_challenged', 'from_id': uid, 'from_name': await _bf_name(uid, s['name'])})
    return {'ok': True, 'status': 'matched', 'battle': battle, 'message': f"Đã ra tay với {tp['ten']}!"}


# ----- HTTP API Tổ Đội -----
@router.get('/api/to-doi')
async def api_to_doi(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    return await _party_payload(s['user_id'])


@router.post('/api/to-doi/moi')
async def api_to_doi_moi(body: TargetUserBody, authorization: str | None = Header(default=None)):
    s = _session(authorization)
    try:
        party = await party_invite(db, s['user_id'], body.target_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    await _bf_refresh_party_presence([s['user_id']])
    await _bf_send([body.target_id], {'type': 'party_invite', 'from_id': int(s['user_id']), 'from_name': await _bf_name(s['user_id'], s['name'])})
    target = await db.get_player(body.target_id)
    return {'ok': True, 'message': f"Đã gửi lời mời Tổ Đội tới {target['ten'] if target else 'đạo hữu'}.", 'party': party,
            'invites': await party_invites_for(db, s['user_id'])}


@router.post('/api/to-doi/chap-nhan')
async def api_to_doi_chap_nhan(body: PartyInviteIdBody, authorization: str | None = Header(default=None)):
    s = _session(authorization)
    try:
        party = await party_accept(db, s['user_id'], body.invite_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    ids = [x['user_id'] for x in party['members']]
    await _bf_refresh_party_presence(ids)
    await _bf_send([x for x in ids if int(x) != int(s['user_id'])], {'type': 'party_update', 'message': f"{await _bf_name(s['user_id'], s['name'])} đã gia nhập Tổ Đội."})
    return {'ok': True, 'message': 'Đã gia nhập Tổ Đội.', **await _party_payload(s['user_id'])}


@router.post('/api/to-doi/tu-choi')
async def api_to_doi_tu_choi(body: PartyInviteIdBody, authorization: str | None = Header(default=None)):
    s = _session(authorization)
    inviter = await party_decline(db, s['user_id'], body.invite_id)
    if inviter:
        await _bf_send([inviter], {'type': 'party_update', 'message': f"{await _bf_name(s['user_id'], s['name'])} đã từ chối lời mời Tổ Đội."})
    return {'ok': True, 'message': 'Đã từ chối lời mời.', **await _party_payload(s['user_id'])}


@router.post('/api/to-doi/roi')
async def api_to_doi_roi(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    try:
        notify = await party_leave(db, s['user_id'])
    except ValueError as e:
        raise HTTPException(400, str(e))
    await _bf_refresh_party_presence(notify)
    await _bf_send([x for x in notify if int(x) != int(s['user_id'])], {'type': 'party_update', 'message': f"{await _bf_name(s['user_id'], s['name'])} đã rời Tổ Đội."})
    return {'ok': True, 'message': 'Đã rời Tổ Đội.', **await _party_payload(s['user_id'])}


@router.post('/api/to-doi/kick')
async def api_to_doi_kick(body: TargetUserBody, authorization: str | None = Header(default=None)):
    s = _session(authorization)
    try:
        notify = await party_kick(db, s['user_id'], body.target_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    await _bf_refresh_party_presence(notify)
    await _bf_send([x for x in notify if int(x) != int(s['user_id'])], {'type': 'party_update', 'message': 'Đội Trưởng đã điều chỉnh Tổ Đội.'})
    return {'ok': True, 'message': 'Đã mời thành viên rời đội.', **await _party_payload(s['user_id'])}
