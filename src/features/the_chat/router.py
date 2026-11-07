from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from .service import the_chat_payload, thuc_tinh_the_chat, chuyen_the_chat, tien_hoa_the_chat


class TheChatTargetBody(BaseModel):
    target_id: int = Field(gt=0)


def build_the_chat_router(db, session_resolver, quest_progress=None) -> APIRouter:
    router = APIRouter(prefix="/api/the-chat", tags=["the-chat"])

    @router.get("")
    async def get_the_chat(authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        return await the_chat_payload(db, int(s["user_id"]))

    @router.post("/thuc-tinh")
    async def awaken_the_chat(authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        row, err = await thuc_tinh_the_chat(db, int(s["user_id"]))
        if err:
            raise HTTPException(400, err)
        # Bảo đảm Thể Chất thức tỉnh lần đầu được ghi vào kho sở hữu.
        await db._conn.execute(
            "INSERT OR IGNORE INTO nguoi_choi_the_chat_so_huu(user_id,the_chat_id,acquired_at,source) VALUES(?,?,strftime('%s','now'),'awaken')",
            (int(s["user_id"]), int(row["id"])),
        )
        await db._conn.commit()
        if quest_progress:
            try:
                await quest_progress(int(s["user_id"]), "thuc_tinh_the_chat")
            except Exception:
                pass
        payload = await the_chat_payload(db, int(s["user_id"]))
        payload["message"] = f"Thức tỉnh thành công: {row['ten']} · {row['ten_pham_chat']}."
        return payload

    @router.post("/chuyen-doi")
    async def switch_the_chat(body: TheChatTargetBody, authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        ok, msg = await chuyen_the_chat(db, int(s["user_id"]), int(body.target_id))
        if not ok:
            raise HTTPException(400, msg)
        payload = await the_chat_payload(db, int(s["user_id"]))
        payload["message"] = msg
        return payload

    @router.post("/tien-hoa")
    async def evolve_the_chat(body: TheChatTargetBody, authorization: str | None = Header(default=None)):
        s = session_resolver(authorization)
        ok, msg = await tien_hoa_the_chat(db, int(s["user_id"]), int(body.target_id))
        if not ok:
            raise HTTPException(400, msg)
        payload = await the_chat_payload(db, int(s["user_id"]))
        payload["message"] = msg
        return payload

    return router
