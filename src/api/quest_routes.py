from fastapi import Header, HTTPException
from pydantic import BaseModel, Field
from src.services.quest_service import progress_event
from src.services.quest_service import get_quest_payload, claim_quest


def register_quest_routes(app, db, session_getter):
    @app.get('/api/quests')
    async def api_quests(authorization: str | None = Header(default=None)):
        s = session_getter(authorization)
        return await get_quest_payload(db, s['user_id'])

    @app.post('/api/quests/ui-event')
    async def api_quest_ui_event(body: QuestUiEventBody, authorization: str | None = Header(default=None)):
        s = session_getter(authorization)
        if body.event not in {'mo_gioi_chi'}:
            raise HTTPException(400, 'Sự kiện UI không hợp lệ.')
        await progress_event(db, s['user_id'], body.event, 1, body.data or {})
        return {'ok': True}

    @app.post('/api/quests/{quest_id}/claim')
    async def api_quest_claim(quest_id: int, authorization: str | None = Header(default=None)):
        s = session_getter(authorization)
        try:
            return await claim_quest(db, s['user_id'], quest_id)
        except ValueError as e:
            raise HTTPException(400, str(e))


class QuestUiEventBody(BaseModel):
    event: str = Field(min_length=1,max_length=50)
    data: dict = Field(default_factory=dict)
