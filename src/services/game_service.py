import math
import os
import random
import time

from src.core import config
from src.core.database import Database
from .cultivation_service import cultivation_payload
from .title_service import equipped_title
from .event_service import heavenly_stat_multipliers
from .dong_phu_service import get_dong_phu_bonuses
from .pill_service import get_active_pill_bonuses, pill_effect_preview
from src.features.the_chat.service import get_the_chat_bonuses, the_chat_payload
from src.features.than_hon.service import get_than_hon_bonuses
from src.features.thien_phu.service import get_thien_phu_bonuses, get_thien_phu_skills
from src.features.thien_phu.skills import DEMON_RELIEF
from src.core.tribulation_backlash import backlash_active, backlash_status, BACKLASH_STAT_MULTIPLIER

FAST_MODE = os.getenv("WEB_FAST_MODE", "1") == "1"
COMBAT_CD = 6 if FAST_MODE else config.DANHQUAI_COOLDOWN_GIAY

# Các cột ngoài player-core cần cho /api/me + tính chỉ số. Không kéo theo JSON inventory lớn.
_PLAYER_PAYLOAD_EXTRA_COLUMNS = (
    'ti_le_bao_kich','sat_thuong_bao_kich','cultivation_crit_rate_bonus','last_natural_regen_time',
    'linh_can_da_thuc_tinh','isvip','vip_until','gioi_tinh','diem_linh_ngo','last_danhquai',
)

LUCK_POINT_RATE = 0.00001  # 1 điểm May mắn = +0,001 điểm phần trăm

def luck_bonus_rate(may_man: int | float) -> float:
    return max(0.0, float(may_man or 0)) * LUCK_POINT_RATE

def chance_with_luck(base_rate: float, may_man: int | float, cap: float = 1.0) -> float:
    return max(0.0, min(cap, float(base_rate) + luck_bonus_rate(may_man)))

def roll_with_luck(base_rate: float, may_man: int | float, cap: float = 1.0) -> bool:
    return random.random() < chance_with_luck(base_rate, may_man, cap)


async def recalculate_player_stats(db: Database, player) -> dict:
    """Tu vi CỘNG THẲNG theo tầng: gốc + điểm tu vi + flat trang bị, rồi mới áp tổng % một lần.
    Chỉ số gốc không bị hệ số tu vi nhân lên.
    """
    b = await db.tinh_bonus_trang_bi(player["user_id"])
    r = await db.get_cultivation_realm(int(player["cultivation_realm_id"]))
    cbonus = await db.get_cultivation_position_bonuses(int(player["cultivation_realm_id"]), int(player["cultivation_stage"] or 1))
    demon = bool(player["is_demonized"])
    atk_demon = (1.0 - float(r["demon_atk_penalty"])) if demon and r else 1.0
    def_demon = (1.0 - float(r["demon_def_penalty"])) if demon and r else 1.0
    hp_demon = (1.0 - float(r["demon_hp_penalty"])) if demon and r else 1.0
    dao_lu_mult = 1.10 if await _dao_lu_online(db, player['user_id']) else 1.0
    ev_mult = await heavenly_stat_multipliers(db, player['user_id'])
    home=await get_dong_phu_bonuses(db,player['user_id'])
    home_luck=int(home.get('luck_flat',0) or 0)
    pill=await get_active_pill_bonuses(db,player['user_id'])
    body=await get_the_chat_bonuses(db,player['user_id'])
    soul=await get_than_hon_bonuses(db,player['user_id'])
    tp=await get_thien_phu_bonuses(db,player['user_id'])
    # Ma Tâm (Ma Đạo) giảm hình phạt chỉ số khi Nhập Ma.
    if demon:
        relief=DEMON_RELIEF*(await get_thien_phu_skills(db,player['user_id'])).get('ma_tam',0.0)
        atk_demon=1.0-(1.0-atk_demon)*(1.0-relief); def_demon=1.0-(1.0-def_demon)*(1.0-relief); hp_demon=1.0-(1.0-hp_demon)*(1.0-relief)
    # Hệ số tăng trưởng CỘNG DỒN (không nhân): tu vi là điểm cộng thẳng; flat trang bị cộng sau tu vi;
    # mọi nguồn % (option trang bị, kiếp, ma hóa, đạo lữ, sự kiện, đan, thể chất, thần hồn, thiên phú)
    # được cộng chung thành một tổng rồi nhân đúng một lần: (gốc*tu_vi + flat) * (1 + tổng%).
    def _pct(key):
        return (float(pill.get(key,0) or 0) + float(body.get(key,0) or 0) + float(soul.get(key,0) or 0) + float(tp.get(key,0) or 0))/100.0
    trib_pct = float(player["tribulation_bonus"] or 0)
    dao_pct = dao_lu_mult - 1.0
    atk = float(player['atk']) + float(cbonus['atk']) + b.get('atk',0)
    df = float(player['def']) + float(cbonus['def']) + b.get('def',0)
    hp = float(player['hp_max']) + float(cbonus['hp']) + b.get('hp',0)
    speed = (float(player['toc_do']) + float(cbonus['spd']) + b.get('speed',0)) * (1 + b.get('speed_percent',0)/100.0)
    atk_sum = 1.0 + max(-0.9, b.get('atk_percent',0)/100.0 + trib_pct - (1.0-atk_demon) + dao_pct + (ev_mult['atk']-1.0) + _pct('atk_percent'))
    def_sum = 1.0 + max(-0.9, b.get('def_percent',0)/100.0 + trib_pct - (1.0-def_demon) + (ev_mult['def']-1.0) + _pct('def_percent'))
    hp_sum = 1.0 + max(-0.9, b.get('hp_percent',0)/100.0 + trib_pct - (1.0-hp_demon) + dao_pct + (ev_mult['hp']-1.0) + _pct('hp_percent'))
    nn_sum = 1.0 + max(-0.9, trib_pct + dao_pct + _pct('noi_nang_percent'))
    atk_final = atk * atk_sum
    def_final = df * def_sum
    hp_final = hp * hp_sum
    speed_final = speed * (1.0 + dao_pct + _pct('speed_percent'))
    nn_final = (float(player['noi_nang_max']) + float(cbonus['noi_nang'])) * nn_sum
    backlash_mult = BACKLASH_STAT_MULTIPLIER if backlash_active(player) else 1.0
    result = {
        'atk': min(config.MAX_ATK, max(1,int(atk_final * backlash_mult))),
        'def': min(config.MAX_DEF, max(0,int(def_final * backlash_mult))),
        'hp_max': min(config.MAX_HP, max(1,int(hp_final * backlash_mult))),
        'toc_do': max(1,int(speed_final * backlash_mult)),
        'ti_le_bao_kich': max(0.0,min(.95,(float(player['ti_le_bao_kich']) + float(player['cultivation_crit_rate_bonus'] or 0) + b.get('ti_le_bao_kich',0)/100.0 + float(pill.get('crit_rate_percent',0) or 0)/100.0 + float(body.get('crit_rate_percent',0) or 0)/100.0 + float(tp.get('crit_rate_percent',0))/100.0) * backlash_mult)),
        'sat_thuong_bao_kich': max(1.0,(float(player['sat_thuong_bao_kich']) + b.get('sat_thuong_bao_kich',0)/100.0 + float(pill.get('crit_damage_percent',0) or 0)/100.0 + float(body.get('crit_damage_percent',0) or 0)/100.0 + float(tp.get('crit_damage_percent',0))/100.0) * backlash_mult),
        'may_man': max(0,int((int(player['may_man']) + int(round(b.get('may_man',0))) + home_luck + int(round(float(pill.get('luck_flat',0) or 0))) + int(round(float(body.get('luck_flat',0) or 0))) + int(soul.get('may_man_bonus',0) or 0) + int(round(float(tp.get('luck_flat',0))))) * backlash_mult)),
        'hut_noi_nang': max(0.0,float(b.get('hut_noi_nang',0)) * backlash_mult),
        'hut_mau': max(0.0,(float(b.get('hut_mau',0)) + float(tp.get('hut_mau',0))) * backlash_mult),
        'lien_kich': max(0.0,float(b.get('lien_kich',0)) * backlash_mult),
        'phan_don': max(0.0,float(b.get('phan_don',0)) * backlash_mult),
        'bat_tu': max(0.0,float(b.get('bat_tu',0)) * backlash_mult),
        'tuvi': max(0.0,float(b.get('tuvi',0)) * backlash_mult),
        'sat_thuong_chuan': max(0,int(round(float(b.get('sat_thuong_chuan',0)) * backlash_mult))),
        'noi_nang': int(player['noi_nang']),
        'noi_nang_max': min(config.MAX_NOI_NANG, max(1,int(nn_final * backlash_mult))),
    }
    # V121: chết quá nhiều trong 5 giờ -> giảm Công/Thủ/Khí huyết/Thân pháp một thời gian (tu_vong_service).
    from .tu_vong_service import he_so_chi_so
    death_mult = await he_so_chi_so(db, player['user_id'])
    if death_mult < 1.0:
        for key, low in (('atk', 1), ('def', 0), ('hp_max', 1), ('toc_do', 1)):
            result[key] = max(low, int(result[key] * death_mult))
    result['noi_nang'] = min(int(result['noi_nang']), int(result['noi_nang_max']))
    return result

async def effective_stats(db: Database, player) -> dict:
    return await recalculate_player_stats(db, player)


async def _dao_lu_online(db: Database, user_id: int) -> bool:
    now=int(time.time())
    row=await (await db._conn.execute("""SELECT n.last_online FROM quan_he_nguoi_choi q JOIN nguoi_choi n
      ON n.user_id=CASE WHEN q.user_id_1=? THEN q.user_id_2 ELSE q.user_id_1 END
      WHERE q.loai_quan_he=1 AND (q.user_id_1=? OR q.user_id_2=?) LIMIT 1""",(user_id,user_id,user_id))).fetchone()
    return bool(row and int(row['last_online'] or 0)>=now-120)


async def _apply_natural_regen(db: Database, user_id: int, p, stats: dict):
    """Lazy regen: mỗi 6 phút hồi 10% HP/Nội năng, không cộng dồn thời gian khi combat hoặc Bí Cảnh."""
    now=int(time.time()); last=int(p['last_natural_regen_time'] or 0)
    if last<=0:
        await db._conn.execute('UPDATE nguoi_choi SET last_natural_regen_time=? WHERE user_id=?',(now,user_id)); await db._conn.commit(); return p
    combat=await db.get_chien_dau_state(user_id)
    try:
        pc=await (await db._conn.execute("SELECT 1 FROM pvp_tran_dau WHERE trang_thai='active' AND (player_1=? OR player_2=?) LIMIT 1",(user_id,user_id))).fetchone()
    except Exception:
        pc=None
    bc=await (await db._conn.execute('SELECT tang FROM bicanh_state WHERE user_id=?',(user_id,))).fetchone()
    in_bicanh=bool(bc and int(bc['tang'] or 0)>0)
    if combat or pc or in_bicanh:
        # Không cho tích thời gian hồi rồi nhận bù ngay sau khi ra khỏi combat/Bí Cảnh.
        if now-last>=30:
            await db._conn.execute('UPDATE nguoi_choi SET last_natural_regen_time=? WHERE user_id=?',(now,user_id)); await db._conn.commit()
        return p
    home=await get_dong_phu_bonuses(db,user_id)
    speed_bonus=max(0.0,float(home.get('regen_speed_bonus_percent',0) or 0))
    amount_bonus=max(0.0,float(home.get('regen_amount_bonus_percent',0) or 0))
    base_interval=max(60,int(await db.get_cau_hinh_float('natural_regen_interval_seconds',360)))
    interval=max(30,int(round(base_interval/(1.0+speed_bonus/100.0))))
    turns=max(0,(now-last)//interval)
    if turns<=0:return p
    base_pct=max(0.0,float(await db.get_cau_hinh_float('natural_regen_percent',0.10)))
    pct=min(0.90,base_pct*(1.0+amount_bonus/100.0))
    hp_add=max(1,int(stats['hp_max']*pct))*turns
    en_add=max(1,int(stats['noi_nang_max']*pct))*turns
    nhp=min(int(stats['hp_max']),int(p['hp'])+hp_add); nen=min(int(stats['noi_nang_max']),int(p['noi_nang'])+en_add)
    new_last=last+turns*interval
    await db._conn.execute('UPDATE nguoi_choi SET hp=?,noi_nang=?,last_natural_regen_time=? WHERE user_id=?',(nhp,nen,new_last,user_id)); await db._conn.commit()
    return await db.get_player_core(user_id, _PLAYER_PAYLOAD_EXTRA_COLUMNS)

async def player_payload(db: Database, user_id: int, name: str) -> dict:
    p = await db.get_or_create_player_core(user_id, name, _PLAYER_PAYLOAD_EXTRA_COLUMNS)
    stats = await effective_stats(db, p)
    p = await _apply_natural_regen(db,user_id,p,stats)
    stats = await effective_stats(db,p)
    now = int(time.time())
    combat_left = max(0, COMBAT_CD - (now - p["last_danhquai"]))
    lc_rows = await db.get_linh_can_player(user_id) if int(p["linh_can_da_thuc_tinh"] or 0) else []
    he_names={"kim":"Kim","moc":"Mộc","thuy":"Thủy","hoa":"Hỏa","tho":"Thổ"}
    linh_can_names = [f"{he_names.get(x['he'],x['he'])}: {x['do_tinh_khiet']}% - {x['pham_chat_ten']}" for x in lc_rows]
    lc_mult = await db.lay_he_so_tu_luyen_linh_can(user_id)
    cult = await cultivation_payload(db, user_id)
    body_info = await the_chat_payload(db, user_id)
    map_row = None
    if p["ban_do_hien_tai_id"]:
        map_row = await (await db._conn.execute("SELECT id,ten,is_safe_zone,loai_map FROM ban_do WHERE id=?",(p["ban_do_hien_tai_id"],))).fetchone()
    cg = {"ten": cult["display_name"]}
    nxt = None
    need = cult["required_exp"]
    progress = min(100, round((cult["exp"] / max(1, need)) * 100, 1))
    cultivate_left = cult["cooldown"]
    title = await equipped_title(db,user_id)
    main_manual=None
    if 'cong_phap_chinh_id' in p.keys() and p['cong_phap_chinh_id']:
        try:
            mr=await (await db._conn.execute("SELECT id,key,ten,he,pham_cap FROM cong_phap WHERE id=?",(int(p['cong_phap_chinh_id']),))).fetchone()
            main_manual=dict(mr) if mr else None
        except Exception:
            main_manual=None
    from .newbie_service import bao_ho_status
    from .tu_vong_service import trang_thai_phat
    bao_ho = await bao_ho_status(db, await db.get_player(user_id), now)
    return {
        "user_id": p["user_id"],
        "ten": p["ten"],
        "bao_ho_tan_thu": bao_ho,
        "phat_tu_vong": await trang_thai_phat(db, user_id),
        "isvip": bool(int(p["isvip"] or 0)) if "isvip" in p.keys() else False,
        "vip_until": int(p["vip_until"] or 0) if "vip_until" in p.keys() else 0,
        "vip_seconds_left": max(0, int(p["vip_until"] or 0) - now) if "vip_until" in p.keys() and int(p["isvip"] or 0)==1 and int(p["vip_until"] or 0)>0 else 0,
        "danh_hieu": title,
        "tu_vi": cult["exp"],
        "linh_thach": p["linh_thach"],
        "hp": min(int(p["hp"]), stats["hp_max"]),
        "hp_max": stats["hp_max"],
        "atk": stats["atk"],
        "def": stats["def"],
        "toc_do": stats["toc_do"],
        "ti_le_bao_kich": stats["ti_le_bao_kich"],
        "sat_thuong_bao_kich": stats["sat_thuong_bao_kich"],
        "may_man": stats["may_man"],
        "hut_mau": stats.get("hut_mau",0), "hut_noi_nang": stats.get("hut_noi_nang",0),
        "lien_kich": stats.get("lien_kich",0), "phan_don": stats.get("phan_don",0),
        "bat_tu": stats.get("bat_tu",0), "tuvi_bonus": stats.get("tuvi",0),
        "sat_thuong_chuan": stats.get("sat_thuong_chuan",0),
        "noi_nang": min(stats["noi_nang"], stats["noi_nang_max"]),
        "noi_nang_max": stats["noi_nang_max"],
        "canh_gioi": cg["ten"],
        "canh_gioi_tiep": nxt["ten"] if nxt else None,
        "tu_vi_can": need,
        "progress": progress,
        "linh_can": " · ".join(linh_can_names) if linh_can_names else "Chưa thức tỉnh",
        "linh_can_da_thuc_tinh": bool(p["linh_can_da_thuc_tinh"]),
        "linh_can_he_so_exp": lc_mult,
        "linh_can_chi_tiet": [dict(x) for x in lc_rows],
        "the_chat": body_info.get("the_chat", {}).get("ten") if body_info.get("the_chat") else "Chưa thức tỉnh",
        "the_chat_da_thuc_tinh": bool(body_info.get("da_thuc_tinh")),
        "the_chat_chi_tiet": body_info.get("the_chat"),
        "cultivate_cd": cultivate_left,
        "combat_cd": combat_left,
        "dot_pha_bonus": round(float(p["dot_pha_bonus"] or 0) * 100),
        "cultivation": cult,
        "co_duyen": cult["fate"],
        "khi_van": int(p["khi_van"] or 0) if "khi_van" in p.keys() else 0,
        "nghiep_luc": int(p["nghiep_luc"] or 0) if "nghiep_luc" in p.keys() else 0,
        "dao_tam": int(p["dao_tam"] or 300) if "dao_tam" in p.keys() else 300,
        "dao_tam_toi_da": int(p["dao_tam_toi_da"] or 1000) if "dao_tam_toi_da" in p.keys() else 1000,
        "dao_tam_tang": ("Tâm Như Chỉ Thủy" if int(p["dao_tam"] or 300)>=900 else "Minh Kính" if int(p["dao_tam"] or 300)>=760 else "Kiên Định" if int(p["dao_tam"] or 300)>=620 else "Bình Ổn" if int(p["dao_tam"] or 300)>=460 else "Dao Động" if int(p["dao_tam"] or 300)>=280 else "Loạn Tâm") if "dao_tam" in p.keys() else "Bình Ổn",
        "tam_ma_da_thang": int(p["tam_ma_da_thang"] or 0) if "tam_ma_da_thang" in p.keys() else 0,
        "thien_kiep_da_thang": int(p["thien_kiep_da_thang"] or 0) if "thien_kiep_da_thang" in p.keys() else 0,
        "nguyen_than_cap": int(p["nguyen_than_cap"] or 0) if "nguyen_than_cap" in p.keys() else 0,
        "nguyen_than_exp": int(p["nguyen_than_exp"] or 0) if "nguyen_than_exp" in p.keys() else 0,
        "than_thuc": int(p["than_thuc"] or 0) if "than_thuc" in p.keys() else 0,
        "than_thuc_toi_da": int(p["than_thuc_toi_da"] or 0) if "than_thuc_toi_da" in p.keys() else 0,
        "is_demonized": cult["is_demonized"],
        "tribulation_bonus": cult["tribulation_bonus"],
        "thien_loi_phan_phe": backlash_status(p, now),
        "ban_do_hien_tai_id": int(p["ban_do_hien_tai_id"] or 0),
        "ban_do_hien_tai": map_row["ten"] if map_row else "Chưa xác định",
        "is_safe_zone": bool(map_row["is_safe_zone"]) if map_row else False,
        "loai_map": int(map_row["loai_map"] or 0) if map_row else 0,
        "gioi_tinh": int(p["gioi_tinh"] or 0) if "gioi_tinh" in p.keys() else 0,
        "dao_lu_online": await _dao_lu_online(db,user_id),
        "diem_linh_ngo": int(p["diem_linh_ngo"] or 0) if "diem_linh_ngo" in p.keys() else 0,
        "cong_phap_chinh": main_manual,
    }


async def inventory(db: Database, user_id: int) -> list[dict]:
    rows = await db.get_tui_do(user_id)
    out=[]
    type_ids=await db.get_type_vp_ids()
    for item in rows:
        d=await db.get_dinh_nghia_vat_pham(int(item['id_vp']))
        if not d: continue
        opts=item.get('opts',[]) or []
        raw_opt_map={int(x.get('id')):float(x.get('value',0)) for x in opts if isinstance(x,dict) and str(x.get('id','')).isdigit()}
        purity_id=int(item.get('do_tinh_khiet_id') or d['do_tinh_khiet_id'] or 1)
        grade_id=int(item.get('pham_cap_id') or d['pham_cap_id'] or 1)
        purity_percent=max(1,min(120,int(item.get('do_tinh_khiet') or d['do_tinh_khiet'] or 20)))
        is_equip=int(d['type']) in (1,2,3,4,5,6)
        # Chỉ số hiển thị phải giống chỉ số thật: base option × (1 + % tinh khiết),
        # sau đó áp cường hóa; random option giữ quy tắc riêng như tinh_bonus_trang_bi().
        if is_equip:
            base_opts=item.get('base_opts')
            if not isinstance(base_opts,list):
                base_opts=[dict(x) for x in await db.get_option_mac_dinh(int(d['id_vp']))]
            random_opts=item.get('random_opts') if isinstance(item.get('random_opts'),list) else []
            if not random_opts and opts:
                base_map={int(x.get('id')):float(x.get('value',0)) for x in base_opts if isinstance(x,dict)}
                random_opts=[]
                for x in opts:
                    try:
                        oid=int(x.get('id')); val=float(x.get('value',0)); extra=val-base_map.get(oid,0.0)
                        if abs(extra)>1e-9: random_opts.append({'id':oid,'value':extra})
                    except Exception: pass
            cap=int(raw_opt_map.get(11,0))
            if cap>0:
                ecfg=await (await db._conn.execute("SELECT he_so_tang_chi_so FROM cau_hinh_cuong_hoa WHERE cap=? AND pham_cap_id=?",(cap,grade_id))).fetchone()
                base_enhance_mult=float(ecfg['he_so_tang_chi_so']) if ecfg else (1.0+cap*0.03)
            else:
                base_enhance_mult=1.0
            random_enhance_mult=(1.0+cap*0.01) if purity_id>=3 else 1.0
            opt_map={}
            for x in base_opts:
                try:
                    oid=int(x.get('id')); val=float(x.get('value',0))*(1.0+purity_percent/100.0)*base_enhance_mult
                    opt_map[oid]=opt_map.get(oid,0.0)+val
                except Exception: pass
            for x in random_opts:
                try:
                    oid=int(x.get('id')); val=float(x.get('value',0))*random_enhance_mult
                    opt_map[oid]=opt_map.get(oid,0.0)+val
                except Exception: pass
            opt_map[11]=cap
        else:
            opt_map=raw_opt_map
        qc=await db._conn.execute("SELECT ten,ti_le_chi_so,ma_mau FROM do_tinh_khiet_vat_pham WHERE id=?",(purity_id,)); qr=await qc.fetchone()
        gc=await db._conn.execute("SELECT ten,ma_mau FROM pham_cap_vat_pham WHERE id=?",(grade_id,)); gr=await gc.fetchone()
        slot=(d['loai_hien_thi'] or d['loai']) if is_equip else (d['loai_hien_thi'] or d['loai'] or 'Vật phẩm')
        is_pill_here=int(d['type'])==int(type_ids.get('dan_duoc',-1)) or str(d['key'])=='hoi_mau_dan'
        pill_desc=await pill_effect_preview(db,item,d) if is_pill_here else ''
        out.append({
            'id':item['vp_key'],'vp_key':item['vp_key'],'id_vp':int(item['id_vp']),'key':d['key'],'ten':d['ten'],'mo_ta':pill_desc or str(d['mo_ta'] or ''),
            'loai':d['loai'],'type':int(d['type']),'slot':slot,
            'do_tinh_khiet':purity_percent,
            'do_tinh_khiet_id':purity_id,'do_tinh_khiet_ten':qr['ten'] if qr else 'Hạ phẩm',
            'do_tinh_khiet_mau':qr['ma_mau'] if qr and 'ma_mau' in qr.keys() else '#f4f4f4',
            'pham_cap_id':grade_id,'pham_cap_ten':gr['ten'] if gr else f'Phẩm cấp {grade_id}','pham_cap_mau':'#d7d7d7',
            # Chỉ số trang bị hiển thị bằng số nguyên và luôn làm tròn xuống.
            # Tránh các giá trị kiểu 112.00000000000001 do sai số float.
            'atk':math.floor(opt_map.get(3,0)),'atk_percent':math.floor(opt_map.get(4,0)),
            'def':math.floor(opt_map.get(5,0)),'def_percent':math.floor(opt_map.get(6,0)),
            'hp':math.floor(opt_map.get(1,0)),'hp_percent':math.floor(opt_map.get(2,0)),
            'speed':math.floor(opt_map.get(7,0)),'speed_percent':math.floor(opt_map.get(8,0)),
            'crit':math.floor(opt_map.get(9,0)),'crit_damage':math.floor(opt_map.get(10,0)),
            'may_man':math.floor(opt_map.get(22,0)),'enhance':int(opt_map.get(11,0)),
            'cultivate_cd_reduction':math.floor(opt_map.get(30,0)),'retreat_exp_bonus':math.floor(opt_map.get(31,0)),
            'regen_amount_bonus':math.floor(opt_map.get(32,0)),'regen_speed_bonus':math.floor(opt_map.get(33,0)),
            'respawn_hp_bonus':math.floor(opt_map.get(34,0)),'home_luck_bonus':math.floor(opt_map.get(35,0)),
            'opts':opts,'equipped':bool(item.get('da_trang_bi')),'qty':int(item.get('so_luong',1)),
            'is_herb':int(d['type'])==int(type_ids.get('thao_duoc',-1)),
            'is_cauldron':int(d['type'])==int(type_ids.get('lo_luyen_dan',-1)),
            'is_formation':int(d['type'])==int(type_ids.get('tran_phap',-1)),
            'is_pill':is_pill_here,
        })
    return out


