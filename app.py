import hashlib
import hmac
import os
import secrets
import sqlite3
import random
from pathlib import Path

from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from database import Database
import config
from game_service import player_payload, cultivate, breakthrough, fight, inventory, shop_items, effective_stats, simulate_combat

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


class SectCreateBody(BaseModel):
    name: str = Field(min_length=3, max_length=30)


class SectJoinBody(BaseModel):
    sect_id: int


class DonateBody(BaseModel):
    amount: int = Field(ge=1, le=1_000_000_000)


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


@app.get("/api/sect")
async def sect_info(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    p = await db.get_player(s["user_id"])
    current = None
    members = []
    if p and p["mon_phai_id"]:
        mp = await db.get_mon_phai_by_id(p["mon_phai_id"])
        if mp:
            owner = await db.get_player(mp["chu_nhan_id"])
            rows = await db.top_thanh_vien_mon_phai(mp["id"], 50)
            current = {
                "id": mp["id"], "name": mp["ten"], "owner_id": mp["chu_nhan_id"],
                "owner": owner["ten"] if owner else str(mp["chu_nhan_id"]),
                "treasury": mp["kho_linh_thach"], "my_contribution": p["dong_gop"],
                "is_owner": mp["chu_nhan_id"] == s["user_id"],
            }
            members = [{"name": r["ten"], "contribution": r["dong_gop"], "tu_vi": r["tu_vi"]} for r in rows]
    tops = await db.top_mon_phai(20)
    return {"current": current, "members": members, "sects": [
        {"id": r["id"], "name": r["ten"], "members": r["thanh_vien"], "total_cultivation": r["tong_tu_vi"]} for r in tops
    ], "create_fee": config.TAO_TONG_MON_PHI}


@app.post("/api/sect/create")
async def sect_create(body: SectCreateBody, authorization: str | None = Header(default=None)):
    s = _session(authorization)
    p = await db.get_player(s["user_id"])
    if p["mon_phai_id"]:
        raise HTTPException(400, "Bạn đã có Tông Môn")
    name = " ".join(body.name.strip().split())
    if await db.get_mon_phai_by_ten(name):
        raise HTTPException(409, "Tên Tông Môn đã tồn tại")
    if not await db.tru_linh_thach(s["user_id"], config.TAO_TONG_MON_PHI):
        raise HTTPException(400, f"Cần {config.TAO_TONG_MON_PHI} linh thạch để lập Tông Môn")
    sect_id = await db.tao_mon_phai(name, s["user_id"])
    await db.gia_nhap_mon_phai(s["user_id"], sect_id)
    return {"ok": True, "message": f"Đã khai sơn lập phái: {name}", "player": await player_payload(db, s["user_id"], s["name"])}


@app.post("/api/sect/join")
async def sect_join(body: SectJoinBody, authorization: str | None = Header(default=None)):
    s = _session(authorization)
    p = await db.get_player(s["user_id"])
    if p["mon_phai_id"]:
        raise HTTPException(400, "Bạn đã có Tông Môn")
    mp = await db.get_mon_phai_by_id(body.sect_id)
    if not mp:
        raise HTTPException(404, "Tông Môn không tồn tại")
    await db.gia_nhap_mon_phai(s["user_id"], body.sect_id)
    return {"ok": True, "message": f"Đã gia nhập {mp['ten']}"}


@app.post("/api/sect/leave")
async def sect_leave(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    p = await db.get_player(s["user_id"])
    if not p["mon_phai_id"]:
        raise HTTPException(400, "Bạn chưa có Tông Môn")
    mp = await db.get_mon_phai_by_id(p["mon_phai_id"])
    if mp and mp["chu_nhan_id"] == s["user_id"]:
        raise HTTPException(400, "Tông chủ không thể rời Tông Môn")
    await db.roi_mon_phai(s["user_id"])
    return {"ok": True, "message": "Đã rời Tông Môn"}


@app.post("/api/sect/donate")
async def sect_donate(body: DonateBody, authorization: str | None = Header(default=None)):
    s = _session(authorization)
    p = await db.get_player(s["user_id"])
    if not p["mon_phai_id"]:
        raise HTTPException(400, "Bạn chưa có Tông Môn")
    if not await db.gop_quy_tong_mon(p["mon_phai_id"], s["user_id"], body.amount):
        raise HTTPException(400, "Không đủ linh thạch")
    return {"ok": True, "message": f"Đã đóng góp {body.amount:,} linh thạch"}


@app.get("/api/dungeon")
async def dungeon_info(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    status = await db.get_trang_thai_bicanh(s["user_id"])
    state = await db.bicanh_get_state(s["user_id"])
    return {"status": status, "state": state, "max_floor": config.BICANH_SO_TANG_TOI_DA, "enemies_per_floor": config.BICANH_SO_QUAI_MOI_TANG}


@app.post("/api/dungeon/start")
async def dungeon_start(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    status = await db.get_trang_thai_bicanh(s["user_id"])
    state = await db.bicanh_get_state(s["user_id"])
    if state["tang"]:
        raise HTTPException(400, "Bạn đang ở trong Bí Cảnh")
    if status["luot_con_lai"] <= 0:
        raise HTTPException(400, "Hôm nay đã hết lượt Bí Cảnh")
    await db.bat_dau_luot_bicanh(s["user_id"])
    await db.bicanh_start(s["user_id"])
    return {"ok": True, "message": "Đã tiến vào Vân Hải Cổ Cảnh"}


@app.post("/api/dungeon/fight")
async def dungeon_fight(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    state = await db.bicanh_get_state(s["user_id"])
    if not state["tang"]:
        raise HTTPException(400, "Hãy bắt đầu một lượt Bí Cảnh trước")
    p = await db.get_player(s["user_id"])
    stats = await effective_stats(db, p)
    floor = int(state["tang"])
    enemy_no = int(state["quai"] or 1)
    scale = 1 + (floor - 1) * config.BICANH_HE_SO_KHO_MOI_TANG
    base_hp = max(25, int(stats["hp_max"] * 0.55))
    monster = {
        "ten": f"Huyễn Thú Tầng {floor} · {enemy_no}",
        "hp": max(20, round(base_hp * scale)),
        "atk": max(3, round((stats["def"] * 0.45 + 6) * scale)),
        "def": max(1, round(stats["atk"] * 0.16 * scale)),
    }
    current_hp = int(state["player_hp"] or stats["hp_max"])
    result = simulate_combat(stats["atk"], stats["def"], current_hp, monster)
    if not result["win"]:
        await db.bicanh_end(s["user_id"])
        await db.ket_thuc_luot_bicanh(s["user_id"])
        return {"ok": True, "win": False, "monster": monster, "combat": result, "message": f"Bại tại tầng {floor}. Lượt Bí Cảnh kết thúc."}

    if enemy_no < config.BICANH_SO_QUAI_MOI_TANG:
        await db.bicanh_next_enemy(s["user_id"], result["player_hp"], 0, 0)
        return {"ok": True, "win": True, "floor_clear": False, "monster": monster, "combat": result, "message": f"Đã hạ Huyễn Thú {enemy_no}/{config.BICANH_SO_QUAI_MOI_TANG} ở tầng {floor}."}

    tv = round(config.BICANH_TU_VI_GOC_MOI_TANG * (config.BICANH_TU_VI_HE_SO_TANG ** (floor - 1)))
    lt = round(config.BICANH_LINHTHACH_GOC_MOI_TANG * (config.BICANH_LINHTHACH_HE_SO_TANG ** (floor - 1)))
    await db.bicanh_complete_floor(s["user_id"], result["player_hp"], tv, lt)
    if floor >= config.BICANH_SO_TANG_TOI_DA:
        await db.cong_thuong_danhquai(s["user_id"], config.BICANH_THUONG_HOAN_THANH_TU_VI, config.BICANH_THUONG_HOAN_THANH_LINHTHACH)
        await db.bicanh_end(s["user_id"])
        await db.ket_thuc_luot_bicanh(s["user_id"])
        return {"ok": True, "win": True, "completed": True, "monster": monster, "combat": result, "message": f"Phá đảo Bí Cảnh! +{tv + config.BICANH_THUONG_HOAN_THANH_TU_VI:,} tu vi, +{lt + config.BICANH_THUONG_HOAN_THANH_LINHTHACH:,} linh thạch."}
    return {"ok": True, "win": True, "floor_clear": True, "monster": monster, "combat": result, "message": f"Vượt tầng {floor}! +{tv:,} tu vi, +{lt:,} linh thạch. Tiến vào tầng {floor + 1}."}


@app.post("/api/dungeon/leave")
async def dungeon_leave(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    state = await db.bicanh_get_state(s["user_id"])
    if not state["tang"]:
        raise HTTPException(400, "Bạn không ở trong Bí Cảnh")
    await db.bicanh_end(s["user_id"])
    await db.ket_thuc_luot_bicanh(s["user_id"])
    return {"ok": True, "message": "Đã rời Bí Cảnh"}
