import hashlib
import hmac
import os
import secrets
import sqlite3
from pathlib import Path

from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from database import Database
from game_service import player_payload, cultivate, breakthrough, fight, inventory, shop_items

BASE = Path(__file__).resolve().parent
DB_PATH = BASE / "tutien.db"
SESSIONS: dict[str, dict] = {}

app = FastAPI(title="Tu Tiên Giới Web Game", version="1.0")
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")

db = Database(str(DB_PATH))


class AuthBody(BaseModel):
    username: str = Field(min_length=3, max_length=20, pattern=r"^[A-Za-z0-9_\-]+$")
    password: str = Field(min_length=4, max_length=64)


class KeyBody(BaseModel):
    key: str


def _ensure_web_tables():
    con = sqlite3.connect(DB_PATH)
    con.execute("""CREATE TABLE IF NOT EXISTS web_tai_khoan(
        username TEXT PRIMARY KEY COLLATE NOCASE,
        user_id INTEGER NOT NULL UNIQUE,
        salt TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        created_at INTEGER NOT NULL DEFAULT (strftime('%s','now'))
    )""")
    con.commit(); con.close()


def _hash_password(password: str, salt_hex: str) -> str:
    salt = bytes.fromhex(salt_hex)
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 160_000).hex()


def _new_user_id(username: str) -> int:
    digest = hashlib.sha256(("web:" + username.lower()).encode()).digest()
    # IDs web nằm vùng dương lớn, ổn với SQLite INTEGER / Telegram IDs cũ.
    return 3_000_000_000 + int.from_bytes(digest[:4], "big")


def _session(auth: str | None) -> dict:
    if not auth or not auth.startswith("Bearer "):
        raise HTTPException(401, "Chưa đăng nhập")
    token = auth[7:]
    s = SESSIONS.get(token)
    if not s:
        raise HTTPException(401, "Phiên đăng nhập không hợp lệ")
    return s


@app.on_event("startup")
async def startup():
    _ensure_web_tables()
    await db.connect()


@app.on_event("shutdown")
async def shutdown():
    await db.close()


@app.get("/")
async def index():
    return FileResponse(BASE / "static" / "index.html")


@app.post("/api/register")
async def register(body: AuthBody):
    con = sqlite3.connect(DB_PATH)
    if con.execute("SELECT 1 FROM web_tai_khoan WHERE username=?", (body.username,)).fetchone():
        con.close(); raise HTTPException(409, "Tên tài khoản đã tồn tại")
    user_id = _new_user_id(body.username)
    while con.execute("SELECT 1 FROM web_tai_khoan WHERE user_id=?", (user_id,)).fetchone():
        user_id += 1
    salt = secrets.token_hex(16)
    ph = _hash_password(body.password, salt)
    con.execute("INSERT INTO web_tai_khoan(username,user_id,salt,password_hash) VALUES(?,?,?,?)", (body.username, user_id, salt, ph))
    con.commit(); con.close()
    await db.get_or_create_player(user_id, body.username)
    token = secrets.token_urlsafe(32)
    SESSIONS[token] = {"user_id": user_id, "name": body.username}
    return {"token": token, "player": await player_payload(db, user_id, body.username)}


@app.post("/api/login")
async def login(body: AuthBody):
    con = sqlite3.connect(DB_PATH)
    row = con.execute("SELECT user_id,salt,password_hash FROM web_tai_khoan WHERE username=?", (body.username,)).fetchone()
    con.close()
    if not row or not hmac.compare_digest(_hash_password(body.password, row[1]), row[2]):
        raise HTTPException(401, "Sai tài khoản hoặc mật khẩu")
    token = secrets.token_urlsafe(32)
    SESSIONS[token] = {"user_id": row[0], "name": body.username}
    return {"token": token, "player": await player_payload(db, row[0], body.username)}


@app.get("/api/me")
async def me(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    return await player_payload(db, s["user_id"], s["name"])


@app.post("/api/cultivate")
async def api_cultivate(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    result = await cultivate(db, s["user_id"], s["name"])
    result["player"] = await player_payload(db, s["user_id"], s["name"])
    return result


@app.post("/api/breakthrough")
async def api_breakthrough(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    result = await breakthrough(db, s["user_id"], s["name"])
    result["player"] = await player_payload(db, s["user_id"], s["name"])
    return result


@app.post("/api/fight")
async def api_fight(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    result = await fight(db, s["user_id"], s["name"])
    result["player"] = await player_payload(db, s["user_id"], s["name"])
    return result


@app.get("/api/inventory")
async def api_inventory(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    return {"items": await inventory(db, s["user_id"])}


@app.post("/api/equip/{item_id}")
async def equip(item_id: int, authorization: str | None = Header(default=None)):
    s = _session(authorization)
    err = await db.trang_bi_vat_pham(s["user_id"], item_id)
    if err:
        raise HTTPException(400, err)
    return {"ok": True, "message": "Đã trang bị", "player": await player_payload(db, s["user_id"], s["name"])}


@app.get("/api/shop")
async def shop(authorization: str | None = Header(default=None)):
    _session(authorization)
    return {"items": await shop_items(db)}


@app.post("/api/shop/buy")
async def buy(body: KeyBody, authorization: str | None = Header(default=None)):
    s = _session(authorization)
    items = {i["key"]: i for i in await shop_items(db)}
    item = items.get(body.key)
    if not item:
        raise HTTPException(404, "Vật phẩm không có trong shop")
    p = await db.get_player(s["user_id"])
    if p["canh_gioi_idx"] < item["required_idx"]:
        raise HTTPException(400, "Cảnh giới chưa đủ")
    if p["linh_thach"] < item["price"]:
        raise HTTPException(400, "Không đủ linh thạch")
    await db.tru_linh_thach(s["user_id"], item["price"])
    await db.them_vat_pham(s["user_id"], item["key"], 1)
    return {"ok": True, "message": f"Đã mua {item['ten']}", "player": await player_payload(db, s["user_id"], s["name"])}


@app.get("/api/leaderboard")
async def leaderboard(authorization: str | None = Header(default=None)):
    _session(authorization)
    rows = await db.get_top_tu_vi(10)
    return {"rows": [{"name": r["ten"], "tu_vi": r["tu_vi"], "canh_gioi_idx": r["canh_gioi_idx"]} for r in rows]}
