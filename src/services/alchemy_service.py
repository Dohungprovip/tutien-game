import json
import random
import time
import uuid
from collections import defaultdict

from .city_service import SPECIAL_HERB_ID, match_recipe_with_wildcard, profession_info, ensure_profession_ready, craft_duration, finish_craft_profession
from src.core.player_locks import inventory_lock
from src.features.thien_phu.service import get_thien_phu_bonuses, get_thien_phu_skills
from src.features.thien_phu import skills as tp_skills


def _json_list(value):
    if isinstance(value, list):
        return value
    try:
        data = json.loads(value or "[]")
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _clamp(v: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, float(v)))


async def _cfg(db, key: str, default: float) -> float:
    return float(await db.get_cau_hinh_float(key, default))


async def _option_map(db) -> dict[int, str]:
    cur = await db._conn.execute("SELECT id_chi_so,tac_dung FROM vat_pham_chi_so")
    return {int(r["id_chi_so"]): str(r["tac_dung"]) for r in await cur.fetchall()}


def _sum_named_opts(item: dict, option_names: dict[int, str]) -> dict[str, float]:
    out = defaultdict(float)
    for opt in item.get("opts", []) or []:
        try:
            name = option_names.get(int(opt.get("id")))
            if name:
                out[name] += float(opt.get("value", 0) or 0)
        except Exception:
            pass
    return dict(out)


async def _owned_alchemy_items(db, user_id: int):
    inv = await db._get_player_items(user_id, "nhan_khong_gian")
    eq = await db._get_player_items(user_id, "da_trang_bi")
    all_items = [(x, False) for x in inv] + [(x, True) for x in eq]
    result = []
    for item, equipped in all_items:
        dn = await db.get_dinh_nghia_vat_pham(int(item.get("id_vp", -1)))
        if not dn:
            continue
        row = dict(dn)
        result.append({
            "vp_key": str(item.get("vp_key")),
            "id_vp": int(item.get("id_vp")),
            "so_luong": int(item.get("so_luong", 1)),
            "opts": item.get("opts", []) or [],
            "pham_cap_id": int(item.get("pham_cap_id") or row.get("pham_cap_id") or 1),
            "do_tinh_khiet_id": int(item.get("do_tinh_khiet_id") or row.get("do_tinh_khiet_id") or 1),
            "ten": row.get("ten", "Vật phẩm"),
            "type": int(row.get("type") or 0),
            "loai": row.get("loai") or "",
            "tran_phap_id": row.get("tran_phap_id"),
            "equipped": equipped,
        })
    return result


async def _quality_info(db, purity_id: int) -> dict:
    cur = await db._conn.execute("SELECT * FROM do_tinh_khiet_vat_pham WHERE id=?", (int(purity_id),))
    r = await cur.fetchone()
    return dict(r) if r else {"id": 1, "ten": "Hạ phẩm", "bonus_luyen_dan": 0, "ti_le_chi_so": 20, "thu_tu": 1}


async def _grade_name(db, grade_id: int) -> str:
    cur = await db._conn.execute("SELECT ten FROM pham_cap_vat_pham WHERE id=?", (int(grade_id),))
    r = await cur.fetchone()
    return str(r["ten"]) if r else f"Phẩm cấp {grade_id}"


async def _enrich_known_formula(db, entry: dict) -> dict:
    """Bổ sung tỷ lệ gốc, mô tả và tác dụng đan từ DB để dữ liệu cũ/mới đều hiển thị đủ."""
    out = dict(entry)
    try:
        cur = await db._conn.execute(
            "SELECT id,dan_id,ten_cong_thuc,ti_le_thanh_cong,ti_le_no_lo,mo_ta FROM dan_duoc_cong_thuc WHERE id=? OR dan_id=? ORDER BY (id=?) DESC LIMIT 1",
            (int(out.get("cong_thuc_id", -1) or -1), int(out.get("dan_id", -1) or -1), int(out.get("cong_thuc_id", -1) or -1)),
        )
        f = await cur.fetchone()
        if not f:
            return out
        out["ti_le_thanh_dan"] = float(f["ti_le_thanh_cong"] or 0)
        out["ti_le_no_lo"] = float(f["ti_le_no_lo"] or 0)
        out["mo_ta_cong_thuc"] = str(f["mo_ta"] or "")
        dan = await db.get_dinh_nghia_vat_pham(int(f["dan_id"]))
        if dan:
            out["mo_ta_dan_duoc"] = str(dan["mo_ta"] or "") if "mo_ta" in dan.keys() else ""
            out["pham_cap_ten"] = await _grade_name(db, int(dan["pham_cap_id"] or 1)) if "pham_cap_id" in dan.keys() else ""
            try:
                from .pill_service import pill_effect_preview
                txt = await pill_effect_preview(db, {}, dan)
                if txt:
                    out["tac_dung"] = [txt]
            except Exception:
                pass
    except Exception:
        pass
    return out


async def alchemy_payload(db, user_id: int) -> dict:
    p = await db.get_player(user_id)
    items = await _owned_alchemy_items(db, user_id)
    option_names = await _option_map(db)
    type_ids = await db.get_type_vp_ids()
    herb_type = type_ids.get("thao_duoc", -999)
    cauldron_type = type_ids.get("lo_luyen_dan", -998)
    formation_type = type_ids.get("tran_phap", -997)

    herbs, cauldrons, formations = [], [], []
    for x in items:
        q = await _quality_info(db, x["do_tinh_khiet_id"])
        common = dict(x)
        common["do_tinh_khiet_ten"] = q.get("ten")
        common["pham_cap_ten"] = await _grade_name(db, x["pham_cap_id"])
        if x["type"] == herb_type:
            herbs.append(common)
        elif x["type"] == cauldron_type:
            common["alchemy_opts"] = _sum_named_opts(x, option_names)
            cauldrons.append(common)
        elif x["type"] == formation_type and x.get("tran_phap_id"):
            cur = await db._conn.execute("SELECT * FROM tran_phap WHERE id_tran_phap=? AND trang_thai=1", (int(x["tran_phap_id"]),))
            tr = await cur.fetchone()
            if tr and str(tr["linh_vuc"] if "linh_vuc" in tr.keys() else "luyen_dan") == "luyen_dan":
                common["tran_phap"] = dict(tr)
                common["alchemy_opts"] = _sum_named_opts({"opts": _json_list(tr["opts"])}, option_names)
                formations.append(common)

    known = []
    if p:
        try:
            known = _json_list(p["cong_thuc_dan_da_biet"])
        except Exception:
            known = []
        # Bỏ các lần thử sai từng bị lưu nhầm trước đây.
        known = [k for k in known if isinstance(k, dict) and int(k.get("dung_cong_thuc", 1) or 0) == 1]
        known = [await _enrich_known_formula(db, k) for k in known]

    # Không trả nguyên liệu công thức bí mật ra frontend. Người chơi tự thử thảo dược,
    # backend mới là nơi duy nhất dò/đối chiếu dan_duoc_cong_thuc.
    return {
        "herbs": herbs,
        "cauldrons": cauldrons,
        "formations": formations,
        "cong_thuc_dan_da_biet": known,
        "retreating": bool(p and p["is_retreating"]),
        "can_start": bool(p and not p["is_retreating"]),
        "max_herb_slots": int(await _cfg(db, "luyen_dan_so_o_thao_duoc", 10)),
        "profession": await profession_info(db, user_id, "luyen_dan"),
        "base_duration_seconds": 1800,
    }

def _selected_item_map(inv: list[dict]) -> dict[str, dict]:
    return {str(x.get("vp_key")): x for x in inv if x.get("vp_key")}


async def _validate_formation(db, formation_item: dict | None, formula: dict | None, cauldron: dict) -> tuple[bool, str, list]:
    if not formation_item:
        return True, "", []
    tran_id = formation_item.get("tran_phap_id")
    if not tran_id:
        return False, "Vật phẩm được chọn không gắn Trận Pháp hợp lệ.", []
    cur = await db._conn.execute("SELECT * FROM tran_phap WHERE id_tran_phap=? AND trang_thai=1", (int(tran_id),))
    tr = await cur.fetchone()
    if not tr:
        return False, "Trận Pháp không tồn tại hoặc đã bị khóa.", []
    if "linh_vuc" in tr.keys() and str(tr["linh_vuc"] or "luyen_dan") != "luyen_dan":
        return False, "Trận Pháp này thuộc Khí Đạo, không thể dùng cho Luyện Đan.", []
    yeu_cau = {}
    try:
        yeu_cau = json.loads(tr["yeu_cau"] or "{}")
    except Exception:
        pass
    if yeu_cau.get("pham_cap_lo_toi_thieu") and int(cauldron["pham_cap_id"]) < int(yeu_cau["pham_cap_lo_toi_thieu"]):
        return False, "Phẩm cấp lò chưa đủ điều kiện kích hoạt Trận Pháp.", []
    if formula and yeu_cau.get("pham_cap_dan_toi_da") and int(formula["pham_cap_id"]) > int(yeu_cau["pham_cap_dan_toi_da"]):
        return False, "Trận Pháp này không hỗ trợ phẩm cấp đan của công thức được nhận diện.", []
    return True, "", _json_list(tr["opts"])

async def _load_active_formulas(db) -> list[dict]:
    cur = await db._conn.execute("SELECT * FROM dan_duoc_cong_thuc WHERE trang_thai=1 ORDER BY pham_cap_id,id")
    out = []
    for r in await cur.fetchall():
        d = dict(r)
        d["nguyen_lieu"] = sorted(_json_list(d.get("nguyen_lieu")), key=lambda x: int(x.get("thu_tu", 0)))
        dan = await db.get_dinh_nghia_vat_pham(int(d["dan_id"]))
        d["dan_ten"] = dan["ten"] if dan else f"Đan #{d['dan_id']}"
        out.append(d)
    return out


def _formula_totals(formula: dict) -> dict[int, int]:
    totals = defaultdict(int)
    for x in _json_list(formula.get("nguyen_lieu")):
        totals[int(x.get("thao_duoc_id", 0))] += int(x.get("so_luong", 0))
    return dict(totals)


def _selected_totals(selected: list[dict]) -> dict[int, int]:
    totals = defaultdict(int)
    for x in selected:
        totals[int(x.get("id_vp", 0))] += int(x.get("so_luong", 0))
    return dict(totals)


def _identify_formula(formulas: list[dict], selected: list[dict]) -> tuple[dict | None, bool, bool]:
    """Nhận diện công thức, hỗ trợ Tiên Đạo Thảo thay đúng 1 đơn vị thảo dược bất kỳ mỗi đơn vị."""
    totals = _selected_totals(selected)
    exact = [f for f in formulas if match_recipe_with_wildcard(_formula_totals(f), totals, SPECIAL_HERB_ID)]
    candidate = exact[0] if len(exact) == 1 else (exact[0] if exact else None)
    totals_ok = bool(candidate)
    if candidate is None:
        # Chỉ để lưu lần thử sai: tìm công thức có nhiều loại thường trùng nhất.
        selected_ids = {k for k, v in totals.items() if v > 0 and k != SPECIAL_HERB_ID}
        ranked=[]
        for f in formulas:
            req_ids=set(_formula_totals(f).keys())
            score=len(selected_ids & req_ids)
            if score: ranked.append((score,f))
        if ranked:
            ranked.sort(key=lambda x:x[0], reverse=True)
            if len(ranked)==1 or ranked[0][0]>ranked[1][0]: candidate=ranked[0][1]
    if not candidate:
        return None, False, False
    # Trải từng bước thành chuỗi đơn vị để không phụ thuộc cách chia ô (vd. 2 ô x1 = 1 ô x2).
    required_order = [int(x.get("thao_duoc_id", 0)) for x in candidate["nguyen_lieu"] for _ in range(max(1, int(x.get("so_luong", 1) or 1)))]
    selected_order = [int(x.get("id_vp",0)) for x in selected for _ in range(max(1, int(x.get("so_luong", 1) or 1)))]
    order_ok = totals_ok and len(selected_order)==len(required_order) and all(sid==rid or sid==SPECIAL_HERB_ID for sid,rid in zip(selected_order,required_order))
    return candidate, totals_ok, order_ok

async def _requirements_valid(formula: dict, selected: list[dict]) -> tuple[bool, str]:
    reqs = _json_list(formula.get("nguyen_lieu"))
    for req in reqs:
        herb_id = int(req.get("thao_duoc_id", 0))
        rows = [x for x in selected if int(x.get("id_vp", 0)) == herb_id]
        # Tiên Đạo Thảo là vật thay thế tuyệt đối và không bị chặn bởi yêu cầu phẩm/tinh khiết.
        for x in rows:
            if req.get("pham_cap_toi_thieu") is not None and int(x.get("pham_cap_id", 1)) < int(req["pham_cap_toi_thieu"]):
                return False, f"{x.get('ten','Thảo dược')} chưa đạt phẩm cấp tối thiểu."
            if req.get("do_tinh_khiet_toi_thieu") is not None and int(x.get("do_tinh_khiet_id", 1)) < int(req["do_tinh_khiet_toi_thieu"]):
                return False, f"{x.get('ten','Thảo dược')} chưa đạt độ tinh khiết tối thiểu."
    return True, ""


async def _save_known_formula(db, user_id: int, formula: dict | None, selected: list[dict], dung_cong_thuc: bool):
    if not formula:
        return
    cur = await db._conn.execute("SELECT cong_thuc_dan_da_biet FROM nguoi_choi WHERE user_id=?", (int(user_id),))
    row = await cur.fetchone()
    known = _json_list(row["cong_thuc_dan_da_biet"] if row else "[]")
    steps = []
    for i, x in enumerate(selected, 1):
        steps.append({
            "thu_tu": i,
            "thao_duoc_id": int(x.get("id_vp", 0)),
            "ten_thao_duoc": str(x.get("ten", "Thảo dược")),
            "so_luong": int(x.get("so_luong", 1)),
        })
    entry = {
        "cong_thuc_id": int(formula["id"]),
        "dan_id": int(formula["dan_id"]),
        "ten_dan_duoc": str(formula.get("dan_ten") or formula.get("ten_cong_thuc") or "Đan dược"),
        "thu_tu_thao_duoc": steps,
        "dung_cong_thuc": 1 if dung_cong_thuc else 0,
        "cap_nhat_luc": int(time.time()),
    }
    replaced = False
    for i, old in enumerate(known):
        if int(old.get("dan_id", -1)) == int(entry["dan_id"]):
            known[i] = entry
            replaced = True
            break
    if not replaced:
        known.append(entry)
    await db._conn.execute(
        "UPDATE nguoi_choi SET cong_thuc_dan_da_biet=? WHERE user_id=?",
        (json.dumps(known, ensure_ascii=False, separators=(",", ":")), int(user_id)),
    )


async def forget_known_formula(db, user_id: int, dan_id: int) -> dict:
    async with inventory_lock(int(user_id)):
        cur = await db._conn.execute("SELECT cong_thuc_dan_da_biet FROM nguoi_choi WHERE user_id=?", (int(user_id),))
        row = await cur.fetchone()
        if not row:
            return {"ok": False, "message": "Không tìm thấy nhân vật."}
        known = _json_list(row["cong_thuc_dan_da_biet"])
        kept = [k for k in known if not (isinstance(k, dict) and int(k.get("dan_id", -1)) == int(dan_id))]
        if len(kept) == len(known):
            return {"ok": False, "message": "Công thức này không có trong danh sách đã biết."}
        await db._conn.execute(
            "UPDATE nguoi_choi SET cong_thuc_dan_da_biet=? WHERE user_id=?",
            (json.dumps(kept, ensure_ascii=False, separators=(",", ":")), int(user_id)),
        )
        await db._conn.commit()
        return {"ok": True, "message": "Đã xóa công thức khỏi danh sách đã biết."}


async def calculate_alchemy_rate(db, formula: dict, selected: list[dict], cauldron: dict, formation_opts: list, order_correct: bool, user_id: int | None = None) -> dict:
    option_names = await _option_map(db)
    cauldron_opts = _sum_named_opts(cauldron, option_names)
    formation_item = {"opts": formation_opts}
    formation_named = _sum_named_opts(formation_item, option_names)

    weighted_bonus = 0.0
    weighted_grade_extra = 0.0
    total_qty = 0
    req_by_id = {int(x["thao_duoc_id"]): x for x in _json_list(formula["nguyen_lieu"])}
    for s in selected:
        qty = int(s["so_luong"])
        q = await _quality_info(db, int(s["do_tinh_khiet_id"]))
        weighted_bonus += float(q.get("bonus_luyen_dan", 0) or 0) * qty
        req = req_by_id.get(int(s["id_vp"]))
        min_grade = int((req or {}).get("pham_cap_toi_thieu") or 1)
        weighted_grade_extra += max(0, int(s["pham_cap_id"]) - min_grade) * qty
        total_qty += qty
    ingredient_bonus = weighted_bonus / max(1, total_qty)
    grade_extra_avg = weighted_grade_extra / max(1, total_qty)
    grade_bonus_step = await _cfg(db, "luyen_dan_bonus_thao_duoc_moi_cap", 0.5)
    ingredient_bonus += grade_extra_avg * grade_bonus_step

    base_success = float(formula["ti_le_thanh_cong"])
    base_explode = float(formula["ti_le_no_lo"])
    order_bonus = await _cfg(db, "luyen_dan_bonus_dung_cong_thuc", 50.0) if order_correct else 0.0
    down_per_grade = await _cfg(db, "luyen_dan_giam_thanh_dan_moi_cap", 5.0)
    up_explode_per_grade = await _cfg(db, "luyen_dan_tang_no_lo_moi_cap", 5.0)
    grade_penalty = max(0, int(formula["pham_cap_id"]) - 1)

    success = base_success + order_bonus - grade_penalty * down_per_grade + ingredient_bonus
    success += cauldron_opts.get("ti_le_thanh_dan", 0) + formation_named.get("ti_le_thanh_dan", 0)
    # V108: Thiên Phú Đan Đạo.
    talent = await get_thien_phu_bonuses(db, int(user_id)) if user_id is not None else {}
    talent_success = float(talent.get("alchemy_success", 0))
    success += talent_success

    explode = base_explode - order_bonus + grade_penalty * up_explode_per_grade
    explode -= cauldron_opts.get("giam_ti_le_no_lo", 0) + formation_named.get("giam_ti_le_no_lo", 0)

    success = _clamp(success)
    explode = _clamp(explode)
    # Xác suất kết quả phải khả thi; hai cấu hình vẫn được tính độc lập, phần chồng lấn ưu tiên Thành Đan.
    effective_explode = min(explode, max(0.0, 100.0 - success))
    failure = max(0.0, 100.0 - success - effective_explode)
    return {
        "thanh_dan": round(success, 2),
        "no_lo": round(explode, 2),
        "no_lo_thuc_te": round(effective_explode, 2),
        "that_bai": round(failure, 2),
        "bonus_nguyen_lieu": round(ingredient_bonus, 2),
        "bonus_dung_thu_tu": round(order_bonus, 2),
        "cauldron_opts": cauldron_opts,
        "formation_opts": formation_named,
        "thien_phu_thanh_dan": round(talent_success, 2),
        "thien_phu_them_dan": round(float(talent.get("alchemy_extra", 0)), 2),
    }


async def calculate_pill_quantity(db, formula: dict, rates: dict, selected: list[dict]) -> int:
    qty = random.randint(max(1, int(formula["so_dan_min"])), max(1, int(formula["so_dan_max"])))
    qty += int(round(rates["cauldron_opts"].get("tang_so_luong_dan", 0)))
    qty += int(round(rates["formation_opts"].get("tang_so_luong_dan", 0)))
    # V108: Thiên Phú Đan Đạo tăng số đan theo %, phần lẻ thành cơ hội nhận thêm 1 viên.
    extra = max(1, qty) * float(rates.get("thien_phu_them_dan", 0) or 0) / 100.0
    qty += int(extra) + (1 if random.random() < extra - int(extra) else 0)
    return max(1, qty)


async def calculate_pill_quality(db, formula: dict, selected: list[dict], rates: dict) -> int:
    if not selected:
        return 1
    total = sum(int(x["so_luong"]) for x in selected)
    avg_purity = sum(int(x["do_tinh_khiet_id"]) * int(x["so_luong"]) for x in selected) / max(1, total)
    avg_grade = sum(int(x["pham_cap_id"]) * int(x["so_luong"]) for x in selected) / max(1, total)
    score = avg_purity + max(0.0, avg_grade - int(formula["pham_cap_id"])) * await _cfg(db, "luyen_dan_diem_pham_cap_nguyen_lieu", 0.25)
    score += rates["cauldron_opts"].get("tang_pham_chat_dan", 0) / 25.0
    score += rates["formation_opts"].get("tang_pham_chat_dan", 0) / 25.0
    # Ngưỡng lấy từ DB để cân bằng được mà không sửa code.
    t2 = await _cfg(db, "luyen_dan_chat_luong_trung", 1.6)
    t3 = await _cfg(db, "luyen_dan_chat_luong_thuong", 2.5)
    t4 = await _cfg(db, "luyen_dan_chat_luong_cuc", 3.4)
    if score >= t4:
        return 4
    if score >= t3:
        return 3
    if score >= t2:
        return 2
    return 1


async def _consume_selected(inv: list[dict], selections: list[dict]) -> tuple[bool, str, list[dict]]:
    work = json.loads(json.dumps(inv, ensure_ascii=False))
    by_key = _selected_item_map(work)
    for sel in selections:
        key = str(sel.get("vp_key") or "")
        qty = int(sel.get("so_luong") or 0)
        item = by_key.get(key)
        if not item or qty <= 0:
            return False, "Nguyên liệu trong Nhẫn Không Gian đã thay đổi.", inv
        have = int(item.get("so_luong", 1))
        if have < qty:
            return False, f"Không đủ số lượng nguyên liệu {key}.", inv
        item["so_luong"] = have - qty
    work = [x for x in work if int(x.get("so_luong", 1)) > 0]
    return True, "", work


async def _append_reward(db, inv: list[dict], dan_id: int, qty: int, purity_id: int, grade_id: int):
    dn = await db.get_dinh_nghia_vat_pham(int(dan_id))
    if not dn:
        raise ValueError("Định nghĩa đan thành phẩm không tồn tại.")
    base_opts = [dict(x) for x in await db.get_option_mac_dinh(int(dan_id))]
    normalized = json.dumps(base_opts, sort_keys=True, separators=(",", ":"))
    qinfo=await _quality_info(db,purity_id)
    purity_pct=(int(qinfo.get('min_percent',1))+int(qinfo.get('max_percent',39)))//2
    if int(dn["cho_phep_stack"] or 0):
        for item in inv:
            if int(item.get("id_vp", -1)) == int(dan_id) and int(item.get("do_tinh_khiet_id") or purity_id) == int(purity_id) and int(item.get("do_tinh_khiet") or purity_pct)==purity_pct and int(item.get("pham_cap_id") or grade_id) == int(grade_id) and json.dumps(item.get("opts", []), sort_keys=True, separators=(",", ":")) == normalized:
                item["so_luong"] = int(item.get("so_luong", 1)) + qty
                return
    inv.append({
        "vp_key": "vp_" + uuid.uuid4().hex,
        "id_vp": int(dan_id),
        "so_luong": int(qty),
        "opts": base_opts,
        "base_opts": base_opts,
        "random_opts": [],
        "do_tinh_khiet_id": int(purity_id),
        "do_tinh_khiet": int(purity_pct),
        "pham_cap_id": int(grade_id),
    })


async def start_alchemy(db, user_id: int, lo_vp_key: str, tran_phap_vp_key: str | None, ingredients: list[dict], session_key: str) -> dict:
    if not session_key:
        session_key = "alchemy_" + uuid.uuid4().hex
    async with inventory_lock(int(user_id)):
        cur = await db._conn.execute("SELECT * FROM lich_su_luyen_dan WHERE player_id=? AND session_key=?", (int(user_id), str(session_key)))
        old = await cur.fetchone()
        if old:
            return {"ok": True, "duplicate": True, "message": "Phiên luyện đan này đã được xử lý trước đó.", "result": dict(old)}

        p = await db.get_player(user_id)
        if not p:
            return {"ok": False, "message": "Không tìm thấy nhân vật."}
        if int(p["is_retreating"] or 0):
            return {"ok": False, "message": "Đang Bế Quan nên không thể luyện đan. Hãy Xuất Quan trước."}
        ready, profession = await ensure_profession_ready(db, user_id, "luyen_dan")
        if not ready:
            return {"ok": False, "message": f"Đan Đạo đang vận hành, còn {profession['remaining']} giây mới có thể luyện lần tiếp theo.", "profession": profession}
        if not ingredients or len(ingredients) > int(await _cfg(db, "luyen_dan_so_o_thao_duoc", 10)):
            return {"ok": False, "message": "Hãy cho từ 1 đến 10 loại/bước thảo dược vào lò."}

        type_ids = await db.get_type_vp_ids()
        herb_type = type_ids.get("thao_duoc")
        cauldron_type = type_ids.get("lo_luyen_dan")
        formation_type = type_ids.get("tran_phap")

        inv = await db._get_player_items(user_id, "nhan_khong_gian")
        eq = await db._get_player_items(user_id, "da_trang_bi")
        inv_map = _selected_item_map(inv)
        all_map = _selected_item_map(inv + eq)

        lo = all_map.get(str(lo_vp_key))
        if not lo:
            return {"ok": False, "message": "Bạn không sở hữu lò luyện đan đã chọn."}
        lo_dn = await db.get_dinh_nghia_vat_pham(int(lo["id_vp"]))
        if not lo_dn or int(lo_dn["type"]) != int(cauldron_type or -1):
            return {"ok": False, "message": "Vật phẩm đã chọn không phải Lò Luyện Đan hợp lệ."}
        cauldron = dict(lo)
        cauldron["pham_cap_id"] = int(lo.get("pham_cap_id") or lo_dn["pham_cap_id"] or 1)
        cauldron["do_tinh_khiet_id"] = int(lo.get("do_tinh_khiet_id") or lo_dn["do_tinh_khiet_id"] or 1)
        cauldron["opts"] = lo.get("opts", []) or []

        formation_item = None
        if tran_phap_vp_key:
            x = all_map.get(str(tran_phap_vp_key))
            if not x:
                return {"ok": False, "message": "Không sở hữu Trận Pháp đã chọn."}
            dn = await db.get_dinh_nghia_vat_pham(int(x["id_vp"]))
            if not dn or int(dn["type"]) != int(formation_type or -1):
                return {"ok": False, "message": "Vật phẩm đã chọn không phải Trận Pháp."}
            formation_item = dict(x)
            formation_item["tran_phap_id"] = dn["tran_phap_id"]
            formation_item["pham_cap_id"] = int(x.get("pham_cap_id") or dn["pham_cap_id"] or 1)

        selected = []
        requested_by_key = defaultdict(int)
        for s in ingredients:
            key = str(s.get("vp_key") or "")
            qty = int(s.get("so_luong") or 0)
            if not key or qty <= 0:
                return {"ok": False, "message": "Có ô thảo dược chưa hợp lệ."}
            requested_by_key[key] += qty
            item = inv_map.get(key)
            if not item:
                return {"ok": False, "message": "Có thảo dược không còn trong Nhẫn Không Gian."}
            if requested_by_key[key] > int(item.get("so_luong", 1)):
                return {"ok": False, "message": "Số lượng thảo dược đã chọn vượt quá số đang sở hữu."}
            dn = await db.get_dinh_nghia_vat_pham(int(item["id_vp"]))
            if not dn or int(dn["type"]) != int(herb_type or -1):
                return {"ok": False, "message": f"{dn['ten'] if dn else key} không phải thảo dược."}
            selected.append({
                "vp_key": key,
                "id_vp": int(item["id_vp"]),
                "so_luong": qty,
                "pham_cap_id": int(item.get("pham_cap_id") or dn["pham_cap_id"] or 1),
                "do_tinh_khiet_id": int(item.get("do_tinh_khiet_id") or dn["do_tinh_khiet_id"] or 1),
                "ten": dn["ten"],
            })

        formulas = await _load_active_formulas(db)
        formula, totals_ok, order_ok = _identify_formula(formulas, selected)
        requirements_ok, requirement_msg = (await _requirements_valid(formula, selected)) if formula and totals_ok else (False, "")
        exact_recipe = bool(formula and totals_ok and order_ok and requirements_ok)

        ok, msg, formation_opts = await _validate_formation(db, formation_item, formula, cauldron)
        if not ok:
            return {"ok": False, "message": msg}
        duration_seconds = await craft_duration(db, formation_item, "luyen_dan")

        # Sai loại/số lượng/thứ tự/yêu cầu phẩm cấp-tinh khiết => nổ lò 100%.
        rates = None
        if exact_recipe:
            rates = await calculate_alchemy_rate(db, formula, selected, cauldron, formation_opts, True, user_id)
        else:
            rates = {"thanh_dan": 0.0, "no_lo": 100.0, "no_lo_thuc_te": 100.0, "that_bai": 0.0,
                     "bonus_nguyen_lieu": 0.0, "bonus_dung_thu_tu": 0.0,
                     "cauldron_opts": _sum_named_opts(cauldron, await _option_map(db)),
                     "formation_opts": _sum_named_opts({"opts": formation_opts}, await _option_map(db))}

        await db._conn.execute("BEGIN IMMEDIATE")
        try:
            cur = await db._conn.execute("SELECT nhan_khong_gian FROM nguoi_choi WHERE user_id=?", (int(user_id),))
            row = await cur.fetchone()
            current_inv = _json_list(row["nhan_khong_gian"] if row else "[]")
            consumed, consume_msg, new_inv = await _consume_selected(current_inv, selected)
            if not consumed:
                await db._conn.execute("ROLLBACK")
                return {"ok": False, "message": consume_msg}

            if exact_recipe:
                luck = await db.get_may_man_hieu_luc(user_id)
                luck_pct = max(0.0, float(luck) * 0.001)
                success_rate = min(100.0, float(rates["thanh_dan"]) + luck_pct)
                explode_rate = max(0.0, float(rates["no_lo_thuc_te"]) - luck_pct)
                roll = random.random() * 100.0
                if roll < success_rate:
                    result_code = "THANH_CONG"
                elif roll < success_rate + explode_rate:
                    result_code = "NO_LO"
                else:
                    result_code = "THAT_BAI"
            else:
                result_code = "NO_LO"

            pill_qty = 0
            purity_id = 0
            pill_grade_id = 0
            tp_sk = await get_thien_phu_skills(db, int(user_id))
            skill_notes = []
            # Giữ Lửa (Đan Đạo): đúng công thức mà hỏng lò thì có cơ hội thu lại một nửa dược liệu.
            if exact_recipe and result_code in ("THAT_BAI", "NO_LO") and tp_skills.roll(tp_sk, "giu_lua", tp_skills.GIU_LUA_CHANCE):
                back = tp_skills.alchemy_refund(tp_sk, selected, current_inv, new_inv)
                if back:
                    skill_notes.append("Giữ Lửa thu lại một nửa: " + ", ".join(back) + ".")
            if result_code == "THANH_CONG" and formula:
                pill_qty = await calculate_pill_quantity(db, formula, rates, selected)
                # Phẩm chất đan (Hạ/Trung/Thượng/Cực) lấy từ độ tinh khiết nguyên liệu + lò/trận pháp.
                purity_id = await calculate_pill_quality(db, formula, selected, rates)
                if tp_skills.roll(tp_sk, "dan_van", tp_skills.DAN_VAN_CHANCE) and purity_id < 4:
                    purity_id += 1
                    skill_notes.append("Đan Văn hiện lên, đan lên một bậc phẩm chất!")
                pill_grade_id = int(formula["pham_cap_id"])
                await _append_reward(db, new_inv, int(formula["dan_id"]), pill_qty, purity_id, pill_grade_id)

            await db._conn.execute("UPDATE nguoi_choi SET nhan_khong_gian=?,inventory_version=COALESCE(inventory_version,0)+1 WHERE user_id=?", (json.dumps(new_inv, ensure_ascii=False, separators=(",", ":")), int(user_id)))
            # Chỉ ghi nhớ công thức khi luyện đúng và lò không nổ; nổ lò thì không lưu gì.
            if exact_recipe and result_code != "NO_LO":
                await _save_known_formula(db, user_id, formula, selected, True)
            formula_id_for_log = int(formula["id"]) if formula else None
            dan_id_for_log = int(formula["dan_id"]) if formula else None
            await db._conn.execute(
                """INSERT INTO lich_su_luyen_dan(player_id,session_key,cong_thuc_id,lo_vp_key,tran_phap_id,nguyen_lieu_json,
                   ti_le_thanh_dan,ti_le_no_lo,ket_qua,dan_id,so_luong_nhan,do_tinh_khiet_dan,created_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (int(user_id), str(session_key), formula_id_for_log, str(lo_vp_key), int(formation_item["tran_phap_id"]) if formation_item else None,
                 json.dumps(selected, ensure_ascii=False, separators=(",", ":")), float(rates["thanh_dan"]), float(rates["no_lo"]), result_code,
                 dan_id_for_log, int(pill_qty), int(purity_id), int(time.time())),
            )
            # Nguyên liệu + thành phẩm + lịch sử + EXP nghề cùng một transaction.
            profession_gain = await finish_craft_profession(db, user_id, "luyen_dan", duration_seconds, commit=False)
            await db._conn.commit()
        except Exception:
            try:
                await db._conn.execute("ROLLBACK")
            except Exception:
                pass
            raise


        if result_code == "THANH_CONG" and formula:
            q = await _quality_info(db, purity_id)
            message = f"🔥 Thành đan! Nhận {pill_qty} {formula.get('dan_ten','đan dược')} · {q.get('ten','')}"
        elif result_code == "NO_LO":
            if formula and not exact_recipe:
                if not totals_ok:
                    reason = "sai loại hoặc số lượng thảo dược"
                elif not order_ok:
                    reason = "sai thứ tự thảo dược"
                elif not requirements_ok:
                    reason = requirement_msg or "thảo dược chưa đạt yêu cầu"
                else:
                    reason = "công thức chưa hoàn chỉnh"
                message = f"💥 Nổ lò do {reason}. Lần thử sai không được ghi lại."
            else:
                message = "💥 Nổ lò! Nguyên liệu đã tiêu hao, không tạo được đan."
        else:
            message = "🌫️ Luyện đan thất bại. Nguyên liệu đã tiêu hao nhưng lò không nổ."

        if skill_notes:
            message += " " + " ".join(skill_notes)
        quality_name = ""
        if purity_id:
            quality_name = str((await _quality_info(db, purity_id)).get("ten", ""))
        return {
            "ok": True,
            "message": message,
            "ket_qua": result_code,
            "rates": rates,
            "cong_thuc_nhan_dien": formula.get("dan_ten") if formula else None,
            "dung_cong_thuc": exact_recipe,
            "order_correct": order_ok,
            "so_luong_nhan": pill_qty,
            "do_tinh_khiet_dan": purity_id,
            "pham_chat_dan": quality_name,
            "duration_seconds": duration_seconds,
            "profession": profession_gain,
        }

