"""API /api/thien-phu: xem bảng, học một bậc, tẩy điểm."""
from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from src.services.game_service import player_payload
from .service import thien_phu_payload, learn_thien_phu, reset_thien_phu, set_muon_dao

router = APIRouter()

# Gắn từ src/api/app.py (bind_features) để module không import ngược app.py.
db = None
_session = None


def bind(*, db, session):
    globals().update(db=db, _session=session)


class ThienPhuLearnBody(BaseModel):
    key: str = Field(min_length=1, max_length=32)


@router.get('/api/thien-phu')
async def get_thien_phu(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    return await thien_phu_payload(db, int(s['user_id']))


@router.post('/api/thien-phu/hoc')
async def learn(body: ThienPhuLearnBody, authorization: str | None = Header(default=None)):
    s = _session(authorization)
    ok, msg = await learn_thien_phu(db, int(s['user_id']), body.key)
    if not ok:
        raise HTTPException(400, msg)
    return {'ok': True, 'message': msg, 'thien_phu': await thien_phu_payload(db, int(s['user_id'])),
            'player': await player_payload(db, int(s['user_id']), s['name'])}


class MuonDaoBody(BaseModel):
    branch: str = Field(min_length=1, max_length=32)


@router.post('/api/thien-phu/muon-dao')
async def muon_dao(body: MuonDaoBody, authorization: str | None = Header(default=None)):
    s = _session(authorization)
    ok, msg = await set_muon_dao(db, int(s['user_id']), body.branch)
    if not ok:
        raise HTTPException(400, msg)
    return {'ok': True, 'message': msg, 'thien_phu': await thien_phu_payload(db, int(s['user_id']))}


@router.post('/api/thien-phu/tay')
async def reset(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    ok, msg = await reset_thien_phu(db, int(s['user_id']))
    if not ok:
        raise HTTPException(400, msg)
    return {'ok': True, 'message': msg, 'thien_phu': await thien_phu_payload(db, int(s['user_id'])),
            'player': await player_payload(db, int(s['user_id']), s['name'])}
