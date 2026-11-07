"""API /api/combat/*: thao tác trong Battle Popup (đánh thường, kỹ năng, vật phẩm, chạy trốn).

Trận Chiến Trường (có ct_tran_id) được chuyển sang engine tổ đội để kiểm tra lượt theo SPD.
"""
from __future__ import annotations

import random
import time

from fastapi import APIRouter, Header, HTTPException

from src.core import config
from src.core.combat_math import giam_theo_phong_thu
from src.api.schemas import SkillUseBody, CombatItemBody
from src.services.game_service import player_payload, inventory, effective_stats, chance_with_luck, roll_with_luck
from src.services.adventure_service import add_damage, finish_battle_history
from src.services.pet_service import pet_combat_attack
from src.services.pill_service import use_pill, active_pill_payload
from src.features.thien_phu import skills as tp_skills
from src.features.skill_system.service import buff_effect, buff_columns
from src.features.skill_system.service import gain_skill_usage, combo_multiplier, apply_skill_effects, clear_battle_skill_state, effects_payload
from src.features.combat.engine import (
    _battle_payload, _turn_damage_multiplier, _apply_passive_skills, _monster_passive_modifiers, _monster_effective_def,
    _monster_turn, _finish_if_needed,
)
from src.features.chien_truong.engine import (
    _BF_PENDING_RESULTS, _BfUserLock, _bf_tid, _bf_before_action, _bf_after_action, _bf_flee_success, _combat_battle_payload,
    _bf_heal_stale_state,
)

router = APIRouter()


# ------------------------------------------------------------------ phụ thuộc
# Gắn từ src/api/app.py lúc khởi động (bind_features) để module không import ngược app.py.
db = None
_session = None
_quest_progress = None
_player_realm_order = None


def bind(*, db, session, quest_progress, realm_order):
    globals().update(db=db, _session=session, _quest_progress=quest_progress, _player_realm_order=realm_order)


@router.get('/api/combat/buffs')
async def api_combat_pill_buffs(authorization: str | None = Header(default=None)):
    s=_session(authorization); return await active_pill_payload(db,s['user_id'])

@router.get('/api/combat/stats')
async def api_combat_current_stats(authorization: str | None = Header(default=None)):
    s=_session(authorization); p=await db.get_player(s['user_id']); stats=await effective_stats(db,p); st=await db.get_chien_dau_state(s['user_id'])
    bonus={'atk':0,'def':0,'toc_do':0,'ti_le_bao_kich':0.0,'sat_thuong_bao_kich':0.0}
    if st:
        bonus={'atk':int(float(st['buff_atk'] or 0)),'def':int(float(st['buff_def'] or 0)),'toc_do':int(float(st['buff_speed'] or 0)),
               'ti_le_bao_kich':float(st['buff_crit_rate'] or 0),'sat_thuong_bao_kich':float(st['buff_crit_damage'] or 0)}
    return {'base':{'atk':int(stats['atk']),'def':int(stats['def']),'hp_max':int(stats['hp_max']),'toc_do':int(stats['toc_do']),
                    'noi_nang_max':int(stats['noi_nang_max']),'may_man':int(stats['may_man']),
                    'ti_le_bao_kich':float(stats['ti_le_bao_kich']),'sat_thuong_bao_kich':float(stats['sat_thuong_bao_kich'])},
            'skill_bonus':bonus,'pill_buffs':await active_pill_payload(db,s['user_id'])}

@router.get("/api/combat/state")
async def combat_state(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    # V108: trận mồ côi (đã kết thúc hoặc tàn dư hệ cũ) bị dọn trước để client không hiện/khóa trận ma.
    await _bf_heal_stale_state(s["user_id"])
    st=await db.get_chien_dau_state(s["user_id"])
    # V104: kết quả trận Chiến Trường (thắng/chết/bị đưa khỏi trận) chờ client lấy đúng 1 lần.
    result=_BF_PENDING_RESULTS.pop(int(s["user_id"]),None)
    return {"battle":await _combat_battle_payload(s["user_id"],st),"player":await player_payload(db,s["user_id"],s["name"]),"effects":await effects_payload(db,s["user_id"]),"result":result}


@router.get("/api/combat/skills")
async def combat_skills(authorization: str | None = Header(default=None)):
    s=_session(authorization); p=await db.get_player(s["user_id"]); rows=await db.get_ky_nang_da_hoc_db(s["user_id"],chi_trang_bi=True)
    pp=await db.get_player(s["user_id"])
    if pp and pp["is_retreating"]: raise HTTPException(400,"Đang Bế Quan, hành động này bị khóa.")
    out=[]
    for r in rows:
        if str(r.get('phan_loai') or '') not in ('chu_dong','than_thong') or not int(r['da_trang_bi'] or 0):
            continue
        cd_info=await db.get_hoi_chieu_ky_nang(s["user_id"],r["key"]); cd=int(cd_info["con_lai"])
        out.append({"key":r["key"],"ten":r["ten"],"kha_nang":r["kha_nang"],"ten_type":r["ten_type_ky_nang"],"chi_so":r["chi_so_su_dung"],"thong_so":r["thong_so"],
                    "canh_gioi_yeu_cau":r["canh_gioi_yeu_cau"],"hoi_chieu":r["hoi_chieu"],"cooldown_left":cd,"noinang":r["noinang"],"loai_kn":0,"ten_loai":r["ten_loai_ky_nang"],"mo_ta":r["mo_ta"],
                    "phan_loai":r.get('phan_loai'),"phan_loai_ten":r.get('phan_loai_ten'),"he_ky_nang":r.get('he_ky_nang'),"cap_do":r.get('cap_do'),"bac_linh_ngo_ten":r.get('bac_linh_ngo_ten'),
                    "usable":(await _player_realm_order(p))-1>=int(r["canh_gioi_yeu_cau"]) and cd==0 and p["noi_nang"]>=r["noinang"]})
    return {"skills":out,"effects":await effects_payload(db,s['user_id'])}

@router.get("/api/combat/items")
async def combat_items(authorization: str | None = Header(default=None)):
    s=_session(authorization); items=await inventory(db,s["user_id"])
    pp=await db.get_player(s["user_id"])
    if pp and pp["is_retreating"]: raise HTTPException(400,"Đang Bế Quan, hành động này bị khóa.")
    # Mọi Linh Đan đã có cấu hình hiệu ứng đều có thể dùng trong Lịch Luyện.
    return {"items":[i for i in items if (bool(i.get('is_pill')) or i.get('key')=='hoi_mau_dan') and int(i.get("qty",0))>0]}

@router.post("/api/combat/normal")
async def combat_normal(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    async with _BfUserLock(s["user_id"]):
        return await _combat_normal_impl(s)

async def _combat_normal_impl(s):
    st=await db.get_chien_dau_state(s["user_id"])
    pp=await db.get_player(s["user_id"])
    if pp and pp["is_retreating"]: raise HTTPException(400,"Đang Bế Quan, hành động này bị khóa.")
    if not st: raise HTTPException(400,"Chưa có trận chiến. Hãy bắt đầu trước.")
    st=await _bf_before_action(s,st)
    await db.giam_hoi_chieu_ky_nang_mot_luot(s["user_id"])
    p=await db.get_player(s["user_id"]); stats=await effective_stats(db,p); log=[]
    # Kỹ năng Đại Đạo: hồi phục/hiệu ứng đầu lượt, Khát Máu, Phá Giáp, Kiếm Ý, Kết Liễu, Đốt Hồn, Độ Hóa.
    tp_sk=await tp_skills.combat_skills(db,s['user_id']); tp_state=await tp_skills.load_state(db,s['user_id'])
    tp_hp,tp_burn=tp_skills.turn_tick(tp_sk,tp_state,int(st['player_hp']),int(stats['hp_max']),log)
    if tp_hp!=int(st['player_hp']):
        await db.update_chien_dau(s['user_id'],player_hp=tp_hp); await db.set_hp_noinang(s['user_id'],hp=tp_hp); st=await db.get_chien_dau_state(s['user_id'])
    out_mult=tp_skills.out_damage_mult(tp_sk,tp_state,int(st['player_hp']),int(stats['hp_max']))
    atk=max(1,min(config.MAX_ATK,int(stats["atk"]+float(st["buff_atk"])))); mdef=await _monster_effective_def(st,s["user_id"]); true_dmg=int(stats.get('sat_thuong_chuan',0))
    kiem_y_burst=tp_skills.kiem_y_ready(tp_sk,tp_state)
    def _one_hit(force_crit=False):
        cr=chance_with_luck(float(stats['ti_le_bao_kich'])+float(st['buff_crit_rate'] or 0),stats['may_man'],.95)
        crit=force_crit or random.random()<cr; base=giam_theo_phong_thu(atk,tp_skills.ignore_defense(tp_sk,mdef,crit)); total=int(base*(float(stats['sat_thuong_bao_kich'])+float(st['buff_crit_damage'] or 0) if crit else 1))+true_dmg
        return max(1,int(total*out_mult))*_turn_damage_multiplier(int(st['turn_no'])),crit
    total=0; hits=[]
    dmg,crit=_one_hit(kiem_y_burst); total+=dmg; hits.append((dmg,crit))
    if roll_with_luck(float(stats.get('lien_kich',0))/100.0,stats['may_man']):
        dmg2,crit2=_one_hit(); total+=dmg2; hits.append((dmg2,crit2)); log.append('⚡ Liên kích kích hoạt, tung thêm đòn thứ hai!')
    total+=tp_skills.extra_strike(tp_sk,hits[0][0],log)
    for i,(d,c) in enumerate(hits,1): log.append(f"⚔️ Đòn {i} gây {d:,} sát thương"+(" — BẠO KÍCH!" if c else "."))
    tp_stun=False
    if tp_sk or tp_burn:
        extra=tp_skills.outgoing_bonus(tp_sk,tp_state,hits,kiem_y_burst,int(st['monster_hp']),int(st['monster_hp_max']),await tp_skills.monster_is_boss(db,st),log)+tp_burn
        total+=extra; tp_skills.apply_burn(tp_sk,tp_state,total,log); tp_stun=tp_skills.roll_stun(tp_sk,False)
        await tp_skills.save_state(db,s['user_id'],tp_state)
    mhp=max(0,int(st['monster_hp'])-total); await add_damage(db,s['user_id'],gay=total)
    php=int(st['player_hp']); hp_heal=min(max(0,stats['hp_max']-php),max(0,int(total*(float(stats.get('hut_mau',0))+tp_skills.out_lifesteal(tp_state))/100.0))+tp_skills.crit_lifesteal(tp_sk,hits))
    mana_before=int(p['noi_nang']); mana_heal=min(max(0,stats['noi_nang_max']-mana_before),max(0,int(total*float(stats.get('hut_noi_nang',0))/100.0)))
    if hp_heal: php+=hp_heal; log.append(f"🩸 Hút Máu hồi {hp_heal:,} HP.")
    if mana_heal: log.append(f"🔷 Hút Nội năng hồi {mana_heal:,} Nội năng.")
    await db.update_chien_dau(s['user_id'],monster_hp=mhp,player_hp=php)
    if tp_stun and mhp>0:
        await db.update_chien_dau(s['user_id'],monster_stunned=1); log.append('☸️ Độ Hóa: đối thủ bị khống chế, mất lượt kế tiếp.')
    if hp_heal or mana_heal: await db.set_hp_noinang(s['user_id'],hp=php if hp_heal else None,noi_nang=mana_before+mana_heal if mana_heal else None)
    st=await db.get_chien_dau_state(s["user_id"])
    if int(st['monster_hp'])>0:
        before_pet_hp=int(st['monster_hp']); pet_hp,pet_action=await pet_combat_attack(db,s['user_id'],before_pet_hp,await _monster_effective_def(st,s["user_id"]))
        if pet_action:
            mult=_turn_damage_multiplier(int(st['turn_no'])); base_pet=max(0,before_pet_hp-int(pet_hp)); boosted_pet=base_pet*mult; pet_hp=max(0,before_pet_hp-boosted_pet)
            if mult>1: pet_action['text']=f"🐾 {pet_action.get('pet','Linh Thú')} "+(f"thi triển {pet_action.get('skill')}" if pet_action.get('skill') else 'tấn công')+f", gây {boosted_pet:,} sát thương ⚠️ Cuồng Bạo x{mult}."
            await db.update_chien_dau(s['user_id'],monster_hp=pet_hp);log.append(pet_action['text']);st=await db.get_chien_dau_state(s['user_id'])
    return await _combat_after_action(s,st,log)

@router.post("/api/combat/auto-normal")
async def combat_auto_normal(authorization: str | None = Header(default=None)):
    s=_session(authorization); p=await db.get_player(s["user_id"]); now=int(time.time())
    vip_until=int(p['vip_until'] or 0) if p and 'vip_until' in p.keys() else 0
    vip_active=bool(p and int(p['isvip'] or 0)==1 and (vip_until<=0 or vip_until>now))
    if not vip_active:
        if p and int(p['isvip'] or 0)==1:
            await db._conn.execute('UPDATE nguoi_choi SET isvip=0,vip_until=0 WHERE user_id=?',(s['user_id'],)); await db._conn.commit()
        raise HTTPException(403,'Tự động đánh là đặc quyền VIP.')
    return await combat_normal(authorization)

@router.post("/api/combat/skill")
async def combat_skill(body:SkillUseBody, authorization: str | None = Header(default=None)):
    s=_session(authorization)
    async with _BfUserLock(s["user_id"]):
        return await _combat_skill_impl(s,body)

async def _combat_skill_impl(s, body:SkillUseBody):
    st=await db.get_chien_dau_state(s["user_id"])
    if not st: raise HTTPException(400,"Chưa có trận chiến.")
    st=await _bf_before_action(s,st)
    p=await db.get_player(s["user_id"]); rows=await db.get_ky_nang_da_hoc_db(s["user_id"],chi_trang_bi=True); sk=next((r for r in rows if r["key"]==body.key and int(r['da_trang_bi'] or 0)==1),None)
    if not sk: raise HTTPException(400,"Kỹ năng này chưa được trang bị.")
    if str(sk.get('phan_loai') or '') not in ('chu_dong','than_thong'): raise HTTPException(400,"Chỉ Kỹ năng Chủ Động/Thần Thông mới có thể thi triển thủ công.")
    if not await db.co_the_hoc_ky_nang_linh_can(s["user_id"],sk): raise HTTPException(400,"Linh căn của bạn không phù hợp với kỹ năng này.")
    if (await _player_realm_order(p))-1<int(sk["canh_gioi_yeu_cau"]): raise HTTPException(400,"Cảnh giới chưa đủ để sử dụng kỹ năng.")
    cd=await db.get_hoi_chieu_ky_nang(s["user_id"],body.key)
    if not cd["san_sang"]: raise HTTPException(400,f"Kỹ năng còn hồi {cd['con_lai']} lượt.")
    if p["noi_nang"]<sk["noinang"]: raise HTTPException(400,"Không đủ nội năng.")
    await db.giam_hoi_chieu_ky_nang_mot_luot(s["user_id"])
    stats=await effective_stats(db,p)
    tp_sk=await tp_skills.combat_skills(db,s['user_id']); tp_state=await tp_skills.load_state(db,s['user_id']); tp_tick_log=[]
    tp_hp,tp_burn=tp_skills.turn_tick(tp_sk,tp_state,int(st['player_hp']),int(stats['hp_max']),tp_tick_log)
    if tp_hp!=int(st['player_hp']):
        await db.update_chien_dau(s['user_id'],player_hp=tp_hp); await db.set_hp_noinang(s['user_id'],hp=tp_hp); st=await db.get_chien_dau_state(s['user_id'])
    out_mult=tp_skills.out_damage_mult(tp_sk,tp_state,int(st['player_hp']),int(stats['hp_max']))
    sources={"atk":min(config.MAX_ATK,stats["atk"]+float(st["buff_atk"])),"def":min(config.MAX_DEF,stats["def"]+float(st["buff_def"])),"hp":stats["hp_max"],"toc_do":stats["toc_do"]+float(st["buff_speed"]),"speed":stats["toc_do"]+float(st["buff_speed"]),"may_man":stats["may_man"],"noi_nang":stats["noi_nang"]}
    he_so_lc=await db.lay_he_so_uy_luc_linh_can(s["user_id"],sk); value=max(0,int(db.tinh_gia_tri_ky_nang(sk,sources)*he_so_lc/100)); kind=int(sk["kha_nang"]); log=list(tp_tick_log); updates={}
    combo_mult,combo_log=await combo_multiplier(db,s['user_id'],sk); log.extend(combo_log)
    if kind==0: value=max(1,int(value*combo_mult))
    if kind==0:
        mdef=await _monster_effective_def(st,s["user_id"]); dmg=int((giam_theo_phong_thu(value,mdef)+int(stats.get('sat_thuong_chuan',0)))*out_mult*tp_skills.skill_damage_mult(tp_sk))*_turn_damage_multiplier(int(st['turn_no'])); updates["monster_hp"]=max(0,int(st["monster_hp"])-dmg); await add_damage(db,s["user_id"],gay=dmg); log.append(f"✨ {sk['ten']} gây {dmg} sát thương.")
        heal=min(max(0,stats['hp_max']-int(st['player_hp'])),max(0,int(dmg*(float(stats.get('hut_mau',0))+tp_skills.out_lifesteal(tp_state)+tp_skills.skill_lifesteal(tp_sk))/100.0)))
        if heal: updates['player_hp']=int(st['player_hp'])+heal; log.append(f"🩸 Hút Máu hồi {heal} HP.")
        p_after=await db.get_player(s['user_id']); mregen=min(max(0,stats['noi_nang_max']-int(p_after['noi_nang'])),max(0,int(dmg*float(stats.get('hut_noi_nang',0))/100.0)))
        if mregen: await db.set_hp_noinang(s['user_id'],noi_nang=int(p_after['noi_nang'])+mregen); log.append(f"🔷 Hút Nội năng hồi {mregen} Nội năng.")
    elif kind==1:
        nhp=min(stats["hp_max"],int(st["player_hp"])+value); updates["player_hp"]=nhp; log.append(f"💚 {sk['ten']} hồi {nhp-int(st['player_hp'])} HP.")
    elif kind in (2,3):
        # Buff chỉ làm mới lên mức mạnh nhất, không cộng dồn theo số lần dùng.
        cur={'atk':float(st['buff_atk'] or 0),'def':float(st['buff_def'] or 0),'speed':float(st['buff_speed'] or 0),'crit_rate':float(st['buff_crit_rate'] or 0),'crit_damage':float(st['buff_crit_damage'] or 0)}
        base={'atk':stats['atk'],'def':stats['def'],'hp':int(st['player_hp']),'hp_max':stats['hp_max'],'noi_nang':int(p['noi_nang']),'noi_nang_max':stats['noi_nang_max']}
        res,desc=buff_effect(kind,sk,value,cur,base); updates.update(buff_columns(res))
        if 'noi_nang' in res: await db.set_hp_noinang(s['user_id'],noi_nang=res['noi_nang'])
        log.append(f"🔥 {sk['ten']}: {desc}"+(" cho đòn kế tiếp." if kind==2 else " trong trận (dùng lại chỉ làm mới, không cộng dồn)."))
    else:
        updates["monster_stunned"]=1; log.append(f"🌀 {sk['ten']} khống chế đối thủ trong 1 lượt.")
    dealt=max(0,int(st['monster_hp'])-int(updates.get('monster_hp',st['monster_hp']))) if kind==0 else 0
    if kind==0: log.extend(await apply_skill_effects(db,s['user_id'],sk))
    prog=await gain_skill_usage(db,s['user_id'],body.key,dealt)
    if prog.get('level_up'): log.append(f"📈 {sk['ten']} tăng {prog['level_up']} cấp kỹ năng, hiện cấp {prog['level']}.")
    if prog.get('cong_phap_tang_up'): log.append(f"📖 Công Pháp tương ứng tăng {prog['cong_phap_tang_up']} tầng.")
    await db.tru_noi_nang(s["user_id"],int(sk["noinang"])); await db.danh_dau_da_dung_ky_nang(s["user_id"],body.key,sk.get("hoi_chieu"))
    await _quest_progress(s["user_id"],"dung_ky_nang",1,{"ky_nang_key":body.key})
    if tp_burn: updates['monster_hp']=max(0,int(updates.get('monster_hp',st['monster_hp']))-tp_burn)
    if tp_sk or tp_burn: await tp_skills.save_state(db,s['user_id'],tp_state)
    if updates: await db.update_chien_dau(s["user_id"],**updates)
    if 'player_hp' in updates: await db.set_hp_noinang(s['user_id'],hp=updates['player_hp'])
    st=await db.get_chien_dau_state(s["user_id"])
    if int(st['monster_hp'])>0:
        before_pet_hp=int(st['monster_hp']); pet_hp,pet_action=await pet_combat_attack(db,s['user_id'],before_pet_hp,await _monster_effective_def(st,s["user_id"]))
        if pet_action:
            mult=_turn_damage_multiplier(int(st['turn_no'])); base_pet=max(0,before_pet_hp-int(pet_hp)); boosted_pet=base_pet*mult; pet_hp=max(0,before_pet_hp-boosted_pet)
            if mult>1: pet_action['text']=f"🐾 {pet_action.get('pet','Linh Thú')} "+(f"thi triển {pet_action.get('skill')}" if pet_action.get('skill') else 'tấn công')+f", gây {boosted_pet:,} sát thương ⚠️ Cuồng Bạo x{mult}."
            await db.update_chien_dau(s['user_id'],monster_hp=pet_hp);log.append(pet_action['text']);st=await db.get_chien_dau_state(s['user_id'])
    return await _combat_after_action(s,st,log)

@router.post("/api/combat/item")
async def combat_item(body:CombatItemBody, authorization: str | None = Header(default=None)):
    s=_session(authorization)
    async with _BfUserLock(s["user_id"]):
        return await _combat_item_impl(s,body)

async def _combat_item_impl(s, body:CombatItemBody):
    st=await db.get_chien_dau_state(s["user_id"])
    if not st: raise HTTPException(400,"Chưa có trận chiến.")
    st=await _bf_before_action(s,st)
    own=await db.get_vat_pham_so_huu(body.item_id,s["user_id"])
    if not own or own["da_trang_bi"]: raise HTTPException(400,"Vật phẩm không hợp lệ.")
    dn=await db.get_dinh_nghia_vat_pham(own["id_vp"])
    if not dn or int(dn["type"]) in (1,2,3,4,5,6): raise HTTPException(400,"Trang bị không thể dùng như vật phẩm tiêu hao.")
    log=[]
    try:
        pr=await use_pill(db,s["user_id"],body.item_id,'combat')
    except ValueError as e:
        raise HTTPException(400,str(e))
    # Dược Linh (Đan Đạo): đan hồi máu hiệu quả hơn, lần đầu mỗi trận không tốn lượt.
    log.append('🧪 '+pr['message'])
    free_turn=await tp_skills.pill_boost(db,s["user_id"],body.item_id,int(st['player_hp']),log)
    if free_turn:
        log.append('🌿 Dược Linh giúp bạn không mất lượt.')
        await db.them_log_chien_dau(s["user_id"],log); st=await db.get_chien_dau_state(s["user_id"])
        return {"ok":True,"log":log,"result":{"ended":False},"battle":await _combat_battle_payload(s["user_id"],st),
                "player":await player_payload(db,s["user_id"],s["name"]),"effects":await effects_payload(db,s["user_id"])}
    await db.giam_hoi_chieu_ky_nang_mot_luot(s["user_id"])
    log.append('Bạn mất 1 lượt.')
    st=await db.get_chien_dau_state(s["user_id"])
    return await _combat_after_action(s,st,log)

@router.post("/api/combat/flee")
async def combat_flee(authorization: str | None = Header(default=None)):
    s=_session(authorization)
    async with _BfUserLock(s["user_id"]):
        return await _combat_flee_impl(s)

async def _combat_flee_impl(s):
    st=await db.get_chien_dau_state(s["user_id"])
    pp=await db.get_player(s["user_id"])
    if pp and pp["is_retreating"]: raise HTTPException(400,"Đang Bế Quan, hành động này bị khóa.")
    if not st: raise HTTPException(400,"Chưa có trận chiến.")
    st=await _bf_before_action(s,st)
    p=await db.get_player(s["user_id"]); stats=await effective_stats(db,p)
    ps=float(stats["toc_do"]+float(st["buff_speed"])); _mm=await _monster_passive_modifiers(st); ms=float(st["monster_speed"])*(1.0+_mm['speed']); realm_diff=((await _player_realm_order(p))-1)-int(st["monster_realm"])
    chance=max(.05,min(.95,.50+(ps-ms)*.02+realm_diff*.08)); chance=chance_with_luck(chance,stats.get('may_man',0),.95); log=[]
    if random.random()<chance:
        log.append(f"💨 Chạy trốn thành công! Tỷ lệ lần này {chance*100:.0f}%.")
        if _bf_tid(st):
            return await _bf_flee_success(s,st,log,round(chance*100))
        await finish_battle_history(db,s["user_id"],st,'bo_chay',0,[],log)
        await db.end_chien_dau(s["user_id"]); await clear_battle_skill_state(db,s["user_id"]); await db.reset_hoi_chieu_ky_nang_luot(s["user_id"])
        return {"ok":True,"escaped":True,"chance":round(chance*100),"log":log,"battle":{"active":False},"player":await player_payload(db,s["user_id"],s["name"])}
    log.append(f"❌ Chạy trốn thất bại (tỷ lệ {chance*100:.0f}%). Bạn mất 1 lượt.")
    await db.giam_hoi_chieu_ky_nang_mot_luot(s["user_id"])
    return await _combat_after_action(s,st,log,{"escaped":False,"chance":round(chance*100)})




async def _combat_after_action(s, st, log: list[str], extra: dict | None = None) -> dict:
    """Phần chung sau khi người chơi ra đòn: kiểm tra kết thúc, bị động, lượt quái."""
    if _bf_tid(st):
        return await _bf_after_action(s, st, log, extra)
    fin = await _finish_if_needed(s, st, log)
    if not fin["ended"]:
        st = await _apply_passive_skills(s, st, log); fin = await _finish_if_needed(s, st, log)
    if not fin["ended"]:
        st = await _monster_turn(s, st, log); fin = await _finish_if_needed(s, st, log)
    if not fin["ended"]:
        await db.them_log_chien_dau(s["user_id"], log); st = await db.get_chien_dau_state(s["user_id"])
    out = {"ok": True, "log": log, "result": fin, "battle": _battle_payload(None if fin["ended"] else st),
           "player": await player_payload(db, s["user_id"], s["name"]), "effects": [] if fin["ended"] else await effects_payload(db, s["user_id"])}
    if extra:
        out.update(extra)
    return out
