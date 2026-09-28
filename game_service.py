import datetime
import os
import random
import time
from dataclasses import dataclass

import config
from database import Database, get_canh_gioi_info, get_next_canh_gioi_info

FAST_MODE = os.getenv("WEB_FAST_MODE", "1") == "1"
CULTIVATE_CD = 8 if FAST_MODE else config.TULUYEN_COOLDOWN_GIAY
COMBAT_CD = 6 if FAST_MODE else config.DANHQUAI_COOLDOWN_GIAY


def _monster_name(idx: int) -> str:
    available = [q for q in config.QUAI_VAT if q["canh_gioi_yeu_cau"] <= idx]
    return random.choice(available or config.QUAI_VAT[:1])["ten"]


def monster_stats(idx: int) -> dict:
    return {
        "ten": _monster_name(idx),
        "hp": round(config.QUAI_HP_GOC * (config.QUAI_HP_HE_SO ** idx)),
        "atk": round(config.QUAI_ATK_GOC * (config.QUAI_ATK_HE_SO ** idx)),
        "def": round(config.QUAI_DEF_GOC * (config.QUAI_DEF_HE_SO ** idx)),
        "tu_vi_thuong": round(config.QUAI_TUVI_GOC * (config.QUAI_TUVI_HE_SO ** idx)),
        "linh_thach_thuong": round(config.QUAI_LINHTHACH_GOC * (config.QUAI_LINHTHACH_HE_SO ** idx)),
    }


async def effective_stats(db: Database, player) -> dict:
    atk_item, def_item, hp_item = await db.tinh_bonus_trang_bi(player["user_id"])
    return {
        "atk": int(player["atk"] + atk_item),
        "def": int(player["def"] + def_item),
        "hp_max": int(player["hp_max"] + hp_item),
    }


def _row_dict(row):
    return dict(row) if row is not None else None


async def player_payload(db: Database, user_id: int, name: str) -> dict:
    p = await db.get_or_create_player(user_id, name)
    cg = get_canh_gioi_info(p["canh_gioi_idx"])
    nxt = get_next_canh_gioi_info(p["canh_gioi_idx"])
    stats = await effective_stats(db, p)
    now = int(time.time())
    cultivate_left = max(0, CULTIVATE_CD - (now - p["last_tuluyen"]))
    combat_left = max(0, COMBAT_CD - (now - p["last_danhquai"]))
    need = nxt["tu_vi_can"] if nxt else max(1, p["tu_vi"])
    progress = min(100, round((p["tu_vi"] / max(1, need)) * 100, 1))
    linh_can_parts = (p["linh_can"] or "").split("+")
    linh_can_names = [config.LINH_CAN[k]["ten"] for k in linh_can_parts if k in config.LINH_CAN]
    return {
        "user_id": p["user_id"],
        "ten": p["ten"],
        "tu_vi": p["tu_vi"],
        "linh_thach": p["linh_thach"],
        "hp": p["hp"],
        "hp_max": stats["hp_max"],
        "atk": stats["atk"],
        "def": stats["def"],
        "canh_gioi_idx": p["canh_gioi_idx"],
        "canh_gioi": cg["ten"],
        "canh_gioi_tiep": nxt["ten"] if nxt else None,
        "tu_vi_can": need,
        "progress": progress,
        "linh_can": " · ".join(linh_can_names) if linh_can_names else "Chưa thức tỉnh",
        "cultivate_cd": cultivate_left,
        "combat_cd": combat_left,
        "dot_pha_bonus": round(float(p["dot_pha_bonus"] or 0) * 100),
    }


async def cultivate(db: Database, user_id: int, name: str) -> dict:
    p = await db.get_or_create_player(user_id, name)
    now = int(time.time())
    elapsed = now - p["last_tuluyen"]
    if elapsed < CULTIVATE_CD:
        left = CULTIVATE_CD - elapsed
        return {"ok": False, "message": f"Đang nhập định. Còn {left} giây mới có thể tu luyện tiếp."}

    tuvi_min = int(await db.get_cau_hinh_float("tuluyen_tuvi_min", config.TULUYEN_TUVI_MIN))
    tuvi_max = int(await db.get_cau_hinh_float("tuluyen_tuvi_max", config.TULUYEN_TUVI_MAX))
    lt_min = int(await db.get_cau_hinh_float("tuluyen_linhthach_min", config.TULUYEN_LINHTHACH_MIN))
    lt_max = int(await db.get_cau_hinh_float("tuluyen_linhthach_max", config.TULUYEN_LINHTHACH_MAX))
    tuvi = random.randint(tuvi_min, tuvi_max)
    lt = random.randint(lt_min, lt_max)

    # Linh căn Thủy trong source cũ chỉ hoạt động cho đơn linh căn; web hỗ trợ cả song/tam linh căn.
    for k in (p["linh_can"] or "").split("+"):
        if k in config.LINH_CAN:
            tuvi = int(tuvi * (1 + config.LINH_CAN[k].get("tuluyen_mult", 0)))

    ngo_dao = random.random() < config.TY_LE_NGO_DAO
    if ngo_dao:
        tuvi *= 3

    await db.update_tuluyen(user_id, tuvi, lt)
    try:
        await db.tang_dem_nhiemvu(user_id, datetime.date.today().isoformat(), "tuluyen")
        await db.tang_dem_nhiemvu_tuan(user_id, "tuluyen")
        await db.tang_tong_tuluyen(user_id)
        await db.cong_tuvi_tuan(user_id, tuvi)
    except Exception:
        pass
    return {
        "ok": True,
        "title": "Ngộ Đạo!" if ngo_dao else "Tu luyện thành công",
        "message": f"Hấp thu linh khí: +{tuvi:,} tu vi, +{lt:,} linh thạch.",
        "tu_vi_nhan": tuvi,
        "linh_thach_nhan": lt,
    }


async def breakthrough(db: Database, user_id: int, name: str) -> dict:
    p = await db.get_or_create_player(user_id, name)
    cur = get_canh_gioi_info(p["canh_gioi_idx"])
    nxt = get_next_canh_gioi_info(p["canh_gioi_idx"])
    if nxt is None:
        return {"ok": False, "message": "Đã đạt cảnh giới cao nhất hiện có."}
    if p["tu_vi"] < nxt["tu_vi_can"]:
        return {"ok": False, "message": f"Cần {nxt['tu_vi_can']:,} tu vi để đột phá {nxt['ten']}."}

    bonus = min(float(p["dot_pha_bonus"] or 0), config.PHA_CANH_DAN_BONUS_TOI_DA)
    base = await db.get_cau_hinh_float(f"canhgioi_ty_le_{p['canh_gioi_idx'] + 1}", nxt["ty_le_thanh_cong"])
    global_rate = await db.get_cau_hinh_float("he_so_ty_le_dotpha", 1.0)
    rate = min(0.97, max(0.02, base * global_rate + bonus))
    if p["dot_pha_bonus"] > 0:
        await db.reset_dot_pha_bonus(user_id)

    if random.random() < rate:
        new_idx = p["canh_gioi_idx"] + 1
        await db.set_canh_gioi(user_id, new_idx)
        delta_atk = nxt["atk_bonus"] - cur["atk_bonus"]
        delta_def = nxt["def_bonus"] - cur["def_bonus"]
        delta_hp = nxt["hp_bonus"] - cur["hp_bonus"]
        await db.cong_chi_so_dot_pha(user_id, delta_atk, delta_def, delta_hp)
        try:
            await db.them_diem_ky_nang(user_id, 1)
        except Exception:
            pass
        return {
            "ok": True,
            "title": "Đột phá thành công!",
            "message": f"{cur['ten']} ➜ {nxt['ten']} · +{delta_atk} ATK · +{delta_def} DEF · +{delta_hp} HP.",
            "rate": round(rate * 100),
        }

    lost = int(p["tu_vi"] * nxt["hinh_phat"])
    await db.apply_hinh_phat(user_id, lost)
    return {
        "ok": False,
        "title": "Đột phá thất bại",
        "message": f"Thiên lôi bất thành, mất {lost:,} tu vi. Tỷ lệ lần này là {rate*100:.0f}%.",
        "rate": round(rate * 100),
    }


def simulate_combat(atk: int, defense: int, hp: int, monster: dict) -> dict:
    mhp = monster["hp"]
    php = hp
    rounds = []
    for turn in range(1, 31):
        crit = random.random() < 0.12
        dmg = max(1, atk - monster["def"])
        if crit:
            dmg *= 2
        dmg = int(dmg)
        mhp -= dmg
        rounds.append({"turn": turn, "actor": "player", "damage": dmg, "crit": crit})
        if mhp <= 0:
            return {"win": True, "turns": turn, "player_hp": max(1, php), "monster_hp": 0, "log": rounds[-8:]}
        mdmg = max(1, monster["atk"] - defense)
        php -= mdmg
        rounds.append({"turn": turn, "actor": "monster", "damage": mdmg, "crit": False})
        if php <= 0:
            return {"win": False, "turns": turn, "player_hp": 1, "monster_hp": max(1, mhp), "log": rounds[-8:]}
    win = (php / max(1, hp)) >= (mhp / max(1, monster["hp"]))
    return {"win": win, "turns": 30, "player_hp": max(1, php), "monster_hp": max(0, mhp), "log": rounds[-8:]}


async def fight(db: Database, user_id: int, name: str) -> dict:
    p = await db.get_or_create_player(user_id, name)
    now = int(time.time())
    elapsed = now - p["last_danhquai"]
    if elapsed < COMBAT_CD:
        left = COMBAT_CD - elapsed
        return {"ok": False, "message": f"Thể lực chưa hồi phục. Còn {left} giây."}

    stats = await effective_stats(db, p)
    mon = monster_stats(p["canh_gioi_idx"])
    result = simulate_combat(stats["atk"], stats["def"], min(p["hp"], stats["hp_max"]), mon)
    await db.dat_last_danhquai(user_id, now)
    battle_damage = max(0, int(p["hp"]) - int(result["player_hp"]))
    if battle_damage:
        await db.apply_sat_thuong(user_id, battle_damage)
    if result["win"]:
        await db.cong_thuong_danhquai(user_id, mon["tu_vi_thuong"], mon["linh_thach_thuong"])
        try:
            await db.tang_dem_nhiemvu(user_id, datetime.date.today().isoformat(), "danhquai")
            await db.tang_dem_nhiemvu_tuan(user_id, "danhquai")
            await db.tang_tong_danhquai_thang(user_id)
        except Exception:
            pass
        drop = None
        if random.random() < config.DROP_TY_LE_SAU_KHI_THANG:
            defs = await db.get_tat_ca_dinh_nghia_vat_pham()
            candidates = [d for d in defs if d["loai"] in config.SLOT_TEN_HIEN_THI and d["canh_gioi_yeu_cau"] <= p["canh_gioi_idx"] and not d["admin_only"] and not d["hidden"]]
            if candidates:
                d = random.choice(candidates)
                await db.them_vat_pham(user_id, d["key"], 1)
                drop = d["ten"]
        return {
            "ok": True, "win": True, "monster": mon, "combat": result,
            "title": f"Hạ gục {mon['ten']}!",
            "message": f"+{mon['tu_vi_thuong']:,} tu vi · +{mon['linh_thach_thuong']:,} linh thạch" + (f" · Nhặt được {drop}" if drop else ""),
            "drop": drop,
        }

    return {
        "ok": True, "win": False, "monster": mon, "combat": result,
        "title": f"Bại dưới tay {mon['ten']}",
        "message": f"Bị thương và mất {battle_damage} HP. Hãy hồi phục trước khi tái chiến.",
    }


async def inventory(db: Database, user_id: int) -> list[dict]:
    rows = await db.get_tui_do(user_id)
    out = []
    for r in rows:
        d = await db.get_dinh_nghia_vat_pham(r["vat_pham_key"])
        if not d:
            continue
        out.append({
            "id": r["id"], "key": r["vat_pham_key"], "ten": d["ten"], "loai": d["loai"],
            "slot": config.SLOT_TEN_HIEN_THI.get(d["loai"], "Vật phẩm"), "do_hiem": d["do_hiem"],
            "atk": d["atk_bonus"], "def": d["def_bonus"], "hp": d["hp_bonus"],
            "equipped": bool(r["da_trang_bi"]), "qty": r["so_luong"], "enhance": r["cuong_hoa_cap"],
        })
    return out


async def shop_items(db: Database) -> list[dict]:
    defs = await db.get_tat_ca_dinh_nghia_vat_pham()
    out = []
    for d in defs:
        if d["loai"] not in config.SLOT_TEN_HIEN_THI:
            continue
        if d["canh_gioi_yeu_cau"] > config.SHOP_CANHGIOI_YEU_CAU_TOI_DA or d["admin_only"] or d["hidden"]:
            continue
        out.append({
            "key": d["key"], "ten": d["ten"], "slot": config.SLOT_TEN_HIEN_THI[d["loai"]],
            "do_hiem": d["do_hiem"], "atk": d["atk_bonus"], "def": d["def_bonus"], "hp": d["hp_bonus"],
            "price": int(d["gia_ban"] * config.SHOP_GIA_HE_SO), "required_idx": d["canh_gioi_yeu_cau"],
        })
    return out[:36]
