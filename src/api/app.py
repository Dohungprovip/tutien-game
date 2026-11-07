import asyncio
import hashlib
import hmac
import secrets
import sqlite3
import random
import time
import json
import logging
import unicodedata
import difflib
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException, Header, Request
from fastapi.responses import FileResponse, JSONResponse, Response, HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware

from src.core.database import Database, begin_request_player_cache
from src.core.session_store import ExpiringSessionStore, PersistentSessionStore
from src.core.realtime import RealtimeHub
from src.core.rate_limit import SlidingWindowRateLimiter
from src.core.logging_config import configure_logging
from src.core.combat_math import giam_theo_phong_thu
from src.core import paths as data_paths
from src.core.db_backup import adopt_legacy_db, backup_now
from src.core import config
from src.services.game_service import player_payload, inventory, effective_stats, chance_with_luck, roll_with_luck
from src.services.cultivation_service import cultivate as cultivation_cultivate, stage_up, advance_realm, start_retreat, claim_retreat, cultivation_payload, init_retreat_history, retreat_history, auto_finish_retreat_if_ready
from src.services.alchemy_service import alchemy_payload, start_alchemy, forget_known_formula
from src.services.forging_service import init_forging, forging_payload, start_forging
from src.services.social_service import init_social, touch_online, contains_banned_name, cleanup_world_chat_if_due
from src.services.raid_service import raid_shield_status
from src.services.raid_service import init_raid, random_retreaters, raid_retreat, raid_history, raid_notifications, raid_daily_status
from src.services.pvp_service import init_pvp, start_search, cancel_search, search_status, pvp_normal, pvp_skills, pvp_skill, pvp_items, pvp_item, pvp_history, mark_result_seen
from src.services.sect_service import _debit_currency_no_commit as _sect_debit_currency
from src.services.sect_service import init_sect_v18, sect_payload, donate_currency, ensure_member_capacity, activate_or_extend_formation, contribute_item, list_treasure_item, buy_treasure, get_sect_role, set_member_role, transfer_sect_owner, expel_sect_member, sect_ranking, publish_sect_update
from src.services.adventure_service import init_adventure_system, current_city_payload, location_payload, get_battle_history, get_battle_detail, use_special_item, sell_item
from src.services.city_service import init_city_system, city_shop_payload, buy_city_stock, evolution_info, evolve_item, resource_payload, start_resource_search, claim_resource_search, profession_info, craft_history, resource_history, TUTORIAL_BOOK_SHOP_ID, TUTORIAL_BOOK_ID
from src.services.dungeon_service import init_dungeon_system, dungeon_drop_for_enemy
from src.services.progression_balance_service import init_progression_balance
from src.services.pet_service import init_pet_system, pet_payload, start_hatch, claim_hatch, equip_pet, unequip_pet, feed_pet, grant_pet_exp, pet_combat_attack, grant_bicanh_fate, roll_floor10_egg
from src.services.title_service import init_titles, titles_payload, equip_title
from src.services.quest_service import init_quest_system, progress_event
from src.api.quest_routes import register_quest_routes
from src.api.social_routes import build_social_router
from src.api.realtime_routes import build_realtime_router
from src.api.system_routes import build_system_router
from src.api.schemas import LinhCanUpgradeBody, LinhCanChangeBody, ChoDenRaoBanBody, ChoDenIdBody, NganHangBody
from src.api.schemas import AuthBody, AdminLoginBody, ChangePasswordBody, AdminVipBody, AdminItemBody, AdminCheckinBody, AdminBanBody, AdminIpBanBody, AdminDeleteBody, AdminSettingsBody, CharacterCreateBody, KeyBody, SkillEquipBody, SkillBranchBody, ManualActivateBody, SectCreateBody, SectJoinBody, SectApprovalToggleBody, SectApplicationBody, SectMemberRoleBody, SectMemberTargetBody, SectDonateBody, SectItemContributeBody, SectTreasureListBody, SectTreasureBuyBody, SkillUseBody, CombatItemBody, ShopBuyBody, RetreatBody, DungeonChooseBuffBody, SectChatBody, AdminEventStartBody, AdminEventStopBody, AuctionCreateBody, AuctionBidBody, NtExchangeBody, NtShopBuyBody, NtVipBuyBody, AdminNtShopBody, RaidBody, PvpSkillBody, InventoryUseBody, SellItemBody, ForgingStartBody, AlchemyStartBody, AlchemyForgetBody, ResourceSearchBody, PetIdBody, EggIdBody, PetFeedBody, DongPhuPlaceBody, GiftRedeemBody, GiftCreateBody
from src.services.welfare_service import init_welfare_system, daily_progress_event, welfare_payload, claim_daily_quest, redeem_gift, create_gift, checkin_payload, claim_checkin
from src.services.admin_service import init_admin_system, get_settings, set_settings, list_players, player_detail, set_vip_days, add_item as admin_add_item, set_ban, is_account_banned, set_ip_ban, is_ip_banned, delete_account
from src.services.report_service import admin_report_payload, admin_report_excel, admin_report_chart, admin_report_print_html
from src.services.event_service import init_event_system, event_payload, admin_events_payload, admin_start_event, admin_stop_event, auction_payload, create_auction, bid_auction, settle_expired_auctions, record_thien_kiep_kill
from src.services.sect_chat_service import init_sect_chat, sect_chat_list, send_sect_chat
from src.migrations.v51_upgrade import init_v51
from src.migrations.v52_upgrade import init_v52
from src.migrations.v56_upgrade import init_v56
from src.migrations.v57_upgrade import init_v57
from src.migrations.v58_upgrade import init_v58
from src.migrations.v59_upgrade import init_v59
from src.migrations.v60_upgrade import init_v60
from src.migrations.v61_upgrade import init_v61
from src.migrations.v64_upgrade import init_v64
from src.migrations.v65_upgrade import init_v65
from src.migrations.v66_upgrade import init_v66
from src.migrations.v67_refactor_the_chat import init_v67
from src.migrations.v68_skill_system import init_v68
from src.migrations.v70_ky_ngo import init_v70
from src.migrations.v71_dao_tam_thien_kiep import init_v71
from src.migrations.v72_than_hon_than_thuc import init_v72
from src.migrations.v72_1_stability import init_v72_1
from src.migrations.v72_2_reliability import init_v72_2
from src.migrations.v72_3_core_hardening import init_v72_3
from src.migrations.v72_4_tribulation_backlash import init_v72_4
from src.migrations.v96_performance import init_v96
from src.migrations.v102_security import init_v102
from src.migrations.v108_thien_phu import init_v108
from src.migrations.v120_van_hanh import init_v120
from src.services.linh_can_service import linh_can_options, nang_cap_linh_can, doi_he_linh_can
from src.services.tu_vong_service import ghi_nhan_tu_vong, thong_bao_phat, ly_do_cam_chien_dau
from src.services.cho_den_service import cho_den_payload, rao_ban, huy_rao, mua as mua_cho_den, lich_su as lich_su_cho_den
from src.migrations.v122_cho_den_mo_rong import init_v122
from src.migrations.v123_linh_can_tinh import init_v123
from src.migrations.v124_don_dep_db import init_v124
from src.migrations.v125_chuan_hoa_van_ban import init_v125
from src.migrations.v126_the_chat_noi_tai import init_v126
from src.services.ngan_hang_service import ngan_hang_payload, gui_tien, rut_tien
from src.migrations.v121_cho_den_ngan_hang import init_v121
from src.features.skill_system.service import manuals_payload, unlock_tree_node, activate_manual, enlighten_skill, choose_branch, BRANCHES as SKILL_BRANCHES, get_slot_limits, gain_skill_usage, combo_multiplier, apply_skill_effects, monster_def_multiplier, process_monster_effects, clear_battle_skill_state
from src.features.the_chat.router import build_the_chat_router
from src.services.nguyen_tinh_service import exchange_payload as nt_exchange_payload, exchange_nguyen_tinh, nguyen_tinh_shop_payload, buy_nguyen_tinh_shop, vip_payload as nt_vip_payload, buy_vip as buy_nt_vip, admin_shop_list as nt_admin_shop_list, admin_shop_upsert as nt_admin_shop_upsert, admin_shop_delete as nt_admin_shop_delete
from src.services.pill_service import use_pill, active_pill_payload
from src.services.dong_phu_service import dong_phu_payload, place_dong_phu_item
from src.services.first_journey_service import init_first_journey, first_journey_payload, claim_first_journey
from src.features.ky_ngo.service import ky_ngo_status, resolve_ky_ngo_choice, maybe_trigger_ky_ngo
from src.features.dao_tam_thien_kiep.service import dao_tam_status, meditate_dao_tam, guarded_breakthrough, request_tribulation, act_tam_ma, act_thien_kiep
from src.features.than_hon.service import than_hon_status, luyen_than, tham_do_than_thuc, nang_cap_than_hon
# V107: chiến đấu PvE + Chiến Trường tách thành module riêng (route + engine).
from src.features.combat import engine as combat_engine, router as combat_router
from src.features.combat.engine import _dang_bicanh, _turn_damage_multiplier
from src.features.chien_truong import engine as ct_engine, router as ct_router
from src.features.thien_phu import router as tp_router
from src.features.chien_truong.service import init_chien_truong

BASE = Path(__file__).resolve().parents[2]
# Frontend: public/ là bản đã đóng gói (nén + làm rối, tạo bằng build/build_frontend.mjs).
# Chỉ khi chưa build mới phục vụ thẳng mã nguồn đọc được trong static/ (máy dev).
WEB_DIR = BASE / "public" if (BASE / "public" / "index.html").is_file() else BASE / "static"
configure_logging(data_paths.log_dir())
DB_PATH = data_paths.db_path()
LOGGER = logging.getLogger("tutien.api")
# Lần đầu dùng thư mục dữ liệu riêng: đưa DB cũ (cạnh code) sang. Đã có DB ở chỗ mới thì không bao giờ ghi đè.
if DB_PATH.parent != BASE:
    try:
        adopt_legacy_db(BASE / "tutien.db", DB_PATH)
    except Exception:
        LOGGER.exception("Không chuyển được DB cũ sang thư mục dữ liệu %s", DB_PATH.parent)
BACKUP_TASK = None
# V103: phiên người chơi được lưu SQLite (bản băm token) để khởi động lại không bị đăng xuất.
SESSIONS = PersistentSessionStore(config.SESSION_TTL_SECONDS, config.SESSION_MAX_ENTRIES)
ADMIN_SESSIONS = ExpiringSessionStore(config.ADMIN_SESSION_TTL_SECONDS, max(100, config.SESSION_MAX_ENTRIES // 20))
WORLD_CHAT_CLEANUP_TASK = None
BF_RUNTIME_TASK = None
IP_BAN_CACHE: dict[str, tuple[float, bool, str]] = {}
IP_BAN_CACHE_LOCK = asyncio.Lock()
ACCOUNT_BAN_CACHE: dict[int, tuple[float, bool, str]] = {}
ACCOUNT_BAN_CACHE_LOCK = asyncio.Lock()
REALTIME = RealtimeHub()
RATE_LIMITER = SlidingWindowRateLimiter()

app = FastAPI(title="Tu Tiên Giới Web Game", version="96.0")
app.add_middleware(GZipMiddleware, minimum_size=800, compresslevel=5)
app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

db = Database(str(DB_PATH))

def _client_ip(request: Request) -> str:
    direct = str((request.client.host if request.client else '') or '').strip()
    if not bool(getattr(config, 'TRUST_PROXY_HEADERS', False)):
        return direct
    cf = str(request.headers.get('CF-Connecting-IP') or '').strip()
    forwarded = str(request.headers.get('X-Forwarded-For') or '').split(',')[0].strip()
    return cf or forwarded or direct


async def _cached_ip_ban(ip: str) -> tuple[bool, str]:
    ip = str(ip or '').strip()
    if not ip:
        return False, ''
    now = time.monotonic()
    cached = IP_BAN_CACHE.get(ip)
    if cached and cached[0] > now:
        return bool(cached[1]), str(cached[2] or '')
    async with IP_BAN_CACHE_LOCK:
        cached = IP_BAN_CACHE.get(ip)
        if cached and cached[0] > now:
            return bool(cached[1]), str(cached[2] or '')
        try:
            banned, reason = await is_ip_banned(db, ip)
        except Exception:
            # Fail-open giống hành vi cũ, nhưng không nuốt lỗi im lặng.
            LOGGER.exception("Không thể kiểm tra IP ban cho %s", ip)
            return False, ''
        ttl = max(1, int(getattr(config, 'IP_BAN_CACHE_SECONDS', 30)))
        IP_BAN_CACHE[ip] = (now + ttl, bool(banned), str(reason or ''))
        return bool(banned), str(reason or '')


def _invalidate_ip_ban_cache(ip: str | None = None) -> None:
    if ip:
        IP_BAN_CACHE.pop(str(ip).strip(), None)
    else:
        IP_BAN_CACHE.clear()

async def _cached_account_ban(user_id: int) -> tuple[bool, str]:
    uid=int(user_id)
    now=time.monotonic()
    cached=ACCOUNT_BAN_CACHE.get(uid)
    if cached and cached[0]>now:
        return bool(cached[1]),str(cached[2] or '')
    async with ACCOUNT_BAN_CACHE_LOCK:
        cached=ACCOUNT_BAN_CACHE.get(uid)
        if cached and cached[0]>now:
            return bool(cached[1]),str(cached[2] or '')
        banned,reason=await is_account_banned(db,uid)
        ACCOUNT_BAN_CACHE[uid]=(now+15.0,bool(banned),str(reason or ''))
        return bool(banned),str(reason or '')


def _invalidate_account_ban_cache(user_id: int | None = None) -> None:
    if user_id is None:
        ACCOUNT_BAN_CACHE.clear()
    else:
        ACCOUNT_BAN_CACHE.pop(int(user_id),None)

@app.middleware("http")
async def performance_cache_headers(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.startswith(("/static/assets/", "/static/b/")):   # b/: bundle đặt tên theo mã băm, không bao giờ đổi nội dung
        response.headers["Cache-Control"] = "public, max-age=2592000, immutable"
    elif path in ("/static/game.js", "/static/style.css"):
        response.headers["Cache-Control"] = "public, max-age=3600, must-revalidate"
    elif path.startswith("/static/"):
        response.headers["Cache-Control"] = "public, max-age=86400"
    elif path.startswith("/api/"):
        response.headers["Cache-Control"] = "private, no-store"
    return response


# V108: giới hạn chung cho mọi API (theo người chơi; chưa đăng nhập thì theo IP), dư nhiều so với lưu lượng
# bình thường đo được (~8 request/30 giây khi đứng ở Chiến Trường, ~5/giây khi mất WebSocket và đang chạy).
API_LIMIT_ALL = (600, 60)        # mọi request /api/
API_LIMIT_BURST = (80, 10)       # dồn dập trong 10 giây (tải trang ~30 request cùng lúc)
API_LIMIT_ACTION = (180, 60)     # thao tác ghi (POST/PUT/DELETE)
API_LIMIT_ACTION_BURST = (30, 5)
API_LIMIT_POS = (300, 60)        # gửi vị trí Chiến Trường qua HTTP khi mất WebSocket


def _too_fast(retry: int, message: str = 'Thao tác quá nhanh') -> JSONResponse:
    return JSONResponse(status_code=429, content={'detail': f'{message}. Thử lại sau {retry} giây.'}, headers={'Retry-After': str(retry)})


@app.middleware('http')
async def spam_rate_limit(request: Request, call_next):
    """Giới hạn endpoint dễ spam + giới hạn chung cho mọi API; Admin không bị giới hạn chung."""
    path = request.url.path
    begin_request_player_cache()  # cache get_player trong phạm vi request này
    if not path.startswith('/api/'):
        return await call_next(request)
    write = request.method not in ('GET', 'HEAD', 'OPTIONS')
    auth = request.headers.get('authorization', '')
    sess = SESSIONS.get(auth[7:]) if auth.startswith('Bearer ') else None
    ip = _client_ip(request) or 'unknown'
    # V102: đăng nhập/đăng ký luôn tính theo IP (header Authorization do client tự gửi, không được dùng làm khóa).
    identity = f"u{int(sess['user_id'])}" if sess else f'ip{ip}'
    rule = None
    if write:
        if path in ('/api/login', '/api/register'):
            rule = (12, 60, 'auth', f'ip{ip}')
        elif path == '/api/admin/login':
            rule = (6, 60, 'admin_auth', f'ip{ip}')
        elif path in ('/api/chat/world',) or path.startswith('/api/chat/private/'):
            rule = (40, 60, 'chat', identity)
        elif path.startswith('/api/trade/'):
            rule = (60, 60, 'trade', identity)
    if rule:
        limit, window, bucket, who = rule
        ok, retry = await RATE_LIMITER.allow(f'{bucket}:{who}', limit, window)
        if not ok:
            return _too_fast(retry)
    if not path.startswith('/api/admin'):
        checks = [('api', API_LIMIT_ALL), ('apib', API_LIMIT_BURST)]
        if write and path == '/api/chien-truong/vi-tri':
            checks.append(('pos', API_LIMIT_POS))
        elif write and not rule:
            checks += [('act', API_LIMIT_ACTION), ('actb', API_LIMIT_ACTION_BURST)]
        for bucket, (limit, window) in checks:
            ok, retry = await RATE_LIMITER.allow(f'{bucket}:{identity}', limit, window)
            if not ok:
                return _too_fast(retry, 'Bạn gửi yêu cầu quá nhanh')
    return await call_next(request)


@app.middleware('http')
async def ip_ban_guard(request: Request, call_next):
    if request.url.path.startswith('/static/') or request.url.path in ('/health','/ready'):
        return await call_next(request)
    # Admin page/API vẫn được mở để có thể tự gỡ IP ban. Cache tránh mở SQLite sync ở mọi request.
    if not request.url.path.startswith('/api/admin') and request.url.path != '/admin':
        ip = _client_ip(request)
        banned, reason = await _cached_ip_ban(ip)
        if banned:
            return JSONResponse({'detail':'IP đã bị khóa.'+(f' Lý do: {reason}' if reason else '')},status_code=403)
    return await call_next(request)

async def _quest_progress(user_id:int, event:str, amount:int=1, data:dict|None=None):
    # Nhiệm vụ hướng dẫn + nhiệm vụ hằng ngày không được phép làm hỏng gameplay chính.
    tutorial=[]
    try:
        tutorial=await progress_event(db,user_id,event,amount,data or {})
    except Exception as e:
        print(f"[QUEST] {event} error: {e}")
    try:
        await daily_progress_event(db,user_id,event,amount,data or {})
    except Exception as e:
        print(f"[DAILY QUEST] {event} error: {e}")
    return tutorial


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


async def _hash_password_async(password: str, salt_hex: str) -> str:
    """V102: PBKDF2 tốn CPU; chạy ở thread riêng để không làm đứng event loop."""
    return await asyncio.to_thread(_hash_password, password, salt_hex)


# V102: khóa tạm một tài khoản sau nhiều lần nhập sai mật khẩu.
LOGIN_FAIL_LIMIT = 10
LOGIN_FAIL_WINDOW = 900


def _login_fail_key(kind: str, username: str) -> str:
    return f"loginfail:{kind}:{str(username or '').strip().lower()}"


async def _check_login_lock(kind: str, username: str):
    blocked, retry = await RATE_LIMITER.is_blocked(_login_fail_key(kind, username), LOGIN_FAIL_LIMIT, LOGIN_FAIL_WINDOW)
    if blocked:
        minutes = max(1, (retry + 59) // 60)
        raise HTTPException(429, f"Nhập sai quá nhiều lần. Thử lại sau khoảng {minutes} phút.", headers={"Retry-After": str(retry)})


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


_NAME_EXTRA_CHARS = {" ", "-", "_", "."}


def _normalize_sect_name(value: str) -> str:
    """V102: tên Tông Môn dùng cùng bộ ký tự an toàn với Đạo hiệu (chặn chèn HTML/JS)."""
    name = unicodedata.normalize("NFC", " ".join((value or "").strip().split()))
    if not (3 <= len(name) <= 30):
        raise HTTPException(400, "Tên Tông Môn phải từ 3 đến 30 ký tự.")
    for ch in name:
        cat = unicodedata.category(ch)
        if not (cat.startswith("L") or cat.startswith("N") or ch in _NAME_EXTRA_CHARS):
            raise HTTPException(400, "Tên Tông Môn chỉ được chứa chữ, số, khoảng trắng, dấu gạch ngang, gạch dưới hoặc dấu chấm.")
    return name


def _normalize_character_name(value: str) -> str:
    # NFC giúp tên tiếng Việt có dấu được lưu/so sánh ổn định.
    name = unicodedata.normalize("NFC", " ".join((value or "").strip().split()))
    if not (2 <= len(name) <= 24):
        raise HTTPException(400, "Đạo hiệu phải từ 2 đến 24 ký tự.")
    allowed_extra = {" ", "-", "_", "."}
    for ch in name:
        cat = unicodedata.category(ch)
        if not (cat.startswith("L") or cat.startswith("N") or ch in allowed_extra):
            raise HTTPException(400, "Đạo hiệu chỉ được chứa chữ, số, khoảng trắng, dấu gạch ngang, gạch dưới hoặc dấu chấm.")
    return name


async def _player_realm_order(player) -> int:
    row = await db.def_fetchone("SELECT realm_order FROM cultivation_realm WHERE id=?", (int(player["cultivation_realm_id"] or 1),))
    return int(row["realm_order"] if row else 1)


def _name_guard_keys(value: str) -> tuple[str,str]:
    raw=unicodedata.normalize("NFKC"," ".join((value or "").strip().split())).casefold()
    no_acc=''.join(c for c in unicodedata.normalize("NFD",raw) if unicodedata.category(c)!="Mn")
    normalized=' '.join(re.findall(r"[a-z0-9]+",no_acc))
    compact=''.join(re.findall(r"[a-z0-9]+",no_acc))
    return normalized,compact

async def _ensure_name_available(kind: str, name: str):
    banned=await contains_banned_name(db,name)
    if banned:
        raise HTTPException(400,"Tên chứa từ/cụm từ nằm trong ban list tên. Hãy chọn tên khác.")
    normalized,compact=_name_guard_keys(name)
    if len(compact)<2:
        raise HTTPException(400,"Tên quá ngắn sau khi chuẩn hóa.")
    rows=await (await db._conn.execute(
        "SELECT ten_goc,ten_chuan,ten_rut_gon FROM ten_dinh_danh WHERE loai=?",(kind,)
    )).fetchall()
    threshold=float(await db.get_cau_hinh_float("ten_gan_giong_nguong",0.88))
    for r in rows:
        other=str(r["ten_rut_gon"] or "")
        if normalized==str(r["ten_chuan"] or "") or compact==other:
            raise HTTPException(409,f'Tên quá giống với "{r["ten_goc"]}".')
        ratio=difflib.SequenceMatcher(None,compact,other).ratio() if compact and other else 0
        # Chặn sai khác rất nhỏ hoặc thêm/bớt 1-2 ký tự để giả mạo tên.
        close_len=abs(len(compact)-len(other))<=2
        contained=close_len and min(len(compact),len(other))>=4 and (compact in other or other in compact)
        if ratio>=threshold or contained:
            raise HTTPException(409,f'Tên quá gần giống với "{r["ten_goc"]}". Hãy chọn tên khác.')

async def _register_guard_name(kind: str, owner_id: int, name: str):
    normalized,compact=_name_guard_keys(name)
    await db._conn.execute("""INSERT OR REPLACE INTO ten_dinh_danh(loai,owner_id,ten_goc,ten_chuan,ten_rut_gon,created_at)
      VALUES(?,?,?,?,?,?)""",(kind,int(owner_id),name,normalized,compact,int(time.time())))
    await db._conn.commit()

def _admin_session(auth: str | None) -> dict:
    if not auth or not auth.startswith("Bearer "):
        raise HTTPException(401, "Chưa đăng nhập Admin")
    token=auth[7:]
    sess=ADMIN_SESSIONS.get(token)
    if not sess:
        raise HTTPException(401, "Phiên Admin không hợp lệ")
    return sess

def bind_features(database) -> None:
    """V107: gắn DB + helper dùng chung cho các module đã tách khỏi app.py.
    Test gọi lại hàm này khi đổi sang DB tạm."""
    combat_engine.bind(db=database, quest_progress=_quest_progress, realm_order=_player_realm_order)
    combat_router.bind(db=database, session=_session, quest_progress=_quest_progress, realm_order=_player_realm_order)
    ct_engine.bind(db=database, hub=REALTIME, quest_progress=_quest_progress)
    ct_router.bind(db=database, session=_session, quest_progress=_quest_progress)
    tp_router.bind(db=database, session=_session)


bind_features(db)

# V96: router hóa các nhóm API độc lập + WebSocket realtime + health check.
app.include_router(build_social_router(db, _session, _quest_progress, REALTIME))
app.include_router(build_realtime_router(
    SESSIONS, REALTIME,
    handlers={
        'bf_join': lambda uid, msg: ct_engine._ws_bf_join(uid, msg),
        'bf_leave': lambda uid, msg: ct_engine._ws_bf_leave(uid, msg),
        'bf_pos': lambda uid, msg: ct_engine._ws_bf_pos(uid, msg),
    },
    on_disconnect=lambda uid: ct_engine._ws_bf_disconnect(uid),
))
app.include_router(build_system_router(db, REALTIME))
app.include_router(combat_router.router)
app.include_router(ct_router.router)
app.include_router(tp_router.router)

async def _is_game_admin(user_id:int) -> bool:
    """Quyền Admin chỉ dựa trên cờ is_admin=1 của tài khoản game."""
    row=await (await db._conn.execute(
        "SELECT COALESCE(is_admin,0) AS is_admin FROM web_tai_khoan WHERE user_id=?",
        (int(user_id),)
    )).fetchone()
    return bool(row and int(row['is_admin'] or 0)==1)

@app.middleware("http")
async def khoa_api_khi_chien_dau(request: Request, call_next):
    """Khóa backend riêng cho PvE/PvP và Bế Quan; frontend không thể né bằng DevTools."""
    path=request.url.path
    # Admin API luôn có lối riêng. Bảo trì chỉ chặn game, không chặn trang quản trị.
    if path.startswith('/api/admin/'):
        return await call_next(request)
    if path.startswith('/api/'):
        settings=await get_settings(db)
        auth=request.headers.get('authorization','')
        sess=SESSIONS.get(auth[7:]) if auth.startswith('Bearer ') else None
        if sess:
            banned,reason=await _cached_account_ban(sess['user_id'])
            if banned:
                return JSONResponse(status_code=403,content={'detail':'Tài khoản đã bị khóa.' + (f' Lý do: {reason}' if reason else '')})
        if int(settings.get('maintenance_mode',0))==1:
            allowed_admin=bool(sess and await _is_game_admin(sess['user_id']))
            if not allowed_admin and path not in ('/api/admin/login','/api/login'):
                return JSONResponse(status_code=503,content={'detail':str(settings.get('maintenance_message') or 'Máy chủ đang bảo trì. Chỉ Admin được vào game.')})
    if path.startswith('/api/') and path not in ('/api/login','/api/register'):
        auth=request.headers.get('authorization','')
        if auth.startswith('Bearer '):
            sess=SESSIONS.get(auth[7:])
            if sess:
                try: await touch_online(db,sess['user_id'])
                except Exception:
                    LOGGER.exception("touch_online thất bại cho user_id=%s", sess['user_id'])
                try: st=await db.get_chien_dau_state(sess['user_id'])
                except Exception: st=None
                try:
                    cur=await db._conn.execute("SELECT 1 FROM pvp_tran_dau WHERE trang_thai='active' AND (player_1=? OR player_2=?) LIMIT 1",(sess['user_id'],sess['user_id']))
                    pst=await cur.fetchone()
                except Exception: pst=None
                if st and not (path=='/api/me' or path.startswith('/api/combat/') or path.startswith('/api/ky-ngo') or path=='/api/chat/private/contacts' or path.startswith('/api/chien-truong') or path.startswith('/api/to-doi')):
                    return JSONResponse(status_code=409,content={'detail':'Đang chiến đấu với yêu thú. Chỉ có thể thao tác trong Battle Popup.'})
                if pst and not (path=='/api/me' or path.startswith('/api/pvp/') or path.startswith('/api/ky-ngo') or path=='/api/chat/private/contacts' or path.startswith('/api/chien-truong') or path.startswith('/api/to-doi')):
                    return JSONResponse(status_code=409,content={'detail':'Đang đối chiến với người chơi. Chỉ có thể thao tác trong popup Đối Chiến.'})
                try:
                    bcst=await db.bicanh_get_state(sess['user_id'])
                except Exception:
                    bcst=None
                if bcst and int(bcst.get('tang') or 0)>0 and not (
                    path=='/api/me'
                    or path=='/api/dungeon'
                    or path.startswith('/api/dungeon/')
                    or path.startswith('/api/ky-ngo')
                    or path=='/api/chat/private/contacts'
                ):
                    return JSONResponse(status_code=409,content={'detail':'Đang ở trong Bí Cảnh. Chỉ có thể chiến đấu, chọn truyền thừa hoặc Rời Bí Cảnh.'})
                retreat_allowed = path in ('/api/me','/api/cultivation','/api/dot-kich/thong-bao','/api/chat/private/contacts') or path == '/api/cultivation/retreat/claim' or path.startswith('/api/ky-ngo') or (path.startswith('/api/dong-phu/') and request.method == 'GET')
                if not retreat_allowed:
                    try: pp=await db.get_player_core(sess['user_id'], ('is_retreating','retreat_end_time'))
                    except Exception: pp=None
                    if pp and int(pp['is_retreating'] or 0):
                        # Bế Quan đã hết giờ (hoặc dữ liệu hỏng, không có giờ kết thúc): tự Xuất Quan thay vì chặn người chơi.
                        if int(pp['retreat_end_time'] or 0)<=int(time.time()):
                            try: auto=await claim_retreat(db,sess['user_id'])
                            except Exception:
                                LOGGER.exception("Tự Xuất Quan thất bại cho user_id=%s",sess['user_id']); auto=None
                            if auto and auto.get('ok'): return await call_next(request)
                        return JSONResponse(status_code=409,content={'detail':'Đang Bế Quan. Chỉ có thể Xuất Quan trước khi thực hiện chức năng khác.'})
    return await call_next(request)


# V96: Social/Chat/Trade routes đã tách sang src/api/social_routes.py.

# ===== V86: Khôi phục đầy đủ API Tông Môn =====
@app.get('/api/sect')
async def api_sect(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    payload=await sect_payload(db,s['user_id'])
    payload['create_fee']=int(await db.get_cau_hinh_float('tong_mon_create_fee',100000))
    return payload

@app.get('/api/sect/ranking')
async def api_sect_ranking(limit:int=100,q:str='',authorization: str | None = Header(default=None)):
    s=_session(authorization)
    p=await db.get_player(s['user_id'])
    payload=await sect_payload(db,s['user_id'])
    return {
        'rows':await sect_ranking(db,limit,q),
        'in_sect':bool(p and p['mon_phai_id']),
        'join_cooldown_remaining':int(payload.get('join_cooldown_remaining',0) or 0)
    }

@app.post('/api/sect/create')
async def api_sect_create(body:SectCreateBody,authorization: str | None = Header(default=None)):
    s=_session(authorization)
    p=await db.get_player(s['user_id'])
    if not p: raise HTTPException(404,'Không tìm thấy nhân vật.')
    if p['mon_phai_id']: raise HTTPException(400,'Bạn đã có Tông Môn.')
    payload=await sect_payload(db,s['user_id'])
    if int(payload.get('join_cooldown_remaining',0) or 0)>0:
        raise HTTPException(400,'Bạn đang trong thời gian chờ gia nhập Tông Môn.')
    name=_normalize_sect_name(body.name)
    if await db.get_mon_phai_by_ten(name): raise HTTPException(409,'Tên Tông Môn đã tồn tại.')
    await _ensure_name_available('tong_mon',name)
    fee=int(await db.get_cau_hinh_float('tong_mon_create_fee',100000))
    if int(p['linh_thach'] or 0)<fee: raise HTTPException(400,f'Cần {fee:,} Linh Thạch để lập Tông Môn.')
    await db._conn.execute('BEGIN IMMEDIATE')
    try:
        # V102: trừ qua hàm chung để cột linh_thach và Linh Thạch trong túi luôn khớp nhau.
        if not await _sect_debit_currency(db,s['user_id'],900001,fee):
            raise HTTPException(400,f'Cần {fee:,} Linh Thạch để lập Tông Môn.')
        cur=await db._conn.execute('INSERT INTO mon_phai(ten,chu_nhan_id,created_at) VALUES(?,?,?)',(name,s['user_id'],int(time.time())))
        sid=int(cur.lastrowid)
        await db._conn.execute('UPDATE nguoi_choi SET mon_phai_id=?,dong_gop=0 WHERE user_id=?',(sid,s['user_id']))
        await db._conn.execute('INSERT OR REPLACE INTO tong_mon_thanh_vien(mon_phai_id,user_id,chuc_vu) VALUES(?,?,?)',(sid,s['user_id'],3))
        await db._conn.commit()
    except Exception:
        await db._conn.rollback(); raise
    await _register_guard_name('tong_mon',sid,name)
    publish_sect_update(sid,'create',{'user_id':s['user_id']})
    return {'ok':True,'message':f'Đã khai sơn lập phái {name}.','player':await player_payload(db,s['user_id'],s['name'])}

@app.post('/api/sect/join')
async def api_sect_join(body:SectJoinBody,authorization: str | None = Header(default=None)):
    s=_session(authorization)
    p=await db.get_player(s['user_id'])
    if not p: raise HTTPException(404,'Không tìm thấy nhân vật.')
    if p['mon_phai_id']: raise HTTPException(400,'Bạn đã có Tông Môn.')
    payload=await sect_payload(db,s['user_id'])
    if int(payload.get('join_cooldown_remaining',0) or 0)>0:
        raise HTTPException(400,'Bạn đang trong thời gian chờ gia nhập Tông Môn.')
    mp=await db.get_mon_phai_by_id(int(body.sect_id))
    if not mp: raise HTTPException(404,'Tông Môn không tồn tại.')
    try:
        await ensure_member_capacity(db,int(body.sect_id))
    except ValueError as e:
        raise HTTPException(400,str(e))
    if int(mp['yeu_cau_duyet'] or 0)==1:
        await db.tao_don_xin_gia_nhap(int(body.sect_id),s['user_id'])
        publish_sect_update(int(body.sect_id),'application',{'user_id':s['user_id']})
        return {'ok':True,'message':'Đã gửi đơn xin gia nhập Tông Môn.'}
    await db.gia_nhap_mon_phai(s['user_id'],int(body.sect_id))
    await db._conn.execute('INSERT OR IGNORE INTO tong_mon_thanh_vien(mon_phai_id,user_id,chuc_vu) VALUES(?,?,0)',(int(body.sect_id),s['user_id']))
    await db._conn.commit()
    publish_sect_update(int(body.sect_id),'join',{'user_id':s['user_id']})
    return {'ok':True,'message':f'Đã gia nhập {mp["ten"]}.'}

@app.post('/api/sect/leave')
async def api_sect_leave(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    p=await db.get_player(s['user_id'])
    if not p or not p['mon_phai_id']: raise HTTPException(400,'Bạn chưa có Tông Môn.')
    sid=int(p['mon_phai_id']); mp=await db.get_mon_phai_by_id(sid)
    if mp and int(mp['chu_nhan_id'])==int(s['user_id']):
        raise HTTPException(400,'Tông chủ phải truyền ngôi trước khi rời Tông Môn.')
    await db._conn.execute('UPDATE nguoi_choi SET roi_tong_mon_luc=? WHERE user_id=?',(int(time.time()),s['user_id']))
    await db._conn.commit()
    await db.roi_mon_phai(s['user_id'])
    publish_sect_update(sid,'leave',{'user_id':s['user_id']})
    return {'ok':True,'message':'Đã rời Tông Môn.'}

@app.post('/api/sect/approval/toggle')
async def api_sect_approval_toggle(body:SectApprovalToggleBody,authorization: str | None = Header(default=None)):
    s=_session(authorization)
    p=await db.get_player(s['user_id'])
    if not p or not p['mon_phai_id']: raise HTTPException(400,'Bạn chưa có Tông Môn.')
    role=await get_sect_role(db,s['user_id'],int(p['mon_phai_id']))
    if role is None or int(role)<2: raise HTTPException(403,'Chỉ Tông chủ hoặc Phó tông chủ được thay đổi chế độ xét duyệt.')
    await db.dat_yeu_cau_duyet(int(p['mon_phai_id']),bool(body.enabled))
    publish_sect_update(int(p['mon_phai_id']),'approval')
    return {'ok':True,'message':'Đã cập nhật chế độ xét duyệt.'}

@app.post('/api/sect/application/approve')
async def api_sect_application_approve(body:SectApplicationBody,authorization: str | None = Header(default=None)):
    s=_session(authorization)
    p=await db.get_player(s['user_id'])
    if not p or not p['mon_phai_id']: raise HTTPException(400,'Bạn chưa có Tông Môn.')
    sid=int(p['mon_phai_id'])
    role=await get_sect_role(db,s['user_id'],sid)
    if role is None or int(role)<1: raise HTTPException(403,'Bạn không có quyền duyệt đơn.')
    row=await (await db._conn.execute('SELECT * FROM mon_phai_don_xin WHERE id=? AND mon_phai_id=?',(int(body.application_id),sid))).fetchone()
    if not row: raise HTTPException(404,'Đơn xin không còn tồn tại.')
    try: await ensure_member_capacity(db,sid)
    except ValueError as e: raise HTTPException(400,str(e))
    target=await db.get_player(int(row['user_id']))
    if target and target['mon_phai_id']:
        await db._conn.execute('DELETE FROM mon_phai_don_xin WHERE id=?',(int(body.application_id),)); await db._conn.commit()
        raise HTTPException(400,'Người chơi này đã gia nhập Tông Môn khác.')
    await db.gia_nhap_mon_phai(int(row['user_id']),sid)
    await db._conn.execute('INSERT OR IGNORE INTO tong_mon_thanh_vien(mon_phai_id,user_id,chuc_vu) VALUES(?,?,0)',(sid,int(row['user_id'])))
    await db._conn.execute('DELETE FROM mon_phai_don_xin WHERE user_id=?',(int(row['user_id']),))
    await db._conn.commit()
    publish_sect_update(sid,'approve',{'user_id':int(row['user_id'])})
    return {'ok':True,'message':'Đã duyệt đơn gia nhập.'}

@app.post('/api/sect/application/reject')
async def api_sect_application_reject(body:SectApplicationBody,authorization: str | None = Header(default=None)):
    s=_session(authorization)
    p=await db.get_player(s['user_id'])
    if not p or not p['mon_phai_id']: raise HTTPException(400,'Bạn chưa có Tông Môn.')
    sid=int(p['mon_phai_id'])
    role=await get_sect_role(db,s['user_id'],sid)
    if role is None or int(role)<1: raise HTTPException(403,'Bạn không có quyền từ chối đơn.')
    await db._conn.execute('DELETE FROM mon_phai_don_xin WHERE id=? AND mon_phai_id=?',(int(body.application_id),sid))
    await db._conn.commit()
    publish_sect_update(sid,'reject')
    return {'ok':True,'message':'Đã từ chối đơn gia nhập.'}

@app.post('/api/sect/member/role')
async def api_sect_member_role(body:SectMemberRoleBody,authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try: name=await set_member_role(db,s['user_id'],body.target_id,body.role)
    except ValueError as e: raise HTTPException(400,str(e))
    p=await db.get_player(s['user_id'])
    if p and p['mon_phai_id']: publish_sect_update(int(p['mon_phai_id']),'role')
    return {'ok':True,'message':f'Đã cập nhật chức vụ: {name}.'}

@app.post('/api/sect/member/transfer-owner')
async def api_sect_transfer_owner(body:SectMemberTargetBody,authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try: name=await transfer_sect_owner(db,s['user_id'],body.target_id)
    except ValueError as e: raise HTTPException(400,str(e))
    p=await db.get_player(s['user_id'])
    if p and p['mon_phai_id']: publish_sect_update(int(p['mon_phai_id']),'owner')
    return {'ok':True,'message':f'Đã truyền ngôi Tông chủ cho {name}.'}

@app.post('/api/sect/member/expel')
async def api_sect_expel(body:SectMemberTargetBody,authorization: str | None = Header(default=None)):
    s=_session(authorization)
    p=await db.get_player(s['user_id']); sid=int(p['mon_phai_id']) if p and p['mon_phai_id'] else 0
    try: name=await expel_sect_member(db,s['user_id'],body.target_id)
    except ValueError as e: raise HTTPException(400,str(e))
    if sid: publish_sect_update(sid,'expel',{'user_id':body.target_id})
    return {'ok':True,'message':f'Đã trục xuất {name}.'}

@app.post('/api/sect/donate')
async def api_sect_donate(body:SectDonateBody,authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try: r=await donate_currency(db,s['user_id'],body.vp_id,body.amount)
    except ValueError as e: raise HTTPException(400,str(e))
    p=await db.get_player(s['user_id'])
    if p and p['mon_phai_id']: publish_sect_update(int(p['mon_phai_id']),'donate')
    return {'ok':True,'message':f'Đã đóng góp, nhận {r.get("sect_exp",0):,} EXP Tông Môn.' if isinstance(r,dict) else 'Đóng góp thành công.','data':r}

@app.post('/api/sect/formation/activate')
async def api_sect_formation_activate(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try: r=await activate_or_extend_formation(db,s['user_id'])
    except ValueError as e: raise HTTPException(400,str(e))
    p=await db.get_player(s['user_id'])
    if p and p['mon_phai_id']: publish_sect_update(int(p['mon_phai_id']),'formation')
    return {'ok':True,'message':'Đã kích hoạt/duy trì Trận Pháp Tông Môn.','data':r}

@app.post('/api/sect/treasure/contribute')
async def api_sect_treasure_contribute(body:SectItemContributeBody,authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try: r=await contribute_item(db,s['user_id'],body.vp_key,body.quantity)
    except ValueError as e: raise HTTPException(400,str(e))
    p=await db.get_player(s['user_id'])
    if p and p['mon_phai_id']: publish_sect_update(int(p['mon_phai_id']),'treasure')
    return {'ok':True,'message':'Đã góp vật phẩm vào Kho Tông Môn.','data':r}

@app.post('/api/sect/treasure/list')
async def api_sect_treasure_list(body:SectTreasureListBody,authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try: r=await list_treasure_item(db,s['user_id'],body.kho_uid,body.quantity,body.price)
    except ValueError as e: raise HTTPException(400,str(e))
    p=await db.get_player(s['user_id'])
    if p and p['mon_phai_id']: publish_sect_update(int(p['mon_phai_id']),'treasure')
    return {'ok':True,'message':'Đã đưa vật phẩm lên Tông Môn Bảo Các.','data':r}

@app.post('/api/sect/treasure/buy')
async def api_sect_treasure_buy(body:SectTreasureBuyBody,authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try: r=await buy_treasure(db,s['user_id'],body.listing_id,body.quantity)
    except ValueError as e: raise HTTPException(400,str(e))
    p=await db.get_player(s['user_id'])
    if p and p['mon_phai_id']: publish_sect_update(int(p['mon_phai_id']),'treasure')
    return {'ok':True,'message':'Đã mua vật phẩm từ Tông Môn Bảo Các.','data':r}


@app.get('/api/chat/sect')
async def api_sect_chat(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try:return {'rows':await sect_chat_list(db,s['user_id'])}
    except ValueError as e:raise HTTPException(400,str(e))

@app.post('/api/chat/sect')
async def api_sect_chat_send(body:SectChatBody, authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try:
        await send_sect_chat(db,s['user_id'],body.noi_dung)
        p=await db.get_player(s['user_id'])
        if p and p['mon_phai_id']: publish_sect_update(int(p['mon_phai_id']),'sect_chat',{'user_id':int(s['user_id'])})
        return {'ok':True,'rows':await sect_chat_list(db,s['user_id'])}
    except ValueError as e:raise HTTPException(400,str(e))

@app.get('/api/events/current')
async def api_events_current(authorization: str | None = Header(default=None)):
    s=_session(authorization); return await event_payload(db,s['user_id'])

@app.get('/api/auction')
async def api_auction(category: str | None = None, authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try:return await auction_payload(db,s['user_id'],category)
    except ValueError as e:raise HTTPException(400,str(e))

@app.post('/api/auction/create')
async def api_auction_create(body:AuctionCreateBody, authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try:
        r=await create_auction(db,s['user_id'],body.vp_key,body.quantity)
        return {'ok':True,'message':'Đã đưa vật phẩm lên đấu giá trong 30 phút.','auction':r}
    except ValueError as e:raise HTTPException(400,str(e))

@app.post('/api/auction/bid')
async def api_auction_bid(body:AuctionBidBody, authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try:
        r=await bid_auction(db,s['user_id'],body.auction_id,body.currency_vp_id,body.amount)
        return {'ok':True,'message':'Trả giá thành công. Giá hiện tại đã được cập nhật.','bid':r}
    except ValueError as e:raise HTTPException(400,str(e))

@app.post('/api/pvp/search')
async def api_pvp_search(authorization: str | None = Header(default=None)):
    s=_session(authorization); r=await start_search(db,s['user_id'])
    if not r.get('ok'): raise HTTPException(400,r.get('message','Không thể tìm trận.'))
    return r

@app.get('/api/pvp/status')
async def api_pvp_status(authorization: str | None = Header(default=None)):
    s=_session(authorization); return await search_status(db,s['user_id'])

@app.post('/api/pvp/cancel')
async def api_pvp_cancel(authorization: str | None = Header(default=None)):
    s=_session(authorization); return await cancel_search(db,s['user_id'])

@app.post('/api/pvp/normal')
async def api_pvp_normal(authorization: str | None = Header(default=None)):
    s=_session(authorization); r=await pvp_normal(db,s['user_id'])
    if not r.get('ok'): raise HTTPException(400,r.get('message','Không thể đánh thường.'))
    return r

@app.get('/api/pvp/skills')
async def api_pvp_skills(authorization: str | None = Header(default=None)):
    s=_session(authorization); return {'skills':await pvp_skills(db,s['user_id'])}

@app.post('/api/pvp/skill')
async def api_pvp_skill(body:PvpSkillBody, authorization: str | None = Header(default=None)):
    s=_session(authorization); r=await pvp_skill(db,s['user_id'],body.key)
    if not r.get('ok'): raise HTTPException(400,r.get('message','Không thể dùng kỹ năng.'))
    return r

@app.get('/api/pvp/items')
async def api_pvp_items(authorization: str | None = Header(default=None)):
    s=_session(authorization); return {'items':await pvp_items(db,s['user_id'])}

@app.post('/api/pvp/item')
async def api_pvp_item(body:KeyBody, authorization: str | None = Header(default=None)):
    s=_session(authorization); r=await pvp_item(db,s['user_id'],body.key)
    if not r.get('ok'): raise HTTPException(400,r.get('message','Không thể dùng vật phẩm.'))
    return r

@app.post('/api/pvp/result-seen')
async def api_pvp_result_seen(body:KeyBody, authorization: str | None = Header(default=None)):
    s=_session(authorization); r=await mark_result_seen(db,s['user_id'],body.key); await _quest_progress(s['user_id'],'pvp_hoan_thanh'); return r

@app.get('/api/lich-su/doi-chien')
async def api_lich_su_doi_chien(authorization: str | None = Header(default=None)):
    s=_session(authorization); return {'rows':await pvp_history(db,s['user_id'])}

@app.get('/api/dot-kich-dong-phu')
async def api_dot_kich_list(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    return {'rows':await random_retreaters(db,s['user_id'],10),'daily':await raid_daily_status(db,s['user_id']),'shield':await raid_shield_status(db,s['user_id'])}

@app.post('/api/dot-kich-dong-phu')
async def api_dot_kich(body:RaidBody, authorization: str | None = Header(default=None)):
    s=_session(authorization)
    r=await raid_retreat(db,s['user_id'],body.target_id)
    if not r.get('ok'): raise HTTPException(400,r.get('message','Đột kích thất bại.'))
    r['player']=await player_payload(db,s['user_id'],s['name'])
    await REALTIME.send_user(int(body.target_id), {'type':'raid_update','from_user_id':int(s['user_id'])})
    return r

@app.get('/api/dot-kich/thong-bao')
async def api_dot_kich_thong_bao(authorization: str | None = Header(default=None)):
    s=_session(authorization); return {'rows':await raid_notifications(db,s['user_id'])}

@app.get('/api/lich-su/dot-kich')
async def api_lich_su_dot_kich(authorization: str | None = Header(default=None)):
    s=_session(authorization); return {'rows':await raid_history(db,s['user_id'])}

@app.get('/api/lich-su/be-quan')
async def api_lich_su_be_quan(authorization: str | None = Header(default=None)):
    s=_session(authorization); return {'rows':await retreat_history(db,s['user_id'])}


async def _world_chat_cleanup_loop():
    while True:
        try:
            SESSIONS.cleanup()
            ADMIN_SESSIONS.cleanup()
            try:
                await SESSIONS.flush(db._conn)
            except Exception:
                LOGGER.exception("Không ghi được phiên đăng nhập xuống SQLite")
            await cleanup_world_chat_if_due(db)
            await settle_expired_auctions(db)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print(f'[WORLD CHAT CLEANUP] {e}')
        await asyncio.sleep(30)

@app.on_event("startup")
async def startup():
    global WORLD_CHAT_CLEANUP_TASK
    _ensure_web_tables()
    await db.connect()
    await init_v51(db)
    await init_quest_system(db)
    await init_welfare_system(db)
    await init_admin_system(db)
    await init_adventure_system(db)
    await db.migrate_skill_loadout_v21()
    await init_forging(db)
    await init_city_system(db)
    await init_dungeon_system(db)
    await init_progression_balance(db)
    await init_pet_system(db)
    await init_v52(db)
    await init_titles(db)
    await init_social(db)
    await init_raid(db)
    await init_retreat_history(db)
    await init_pvp(db)
    await init_sect_v18(db)
    await init_sect_chat(db)
    await init_event_system(db)
    await init_v56(db)
    await init_v57(db)
    await init_v58(db)
    await init_v59(db)
    await init_v60(db)
    await init_v61(db)
    await init_v64(db)
    await init_v65(db)
    await init_v66(db)
    await init_v67(db)
    await init_v68(db)
    await init_v70(db)
    await init_v71(db)
    await init_v72(db)
    await init_v72_1(db)
    await init_v72_2(db)
    await init_v72_3(db)
    await init_v72_4(db)
    await init_v96(db)
    await init_v102(db)
    await init_v108(db)
    await init_v120(db)
    await init_v121(db)
    await init_v122(db)
    await init_v123(db)
    await init_v124(db)
    await init_v125(db)
    await init_v126(db)
    await init_chien_truong(db)
    try:
        loaded = await SESSIONS.load(db._conn)
        LOGGER.info('Đã nạp %s phiên đăng nhập còn hạn', loaded)
    except Exception:
        LOGGER.exception('Không nạp được phiên đăng nhập đã lưu')
    await init_first_journey(db)
    await settle_expired_auctions(db)
    await cleanup_world_chat_if_due(db)
    WORLD_CHAT_CLEANUP_TASK=asyncio.create_task(_world_chat_cleanup_loop())
    global BF_RUNTIME_TASK, BACKUP_TASK
    BF_RUNTIME_TASK=asyncio.create_task(ct_engine.BF_RUNTIME.run())
    BACKUP_TASK=asyncio.create_task(_backup_loop())


async def _backup_loop():
    """Sao lưu DB định kỳ khi server chạy lâu (lần đầu đã làm lúc khởi động, trong Database.connect)."""
    interval=max(1,int(config.BACKUP_INTERVAL_HOURS))*3600
    while True:
        await asyncio.sleep(interval)
        try:
            await asyncio.to_thread(backup_now, DB_PATH, data_paths.backup_dir(), config.BACKUP_KEEP_DAYS, config.BACKUP_MIRROR_DIR or None)
        except Exception:
            LOGGER.exception("Sao lưu DB định kỳ thất bại")


@app.on_event("shutdown")
async def shutdown():
    global WORLD_CHAT_CLEANUP_TASK
    if WORLD_CHAT_CLEANUP_TASK:
        WORLD_CHAT_CLEANUP_TASK.cancel()
        try: await WORLD_CHAT_CLEANUP_TASK
        except asyncio.CancelledError: pass
        WORLD_CHAT_CLEANUP_TASK=None
    global BF_RUNTIME_TASK
    if BF_RUNTIME_TASK:
        BF_RUNTIME_TASK.cancel()
        try: await BF_RUNTIME_TASK
        except asyncio.CancelledError: pass
        BF_RUNTIME_TASK=None
    global BACKUP_TASK
    if BACKUP_TASK:
        BACKUP_TASK.cancel()
        try: await BACKUP_TASK
        except asyncio.CancelledError: pass
        BACKUP_TASK=None
    try:
        await SESSIONS.flush(db._conn)
    except Exception:
        LOGGER.exception("Không ghi được phiên đăng nhập khi tắt server")
    await db.close()


@app.get("/")
async def index():
    # V104.1: luôn hỏi lại server để index.html không bị cache lệch phiên bản với game.js.
    return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-cache"})

@app.get("/admin")
async def admin_page():
    return FileResponse(WEB_DIR / "admin.html", headers={"Cache-Control": "no-cache"})


@app.post("/api/register")
async def register(body: AuthBody, request: Request):
    con = sqlite3.connect(DB_PATH)
    if con.execute("SELECT 1 FROM web_tai_khoan WHERE username=?", (body.username,)).fetchone():
        con.close(); raise HTTPException(409, "Tên tài khoản đã tồn tại")
    # Chống tạo tài khoản hàng loạt: đếm theo IP đăng ký trong DB nên khởi động lại server cũng không lách được.
    ip = _client_ip(request); now = int(time.time())
    if ip:
        hour, day = con.execute("SELECT SUM(created_at>?),COUNT(*) FROM web_tai_khoan WHERE reg_ip=? AND created_at>?",
                                (now - 3600, ip, now - 86400)).fetchone()
        if int(hour or 0) >= config.REGISTER_PER_IP_HOUR or int(day or 0) >= config.REGISTER_PER_IP_DAY:
            con.close()
            LOGGER.warning("Chặn đăng ký hàng loạt từ IP %s (%s/giờ, %s/ngày)", ip, hour or 0, day)
            raise HTTPException(429, "Mạng của bạn đã tạo quá nhiều tài khoản gần đây. Hãy thử lại sau.")
    user_id = _new_user_id(body.username)
    while con.execute("SELECT 1 FROM web_tai_khoan WHERE user_id=?", (user_id,)).fetchone():
        user_id += 1
    salt = secrets.token_hex(16)
    ph = await _hash_password_async(body.password, salt)
    try:
        con.execute("INSERT INTO web_tai_khoan(username,user_id,salt,password_hash,last_ip,reg_ip,created_at) VALUES(?,?,?,?,?,?,?)", (body.username, user_id, salt, ph, ip, ip, now))
        con.commit()
    except sqlite3.IntegrityError:
        # V103: hai yêu cầu đăng ký cùng tên gửi đồng thời -> báo trùng thay vì lỗi 500.
        con.close(); raise HTTPException(409, "Tên tài khoản đã tồn tại")
    con.close()
    # V13: chỉ tạo tài khoản. Nhân vật/Đạo hiệu được tạo ở bước kế tiếp.
    token = secrets.token_urlsafe(32)
    SESSIONS[token] = {"user_id": user_id, "name": body.username}
    return {"token": token, "needs_character_name": True, "player": None}


@app.post("/api/login")
async def login(body: AuthBody, request: Request):
    con = sqlite3.connect(DB_PATH)
    row = con.execute("SELECT user_id,salt,password_hash,COALESCE(is_admin,0),COALESCE(is_banned,0),COALESCE(ban_reason,'') FROM web_tai_khoan WHERE username=?", (body.username,)).fetchone()
    con.close()
    await _check_login_lock('game', body.username)
    # Luôn băm (kể cả khi tài khoản không tồn tại) để thời gian phản hồi giống nhau.
    calc = await _hash_password_async(body.password, row[1] if row else '00' * 16)
    if not row or not hmac.compare_digest(calc, row[2]):
        await RATE_LIMITER.record(_login_fail_key('game', body.username))
        raise HTTPException(401, "Sai tài khoản hoặc mật khẩu")
    await RATE_LIMITER.reset(_login_fail_key('game', body.username))
    # Chỉ ghi IP sau khi đăng nhập đúng (trước đây ghi cả khi sai mật khẩu).
    con = sqlite3.connect(DB_PATH)
    con.execute("UPDATE web_tai_khoan SET last_ip=? WHERE user_id=?",(_client_ip(request),int(row[0]))); con.commit(); con.close()
    if int(row[4] or 0)==1:
        raise HTTPException(403, "Tài khoản đã bị khóa." + (f" Lý do: {row[5]}" if row[5] else ""))
    settings=await get_settings(db)
    if int(settings.get('maintenance_mode',0))==1 and int(row[3] or 0)!=1:
        raise HTTPException(503,str(settings.get('maintenance_message') or 'Máy chủ đang bảo trì. Chỉ tài khoản có admin = 1 được vào game.'))
    token = secrets.token_urlsafe(32)
    SESSIONS[token] = {"user_id": row[0], "name": body.username}
    p = await db.get_player(row[0])
    if p is None:
        return {"token": token, "needs_character_name": True, "player": None}
    await touch_online(db,row[0],force=True)
    retreat_result = await auto_finish_retreat_if_ready(db, row[0])
    return {
        "token": token,
        "needs_character_name": False,
        "player": await player_payload(db, row[0], body.username),
        "retreat_result": retreat_result
    }


@app.post("/api/account/change-password")
async def change_password(body:ChangePasswordBody, authorization: str | None = Header(default=None)):
    sess=_session(authorization)
    con=sqlite3.connect(DB_PATH)
    row=con.execute("SELECT username,salt,password_hash FROM web_tai_khoan WHERE user_id=?",(sess["user_id"],)).fetchone()
    if not row or not hmac.compare_digest(await _hash_password_async(body.current_password,row[1]),row[2]):
        con.close(); raise HTTPException(400,"Mật khẩu hiện tại không đúng.")
    if hmac.compare_digest(body.current_password,body.new_password):
        con.close(); raise HTTPException(400,"Mật khẩu mới phải khác mật khẩu hiện tại.")
    salt=secrets.token_hex(16); ph=await _hash_password_async(body.new_password,salt)
    con.execute("UPDATE web_tai_khoan SET salt=?,password_hash=? WHERE user_id=?",(salt,ph,sess["user_id"]))
    con.commit(); con.close()
    # Thu hồi mọi phiên của tài khoản sau khi đổi mật khẩu.
    SESSIONS.revoke_user(int(sess["user_id"]))
    return {"ok":True,"message":"Đổi mật khẩu thành công. Hãy đăng nhập lại bằng mật khẩu mới."}


@app.post("/api/character/create")
async def create_character(body: CharacterCreateBody, authorization: str | None = Header(default=None)):
    sess = _session(authorization)
    if await db.get_player(sess["user_id"]):
        raise HTTPException(409, "Tài khoản này đã có Đạo hiệu.")
    ten = _normalize_character_name(body.ten)
    await _ensure_name_available("dao_hieu", ten)
    await db.create_player(sess["user_id"], ten)
    await _register_guard_name("dao_hieu", sess["user_id"], ten)
    await db._conn.execute("UPDATE nguoi_choi SET gioi_tinh=? WHERE user_id=?", (int(body.gioi_tinh), sess["user_id"]))
    await db._conn.commit()
    await touch_online(db, sess["user_id"], force=True)
    return {"ok": True, "message": f"Đạo hiệu {ten} đã được khắc vào Thiên Đạo.", "player": await player_payload(db, sess["user_id"], sess["name"])}


@app.get("/api/me")
async def me(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    p = await db.get_player(s["user_id"])
    if p is None:
        return {"needs_character_name": True}
    retreat_result = await auto_finish_retreat_if_ready(db, s["user_id"])
    payload = await player_payload(db, s["user_id"], s["name"])
    if isinstance(payload, dict) and retreat_result:
        payload["retreat_result"] = retreat_result
    return payload


@app.post("/api/cultivate")
async def api_cultivate(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    result = await cultivation_cultivate(db, s["user_id"])
    if result.get("ok"):
        await _quest_progress(s["user_id"],"tu_luyen")
        result["ky_ngo"] = await maybe_trigger_ky_ngo(db, s["user_id"], "tu_luyen")
    result["player"] = await player_payload(db, s["user_id"], s["name"])
    return result


@app.post("/api/breakthrough")
async def api_breakthrough(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    result = await guarded_breakthrough(db, s["user_id"], advance_realm)
    if result.get("ok"):
        await _quest_progress(s["user_id"],"dot_pha")
        _p=await db.get_player(s["user_id"]); await _quest_progress(s["user_id"],"dat_canh_gioi",1,{"realm_id":int(_p["cultivation_realm_id"] or 1)})
        result["ky_ngo"] = await maybe_trigger_ky_ngo(db, s["user_id"], "dot_pha")
    result["player"] = await player_payload(db, s["user_id"], s["name"])
    return result


@app.post("/api/cultivation/stage-up")
async def api_stage_up(authorization: str | None = Header(default=None)):
    s=_session(authorization); result=await stage_up(db,s["user_id"]);
    if result.get("ok"):
        await _quest_progress(s["user_id"],"thang_tang")
        if int(result.get("fate_gain",0) or 0)>0: await _quest_progress(s["user_id"],"nhan_co_duyen")
    result["player"]=await player_payload(db,s["user_id"],s["name"]); return result

@app.post("/api/cultivation/tribulation")
async def api_tribulation(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    result=await request_tribulation(db,s["user_id"])
    result["player"]=await player_payload(db,s["user_id"],s["name"])
    return result

@app.post("/api/cultivation/retreat")
async def api_retreat(body: RetreatBody, authorization: str | None = Header(default=None)):
    s=_session(authorization); result=await start_retreat(db,s["user_id"],body.minutes);
    if result.get("ok"): await _quest_progress(s["user_id"],"be_quan")
    result["player"]=await player_payload(db,s["user_id"],s["name"]); return result

@app.post("/api/cultivation/retreat/claim")
async def api_retreat_claim(authorization: str | None = Header(default=None)):
    s=_session(authorization); result=await claim_retreat(db,s["user_id"]);
    if result.get("ok"):
        result["ky_ngo"] = await maybe_trigger_ky_ngo(db, s["user_id"], "be_quan")
    result["player"]=await player_payload(db,s["user_id"],s["name"]); return result

@app.get("/api/cultivation")
async def api_cultivation(authorization: str | None = Header(default=None)):
    s=_session(authorization); return await cultivation_payload(db,s["user_id"])

@app.get('/api/dong-phu/bai-tri')
async def api_dong_phu_bai_tri(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    return await dong_phu_payload(db,s['user_id'])

@app.get('/api/khoi-dao')
async def api_khoi_dao(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    return await first_journey_payload(db, s['user_id'])

@app.post('/api/khoi-dao/{milestone_id}/claim')
async def api_khoi_dao_claim(milestone_id:int, authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try:
        return await claim_first_journey(db, s['user_id'], milestone_id)
    except ValueError as e:
        raise HTTPException(400, str(e))

@app.get('/api/dao-tam')
async def api_dao_tam(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    return await dao_tam_status(db,s['user_id'])

@app.post('/api/dao-tam/meditate')
async def api_dao_tam_meditate(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    result = await meditate_dao_tam(db,s['user_id'])
    result['player'] = await player_payload(db,s['user_id'],s['name'])
    return result

@app.post('/api/tam-ma/act/{action}')
async def api_tam_ma_act(action:str, authorization: str | None = Header(default=None)):
    s=_session(authorization)
    result = await act_tam_ma(db,s['user_id'],action)
    result['player'] = await player_payload(db,s['user_id'],s['name'])
    return result

@app.post('/api/thien-kiep/act/{action}')
async def api_thien_kiep_act(action:str, authorization: str | None = Header(default=None)):
    s=_session(authorization)
    result = await act_thien_kiep(db,s['user_id'],action,advance_realm)
    if result.get('breakthrough',{}).get('ok'):
        await _quest_progress(s['user_id'],'dot_pha')
        _p=await db.get_player(s['user_id']); await _quest_progress(s['user_id'],'dat_canh_gioi',1,{'realm_id':int(_p['cultivation_realm_id'] or 1)})
        result['ky_ngo'] = await maybe_trigger_ky_ngo(db, s['user_id'], 'dot_pha')
    result['player'] = await player_payload(db,s['user_id'],s['name'])
    return result

@app.get('/api/than-hon')
async def api_than_hon(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    return await than_hon_status(db,s['user_id'])

@app.post('/api/than-hon/luyen-than')
async def api_luyen_than(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try:
        result=await luyen_than(db,s['user_id'])
        result['player']=await player_payload(db,s['user_id'],s['name'])
        return result
    except ValueError as e:
        raise HTTPException(400,str(e))

@app.post('/api/than-hon/tham-do')
async def api_tham_do_than_thuc(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try:
        result=await tham_do_than_thuc(db,s['user_id'])
        result['player']=await player_payload(db,s['user_id'],s['name'])
        return result
    except ValueError as e:
        raise HTTPException(400,str(e))

@app.post('/api/than-hon/nang-cap')
async def api_nang_cap_than_hon(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try:
        result=await nang_cap_than_hon(db,s['user_id'])
        result['player']=await player_payload(db,s['user_id'],s['name'])
        return result
    except ValueError as e:
        raise HTTPException(400,str(e))

@app.get('/api/ky-ngo')
async def api_ky_ngo(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    return await ky_ngo_status(db, s['user_id'])

@app.post('/api/ky-ngo/choose/{choice_id}')
async def api_ky_ngo_choose(choice_id:int, authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try:
        r=await resolve_ky_ngo_choice(db, s['user_id'], choice_id)
        r['player']=await player_payload(db,s['user_id'],s['name'])
        return r
    except ValueError as e:
        raise HTTPException(400,str(e))

@app.post('/api/dong-phu/bai-tri')
async def api_dong_phu_bai_tri_place(body:DongPhuPlaceBody,authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try:
        r=await place_dong_phu_item(db,s['user_id'],body.vp_key)
        r['ok']=True
        r['player']=await player_payload(db,s['user_id'],s['name'])
        return r
    except ValueError as e:
        raise HTTPException(400,str(e))


@app.get("/api/alchemy")
async def api_alchemy(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    return await alchemy_payload(db, s["user_id"])

@app.post("/api/alchemy/start")
async def api_alchemy_start(body: AlchemyStartBody, authorization: str | None = Header(default=None)):
    s = _session(authorization)
    result = await start_alchemy(
        db, s["user_id"], body.lo_vp_key, body.tran_phap_vp_key,
        [x.dict() for x in body.ingredients], body.session_key
    )
    if not result.get("ok"):
        raise HTTPException(400, result.get("message", "Không thể luyện đan."))
    await _quest_progress(s["user_id"],"luyen_dan",1,{"thanh_cong":True,"ket_qua":result.get("ket_qua")})
    result["player"] = await player_payload(db, s["user_id"], s["name"])
    return result

@app.post("/api/alchemy/forget")
async def api_alchemy_forget(body: AlchemyForgetBody, authorization: str | None = Header(default=None)):
    s = _session(authorization)
    result = await forget_known_formula(db, s["user_id"], body.dan_id)
    if not result.get("ok"):
        raise HTTPException(400, result.get("message", "Không thể xóa công thức."))
    return result

@app.get("/api/forging")
async def api_forging(authorization: str | None = Header(default=None)):
    s=_session(authorization); return await forging_payload(db,s["user_id"])

@app.post("/api/forging/start")
async def api_forging_start(body: ForgingStartBody, authorization: str | None = Header(default=None)):
    s=_session(authorization)
    result=await start_forging(db,s["user_id"],body.lo_vp_key,body.ban_ve_vp_key,body.tran_phap_vp_key,[x.dict() for x in body.ingredients],body.session_key)
    if not result.get("ok"): raise HTTPException(400,result.get("message","Không thể Luyện Khí."))
    await _quest_progress(s["user_id"],"luyen_khi",1,{"thanh_cong":True,"ket_qua":result.get("ket_qua")})
    result["player"]=await player_payload(db,s["user_id"],s["name"]); return result


@app.get("/api/skills/loadout")
async def api_skill_loadout(authorization: str | None = Header(default=None)):
    sess=_session(authorization)
    rows=await db.get_ky_nang_da_hoc_db(sess["user_id"])
    limits=await get_slot_limits(db,sess['user_id'])
    counts={'chu_dong':0,'bi_dong':0,'tam_phap':0,'than_thong':0};skills=[]
    for r in rows:
        cat=str(r.get('phan_loai') or ('bi_dong' if int(r['loai_kn'] or 0)==1 else 'chu_dong'))
        equipped=bool(r['da_trang_bi'])
        if equipped: counts[cat]=counts.get(cat,0)+1
        skills.append({
            'key':r['key'],'ten':r['ten'],'mo_ta':r['mo_ta'],'loai_kn':int(r['loai_kn'] or 0),
            'phan_loai':cat,'phan_loai_ten':r.get('phan_loai_ten',cat),'ten_loai':r['ten_loai_ky_nang'],
            'kha_nang':int(r['kha_nang']),'ten_type':r['ten_type_ky_nang'],'chi_so':r['chi_so_su_dung'],
            'thong_so':r['thong_so'],'thong_so_goc':r.get('thong_so_goc',r['thong_so']),
            'noinang':int(r['noinang']),'noinang_goc':int(r.get('noinang_goc',r['noinang']) or 0),
            'hoi_chieu':int(r['hoi_chieu']),'hoi_chieu_goc':int(r.get('hoi_chieu_goc',r['hoi_chieu']) or 0),
            'canh_gioi_yeu_cau':int(r['canh_gioi_yeu_cau']),'equipped':equipped,'he_ky_nang':r.get('he_ky_nang','vo'),'pham_cap_ky_nang':r.get('pham_cap_ky_nang','Phàm'),
            'cap_do':int(r.get('cap_do',1)),'max_cap_do':int(r.get('max_cap_do',10)),'exp_ky_nang':int(r.get('exp_ky_nang',0)),
            'exp_can':int(r.get('exp_can',0)),'do_thuan_thuc':int(r.get('do_thuan_thuc',0)),
            'bac_linh_ngo':int(r.get('bac_linh_ngo',0)),'bac_linh_ngo_ten':r.get('bac_linh_ngo_ten','Nhập Môn'),
            'thuan_thuc_can':int(r.get('thuan_thuc_can',0)),'nhanh':r.get('nhanh'),'nhanh_ten':r.get('nhanh_ten'),
            'co_the_linh_ngo':bool(r.get('co_the_linh_ngo')),'co_the_chon_nhanh':bool(r.get('co_the_chon_nhanh')),
            'the_chat_skill_bonus_percent':float(r.get('the_chat_skill_bonus_percent',0)),'cong_phap_bonus_percent':float(r.get('cong_phap_bonus_percent',0)),
            'cong_phap':r.get('cong_phap'),'hieu_ung_chien_dau':r.get('hieu_ung_chien_dau',[]),'combo':r.get('combo'),
            'linh_can_can':str(r.get('linh_can_can') or 'vo'),'du_linh_can':await db.co_the_hoc_ky_nang_linh_can(sess['user_id'],r),
        })
    return {'skills':skills,'counts':counts,'limits':limits,
            'active_count':counts['chu_dong'],'passive_count':counts['bi_dong'],
            'tam_phap_count':counts['tam_phap'],'than_thong_count':counts['than_thong']}

@app.post("/api/skills/loadout")
async def api_skill_loadout_set(body:SkillEquipBody, authorization: str | None = Header(default=None)):
    sess=_session(authorization)
    ok,msg=await db.set_ky_nang_trang_bi(sess['user_id'],body.key,body.equipped)
    if not ok: raise HTTPException(400,msg)
    if body.equipped: await _quest_progress(sess['user_id'],'trang_bi_ky_nang')
    return {'ok':True,'message':msg}

@app.post('/api/skills/linh-ngo')
async def api_skill_linh_ngo(body:KeyBody,authorization: str | None = Header(default=None)):
    sess=_session(authorization);result=await enlighten_skill(db,sess['user_id'],body.key)
    if not result.get('ok'): raise HTTPException(400,result.get('message','Không thể lĩnh ngộ.'))
    return result

@app.post('/api/skills/branch')
async def api_skill_branch(body:SkillBranchBody,authorization: str | None = Header(default=None)):
    sess=_session(authorization);result=await choose_branch(db,sess['user_id'],body.key,body.branch)
    if not result.get('ok'): raise HTTPException(400,result.get('message','Không thể chọn nhánh.'))
    return result

@app.get('/api/skills/branches')
async def api_skill_branches(authorization: str | None = Header(default=None)):
    _session(authorization);return {'branches':SKILL_BRANCHES}

@app.get('/api/cong-phap')
async def api_cong_phap(he:str|None=None,authorization: str | None = Header(default=None)):
    sess=_session(authorization);return await manuals_payload(db,sess['user_id'],he)

@app.post('/api/cong-phap/unlock')
async def api_cong_phap_unlock(body:KeyBody,authorization: str | None = Header(default=None)):
    sess=_session(authorization);result=await unlock_tree_node(db,sess['user_id'],body.key)
    if not result.get('ok'): raise HTTPException(400,result.get('message','Không thể lĩnh ngộ node.'))
    return result

@app.post('/api/cong-phap/activate')
async def api_cong_phap_activate(body:ManualActivateBody,authorization: str | None = Header(default=None)):
    sess=_session(authorization);result=await activate_manual(db,sess['user_id'],body.manual_id)
    if not result.get('ok'): raise HTTPException(400,result.get('message','Không thể chọn Công Pháp.'))
    return result

@app.get("/api/inventory")
async def api_inventory(authorization: str | None = Header(default=None)):
    s = _session(authorization)
    items = await inventory(db, s["user_id"])
    # Khi đang tham chiến/Lịch Luyện/Bí Cảnh, Nhẫn Không Gian chỉ cho thấy Đan Dược.
    # Việc lọc nằm ở backend để không thể lách bằng cách gọi API trực tiếp.
    restricted = bool(await db.get_chien_dau_state(s["user_id"])) or bool(await _dang_bicanh(s["user_id"]))
    if restricted:
        items = [x for x in items if bool(x.get("is_pill")) and not bool(x.get("equipped"))]
    return {"items": items, "combat_inventory_limited": restricted}

@app.post("/api/inventory/discard/{vp_key}")
async def discard_inventory_item(vp_key:str, authorization: str | None = Header(default=None)):
    sess=_session(authorization)
    inv=await db._get_player_items(sess["user_id"],"nhan_khong_gian")
    item=next((x for x in inv if str(x.get("vp_key"))==str(vp_key)),None)
    if not item: raise HTTPException(404,"Vật phẩm không còn trong Nhẫn Không Gian.")
    if int(item.get("id_vp",-1))==900001: raise HTTPException(400,"Không thể vứt bỏ Linh Thạch bằng chức năng này.")
    dn=await db.get_dinh_nghia_vat_pham(int(item.get("id_vp",-1)))
    ten=str(dn["ten"] if dn else "Vật phẩm")
    qty=max(1,int(item.get("so_luong",1)))
    inv.remove(item)
    await db._save_json_items(sess["user_id"],"nhan_khong_gian",inv)
    return {"ok":True,"message":f"Đã vứt bỏ {ten} x{qty}.","vp_key":vp_key}


@app.post("/api/equip/{item_id}")
async def equip(item_id: str, authorization: str | None = Header(default=None)):
    s = _session(authorization)
    err = await db.trang_bi_vat_pham(s["user_id"], item_id)
    if err:
        raise HTTPException(400, err)
    await _quest_progress(s["user_id"],"trang_bi")
    return {"ok": True, "message": "Đã trang bị", "player": await player_payload(db, s["user_id"], s["name"])}


@app.post("/api/unequip/{slot}")
async def unequip(slot: str, authorization: str | None = Header(default=None)):
    s=_session(authorization)
    err=await db.thao_trang_bi(s['user_id'],slot)
    if err: raise HTTPException(400,err)
    return {'ok':True,'message':'Đã tháo trang bị','player':await player_payload(db,s['user_id'],s['name'])}

@app.get("/api/enhance/{vp_key}")
async def enhance_info(vp_key: str, authorization: str | None = Header(default=None)):
    s=_session(authorization)
    info,err=await db.cuong_hoa_thong_tin(s['user_id'],vp_key)
    if err: raise HTTPException(400,err)
    return {'ok':True,'info':info}

@app.post("/api/enhance/{vp_key}")
async def enhance(vp_key: str, authorization: str | None = Header(default=None)):
    s=_session(authorization)
    ok,msg=await db.cuong_hoa_vat_pham(s['user_id'],vp_key)
    if not ok: raise HTTPException(400,msg)
    await _quest_progress(s['user_id'],'cuong_hoa')
    return {'ok':True,'message':msg,'player':await player_payload(db,s['user_id'],s['name'])}

@app.get("/api/titles")
async def api_titles(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    return await titles_payload(db,s["user_id"])

@app.post("/api/titles/equip")
async def api_titles_equip(body: KeyBody, authorization: str | None = Header(default=None)):
    s=_session(authorization)
    ok,msg=await equip_title(db,s["user_id"],body.key)
    if not ok: raise HTTPException(400,msg)
    return {"ok":True,"message":msg,"titles":await titles_payload(db,s["user_id"]),"player":await player_payload(db,s["user_id"],s["name"])}

@app.get("/api/professions")
async def professions(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    return {'dan_dao':await profession_info(db,s['user_id'],'luyen_dan'),'khi_dao':await profession_info(db,s['user_id'],'luyen_khi')}

@app.get('/api/lich-su/che-tao')
async def api_lich_su_che_tao(authorization: str | None = Header(default=None)):
    s=_session(authorization); return {'rows':await craft_history(db,s['user_id'])}

@app.get('/api/lich-su/san-vat')
async def api_lich_su_san_vat(authorization: str | None = Header(default=None)):
    s=_session(authorization); return {'rows':await resource_history(db,s['user_id'])}

@app.get("/api/shop")
async def shop(tab_id: int | None = None, location_id: int | None = None, menu_key: str | None = None, authorization: str | None = Header(default=None)):
    s=_session(authorization)
    if await db.get_loai_map_hien_tai(s["user_id"]) != 0:
        raise HTTPException(400,"Cửa hàng chỉ có ở map an toàn. Hãy di chuyển tới map an toàn trước.")
    if tab_id is not None and location_id is not None:
        row=await (await db._conn.execute("SELECT * FROM tab_shop WHERE id_tab_shop=? AND dia_diem_id=? AND is_active=1",(tab_id,location_id))).fetchone()
        if not row: raise HTTPException(400,"Quầy hàng này không thuộc địa điểm NPC đang đứng.")
        if menu_key and str(row['menu_key'] or '')!=str(menu_key): raise HTTPException(400,"Hãy chọn đúng chức năng của NPC trước khi mở quầy hàng.")
    payload=await city_shop_payload(db,s['user_id'],tab_id)
    if tab_id is not None:
        payload['items']=[x for x in payload.get('items',[]) if int(x.get('tab_id',0))==int(tab_id)]
    return payload


@app.post("/api/shop/buy")
async def buy(body: ShopBuyBody, authorization: str | None = Header(default=None)):
    s=_session(authorization)
    if await db.get_loai_map_hien_tai(s["user_id"]) != 0:
        raise HTTPException(400,"Chỉ có thể mua đồ tại map an toàn.")
    # Lấy đúng temp_id từ listing thật. Trước V59 code tra itemshop bằng shop_id của
    # shop_thanh_stock nên nhiệm vụ "Bí Tịch Đầu Tiên" mua đúng sách vẫn không được tính.
    _temp_id=None
    if int(body.shop_id)==int(TUTORIAL_BOOK_SHOP_ID):
        _temp_id=int(TUTORIAL_BOOK_ID)
    elif int(body.shop_id)<0:
        _lr=await (await db._conn.execute("SELECT temp_id FROM shop_nguoi_choi_ban WHERE id=?",(-int(body.shop_id),))).fetchone()
        if _lr:_temp_id=int(_lr["temp_id"])
    else:
        _lr=await (await db._conn.execute("SELECT temp_id FROM shop_thanh_stock WHERE id=?",(int(body.shop_id),))).fetchone()
        if _lr:_temp_id=int(_lr["temp_id"])
    ok,msg=await buy_city_stock(db,s["user_id"],body.shop_id,body.quantity)
    if not ok: raise HTTPException(400,msg)
    _type=''
    if _temp_id is not None:
        _row=await db.def_fetchone("SELECT t.ten_type FROM vat_pham_dinh_nghia v LEFT JOIN type_vp t ON t.id_type=v.type WHERE v.id_vp=?",(_temp_id,))
        _type=str(_row["ten_type"] if _row else '')
    await _quest_progress(s["user_id"],"mua_vat_pham",max(1,int(body.quantity)),{"type":_type,"temp_id":_temp_id})
    return {"ok":True,"message":msg,"player":await player_payload(db,s["user_id"],s["name"])}


@app.get('/api/evolution/{vp_key}')
async def api_evolution_info(vp_key:str, authorization: str | None = Header(default=None)):
    s=_session(authorization); info,err=await evolution_info(db,s['user_id'],vp_key)
    if err: raise HTTPException(400,err)
    return info

@app.post('/api/evolution/{vp_key}')
async def api_evolution(vp_key:str, authorization: str | None = Header(default=None)):
    s=_session(authorization); ok,msg,info=await evolve_item(db,s['user_id'],vp_key)
    if not ok: raise HTTPException(400,msg)
    return {'ok':True,'message':msg,'evolution':info,'player':await player_payload(db,s['user_id'],s['name'])}

@app.get('/api/san-vat')
async def api_san_vat(authorization: str | None = Header(default=None)):
    s=_session(authorization); return await resource_payload(db,s['user_id'])

@app.post('/api/san-vat/start')
async def api_san_vat_start(body:ResourceSearchBody, authorization: str | None = Header(default=None)):
    s=_session(authorization);ok,msg,state=await start_resource_search(db,s['user_id'],body.loai,body.linh_thu_id)
    if not ok: raise HTTPException(400,msg)
    return {'ok':True,'message':msg,'data':state}

@app.post('/api/san-vat/claim')
async def api_san_vat_claim(slot:str='', authorization: str | None = Header(default=None)):
    s=_session(authorization);ok,msg,reward=await claim_resource_search(db,s['user_id'],slot)
    if not ok: raise HTTPException(400,msg)
    _loai=str((reward or {}).get('loai','')) if isinstance(reward,dict) else ''
    if not _loai:
        _lr=await (await db._conn.execute('SELECT loai FROM lich_su_san_vat WHERE player_id=? ORDER BY id DESC LIMIT 1',(s['user_id'],))).fetchone(); _loai=str(_lr['loai'] if _lr else '')
    await _quest_progress(s['user_id'],'tim_san_vat',1,{'loai':_loai})
    return {'ok':True,'message':msg,'reward':reward,'player':await player_payload(db,s['user_id'],s['name'])}


@app.get("/api/leaderboard")
async def leaderboard(type: str = "tu_vi", authorization: str | None = Header(default=None)):
    _session(authorization)
    board=str(type or "tu_vi").strip().lower()
    if board not in ("tu_vi","bi_canh","tien_tai","tong_mon"):
        raise HTTPException(400,"Loại Thiên Bảng không hợp lệ.")

    admin_ids=set()
    try:
        cols={str(r["name"]) for r in await (await db._conn.execute("PRAGMA table_info(web_tai_khoan)")).fetchall()}
        if "is_admin" in cols:
            admin_ids.update(int(r["user_id"]) for r in await (await db._conn.execute(
                "SELECT user_id FROM web_tai_khoan WHERE COALESCE(is_admin,0)=1"
            )).fetchall())
    except Exception as e:
        print(f"[LEADERBOARD] Không đọc được is_admin: {e}")
    try:
        admin_ids.update(int(x) for x in (getattr(config,"ADMIN_USER_IDS",[]) or []))
    except Exception:
        pass

    if board=="tong_mon":
        rows=await (await db._conn.execute("""SELECT m.id,m.ten,m.cap_tong_mon,m.exp_tong_mon,COUNT(n.user_id) thanh_vien
            FROM mon_phai m LEFT JOIN nguoi_choi n ON n.mon_phai_id=m.id
            GROUP BY m.id ORDER BY COALESCE(m.exp_tong_mon,0) DESC,COALESCE(m.cap_tong_mon,1) DESC,m.id ASC LIMIT 10""")).fetchall()
        return {"type":board,"rows":[{
            "rank":i+1,"sect_id":int(r["id"]),"name":str(r["ten"]),
            "level":int(r["cap_tong_mon"] or 1),"exp":int(r["exp_tong_mon"] or 0),
            "members":int(r["thanh_vien"] or 0)
        } for i,r in enumerate(rows)]}

    if board=="tu_vi":
        rows=await db.get_top_tu_vi(100)
        data=[]
        for r in rows:
            rn=str(r["cultivation_realm_name"]); st=int(r["cultivation_stage"] or 1)
            mx=await db.def_fetchone("SELECT max_stage FROM cultivation_realm WHERE id=?",(int(r["cultivation_realm_id"]),))
            display=rn if mx and int(mx["max_stage"] or 1)==1 else f"{rn} Tầng {st}"
            data.append({"user_id":int(r["user_id"]),"name":str(r["ten"] or ''),"realm":display,"exp":int(r["cultivation_exp"] or 0)})
    elif board=="bi_canh":
        rows=await (await db._conn.execute("""SELECT user_id,ten,COALESCE(bicanh_tang_cao_nhat,0) floor
            FROM nguoi_choi WHERE COALESCE(bicanh_tang_cao_nhat,0)>=2
            ORDER BY floor DESC,cultivation_realm_id DESC,cultivation_stage DESC,cultivation_exp DESC,user_id ASC""")).fetchall()
        data=[{"user_id":int(r["user_id"]),"name":str(r["ten"] or ''),"floor":int(r["floor"] or 0)} for r in rows]
    else:
        rates={900001:1,900002:10,900003:100,900004:1000}
        try:
            rr=await (await db._conn.execute("SELECT vp_id,he_so_quy_doi FROM dau_gia_tien_te WHERE is_active=1")).fetchall()
            for x in rr: rates[int(x["vp_id"])]=max(0,int(x["he_so_quy_doi"] or 0))
        except Exception:
            pass
        rows=await (await db._conn.execute("SELECT user_id,ten,linh_thach,nhan_khong_gian FROM nguoi_choi")).fetchall()
        data=[]
        for r in rows:
            try: inv=json.loads(r["nhan_khong_gian"] or '[]')
            except Exception: inv=[]
            amounts={900001:int(r["linh_thach"] or 0)}
            for it in inv:
                try:
                    iid=int(it.get("id_vp",0)); qty=max(0,int(it.get("so_luong",0) or 0))
                    if iid!=900001: amounts[iid]=amounts.get(iid,0)+qty
                except Exception: pass
            total=sum(max(0,int(amounts.get(iid,0)))*max(0,int(rate)) for iid,rate in rates.items())
            data.append({"user_id":int(r["user_id"]),"name":str(r["ten"] or ''),"wealth":int(total)})
        data.sort(key=lambda x:(-int(x["wealth"]),int(x["user_id"])))

    final=[]; normal_rank=0
    for x in data:
        is_admin=int(x["user_id"]) in admin_ids
        if is_admin:
            y=dict(x); y.update({"rank":0,"is_admin":True}); final.append(y); continue
        if normal_rank>=10: continue
        normal_rank+=1; y=dict(x); y.update({"rank":normal_rank,"is_admin":False}); final.append(y)
    return {"type":board,"rows":final}


async def _bicanh_buff_defs_map():
    return {d["buff_key"]: d for d in await db.bicanh_get_buff_defs()}


async def _bicanh_options_payload(keys: list[str]) -> list[dict]:
    defs = await _bicanh_buff_defs_map()
    out = []
    for k in keys:
        d = defs.get(k)
        if not d:
            continue
        out.append({"key": k, "ten": d["ten"], "nhom": d["nhom"], "mo_ta": d["mo_ta"]})
    return out


async def _bicanh_active_buffs_payload(user_id: int) -> list[dict]:
    state = await db.bicanh_get_state(user_id)
    defs = await _bicanh_buff_defs_map()
    out = []
    for k in state.get("buff", []) or []:
        d = defs.get(k)
        out.append({"key": k, "ten": d["ten"] if d else k, "nhom": d["nhom"] if d else "?"})
    return out


async def _bicanh_stats_payload(user_id: int) -> dict:
    p = await db.get_player(user_id)
    base = await effective_stats(db, p)
    bonus = await db.bicanh_effective_stat_bonus(user_id)
    canbang = await db.bicanh_buff_can_bang(user_id)
    atk_pct = float(bonus.get("atk_percent", 0)) + float(canbang.get("atk_percent", 0))
    hp_pct = float(bonus.get("hp_percent", 0)) + float(canbang.get("hp_percent", 0))
    def_pct = float(bonus.get("def_percent", 0))
    speed_pct = float(bonus.get("speed_percent", 0))
    cap_mult = max(1.0, float(getattr(config, "BICANH_STAT_CAP_MULTIPLIER", 1.60)))
    return {
        "atk": max(1, min(int(round(config.MAX_ATK * cap_mult)), int(round(base["atk"] * (1 + atk_pct / 100.0))))),
        "def": max(0, min(int(round(config.MAX_DEF * cap_mult)), int(round(base["def"] * (1 + def_pct / 100.0))))),
        "hp_max": max(1, min(int(round(config.MAX_HP * cap_mult)), int(round(base["hp_max"] * (1 + hp_pct / 100.0))))),
        "noi_nang": int(p["noi_nang"]), "noi_nang_max": int(base["noi_nang_max"]),
        "toc_do": max(1, int(round(base["toc_do"] * (1 + speed_pct / 100.0)))),
        "ti_le_bao_kich": min(.95, float(base["ti_le_bao_kich"]) + float(bonus.get("crit_percent", 0)) / 100.0),
        "sat_thuong_bao_kich": max(1.0, float(base["sat_thuong_bao_kich"]) + float(bonus.get("crit_damage_percent", 0)) / 100.0),
        "may_man": int(base["may_man"] + float(bonus.get("may_man_flat", 0))),
        "hut_noi_nang": float(base.get("hut_noi_nang",0)) + float(bonus.get("hut_noi_nang_percent",0)),
        "hut_mau": float(base.get("hut_mau",0)) + float(bonus.get("hut_mau_percent",0)),
        "lien_kich": float(base.get("lien_kich",0)) + float(bonus.get("lien_kich_percent",0)),
        "phan_don": float(base.get("phan_don",0)) + float(bonus.get("phan_don_percent",0)),
        "bat_tu": float(base.get("bat_tu",0)), "tuvi": float(base.get("tuvi",0)),
        "sat_thuong_chuan": int(base.get("sat_thuong_chuan",0) + float(bonus.get("sat_thuong_chuan_flat",0))),
        "canh_gioi": (await player_payload(db,user_id,p["ten"]))["canh_gioi"],
        "buff_atk_percent": round(atk_pct,2), "buff_hp_percent": round(hp_pct,2), "buff_def_percent": round(def_pct,2),
        "giam_st_percent": float(bonus.get("giam_st_percent",0)),
        "xuyen_giap_percent": float(bonus.get("xuyen_giap_percent",0)),
        "reward_tuvi_percent": float(bonus.get("reward_tuvi_percent",0)),
        "reward_linhthach_percent": float(bonus.get("reward_linhthach_percent",0)),
        "drop_rate_percent": float(bonus.get("drop_rate_percent",0)),
    }

async def _bicanh_meta(user_id:int) -> dict:
    row=await (await db._conn.execute("SELECT inventory_json FROM bicanh_state WHERE user_id=?",(user_id,))).fetchone()
    try: return json.loads(row["inventory_json"] or "{}") if row else {}
    except Exception: return {}


async def _bicanh_prepare_enemy(user_id:int):
    st=await db.bicanh_get_state(user_id)
    if not st["tang"] or st.get("cho_di_tiep"): return
    # Mỗi Huyễn Thú là một mục tiêu mới: không mang Ấn/Độc/Thiêu Đốt từ quái trước sang.
    await clear_battle_skill_state(db,user_id)
    stats=await _bicanh_stats_payload(user_id); bonus=await db.bicanh_effective_stat_bonus(user_id)
    floor=int(st["tang"]); enemy_no=int(st["quai"] or 1)
    # V59: scale Bí Cảnh dịu hơn. Tầng 1 dùng HP = Chiến lực x7,
    # công quái = (Phòng ngự + 1.5% Khí huyết) x1.35, DEF = Chiến lực x0.15.
    # Mỗi tầng HP tăng đúng +1 hệ số Chiến lực; các stat còn lại chỉ tăng nhẹ để tránh phình quá nhanh.
    hp=max(2500, round(stats["atk"] * (7.0 + 1.0*(floor-1))))
    atk=max(80, round((stats["def"] + stats["hp_max"]*.015) * (1.35 + .05*(floor-1))))
    df=max(25, round(stats["atk"] * (.15 + .015*(floor-1))))
    spd=max(1, round(8.0+(floor-1)*.35))
    hp*=max(.45,1-min(.55,float(bonus.get('monster_hp_reduction_percent',0))/100.0))
    atk*=max(.50,1-min(.50,float(bonus.get('monster_atk_reduction_percent',0))/100.0))
    df*=max(.45,1-min(.55,float(bonus.get('monster_def_reduction_percent',0))/100.0))
    hp,atk,df=int(round(hp)),int(round(atk)),int(round(df))
    spd=int(round(spd))
    is_boss=enemy_no==config.BICANH_SO_QUAI_MOI_TANG
    if is_boss:
        hp*=5; atk*=5; df*=5; spd*=5
    meta=await _bicanh_meta(user_id)
    monster_name=(f"Thủ Hộ Giả Tầng {floor}" if is_boss else f"Huyễn Thú Tầng {floor} · {enemy_no}")
    spawn_log=(f"👑 {monster_name} xuất hiện — toàn bộ chỉ số x5." if is_boss else f"🌀 {monster_name} xuất hiện.")
    meta.update({"monster_name":monster_name,"monster_atk":atk,"monster_def":df,"monster_speed":spd,"turn":1,"combat_logs":[spawn_log],"temp_def":0,"temp_atk":0})
    await db._conn.execute("UPDATE bicanh_state SET quai_hp=?,quai_hp_max=?,inventory_json=?,updated_at=? WHERE user_id=?",(hp,hp,json.dumps(meta,ensure_ascii=False),int(time.time()),user_id))
    await db._conn.commit()

async def _bicanh_payload(user_id:int) -> dict:
    status=await db.get_trang_thai_bicanh(user_id); state=await db.bicanh_get_state(user_id)
    if state["tang"] and not state.get("cho_di_tiep") and int(state.get("quai_hp") or 0)<=0: await _bicanh_prepare_enemy(user_id); state=await db.bicanh_get_state(user_id)
    stats=await _bicanh_stats_payload(user_id); meta=await _bicanh_meta(user_id)
    canbang=await db.bicanh_buff_can_bang(user_id) if state["tang"] else {"atk_percent":0,"hp_percent":0,"deficit_ratio":0}
    monster=None
    if state["tang"] and int(state.get("quai_hp_max") or 0)>0:
        monster={"ten":meta.get("monster_name","Huyễn Thú"),"hp":int(state["quai_hp"]),"hp_max":int(state["quai_hp_max"]),"atk":int(meta.get("monster_atk",0)),"def":int(meta.get("monster_def",0)),"speed":int(meta.get("monster_speed",0))}
    return {"status":status,"state":state,"stats":stats,"monster":monster,"turn":int(meta.get("turn",1)),"logs":meta.get("combat_logs",[]) or [],"max_floor":config.BICANH_SO_TANG_TOI_DA,"enemies_per_floor":config.BICANH_SO_QUAI_MOI_TANG,"buff_options":await _bicanh_options_payload(state.get("buff_options",[]) or []),"active_buffs":await _bicanh_active_buffs_payload(user_id),"can_bang":canbang,"cho_di_tiep":state.get("cho_di_tiep",False)}

async def _bicanh_finish_enemy(user_id:int, player_hp:int, logs:list[str]) -> dict:
    state=await db.bicanh_get_state(user_id); floor=int(state["tang"]); enemy_no=int(state["quai"] or 1)
    bonus=await db.bicanh_effective_stat_bonus(user_id)
    drops=await dungeon_drop_for_enemy(db,user_id,floor,enemy_no,bonus)
    if drops:
        logs.append("🎁 Bí Cảnh rơi: "+", ".join(f"{x['so_luong']} {x['ten']}" for x in drops))
    _,fate_logs=await grant_bicanh_fate(db,user_id,enemy_no)
    logs.extend(fate_logs)
    floor_tv=max(1,round(config.BICANH_TU_VI_GOC_MOI_TANG*(config.BICANH_TU_VI_HE_SO_TANG**(floor-1))))
    pet_gain=await grant_pet_exp(db,user_id,max(1,round(floor_tv/max(1,config.BICANH_SO_QUAI_MOI_TANG))))
    if pet_gain:
        logs.append(f"🐾 Linh Thú nhận +{pet_gain['gain']:,} EXP." + (f" Tăng {pet_gain['up']} cấp/tầng." if pet_gain.get('up') else ''))
    egg_drop=None
    if floor>=config.BICANH_SO_TANG_TOI_DA and enemy_no==config.BICANH_SO_QUAI_MOI_TANG:
        egg_ok,egg_drop,egg_msg=await roll_floor10_egg(db,user_id)
        if egg_msg: logs.append(f"🥚 {egg_msg}")
    thien_kiep=await record_thien_kiep_kill(db,1)
    if thien_kiep and thien_kiep.get('finished'):
        logs.append('⚡ Thiên Kiếp đã được toàn server hóa giải!')
    ky_ngo=await maybe_trigger_ky_ngo(db,user_id,"bi_canh")
    if enemy_no < config.BICANH_SO_QUAI_MOI_TANG:
        await db.bicanh_next_enemy(user_id,player_hp,0,0); await _bicanh_prepare_enemy(user_id)
        return {"ended":False,"message":f"Đã hạ Huyễn Thú {enemy_no}/{config.BICANH_SO_QUAI_MOI_TANG} ở tầng {floor}.","drops":drops,"egg":egg_drop,"ky_ngo":ky_ngo}
    tv=round(config.BICANH_TU_VI_GOC_MOI_TANG*(config.BICANH_TU_VI_HE_SO_TANG**(floor-1)))
    lt=round(config.BICANH_LINHTHACH_GOC_MOI_TANG*(config.BICANH_LINHTHACH_HE_SO_TANG**(floor-1)))
    tv=max(1,round(tv*(1+float(bonus.get('reward_tuvi_percent',0))/100.0)))
    lt=max(0,round(lt*(1+float(bonus.get('reward_linhthach_percent',0))/100.0)))
    stats=await _bicanh_stats_payload(user_id)
    heal_pct=float(bonus.get("hoi_moi_tang_percent",0)); hp_after=min(stats["hp_max"],player_hp+round(stats["hp_max"]*heal_pct/100)) if heal_pct>0 else player_hp
    mana_pct=float(bonus.get('hoi_noi_nang_moi_tang_percent',0))
    if mana_pct>0:
        p=await db.get_player(user_id); mn=int(p['noi_nang']); mn2=min(stats['noi_nang_max'],mn+round(stats['noi_nang_max']*mana_pct/100))
        if mn2>mn: await db.set_hp_noinang(user_id,noi_nang=mn2); logs.append(f"🔷 Truyền thừa hồi {mn2-mn:,} Nội năng.")
    await db.bicanh_complete_floor(user_id,hp_after,tv,lt)
    await _quest_progress(user_id,"vuot_tang_bi_canh")
    # Bí Cảnh là nguồn Lĩnh Ngộ có giới hạn tự nhiên theo số tầng: mỗi tầng chẵn +1 điểm.
    if floor % 2 == 0:
        from src.features.skill_system.service import grant_enlightenment_points
        ep=await grant_enlightenment_points(db,user_id,1,'bi_canh')
        logs.append(f"🧠 Vượt tầng {floor}: +1 Điểm Lĩnh Ngộ (hiện có {ep['total']}).")
    if floor>=config.BICANH_SO_TANG_TOI_DA:
        await db.cong_thuong_danhquai(user_id,config.BICANH_THUONG_HOAN_THANH_TU_VI,config.BICANH_THUONG_HOAN_THANH_LINHTHACH); await db.bicanh_end(user_id); await db.ket_thuc_luot_bicanh(user_id)
        return {"ended":True,"completed":True,"message":f"Phá đảo Bí Cảnh! +{tv+config.BICANH_THUONG_HOAN_THANH_TU_VI:,} tu vi, +{lt+config.BICANH_THUONG_HOAN_THANH_LINHTHACH:,} linh thạch.","drops":drops,"egg":egg_drop,"ky_ngo":ky_ngo}
    if floor % config.BICANH_BUFF_MOI_TANG_CHAN==0:
        opts=await db.bicanh_roll_buff_options(user_id)
        if opts:
            await db.bicanh_set_buff_options(user_id,opts); await db.bicanh_set_continue(user_id,True)
            return {"ended":False,"waiting_buff":True,"message":f"Vượt tầng {floor}! +{tv:,} tu vi, +{lt:,} linh thạch. Hãy chọn một Bí Cảnh Truyền Thừa.","drops":drops,"egg":egg_drop,"ky_ngo":ky_ngo}
    await _bicanh_prepare_enemy(user_id)
    return {"ended":False,"message":f"Vượt tầng {floor}! +{tv:,} tu vi, +{lt:,} linh thạch.","drops":drops,"egg":egg_drop,"ky_ngo":ky_ngo}

async def _bicanh_monster_turn(user_id:int, logs:list[str]) -> bool:
    st=await db.bicanh_get_state(user_id); meta=await _bicanh_meta(user_id); stats=await _bicanh_stats_payload(user_id); bonus=await db.bicanh_effective_stat_bonus(user_id)
    # V68: DOT/khống chế được xử lý trước lượt quái, giống Lịch Luyện thường.
    tick=await process_monster_effects(db,user_id,int(st["quai_hp"]),int(stats["atk"]))
    if tick.get('log'): logs.extend(tick['log'])
    qhp_tick=int(tick.get('monster_hp',st['quai_hp']))
    if qhp_tick!=int(st['quai_hp']):
        await db._conn.execute("UPDATE bicanh_state SET quai_hp=? WHERE user_id=?",(qhp_tick,user_id)); await db._conn.commit(); st=await db.bicanh_get_state(user_id)
    if qhp_tick<=0:
        await _bicanh_finish_enemy(user_id,int(st['player_hp']),logs); return False
    if bool(tick.get('stunned')):
        logs.append(f"🌀 {meta.get('monster_name','Huyễn Thú')} bị khống chế, mất lượt.")
        meta["turn"]=int(meta.get("turn",1))+1; meta["combat_logs"]=(meta.get("combat_logs",[])+logs)[-40:]
        await db._conn.execute("UPDATE bicanh_state SET inventory_json=?,updated_at=? WHERE user_id=?",(json.dumps(meta,ensure_ascii=False),int(time.time()),user_id)); await db._conn.commit(); return False
    defense=stats["def"]+int(meta.get("temp_def",0)); raw=giam_theo_phong_thu(int(meta.get("monster_atk",1)),defense); reduction=max(0,min(.85,float(bonus.get("giam_st_percent",0))/100)); dmg=max(1,int(round(raw*(1-reduction))))*_turn_damage_multiplier(int(meta.get('turn',1)))
    php=max(0,int(st["player_hp"])-dmg)
    if php<=0 and roll_with_luck(float(stats.get('bat_tu',0))/100.0,stats.get('may_man',0)):
        php=1; logs.append('✨ Bất Tử kích hoạt, bạn sống sót với 1 HP!')
    logs.append(f"👹 {meta.get('monster_name','Huyễn Thú')} gây {dmg:,} sát thương.")
    reflected=max(0,int(defense*float(stats.get('phan_don',0))/100.0)); qhp=int(st['quai_hp'])
    if reflected>0:
        qhp=max(0,qhp-reflected); logs.append(f"🔄 Phản đòn gây {reflected:,} sát thương.")
    meta["temp_def"]=0; meta["turn"]=int(meta.get("turn",1))+1; meta["combat_logs"]=(meta.get("combat_logs",[])+logs)[-40:]
    await db._conn.execute("UPDATE bicanh_state SET player_hp=?,quai_hp=?,inventory_json=?,updated_at=? WHERE user_id=?",(php,qhp,json.dumps(meta,ensure_ascii=False),int(time.time()),user_id)); await db._conn.commit()
    if qhp<=0:
        await _bicanh_finish_enemy(user_id,php,logs); return False
    if php<=0:
        await db.bicanh_end(user_id); await db.ket_thuc_luot_bicanh(user_id)
        phat=thong_bao_phat(await ghi_nhan_tu_vong(db,user_id,'bi_canh'))
        if phat: logs.append(phat)
        return True
    return False

async def _bicanh_apply_passives(user_id:int, logs:list[str]) -> None:
    """Kỹ năng Bị Động và Tâm Pháp (loai_kn=1) tự thi triển trong Bí Cảnh khi hết hồi chiêu, giống Lịch Luyện.

    Bí Cảnh lưu trận trong bicanh_state nên không dùng lại được combat_engine._apply_passive_skills (ghi vào chien_dau_state).
    Không tốn Nội năng; buff Công/Thủ dùng chung temp_atk/temp_def của đòn kế tiếp.
    """
    from src.features.skill_system.service import buff_effect
    st=await db.bicanh_get_state(user_id)
    if not st or not st.get("tang") or int(st.get("quai_hp") or 0)<=0: return
    p=await db.get_player(user_id); stats=await _bicanh_stats_payload(user_id); realm=await _player_realm_order(p)
    rows=await db.get_ky_nang_da_hoc_db(user_id,chi_trang_bi=True)
    for sk in rows:
        if int(sk['loai_kn'] or 0)!=1 or not int(sk['da_trang_bi'] or 0) or realm-1<int(sk['canh_gioi_yeu_cau'] or 0): continue
        if not await db.co_the_hoc_ky_nang_linh_can(user_id,sk): continue
        if int(sk.get('hoi_chieu_con_lai') or 0)>0: continue
        st=await db.bicanh_get_state(user_id)
        if int(st.get("quai_hp") or 0)<=0: break
        meta=await _bicanh_meta(user_id); bonus=await db.bicanh_effective_stat_bonus(user_id)
        php=int(st["player_hp"]); mhp=int(st["quai_hp"]); kind=int(sk['kha_nang'] or 0)
        sources={"atk":stats["atk"]+int(meta.get("temp_atk",0)),"def":stats["def"]+int(meta.get("temp_def",0)),"hp":stats["hp_max"],"toc_do":stats["toc_do"],"speed":stats["toc_do"],"may_man":stats["may_man"],"noi_nang":stats["noi_nang_max"]}
        he_so_lc=await db.lay_he_so_uy_luc_linh_can(user_id,sk); value=max(0,int(db.tinh_gia_tri_ky_nang(sk,sources)*he_so_lc/100))
        if kind==0:
            mon_def=max(0,int(meta.get("monster_def",0))*(1-max(0,min(.8,float(bonus.get("xuyen_giap_percent",0))/100))))
            mon_def=max(0,int(mon_def*await monster_def_multiplier(db,user_id)))
            dmg=(giam_theo_phong_thu(value,mon_def)+int(stats.get('sat_thuong_chuan',0)))*_turn_damage_multiplier(int(meta.get('turn',1)))
            mhp=max(0,mhp-dmg); logs.append(f"🌟 Bị động {sk['ten']} tự thi triển, gây {dmg:,} sát thương.")
            heal=min(max(0,stats['hp_max']-php),max(0,int(dmg*float(stats.get('hut_mau',0))/100.0)))
            if heal: php+=heal; logs.append(f"🩸 Hút Máu hồi {heal:,} HP.")
        elif kind==1:
            nhp=min(stats["hp_max"],php+value); logs.append(f"🌟 Bị động {sk['ten']} tự thi triển, hồi {nhp-php:,} HP."); php=nhp
        elif kind in (2,3):
            cur={'atk':float(meta.get('temp_atk',0)),'def':float(meta.get('temp_def',0)),'speed':0,'crit_rate':0,'crit_damage':0}
            base={'atk':stats['atk'],'def':stats['def'],'hp':php,'hp_max':stats['hp_max'],'noi_nang':int(p['noi_nang']),'noi_nang_max':stats['noi_nang_max']}
            res,desc=buff_effect(kind,sk,value,cur,base)
            if 'atk' in res: meta['temp_atk']=int(res['atk'])
            if 'def' in res: meta['temp_def']=int(res['def'])
            if 'hp' in res: php=int(res['hp'])
            if 'noi_nang' in res: await db.set_hp_noinang(user_id,noi_nang=int(res['noi_nang']))
            logs.append(f"🌟 Bị động {sk['ten']} tự thi triển: {desc}.")
        else:
            meta["turn"]=int(meta.get("turn",1))+1; logs.append(f"🌟 Bị động {sk['ten']} tự thi triển, khống chế Huyễn Thú 1 lượt.")
        await db._conn.execute("UPDATE bicanh_state SET quai_hp=?,player_hp=?,inventory_json=?,updated_at=? WHERE user_id=?",(mhp,php,json.dumps(meta,ensure_ascii=False),int(time.time()),user_id)); await db._conn.commit()
        if php!=int(st["player_hp"]): await db.set_hp_noinang(user_id,hp=php)
        await db.danh_dau_da_dung_ky_nang(user_id,sk['key'],sk.get('hoi_chieu'))
        await gain_skill_usage(db,user_id,str(sk['key']),max(0,int(value if kind==0 else 0)),base_exp=10)


@app.get("/api/dungeon")
async def dungeon_info(authorization: str | None = Header(default=None)):
    s=_session(authorization); return await _bicanh_payload(s["user_id"])

@app.post("/api/dungeon/start")
async def dungeon_start(authorization: str | None = Header(default=None)):
    s=_session(authorization); status=await db.get_trang_thai_bicanh(s["user_id"]); state=await db.bicanh_get_state(s["user_id"])
    if state["tang"]: raise HTTPException(400,"Bạn đang ở trong Bí Cảnh")
    if status["luot_con_lai"]<=0: raise HTTPException(400,"Hôm nay đã hết lượt Bí Cảnh")
    cam=await ly_do_cam_chien_dau(db,s["user_id"])
    if cam: raise HTTPException(400,cam)
    await db.bat_dau_luot_bicanh(s["user_id"])
    await db.bicanh_start(s["user_id"])
    # V28: vào Bí Cảnh hồi đầy theo HP tối đa thực tế trong Bí Cảnh, kể cả phần HP được buff thêm.
    _full_stats=await _bicanh_stats_payload(s["user_id"])
    _full_hp=int(_full_stats["hp_max"])
    await db._conn.execute("UPDATE bicanh_state SET player_hp=?,updated_at=? WHERE user_id=?",(_full_hp,int(time.time()),s["user_id"]))
    await db._conn.execute("UPDATE nguoi_choi SET hp=? WHERE user_id=?",(_full_hp,s["user_id"]))
    await db._conn.commit()
    await _bicanh_prepare_enemy(s["user_id"])
    await _quest_progress(s["user_id"],"vao_bi_canh")
    return {"ok":True,"message":"Đã tiến vào Vân Hải Cổ Cảnh","dungeon":await _bicanh_payload(s["user_id"])}

@app.post("/api/dungeon/normal")
async def dungeon_normal(authorization: str | None = Header(default=None)):
    s=_session(authorization); st=await db.bicanh_get_state(s["user_id"])
    if not st["tang"] or st.get("cho_di_tiep"): raise HTTPException(400,"Hiện không thể tấn công.")
    await db.giam_hoi_chieu_ky_nang_mot_luot(s["user_id"])
    meta=await _bicanh_meta(s["user_id"]); stats=await _bicanh_stats_payload(s["user_id"]); bonus=await db.bicanh_effective_stat_bonus(s["user_id"]); logs=[]
    mon_def=max(0,int(meta.get("monster_def",0))*(1-max(0,min(.8,float(bonus.get("xuyen_giap_percent",0))/100))))
    mon_def=max(0,int(mon_def*await monster_def_multiplier(db,s['user_id'])))
    atk=max(1,int(stats['atk']+int(meta.get('temp_atk',0)))); true_dmg=int(stats.get('sat_thuong_chuan',0))
    def one_hit():
        cr=chance_with_luck(float(stats['ti_le_bao_kich']),stats['may_man'],.95)
        crit=random.random()<cr; d=giam_theo_phong_thu(atk,mon_def); return max(1,int(d*(stats['sat_thuong_bao_kich'] if crit else 1))+true_dmg)*_turn_damage_multiplier(int(meta.get('turn',1))),crit
    total=0; hits=[]; d,c=one_hit(); total+=d; hits.append((d,c))
    if roll_with_luck(float(stats.get('lien_kich',0))/100.0,stats['may_man']):
        d2,c2=one_hit(); total+=d2; hits.append((d2,c2)); logs.append('⚡ Liên kích kích hoạt!')
    mhp=max(0,int(st['quai_hp'])-total); php=int(st['player_hp'])
    for i,(d,c) in enumerate(hits,1): logs.append(f"⚔️ Đòn {i} gây {d:,} sát thương"+(" — BẠO KÍCH!" if c else "."))
    heal=min(max(0,stats['hp_max']-php),max(0,int(total*float(stats.get('hut_mau',0))/100.0))); php+=heal
    p=await db.get_player(s['user_id']); mana=int(p['noi_nang']); mregen=min(max(0,stats['noi_nang_max']-mana),max(0,int(total*float(stats.get('hut_noi_nang',0))/100.0)))
    if heal: logs.append(f"🩸 Hút Máu hồi {heal:,} HP.")
    if mregen: logs.append(f"🔷 Hút Nội năng hồi {mregen:,} Nội năng.")
    meta['temp_atk']=0
    await db._conn.execute("UPDATE bicanh_state SET quai_hp=?,player_hp=?,inventory_json=? WHERE user_id=?",(mhp,php,json.dumps(meta,ensure_ascii=False),s['user_id'])); await db._conn.commit()
    if heal or mregen: await db.set_hp_noinang(s['user_id'],hp=php if heal else None,noi_nang=mana+mregen if mregen else None)
    if mhp>0:
        before_pet_hp=mhp; pet_hp,pet_action=await pet_combat_attack(db,s['user_id'],before_pet_hp,int(meta.get('monster_def',0)))
        if pet_action:
            mult=_turn_damage_multiplier(int(meta.get('turn',1))); base_pet=max(0,before_pet_hp-int(pet_hp)); boosted_pet=base_pet*mult; mhp=max(0,before_pet_hp-boosted_pet)
            if mult>1: pet_action['text']=f"🐾 {pet_action.get('pet','Linh Thú')} "+(f"thi triển {pet_action.get('skill')}" if pet_action.get('skill') else 'tấn công')+f", gây {boosted_pet:,} sát thương ⚠️ Cuồng Bạo x{mult}."
            logs.append(pet_action['text']);await db._conn.execute("UPDATE bicanh_state SET quai_hp=? WHERE user_id=?",(mhp,s['user_id']));await db._conn.commit()
    if mhp>0:
        await _bicanh_apply_passives(s['user_id'],logs); st2=await db.bicanh_get_state(s['user_id']); mhp=int(st2['quai_hp']); php=int(st2['player_hp'])
    if mhp<=0:
        res=await _bicanh_finish_enemy(s['user_id'],php,logs); return {"ok":True,"log":logs,"result":res,"dungeon":await _bicanh_payload(s['user_id'])}
    failed=await _bicanh_monster_turn(s['user_id'],logs)
    return {"ok":True,"log":logs,"result":{"ended":failed,"failed":failed,"message":"Bạn đã thất bại trong Bí Cảnh." if failed else ""},"dungeon":await _bicanh_payload(s['user_id'])}

@app.get("/api/dungeon/skills")
async def dungeon_skills(authorization: str | None = Header(default=None)):
    s=_session(authorization); p=await db.get_player(s["user_id"]); rows=await db.get_ky_nang_da_hoc_db(s["user_id"],chi_trang_bi=True); out=[]
    for r in rows:
        if str(r.get('phan_loai') or '') not in ('chu_dong','than_thong') or not int(r["da_trang_bi"] or 0): continue
        cd=await db.get_hoi_chieu_ky_nang(s["user_id"],r["key"]); left=int(cd["con_lai"])
        out.append({"key":r["key"],"ten":r["ten"],"kha_nang":r["kha_nang"],"chi_so":r["chi_so_su_dung"],"thong_so":r["thong_so"],"noi_nang":r["noinang"],"hoi_chieu":r["hoi_chieu"],"mo_ta":r["mo_ta"],"phan_loai":r.get('phan_loai'),"phan_loai_ten":r.get('phan_loai_ten'),"he_ky_nang":r.get('he_ky_nang'),"cap_do":r.get('cap_do'),"bac_linh_ngo_ten":r.get('bac_linh_ngo_ten'),"cooldown_left":left,"usable":left==0 and p["noi_nang"]>=r["noinang"]})
    return {"skills":out}

@app.post("/api/dungeon/skill")
async def dungeon_skill(body:SkillUseBody,authorization: str | None = Header(default=None)):
    s=_session(authorization); st=await db.bicanh_get_state(s["user_id"])
    if not st["tang"] or st.get("cho_di_tiep"): raise HTTPException(400,"Hiện không thể dùng kỹ năng.")
    p=await db.get_player(s["user_id"]); rows=await db.get_ky_nang_da_hoc_db(s["user_id"],chi_trang_bi=True); sk=next((r for r in rows if r["key"]==body.key and str(r.get('phan_loai') or '') in ('chu_dong','than_thong') and int(r["da_trang_bi"] or 0)==1),None)
    if not sk: raise HTTPException(400,"Kỹ năng chưa được trang bị.")
    cd=await db.get_hoi_chieu_ky_nang(s["user_id"],body.key)
    if not cd["san_sang"]: raise HTTPException(400,f"Kỹ năng còn hồi {cd['con_lai']} lượt.")
    if p["noi_nang"]<sk["noinang"]: raise HTTPException(400,"Không đủ nội năng.")
    await db.giam_hoi_chieu_ky_nang_mot_luot(s["user_id"]); await db.tru_noi_nang(s["user_id"],int(sk["noinang"])); await db.danh_dau_da_dung_ky_nang(s["user_id"],body.key)
    meta=await _bicanh_meta(s["user_id"]); stats=await _bicanh_stats_payload(s["user_id"]); kind=int(sk["kha_nang"]); sources={"atk":stats["atk"],"def":stats["def"],"hp":stats["hp_max"],"toc_do":stats["toc_do"],"speed":stats["toc_do"],"noi_nang":stats["noi_nang_max"],"may_man":stats["may_man"]}; he_so_lc=await db.lay_he_so_uy_luc_linh_can(s["user_id"],sk); value=max(1,int(db.tinh_gia_tri_ky_nang(sk,sources)*he_so_lc/100)); logs=[]; mhp=int(st["quai_hp"]); php=int(st["player_hp"]); progression_damage=0
    if kind==0:
        combo_mult,combo_log=await combo_multiplier(db,s['user_id'],sk); logs.extend(combo_log)
        mon_def=max(0,int(meta.get('monster_def',0))*(1-max(0,min(.8,float(stats.get('xuyen_giap_percent',0))/100.0))))
        mon_def=max(0,int(mon_def*await monster_def_multiplier(db,s['user_id'])))
        dmg=max(1,int(round((giam_theo_phong_thu(value,mon_def)+int(stats.get('sat_thuong_chuan',0)))*combo_mult)))*_turn_damage_multiplier(int(meta.get('turn',1)))
        progression_damage=dmg; mhp=max(0,mhp-dmg); logs.append(f"✨ {sk['ten']} gây {dmg:,} sát thương.")
        logs.extend(await apply_skill_effects(db,s['user_id'],sk))
        heal=min(max(0,stats['hp_max']-php),max(0,int(dmg*float(stats.get('hut_mau',0))/100.0))); php+=heal
        if heal: logs.append(f'🩸 Hút Máu hồi {heal:,} HP.')
        p_after=await db.get_player(s['user_id']); mregen=min(max(0,stats['noi_nang_max']-int(p_after['noi_nang'])),max(0,int(dmg*float(stats.get('hut_noi_nang',0))/100.0)))
        if mregen: await db.set_hp_noinang(s['user_id'],noi_nang=int(p_after['noi_nang'])+mregen); logs.append(f'🔷 Hút Nội năng hồi {mregen:,} Nội năng.')
    elif kind==1:
        old=php; php=min(stats["hp_max"],php+value); logs.append(f"💚 {sk['ten']} hồi {php-old:,} HP.")
    elif kind==2:
        meta["temp_def"]=int(meta.get("temp_def",0))+value; logs.append(f"🛡️ {sk['ten']} tăng {value:,} DEF cho đòn kế tiếp.")
    elif kind==3:
        meta["temp_atk"]=int(meta.get("temp_atk",0))+value; logs.append(f"🔥 {sk['ten']} tăng {value:,} ATK cho đòn kế tiếp.")
    else:
        logs.append(f"🌀 {sk['ten']} áp chế Huyễn Thú, đối thủ mất lượt."); meta["turn"]=int(meta.get("turn",1))+1; meta["combat_logs"]=(meta.get("combat_logs",[])+logs)[-40:]
        await db._conn.execute("UPDATE bicanh_state SET inventory_json=? WHERE user_id=?",(json.dumps(meta,ensure_ascii=False),s["user_id"])); await db._conn.commit(); prog=await gain_skill_usage(db,s['user_id'],body.key,0,base_exp=24); logs.append(f"📖 Thuần thục +{prog.get('mastery_gain',0)}, EXP kỹ năng +{prog.get('exp_gain',0)}."); return {"ok":True,"log":logs,"result":{"ended":False},"dungeon":await _bicanh_payload(s["user_id"])}
    await db._conn.execute("UPDATE bicanh_state SET quai_hp=?,player_hp=?,inventory_json=? WHERE user_id=?",(mhp,php,json.dumps(meta,ensure_ascii=False),s["user_id"])); await db._conn.commit()
    prog=await gain_skill_usage(db,s['user_id'],body.key,progression_damage,base_exp=24)
    logs.append(f"📖 Thuần thục +{prog.get('mastery_gain',0)}, EXP kỹ năng +{prog.get('exp_gain',0)}.")
    if int(prog.get('level_up',0) or 0)>0: logs.append(f"⬆️ {sk['ten']} đạt Lv.{prog.get('level')}.")
    if int(prog.get('cong_phap_tang_up',0) or 0)>0: logs.append(f"☯ Công Pháp tăng {prog.get('cong_phap_tang_up')} tầng.")
    if mhp>0:
        before_pet_hp=mhp; pet_hp,pet_action=await pet_combat_attack(db,s['user_id'],before_pet_hp,int(meta.get('monster_def',0)))
        if pet_action:
            mult=_turn_damage_multiplier(int(meta.get('turn',1))); base_pet=max(0,before_pet_hp-int(pet_hp)); boosted_pet=base_pet*mult; mhp=max(0,before_pet_hp-boosted_pet)
            if mult>1: pet_action['text']=f"🐾 {pet_action.get('pet','Linh Thú')} "+(f"thi triển {pet_action.get('skill')}" if pet_action.get('skill') else 'tấn công')+f", gây {boosted_pet:,} sát thương ⚠️ Cuồng Bạo x{mult}."
            logs.append(pet_action['text']);await db._conn.execute("UPDATE bicanh_state SET quai_hp=? WHERE user_id=?",(mhp,s['user_id']));await db._conn.commit()
    if mhp>0:
        await _bicanh_apply_passives(s["user_id"],logs); st2=await db.bicanh_get_state(s["user_id"]); mhp=int(st2['quai_hp']); php=int(st2['player_hp'])
    if mhp<=0:
        res=await _bicanh_finish_enemy(s["user_id"],php,logs); return {"ok":True,"log":logs,"result":res,"dungeon":await _bicanh_payload(s["user_id"])}
    failed=await _bicanh_monster_turn(s["user_id"],logs); return {"ok":True,"log":logs,"result":{"ended":failed,"failed":failed},"dungeon":await _bicanh_payload(s["user_id"])}

@app.get('/api/dungeon/pill-buffs')
async def dungeon_pill_buffs(authorization: str | None = Header(default=None)):
    s=_session(authorization); return await active_pill_payload(db,s['user_id'])

@app.get("/api/dungeon/items")
async def dungeon_items(authorization: str | None = Header(default=None)):
    s=_session(authorization); items=await inventory(db,s["user_id"]); return {"items":[i for i in items if (bool(i.get('is_pill')) or i.get('key')=='hoi_mau_dan') and int(i.get("qty",0))>0]}

@app.post("/api/dungeon/item")
async def dungeon_item(body:CombatItemBody,authorization: str | None = Header(default=None)):
    s=_session(authorization); st=await db.bicanh_get_state(s["user_id"])
    if not st["tang"]: raise HTTPException(400,"Không ở trong Bí Cảnh.")
    # Frontend gửi vp_key (mã định danh riêng của từng vật phẩm trong túi), không phải
    # key định nghĩa vật phẩm ("hoi_mau_dan"/"hoi_nguyen_dan"). Phải tra ra định nghĩa
    # trước, giống hệt /api/combat/item, nếu không mọi lần dùng đan dược sẽ luôn thất bại.
    own = await db.get_vat_pham_so_huu(body.item_id, s["user_id"])
    if not own: raise HTTPException(400,'Vật phẩm không hợp lệ.')
    try:
        pr=await use_pill(db,s["user_id"],body.item_id,'dungeon')
        msg=pr['message']
    except ValueError as e:
        raise HTTPException(400,str(e))
    await db.giam_hoi_chieu_ky_nang_mot_luot(s["user_id"])
    logs=["🧪 "+msg]; failed=await _bicanh_monster_turn(s["user_id"],logs)
    return {"ok":True,"log":logs,"result":{"ended":failed,"failed":failed},"dungeon":await _bicanh_payload(s["user_id"])}

@app.post("/api/dungeon/choose-buff")
async def dungeon_choose_buff(body:DungeonChooseBuffBody,authorization: str | None = Header(default=None)):
    s=_session(authorization); state=await db.bicanh_get_state(s["user_id"])
    if not state["tang"] or not state.get("cho_di_tiep"): raise HTTPException(400,"Hiện không có Bí Cảnh Truyền Thừa để chọn.")
    if not await db.bicanh_choose_buff(s["user_id"],body.buff_key): raise HTTPException(400,"Lựa chọn không hợp lệ.")
    await db.bicanh_set_continue(s["user_id"],False); await _bicanh_prepare_enemy(s["user_id"]); defs=await _bicanh_buff_defs_map(); d=defs.get(body.buff_key)
    await _quest_progress(s['user_id'],'chon_buff_bi_canh')
    return {"ok":True,"message":f"Đã lĩnh ngộ [{d['ten'] if d else body.buff_key}].","dungeon":await _bicanh_payload(s["user_id"])}

@app.post("/api/dungeon/leave")
async def dungeon_leave(authorization: str | None = Header(default=None)):
    s=_session(authorization); state=await db.bicanh_get_state(s["user_id"])
    if not state["tang"]: raise HTTPException(400,"Bạn không ở trong Bí Cảnh")
    await db.bicanh_end(s["user_id"]); await db.ket_thuc_luot_bicanh(s["user_id"])
    return {"ok":True,"message":"Đã chủ động rời Bí Cảnh"}


@app.get('/api/linh-thu')
async def api_linh_thu(authorization: str | None = Header(default=None)):
    s=_session(authorization); return await pet_payload(db,s['user_id'])

@app.post('/api/linh-thu/ap')
async def api_linh_thu_ap(body:EggIdBody, authorization: str | None = Header(default=None)):
    s=_session(authorization);ok,msg=await start_hatch(db,s['user_id'],body.egg_id)
    if not ok: raise HTTPException(400,msg)
    await _quest_progress(s['user_id'],'ap_trung')
    return {'ok':True,'message':msg,'data':await pet_payload(db,s['user_id'])}

@app.post('/api/linh-thu/nhan')
async def api_linh_thu_nhan(body:EggIdBody, authorization: str | None = Header(default=None)):
    s=_session(authorization);ok,msg,pet=await claim_hatch(db,s['user_id'],body.egg_id)
    if not ok: raise HTTPException(400,msg)
    await _quest_progress(s['user_id'],'nhan_linh_thu')
    return {'ok':True,'message':msg,'pet':pet,'data':await pet_payload(db,s['user_id'])}

@app.post('/api/linh-thu/trang-bi')
async def api_linh_thu_trang_bi(body:PetIdBody, authorization: str | None = Header(default=None)):
    s=_session(authorization);ok,msg=await equip_pet(db,s['user_id'],body.pet_id)
    if not ok: raise HTTPException(400,msg)
    await _quest_progress(s['user_id'],'trang_bi_linh_thu')
    return {'ok':True,'message':msg,'data':await pet_payload(db,s['user_id'])}

@app.post('/api/linh-thu/thao')
async def api_linh_thu_thao(authorization: str | None = Header(default=None)):
    s=_session(authorization);ok,msg=await unequip_pet(db,s['user_id'])
    return {'ok':ok,'message':msg,'data':await pet_payload(db,s['user_id'])}

@app.post('/api/linh-thu/cho-an')
async def api_linh_thu_cho_an(body:PetFeedBody, authorization: str | None = Header(default=None)):
    s=_session(authorization);ok,msg,hunger=await feed_pet(db,s['user_id'],body.pet_id,body.item_id)
    if not ok: raise HTTPException(400,msg)
    await _quest_progress(s['user_id'],'cho_linh_thu_an')
    return {'ok':True,'message':msg,'do_no':hunger,'data':await pet_payload(db,s['user_id'])}

@app.get("/api/tien-te")
async def api_tien_te(authorization: str | None = Header(default=None)):
    s=_session(authorization); p=await db.get_player(s["user_id"])
    try: inv=json.loads(p["nhan_khong_gian"] or "[]")
    except Exception: inv=[]
    amounts={}
    for it in inv:
        try: amounts[int(it.get("id_vp"))]=amounts.get(int(it.get("id_vp")),0)+int(it.get("so_luong",0))
        except Exception: pass
    rows=await (await db._conn.execute("""SELECT t.vp_id,t.key,t.ten,t.la_linh_thach_chinh,v.key item_key FROM tien_te_cau_hinh t LEFT JOIN vat_pham_dinh_nghia v ON v.id_vp=t.vp_id ORDER BY t.vp_id""")).fetchall()
    out=[]
    for r in rows:
        amount=int(p["linh_thach"] or 0) if int(r["la_linh_thach_chinh"] or 0) else int(amounts.get(int(r["vp_id"]),0))
        out.append({"vp_id":int(r["vp_id"]),"key":r["key"],"ten":r["ten"],"so_luong":amount})
    return {"tien_te":out}

@app.get("/api/linh-can")
async def api_linh_can(authorization: str | None = Header(default=None)):
    s=_session(authorization); p=await db.get_player(s["user_id"]); rows=await db.get_linh_can_player(s["user_id"]); hs=await db.lay_he_so_tu_luyen_linh_can(s["user_id"])
    return {"da_thuc_tinh":bool(p["linh_can_da_thuc_tinh"]),"he_so_exp":hs,"linh_can":[dict(x) for x in rows]}

@app.get("/api/linh-can/cai-thien")
async def api_linh_can_cai_thien(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    return await linh_can_options(db,s["user_id"])

@app.post("/api/linh-can/nang-cap")
async def api_linh_can_nang_cap(body: LinhCanUpgradeBody, authorization: str | None = Header(default=None)):
    s=_session(authorization); ok,msg=await nang_cap_linh_can(db,s["user_id"],body.slot)
    if not ok: raise HTTPException(400,msg)
    return {"ok":True,"message":msg,"options":await linh_can_options(db,s["user_id"]),"player":await player_payload(db,s["user_id"],s["name"])}

@app.post("/api/linh-can/doi-he")
async def api_linh_can_doi_he(body: LinhCanChangeBody, authorization: str | None = Header(default=None)):
    s=_session(authorization); ok,msg=await doi_he_linh_can(db,s["user_id"],body.slot)
    if not ok: raise HTTPException(400,msg)
    return {"ok":True,"message":msg,"options":await linh_can_options(db,s["user_id"]),"player":await player_payload(db,s["user_id"],s["name"])}

@app.post("/api/linh-can/thuc-tinh")
async def api_thuc_tinh_linh_can(authorization: str | None = Header(default=None)):
    s=_session(authorization); loai,err=await db.thuc_tinh_linh_can(s["user_id"])
    if err: raise HTTPException(400,err)
    await _quest_progress(s["user_id"],"thuc_tinh_linh_can")
    rows=await db.get_linh_can_player(s["user_id"]); hs=await db.lay_he_so_tu_luyen_linh_can(s["user_id"])
    return {"ok":True,"message":f"Thức tỉnh thành công {loai['ten']}! Tốc độ tu luyện {hs}%.","linh_can":[dict(x) for x in rows],"player":await player_payload(db,s["user_id"],s["name"])}

@app.get('/api/pills/buffs')
async def api_pill_buffs(authorization: str | None = Header(default=None)):
    s=_session(authorization); return await active_pill_payload(db,s['user_id'])

@app.post("/api/inventory/use")
async def api_inventory_use(body:InventoryUseBody,authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try:
        msg=await use_special_item(db,s['user_id'],body.vp_key)
        if str(msg).startswith('Đã học kỹ năng'): await _quest_progress(s['user_id'],'hoc_ky_nang')
        elif str(msg).startswith('Đã học '): await _quest_progress(s['user_id'],'hoc_dan_phuong')
        return {'ok':True,'message':msg,'player':await player_payload(db,s['user_id'],s['name'])}
    except ValueError as e: raise HTTPException(400,str(e))

@app.post("/api/thanh/ban")
async def api_thanh_ban(body:SellItemBody,authorization: str | None = Header(default=None)):
    s=_session(authorization); city=await current_city_payload(db,s['user_id'])
    if not city['is_safe_zone']: raise HTTPException(400,'Chỉ có thể bán vật phẩm khi đang ở trong thành.')
    try:
        price,name,full_price,qty=await sell_item(db,s['user_id'],body.vp_key,body.location_key,body.quantity)
        await _quest_progress(s['user_id'],'ban_vat_pham',max(1,int(qty)))
        return {'ok':True,'message':(f'Đã bán {qty} {name}, nhận {price:,} Linh Thạch. Vật phẩm đã được đưa lên hệ thống shop thành trì.' if int(price)==int(full_price) else f'Đã bán {qty} {name}, nhận {price:,} Linh Thạch (70% giá trị {full_price:,} Linh Thạch). Vật phẩm đã được đưa lên hệ thống shop thành trì.'),'player':await player_payload(db,s['user_id'],s['name'])}
    except ValueError as e: raise HTTPException(400,str(e))

# ===== V65: Nguyên Tinh Thương Hội =====
@app.get('/api/nguyen-tinh/exchange')
async def api_nt_exchange_get(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    if await db.get_loai_map_hien_tai(s['user_id']) != 0: raise HTTPException(400,'Chỉ giao dịch tại thành an toàn.')
    return await nt_exchange_payload(db,s['user_id'])

@app.post('/api/nguyen-tinh/exchange')
async def api_nt_exchange(body:NtExchangeBody,authorization: str | None = Header(default=None)):
    s=_session(authorization)
    if await db.get_loai_map_hien_tai(s['user_id']) != 0: raise HTTPException(400,'Chỉ giao dịch tại thành an toàn.')
    try:
        r=await exchange_nguyen_tinh(db,s['user_id'],body.amount)
        return {'ok':True,'message':f'Đã đổi {r["spent"]:,} Nguyên Tinh thành {r["received"]:,} Linh Thạch.','data':r,'player':await player_payload(db,s['user_id'],s['name'])}
    except ValueError as e: raise HTTPException(400,str(e))

@app.get('/api/nguyen-tinh/shop')
async def api_nt_shop(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    if await db.get_loai_map_hien_tai(s['user_id']) != 0: raise HTTPException(400,'Chỉ giao dịch tại thành an toàn.')
    return await nguyen_tinh_shop_payload(db,s['user_id'])

@app.post('/api/nguyen-tinh/shop/buy')
async def api_nt_shop_buy(body:NtShopBuyBody,authorization: str | None = Header(default=None)):
    s=_session(authorization)
    if await db.get_loai_map_hien_tai(s['user_id']) != 0: raise HTTPException(400,'Chỉ giao dịch tại thành an toàn.')
    try:
        r=await buy_nguyen_tinh_shop(db,s['user_id'],body.listing_id,body.quantity)
        return {'ok':True,'message':f'Đã mua {r["item_name"]} x{r["quantity"]:,}, tiêu {r["cost"]:,} Nguyên Tinh.','data':r,'player':await player_payload(db,s['user_id'],s['name'])}
    except ValueError as e: raise HTTPException(400,str(e))

@app.get('/api/nguyen-tinh/vip')
async def api_nt_vip(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    if await db.get_loai_map_hien_tai(s['user_id']) != 0: raise HTTPException(400,'Chỉ giao dịch tại thành an toàn.')
    return await nt_vip_payload(db,s['user_id'])

@app.post('/api/nguyen-tinh/vip/buy')
async def api_nt_vip_buy(body:NtVipBuyBody,authorization: str | None = Header(default=None)):
    s=_session(authorization)
    if await db.get_loai_map_hien_tai(s['user_id']) != 0: raise HTTPException(400,'Chỉ giao dịch tại thành an toàn.')
    try:
        r=await buy_nt_vip(db,s['user_id'],body.package_id)
        pkg=r['package']
        return {'ok':True,'message':f'Đã mua {pkg["days"]} ngày VIP với {pkg["nguyen_tinh"]} Nguyên Tinh.','data':r,'player':await player_payload(db,s['user_id'],s['name'])}
    except ValueError as e: raise HTTPException(400,str(e))

# ===== V7: Thành trì / lịch sử / sáng tạo công pháp =====
@app.get("/api/thanh")
async def api_thanh(authorization: str | None = Header(default=None)):
    s=_session(authorization); payload=await current_city_payload(db,s['user_id']);
    if payload.get('is_safe_zone'): await _quest_progress(s['user_id'],'vao_thanh')
    return payload

@app.get("/api/thanh/dia-diem/{location_id}")
async def api_thanh_dia_diem(location_id:int,authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try:
        payload=await location_payload(db,s['user_id'],location_id)
        await _quest_progress(s['user_id'],'mo_dia_diem',1,{'location_key':str(payload.get('location',{}).get('key',''))})
        return payload
    except ValueError as e: raise HTTPException(400,str(e))

# ---------- V121 · Chợ Đen ----------
@app.get("/api/cho-den")
async def api_cho_den(tim: str = '', authorization: str | None = Header(default=None)):
    s=_session(authorization); return await cho_den_payload(db,s["user_id"],tim[:40])

async def _cho_den_result(s, ok_msg):
    ok,msg=ok_msg
    if not ok: raise HTTPException(400,msg)
    return {"ok":True,"message":msg,"cho_den":await cho_den_payload(db,s["user_id"]),"player":await player_payload(db,s["user_id"],s["name"])}

@app.get("/api/cho-den/lich-su")
async def api_cho_den_lich_su(id_vp: int = 0, authorization: str | None = Header(default=None)):
    s=_session(authorization); return await lich_su_cho_den(db,s["user_id"],id_vp or None)

@app.post("/api/cho-den/rao-ban")
async def api_cho_den_rao_ban(body: ChoDenRaoBanBody, authorization: str | None = Header(default=None)):
    s=_session(authorization); return await _cho_den_result(s,await rao_ban(db,s["user_id"],body.vp_key,body.so_luong,body.gia,body.tien_te))

@app.post("/api/cho-den/huy")
async def api_cho_den_huy(body: ChoDenIdBody, authorization: str | None = Header(default=None)):
    s=_session(authorization); return await _cho_den_result(s,await huy_rao(db,s["user_id"],body.id))

@app.post("/api/cho-den/mua")
async def api_cho_den_mua(body: ChoDenIdBody, authorization: str | None = Header(default=None)):
    s=_session(authorization); return await _cho_den_result(s,await mua_cho_den(db,s["user_id"],body.id))


# ---------- V121 · Ngân Hàng ----------
@app.get("/api/ngan-hang")
async def api_ngan_hang(authorization: str | None = Header(default=None)):
    s=_session(authorization); return await ngan_hang_payload(db,s["user_id"])

async def _ngan_hang_result(s, ok_msg):
    ok,msg=ok_msg
    if not ok: raise HTTPException(400,msg)
    return {"ok":True,"message":msg,"ngan_hang":await ngan_hang_payload(db,s["user_id"]),"player":await player_payload(db,s["user_id"],s["name"])}

@app.post("/api/ngan-hang/gui")
async def api_ngan_hang_gui(body: NganHangBody, authorization: str | None = Header(default=None)):
    s=_session(authorization); return await _ngan_hang_result(s,await gui_tien(db,s["user_id"],body.vp_id,body.so_luong))

@app.post("/api/ngan-hang/rut")
async def api_ngan_hang_rut(body: NganHangBody, authorization: str | None = Header(default=None)):
    s=_session(authorization); return await _ngan_hang_result(s,await rut_tien(db,s["user_id"],body.vp_id,body.so_luong))


@app.get("/api/lich-su/lich-luyen")
async def api_lich_su_lich_luyen(authorization: str | None = Header(default=None)):
    s=_session(authorization); return {'rows':await get_battle_history(db,s['user_id'])}

@app.get("/api/lich-su/giao-tranh/{battle_key}")
async def api_lich_su_giao_tranh(battle_key:str,authorization: str | None = Header(default=None)):
    s=_session(authorization); d=await get_battle_detail(db,s['user_id'],battle_key)
    if not d: raise HTTPException(404,'Không tìm thấy lịch sử trận.')
    return d


# ===== Hệ thống Nhiệm Vụ Nhập Môn =====
@app.get("/api/welfare")
async def api_welfare(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    return await welfare_payload(db,s["user_id"])

@app.post("/api/daily-quests/{config_id}/claim")
async def api_daily_quest_claim(config_id:int, authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try:
        r=await claim_daily_quest(db,s["user_id"],config_id)
    except ValueError as e:
        raise HTTPException(400,str(e))
    r["player"]=await player_payload(db,s["user_id"],s["name"])
    return r

@app.get("/api/checkin")
async def api_checkin(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    return await checkin_payload(db,s["user_id"])

@app.post("/api/checkin/claim")
async def api_checkin_claim(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try:
        r=await claim_checkin(db,s["user_id"])
    except ValueError as e:
        raise HTTPException(400,str(e))
    r["player"]=await player_payload(db,s["user_id"],s["name"])
    return r

@app.post("/api/giftcode/redeem")
async def api_giftcode_redeem(body:GiftRedeemBody, authorization: str | None = Header(default=None)):
    s=_session(authorization)
    try:
        r=await redeem_gift(db,s["user_id"],body.code)
    except ValueError as e:
        raise HTTPException(400,str(e))
    r["player"]=await player_payload(db,s["user_id"],s["name"])
    return r

def _giftcode_admin_ok(token: str | None, authorization: str | None) -> None:
    """Quyền tạo/xem giftcode: phiên Admin đã đăng nhập (/api/admin/login) HOẶC token GIFTCODE_ADMIN_TOKEN.
    Trước đây chỉ có token từ biến môi trường (mặc định rỗng) nên server chưa đặt biến thì mọi thao tác đều bị từ chối."""
    if authorization and authorization.startswith("Bearer ") and ADMIN_SESSIONS.get(authorization[7:]):
        return
    expected=str(getattr(config,"GIFTCODE_ADMIN_TOKEN","") or "")
    if expected and token and secrets.compare_digest(str(token).encode(),expected.encode()):
        return
    if not token:
        raise HTTPException(403,"Chưa đăng nhập Admin. Hãy đăng nhập tài khoản Admin trên trang này"
                                + ("" if expected else " (server chưa đặt biến môi trường GIFTCODE_ADMIN_TOKEN nên chưa dùng được token)") + ".")
    raise HTTPException(403,"Admin token không hợp lệ.")

@app.get("/giftcode-admin")
async def giftcode_admin_page():
    return FileResponse(WEB_DIR / "giftcode-admin.html", headers={"Cache-Control": "no-cache"})

@app.post("/api/admin/giftcode/create")
async def api_giftcode_create(body:GiftCreateBody, x_admin_gift_token: str | None = Header(default=None, alias="X-Admin-Gift-Token"), authorization: str | None = Header(default=None)):
    _giftcode_admin_ok(x_admin_gift_token, authorization)
    try:
        return await create_gift(db,body.id,body.ten_gift,[x.dict() for x in body.items],body.isvip,body.max_uses,body.active)
    except ValueError as e:
        raise HTTPException(400,str(e))

@app.get("/api/admin/giftcode/list")
async def api_giftcode_list(x_admin_gift_token: str | None = Header(default=None, alias="X-Admin-Gift-Token"), authorization: str | None = Header(default=None)):
    _giftcode_admin_ok(x_admin_gift_token, authorization)
    rows=await (await db._conn.execute("SELECT * FROM giftcode ORDER BY id DESC LIMIT 200")).fetchall()
    out=[]
    for r in rows:
        d=dict(r)
        try: d["items"]=json.loads(d.pop("items_json") or "[]")
        except Exception: d["items"]=[]
        out.append(d)
    return {"rows":out}

@app.post("/api/admin/login")
async def api_admin_login(body:AdminLoginBody):
    con=sqlite3.connect(DB_PATH)
    row=con.execute(
        "SELECT user_id,username,salt,password_hash,COALESCE(is_admin,0),COALESCE(is_banned,0),COALESCE(ban_reason,'') "
        "FROM web_tai_khoan WHERE username=?",
        (body.username,)
    ).fetchone()
    con.close()
    await _check_login_lock('admin', body.username)
    calc=await _hash_password_async(body.password,row[2] if row else '00'*16)
    if not row or not hmac.compare_digest(calc,row[3]):
        await RATE_LIMITER.record(_login_fail_key('admin', body.username))
        raise HTTPException(401,'Sai tài khoản hoặc mật khẩu.')
    await RATE_LIMITER.reset(_login_fail_key('admin', body.username))
    if int(row[5] or 0)==1:
        raise HTTPException(403,'Tài khoản đã bị khóa.' + (f' Lý do: {row[6]}' if row[6] else ''))
    if int(row[4] or 0)!=1:
        raise HTTPException(403,'Tài khoản này không có quyền Admin.')
    token=secrets.token_urlsafe(40)
    ADMIN_SESSIONS[token]={'user_id':int(row[0]),'username':str(row[1])}
    return {'token':token,'username':str(row[1])}

@app.get("/api/admin/me")
async def api_admin_me(authorization: str | None = Header(default=None)):
    a=_admin_session(authorization); return {'username':a['username'],'settings':await get_settings(db)}

@app.get("/api/admin/players")
async def api_admin_players(q:str='', authorization: str | None = Header(default=None)):
    _admin_session(authorization); return {'rows':await list_players(db,q,200)}

@app.get("/api/admin/player/{user_id}")
async def api_admin_player(user_id:int, authorization: str | None = Header(default=None)):
    _admin_session(authorization)
    try:return await player_detail(db,user_id)
    except ValueError as e:raise HTTPException(404,str(e))

@app.post("/api/admin/player/{user_id}/vip")
async def api_admin_player_vip(user_id:int,body:AdminVipBody,authorization: str | None = Header(default=None)):
    _admin_session(authorization)
    try:return await set_vip_days(db,user_id,body.days)
    except ValueError as e:raise HTTPException(400,str(e))

@app.get('/api/admin/checkin/{day}')
async def api_admin_checkin_get(day:int,authorization: str | None = Header(default=None)):
    _admin_session(authorization)
    if day<1 or day>30: raise HTTPException(400,'Ngày điểm danh phải từ 1 đến 30.')
    r=await (await db._conn.execute('SELECT * FROM diem_danh_phan_thuong WHERE ngay_thu=?',(day,))).fetchone()
    if not r: raise HTTPException(404,'Chưa có cấu hình ngày này.')
    try: reward=json.loads(r['thuong_json'] or '{}')
    except Exception: reward={}
    return {'day':day,'reward':reward,'purity_id':int(r['do_tinh_khiet_id'] or 1) if 'do_tinh_khiet_id' in r.keys() else 1,
            'purity_percent':int(r['do_tinh_khiet'] or 20) if 'do_tinh_khiet' in r.keys() else 20}

@app.post('/api/admin/checkin/{day}')
async def api_admin_checkin_set(day:int,body:AdminCheckinBody,authorization: str | None = Header(default=None)):
    _admin_session(authorization)
    if day<1 or day>30: raise HTTPException(400,'Ngày điểm danh phải từ 1 đến 30.')
    ranges={1:(1,39),2:(40,69),3:(70,100),4:(101,120)}; lo,hi=ranges[body.purity_id]
    if not lo<=body.purity_percent<=hi: raise HTTPException(400,f'% tinh khiết phải nằm trong {lo}-{hi}% với phẩm đã chọn.')
    reward=dict(body.reward or {})
    # Điểm danh không được phát Công Pháp; claim backend vẫn có lớp lọc lần cuối.
    await db._conn.execute('''INSERT INTO diem_danh_phan_thuong(ngay_thu,items_json,thuong_json,active,do_tinh_khiet_id,do_tinh_khiet)
                              VALUES(?,?,?,1,?,?) ON CONFLICT(ngay_thu) DO UPDATE SET thuong_json=excluded.thuong_json,
                              active=1,do_tinh_khiet_id=excluded.do_tinh_khiet_id,do_tinh_khiet=excluded.do_tinh_khiet''',
                           (day,'[]',json.dumps(reward,ensure_ascii=False,separators=(',',':')),body.purity_id,body.purity_percent))
    await db._conn.commit(); return {'ok':True,'day':day,'reward':reward,'purity_id':body.purity_id,'purity_percent':body.purity_percent}

@app.post("/api/admin/player/{user_id}/item")
async def api_admin_player_item(user_id:int,body:AdminItemBody,authorization: str | None = Header(default=None)):
    _admin_session(authorization)
    try:return await admin_add_item(db,user_id,body.item,body.quantity,body.purity_id,body.purity_percent)
    except ValueError as e:raise HTTPException(400,str(e))

@app.post("/api/admin/player/{user_id}/ban")
async def api_admin_player_ban(user_id:int,body:AdminBanBody,authorization: str | None = Header(default=None)):
    _admin_session(authorization)
    try:
        r=await set_ban(db,user_id,body.banned,body.reason)
        _invalidate_account_ban_cache(user_id)
        if body.banned:
            SESSIONS.revoke_user(int(user_id))
        return r
    except ValueError as e:raise HTTPException(400,str(e))

@app.post('/api/admin/player/{user_id}/ban-ip')
async def api_admin_player_ban_ip(user_id:int,body:AdminIpBanBody,authorization: str | None = Header(default=None)):
    _admin_session(authorization)
    try:
        result = await set_ip_ban(db,user_id,body.banned,body.reason)
        _invalidate_ip_ban_cache(str(result.get('ip') or ''))
        return result
    except ValueError as e:raise HTTPException(400,str(e))

@app.delete('/api/admin/player/{user_id}')
async def api_admin_player_delete(user_id:int,body:AdminDeleteBody,authorization: str | None = Header(default=None)):
    _admin_session(authorization)
    if str(body.confirm).strip().upper()!='XOA': raise HTTPException(400,'Hãy xác nhận bằng chữ XOA.')
    try:
        r=await delete_account(db,user_id)
        _invalidate_account_ban_cache(user_id)
        SESSIONS.revoke_user(int(user_id))
        return r
    except ValueError as e: raise HTTPException(400,str(e))


@app.get('/api/admin/events')
async def api_admin_events(authorization: str | None = Header(default=None)):
    _admin_session(authorization); return {'rows':await admin_events_payload(db)}

@app.post('/api/admin/events/start')
async def api_admin_events_start(body:AdminEventStartBody, authorization: str | None = Header(default=None)):
    _admin_session(authorization)
    try:
        return await admin_start_event(
            db,body.key,body.hours,body.linh_can_yeu_cau,
            body.atk_bonus_percent,body.hp_bonus_percent,body.def_bonus_percent,
            body.exp_bonus_percent,body.cultivation_penalty_percent,body.kill_target
        )
    except ValueError as e:raise HTTPException(400,str(e))

@app.post('/api/admin/events/stop')
async def api_admin_events_stop(body:AdminEventStopBody, authorization: str | None = Header(default=None)):
    _admin_session(authorization)
    try:return await admin_stop_event(db,body.key)
    except ValueError as e:raise HTTPException(400,str(e))

@app.get('/api/admin/nguyen-tinh-shop')
async def api_admin_nt_shop(authorization: str | None = Header(default=None)):
    _admin_session(authorization); return {'rows':await nt_admin_shop_list(db)}

@app.post('/api/admin/nguyen-tinh-shop')
async def api_admin_nt_shop_save(body:AdminNtShopBody,authorization: str | None = Header(default=None)):
    _admin_session(authorization)
    try:return await nt_admin_shop_upsert(db,body.item,body.price_nt,body.stock,body.purity_id,body.purity_percent,body.is_public,body.listing_id)
    except ValueError as e:raise HTTPException(400,str(e))

@app.delete('/api/admin/nguyen-tinh-shop/{listing_id}')
async def api_admin_nt_shop_delete(listing_id:int,authorization: str | None = Header(default=None)):
    _admin_session(authorization)
    try:return await nt_admin_shop_delete(db,listing_id)
    except ValueError as e:raise HTTPException(400,str(e))

@app.get("/api/admin/settings")
async def api_admin_settings(authorization: str | None = Header(default=None)):
    _admin_session(authorization); return await get_settings(db)

@app.post("/api/admin/settings")
async def api_admin_settings_save(body:AdminSettingsBody,authorization: str | None = Header(default=None)):
    _admin_session(authorization); return await set_settings(db,body.exp_percent,body.maintenance_mode,body.maintenance_message)


@app.get("/api/admin/reports/overview")
async def api_admin_reports_overview(days:int=30, authorization: str | None = Header(default=None)):
    """Dữ liệu tổng hợp cho tab Báo cáo & Thống kê của Admin."""
    _admin_session(authorization)
    return await admin_report_payload(db,days)


@app.get("/api/admin/reports/chart/{kind}")
async def api_admin_reports_chart(kind:str, days:int=30, authorization: str | None = Header(default=None)):
    """Biểu đồ SVG nhẹ, không phụ thuộc matplotlib; kind: daily | realms | activity."""
    _admin_session(authorization)
    try:
        data=await admin_report_chart(db,kind,days)
    except ValueError as e:
        raise HTTPException(400,str(e))
    return Response(content=data,media_type="image/svg+xml; charset=utf-8",headers={"Cache-Control":"no-store"})


@app.get("/api/admin/reports/excel")
async def api_admin_reports_excel(days:int=30, authorization: str | None = Header(default=None)):
    """Xuất báo cáo XLSX nhiều sheet bằng OOXML chuẩn, không cần thư viện nặng."""
    _admin_session(authorization)
    data,filename=await admin_report_excel(db,days)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition":f'attachment; filename="{filename}"',
            "Cache-Control":"no-store",
        },
    )


@app.get("/api/admin/reports/print")
async def api_admin_reports_print(days:int=30, authorization: str | None = Header(default=None)):
    """Bản HTML báo cáo định dạng sẵn để in hoặc lưu PDF."""
    _admin_session(authorization)
    html=await admin_report_print_html(db,days)
    return HTMLResponse(content=html,headers={"Cache-Control":"no-store"})

register_quest_routes(app, db, _session)
app.include_router(build_the_chat_router(db, _session, _quest_progress))


# =====================================================================
# V103 · Xếp hàng thao tác ghi theo người chơi
# ---------------------------------------------------------------------
# Nhiều endpoint kiểm tra điều kiện ("còn lượt", "đã đóng góp hôm nay chưa", "đang ở
# trong Bí Cảnh chưa"...) rồi mới ghi DB. Hai request cùng lúc của CÙNG một người chơi
# (bấm đúp, mạng lag gửi lại, mở 2 tab) có thể cùng vượt qua bước kiểm tra.
# Middleware này cho mọi request ghi (POST/PUT/PATCH/DELETE) của một người chơi chạy lần lượt.
# Đặt ở cuối file để nó là lớp ngoài cùng, bao cả các middleware kiểm tra trạng thái phía trên.
# Dùng lock riêng (không dùng player_lock của service) để tránh tự khóa chéo task.
# =====================================================================
_WRITE_LOCKS: dict[int, asyncio.Lock] = {}
WRITE_LOCK_TIMEOUT = 20


def _write_lock(user_id: int) -> asyncio.Lock:
    lock = _WRITE_LOCKS.get(int(user_id))
    if lock is None:
        lock = _WRITE_LOCKS.setdefault(int(user_id), asyncio.Lock())
    return lock


@app.middleware('http')
async def serialize_player_writes(request: Request, call_next):
    path = request.url.path
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE') and path.startswith('/api/') and not path.startswith('/api/admin'):
        auth = request.headers.get('authorization', '')
        sess = SESSIONS.get(auth[7:]) if auth.startswith('Bearer ') else None
        if sess:
            lock = _write_lock(int(sess['user_id']))
            acq = asyncio.ensure_future(lock.acquire())
            done, _ = await asyncio.wait({acq}, timeout=WRITE_LOCK_TIMEOUT)
            if not done:
                acq.cancel()
                # Nếu lock vừa kịp lấy được đúng lúc hủy thì trả lại ngay, tránh kẹt khóa.
                acq.add_done_callback(lambda f: lock.release() if (not f.cancelled() and f.exception() is None and f.result()) else None)
                return JSONResponse(status_code=429, content={'detail': 'Thao tác trước vẫn đang xử lý. Vui lòng thử lại.'})
            try:
                return await call_next(request)
            finally:
                lock.release()
    return await call_next(request)
