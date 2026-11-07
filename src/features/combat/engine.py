"""Lõi chiến đấu PvE theo lượt: kỹ năng bị động, lượt của quái, rơi đồ, kết thúc trận.

Dùng chung cho trận đánh đơn còn sót từ trước V104 và trận Chiến Trường
(src/features/chien_truong/engine.py). Route HTTP nằm ở router.py cùng thư mục.
"""
from __future__ import annotations

import json
import random

from src.core import config
from src.core.combat_math import giam_theo_phong_thu
from src.services.game_service import effective_stats, roll_with_luck
from src.services.adventure_service import add_damage, finish_battle_history, death_and_respawn
from src.services.pet_service import grant_pet_exp, has_active_pet
from src.services.tu_vong_service import ghi_nhan_tu_vong, thong_bao_phat
from src.services.event_service import record_thien_kiep_kill
from src.features.ky_ngo.service import maybe_trigger_ky_ngo
from src.features.thien_phu import skills as tp_skills
from src.features.skill_system.service import buff_effect, buff_columns
from src.features.skill_system.service import gain_skill_usage, monster_def_multiplier, process_monster_effects, clear_battle_skill_state


# ------------------------------------------------------------------ phụ thuộc
# Gắn từ src/api/app.py lúc khởi động (bind_features) để module không import ngược app.py.
db = None
_quest_progress = None
_player_realm_order = None


def bind(*, db, quest_progress, realm_order):
    globals().update(db=db, _quest_progress=quest_progress, _player_realm_order=realm_order)


async def _dang_bicanh(user_id: int) -> bool:
    st = await db.bicanh_get_state(user_id)
    return bool(st.get("tang"))


def _turn_damage_multiplier(turn_no:int) -> int:
    """Sau lượt 50: x2; sau 75: x4; sau 100: x10 sát thương nhận vào."""
    turn=max(1,int(turn_no or 1))
    if turn>100: return 10
    if turn>75: return 4
    if turn>50: return 2
    return 1

def _turn_damage_note(turn_no:int) -> str:
    mult=_turn_damage_multiplier(turn_no)
    return f" ⚠️ Cuồng Bạo x{mult}." if mult>1 else ""

def _battle_payload(st):
    if not st: return {"active": False}
    try: logs=json.loads(st["log_json"] or "[]")
    except Exception: logs=[]
    return {"active":True,"turn":int(st["turn_no"]),"player_hp":int(st["player_hp"]),"logs":logs,
            "monster":{"ten":st["monster_name"],"hp":int(st["monster_hp"]),"hp_max":int(st["monster_hp_max"]),
                       "atk":int(st["monster_atk"]),"def":int(st["monster_def"]),"speed":int(st["monster_speed"]),"realm":int(st["monster_realm"])}}


async def _apply_passive_skills(s, st, log):
    """Tự thi triển kỹ năng loai_kn=1 khi hết cooldown. Kỹ năng bị động không tốn Nội năng."""
    if not st or int(st['monster_hp'])<=0: return st
    p=await db.get_player(s['user_id']); stats=await effective_stats(db,p)
    rows=await db.get_ky_nang_da_hoc_db(s['user_id'],chi_trang_bi=True)
    for sk in rows:
        if int(sk['loai_kn'] or 0)!=1 or not int(sk['da_trang_bi'] or 0) or (await _player_realm_order(p))-1<int(sk['canh_gioi_yeu_cau']):
            continue
        if not await db.co_the_hoc_ky_nang_linh_can(s['user_id'],sk):
            continue
        if int(sk.get('hoi_chieu_con_lai') or 0)>0:
            continue
        st=await db.get_chien_dau_state(s['user_id'])
        if not st or int(st['monster_hp'])<=0: break
        sources={"atk":min(config.MAX_ATK,stats["atk"]+float(st["buff_atk"])),"def":min(config.MAX_DEF,stats["def"]+float(st["buff_def"])),"hp":stats["hp_max"],"toc_do":stats["toc_do"]+float(st["buff_speed"]),"speed":stats["toc_do"]+float(st["buff_speed"]),"may_man":stats["may_man"],"noi_nang":stats["noi_nang_max"]}
        he_so_lc=await db.lay_he_so_uy_luc_linh_can(s['user_id'],sk); value=max(0,int(db.tinh_gia_tri_ky_nang(sk,sources)*he_so_lc/100)); kind=int(sk['kha_nang']); updates={}
        if kind==0:
            mdef=await _monster_effective_def(st,s["user_id"]); dmg=(giam_theo_phong_thu(value,mdef)+int(stats.get('sat_thuong_chuan',0)))*_turn_damage_multiplier(int(st['turn_no'])); updates['monster_hp']=max(0,int(st['monster_hp'])-dmg); log.append(f"🌟 Bị động {sk['ten']} tự thi triển, gây {dmg} sát thương."+_turn_damage_note(int(st['turn_no'])))
            heal=min(max(0,stats['hp_max']-int(st['player_hp'])),max(0,int(dmg*float(stats.get('hut_mau',0))/100.0)))
            if heal: updates['player_hp']=int(st['player_hp'])+heal; log.append(f"🩸 Hút Máu hồi {heal} HP.")
        elif kind==1:
            nhp=min(stats['hp_max'],int(st['player_hp'])+value); updates['player_hp']=nhp; log.append(f"🌟 Bị động {sk['ten']} tự thi triển, hồi {nhp-int(st['player_hp'])} HP.")
        elif kind in (2,3):
            # Buff chỉ làm mới lên mức mạnh nhất, không cộng dồn theo số lần kích hoạt.
            cur={'atk':float(st['buff_atk'] or 0),'def':float(st['buff_def'] or 0),'speed':float(st['buff_speed'] or 0),'crit_rate':float(st['buff_crit_rate'] or 0),'crit_damage':float(st['buff_crit_damage'] or 0)}
            p_now=await db.get_player(s['user_id'])
            base={'atk':stats['atk'],'def':stats['def'],'hp':int(st['player_hp']),'hp_max':stats['hp_max'],'noi_nang':int(p_now['noi_nang']),'noi_nang_max':stats['noi_nang_max']}
            res,desc=buff_effect(kind,sk,value,cur,base); updates.update(buff_columns(res))
            if 'noi_nang' in res: await db.set_hp_noinang(s['user_id'],noi_nang=res['noi_nang'])
            log.append(f"🌟 Bị động {sk['ten']} tự thi triển: {desc}.")
        else:
            updates['monster_stunned']=1; log.append(f"🌟 Bị động {sk['ten']} tự thi triển, khống chế đối thủ 1 lượt.")
        if updates: await db.update_chien_dau(s['user_id'],**updates)
        if 'player_hp' in updates: await db.set_hp_noinang(s['user_id'],hp=updates['player_hp'])
        await db.danh_dau_da_dung_ky_nang(s['user_id'],sk['key'],sk.get('hoi_chieu'))
        await gain_skill_usage(db,s['user_id'],str(sk['key']),max(0,int(value if kind==0 else 0)),base_exp=10)
    return await db.get_chien_dau_state(s['user_id'])

async def _monster_passive_modifiers(st):
    """Quy đổi kỹ năng bị động của quái thành aura chiến đấu nhỏ, có cap để không phá mốc x2/x5/x10 trong DB.

    Stat lưu trong bảng `quai` vẫn đúng tuyệt đối theo hệ số cảnh giới; passive chỉ là hiệu ứng chiến đấu cộng thêm.
    Mỗi passive tối đa đóng góp 15%, tổng mỗi nhóm tối đa 50%. HP-passive cho hồi tối đa 10% HP/lượt.
    """
    out={'atk':0.0,'def':0.0,'speed':0.0,'regen':0.0}
    try:
        qid=int(st['quai_id']) if st and st['quai_id'] is not None else 0
    except Exception:
        qid=0
    if not qid:
        return out
    q=await (await db._conn.execute('SELECT ky_nang FROM quai WHERE id=?',(qid,))).fetchone()
    if not q:
        return out
    for key in _parse_quai_json_list(q['ky_nang'] or '[]'):
        sk=await (await db._conn.execute('SELECT loai_kn,chi_so_su_dung,thong_so,kha_nang FROM ky_nang_dinh_nghia WHERE key=? AND enabled=1',(str(key),))).fetchone()
        if not sk or int(sk['loai_kn'] or 0)!=1:
            continue
        coeff=max(0.0,float(sk['thong_so'] or 0))
        rate=min(0.15,coeff*0.03)
        stat=str(sk['chi_so_su_dung'] or '').lower()
        if stat=='atk': out['atk']+=rate
        elif stat=='def': out['def']+=rate
        elif stat in ('toc_do','speed'): out['speed']+=rate
        elif stat in ('hp','noi_nang') or int(sk['kha_nang'] or 0)==1: out['regen']+=min(0.03,coeff*0.006)
    out['atk']=min(0.50,out['atk']); out['def']=min(0.50,out['def']); out['speed']=min(0.50,out['speed']); out['regen']=min(0.10,out['regen'])
    return out

async def _monster_effective_def(st,user_id:int|None=None):
    mods=await _monster_passive_modifiers(st)
    base=max(0,int(int(st['monster_def'])*(1.0+mods['def'])))
    if user_id is not None:
        base=max(0,int(base*await monster_def_multiplier(db,int(user_id))))
    return base

async def _monster_turn(s, st, log):
    if int(st["monster_hp"])<=0:return st
    p=await db.get_player(s["user_id"]); stats=await effective_stats(db,p)
    tick=await process_monster_effects(db,s['user_id'],int(st['monster_hp']),int(stats['atk']))
    if tick.get('log'): log.extend(tick['log'])
    if int(tick.get('monster_hp',st['monster_hp']))!=int(st['monster_hp']):
        await db.update_chien_dau(s['user_id'],monster_hp=int(tick['monster_hp'])); st=await db.get_chien_dau_state(s['user_id'])
    if int(st['monster_hp'])<=0:return st
    # Chống khóa khống chế: quái vừa mất lượt thì kháng khống chế ở lượt kế tiếp (lưu trong trạng thái trận của người chơi).
    stunned=bool(int(st["monster_stunned"]) or tick.get('stunned')); tps=await tp_skills.load_state(db,s['user_id'])
    if stunned and tps.get('quai_khang_kc'):
        log.append(f"💢 {st['monster_name']} vừa thoát khống chế, kháng hiệu ứng khống chế lượt này.")
        tps['quai_khang_kc']=0; await tp_skills.save_state(db,s['user_id'],tps)
        await db.update_chien_dau(s["user_id"],monster_stunned=0); st=await db.get_chien_dau_state(s["user_id"])
    elif stunned:
        log.append(f"🌀 {st['monster_name']} bị khống chế, mất lượt.")
        tps['quai_khang_kc']=1; await tp_skills.save_state(db,s['user_id'],tps)
        await db.update_chien_dau(s["user_id"],monster_stunned=0,turn_no=int(st["turn_no"])+1)
        return await db.get_chien_dau_state(s["user_id"])
    elif tps.get('quai_khang_kc'):
        tps['quai_khang_kc']=0; await tp_skills.save_state(db,s['user_id'],tps)
    return await _monster_strike(s,st,log)

MONSTER_NN_REGEN=0.05  # nội năng quái hồi mỗi lượt (tỉ lệ nội năng tối đa)


def _load_monster_skill_state(st, nn_max:int) -> dict:
    """Trạng thái kỹ năng quái trong 1 trận: nội năng hiện tại và hồi chiêu còn lại theo key."""
    try:
        raw=st['monster_skill_state'] if 'monster_skill_state' in st.keys() else '{}'
        data=json.loads(raw or '{}')
    except Exception:
        data={}
    if not isinstance(data,dict): data={}
    cd=data.get('cd') if isinstance(data.get('cd'),dict) else {}
    nn=int(data['nn']) if 'nn' in data else int(nn_max)
    return {'nn':max(0,min(int(nn_max),nn)) if nn_max>0 else max(0,nn),'cd':cd}


async def _monster_strike(s, st, log):
    """Đòn tấn công của quái vào một người chơi (không gồm DOT/khống chế đầu lượt).
    V104: tách riêng để trận Chiến Trường nhiều người chọn mục tiêu dùng chung công thức."""
    if int(st["monster_hp"])<=0:return st
    p=await db.get_player(s["user_id"]); stats=await effective_stats(db,p)
    defense=max(0,min(config.MAX_DEF,int(stats["def"]+float(st["buff_def"]))))
    monster_mods=await _monster_passive_modifiers(st)
    monster_atk=max(1,int(int(st["monster_atk"])*(1.0+monster_mods['atk'])))
    monster_speed=max(1,int(int(st["monster_speed"])*(1.0+monster_mods['speed'])))
    monster_hp=int(st['monster_hp'])
    if monster_mods['regen']>0 and monster_hp>0 and monster_hp<int(st['monster_hp_max']):
        healed=min(int(st['monster_hp_max'])-monster_hp,max(1,int(int(st['monster_hp_max'])*monster_mods['regen'])))
        monster_hp+=healed; log.append(f"🌿 Nội tại của {st['monster_name']} hồi {healed:,} HP.")
    dmg=giam_theo_phong_thu(monster_atk,defense)*_turn_damage_multiplier(int(st['turn_no'])); used_skill=None
    skill_state_changed=False; skill_state={}
    if st['quai_id'] is not None:
        q=await (await db._conn.execute("SELECT type,ky_nang,noi_nang FROM quai WHERE id=?",(int(st['quai_id']),))).fetchone()
        keys=_parse_quai_json_list(q['ky_nang'] if q else '[]')
        skill_state=_load_monster_skill_state(st,int(q['noi_nang'] or 0) if q else 0)
        nn_max=int(q['noi_nang'] or 0) if q else 0
        # Mỗi lượt của quái: hồi chiêu giảm 1, nội năng hồi một phần nhỏ.
        skill_state['cd']={k:int(v)-1 for k,v in skill_state['cd'].items() if int(v)-1>0}
        skill_state['nn']=min(nn_max,int(skill_state['nn'])+int(nn_max*MONSTER_NN_REGEN)); skill_state_changed=True
        chance=max(0.0,min(1.0,float(await db.get_cau_hinh_float('quai_ky_nang_ty_le',0.35))))
        if keys and random.random()<chance:
            usable=[]
            for _key in keys:
                _row=await (await db._conn.execute("SELECT key,hoi_chieu,noinang FROM ky_nang_dinh_nghia WHERE key=? AND enabled=1 AND loai_kn=0 AND kha_nang=0",(str(_key),))).fetchone()
                if not _row: continue
                if int(skill_state['cd'].get(str(_row['key']),0))>0: continue
                if int(skill_state['nn'])<max(0,int(_row['noinang'] or 0)): continue
                usable.append(_row)
            if usable:
                pick=random.choice(usable); key=str(pick['key']); sk=await (await db._conn.execute("SELECT * FROM ky_nang_dinh_nghia WHERE key=? AND enabled=1 AND loai_kn=0",(key,))).fetchone()
                if sk:
                    sources={'atk':monster_atk,'def':int(st['monster_def']),'toc_do':monster_speed,'speed':monster_speed,'hp':int(st['monster_hp_max']),'noi_nang':int(skill_state['nn'])}
                    raw=max(1,int(db.tinh_gia_tri_ky_nang(sk,sources))); dmg=giam_theo_phong_thu(raw,defense)*_turn_damage_multiplier(int(st['turn_no'])); used_skill=sk['ten']
                    skill_state['nn']=int(skill_state['nn'])-max(0,int(sk['noinang'] or 0))
                    if int(sk['hoi_chieu'] or 0)>0: skill_state['cd'][key]=int(sk['hoi_chieu'])
    # Kỹ năng Đại Đạo (Chiến Thể): giảm/chặn/phản sát thương nhận vào, Bất Khuất cứu khỏi đòn chí tử.
    tp_sk=await tp_skills.combat_skills(db,s['user_id']); tp_state=await tp_skills.load_state(db,s['user_id']); tp_log=[]
    has_pet=bool('the_than' in tp_sk and await has_active_pet(db,s['user_id']))
    dmg,tp_reflect=tp_skills.reduce_incoming(tp_sk,tp_state,dmg,tp_log,has_pet)
    before_hp=int(st['player_hp']); php=max(0,before_hp-dmg)
    php=tp_skills.second_wind(tp_sk,tp_state,php,int(stats['hp_max']),tp_log)
    tp_skills.after_hit(tp_sk,tp_state,php,int(stats['hp_max']),tp_log)
    if php<=0 and roll_with_luck(float(stats.get('bat_tu',0))/100.0,stats.get('may_man',0)):
        php=1; log.append('✨ Bất Tử kích hoạt, bạn sống sót với 1 HP!')
    log.append((f"👹 {st['monster_name']} thi triển {used_skill}, gây {dmg} sát thương." if used_skill else f"👹 {st['monster_name']} gây {dmg} sát thương."))
    log.extend(tp_log)
    if tp_reflect>0:
        monster_hp=max(0,monster_hp-tp_reflect); log.append(f"🔄 Phản Chấn dội lại {tp_reflect:,} sát thương.")
        await add_damage(db,s["user_id"],gay=tp_reflect)
    if tp_sk: await tp_skills.save_state(db,s['user_id'],tp_state)
    reflected=max(0,int(defense*float(stats.get('phan_don',0))/100.0))
    if reflected>0:
        monster_hp=max(0,monster_hp-reflected); log.append(f"🔄 Phản đòn gây {reflected:,} sát thương dựa trên DEF.")
        await add_damage(db,s["user_id"],gay=reflected)
    await add_damage(db,s["user_id"],nhan=dmg)
    extra_state={'monster_skill_state':json.dumps(skill_state,separators=(',',':'))} if skill_state_changed else {}
    await db.update_chien_dau(s["user_id"],player_hp=php,monster_hp=monster_hp,buff_def=0,turn_no=int(st["turn_no"])+1,**extra_state)
    await db.set_hp_noinang(s["user_id"],hp=php)
    return await db.get_chien_dau_state(s["user_id"])

def _parse_quai_json_list(raw):
    try:
        data=json.loads(raw or '[]')
        if not isinstance(data,list): return []
        # Hỗ trợ đúng cả dạng một vật phẩm [id, so_luong] và nhiều vật phẩm [[id,so_luong], ...].
        if len(data)>=2 and not isinstance(data[0],(list,dict)) and isinstance(data[0],(int,float,str)):
            try:
                int(data[0]); int(data[1]); return [data[:2]]
            except Exception:
                pass
        return data
    except Exception:
        return []

from src.services.linh_can_service import roll_drop as roll_linh_can_drop


async def _quai_drop_chance(q) -> float:
    # V56 giữ chỉnh sửa drop trước: Thối Thể 5%, mỗi đại cảnh giới sau giảm 0.3 điểm %, sàn 1%.
    realm=max(1,int((q['canh_gioi'] if q and 'canh_gioi' in q.keys() else 1) or 1))
    pct=max(1.0,5.0-max(0,realm-1)*0.3)
    return max(0.0,min(1.0,pct/100.0))

async def _grant_quai_items(user_id:int, raw, q=None):
    rewards=[]
    monster_chance=await _quai_drop_chance(q)
    for entry in _parse_quai_json_list(raw):
        try:
            explicit=1.0
            if isinstance(entry,dict):
                item_id=int(entry.get('id') or entry.get('id_vp')); qty=int(entry.get('so_luong') or entry.get('qty') or 1)
                if 'ty_le' in entry:
                    explicit=float(entry.get('ty_le') or 0); explicit=explicit/100.0 if explicit>1 else explicit
            else:
                item_id=int(entry[0]); qty=int(entry[1])
            if qty<=0: continue
            dn=await db.get_dinh_nghia_vat_pham(item_id)
            if not dn: continue
            # Nguyên Tinh, item admin_only và toàn bộ trang bị type 1-6 tuyệt đối không rơi từ quái.
            # Chặn ở runtime để dù DB/item_roi cũ còn sót trang bị thì người chơi vẫn không thể nhận.
            if item_id==900004 or int(dn['admin_only'] or 0)==1 or int(dn['type'] or 0) in (1,2,3,4,5,6): continue
            # 3 loại tiền tệ thường: Linh Thạch, Thánh Tinh, Thánh Tinh Nguyên
            # luôn có tỷ lệ rơi cứng 20%, không nhân tỷ lệ quái / ty_le / drop_rate.
            if item_id in (900001,900002,900003):
                chance=0.20
            else:
                chance=monster_chance*max(0.0,min(1.0,explicit))
                # Item thường vẫn nhân thêm drop_rate riêng nếu được cấu hình 0 < drop_rate < 1.
                item_rate=float(dn['drop_rate'] or 0) if 'drop_rate' in dn.keys() else 0
                if 0.0<item_rate<1.0:
                    chance*=item_rate
            if random.random()>chance: continue
            if item_id==900001:
                qty*=10  # V56: Linh Thạch rơi từ quái thêm 1 số 0.
                await db._conn.execute("UPDATE nguoi_choi SET linh_thach=MAX(0,linh_thach+?) WHERE user_id=?",(qty,user_id)); await db._conn.commit(); await db.dong_bo_linh_thach_inventory(user_id)
            else:
                await db.them_vat_pham(user_id,item_id,qty)
            rewards.append({'id':item_id,'ten':dn['ten'],'so_luong':qty})
        except Exception:
            continue
    return rewards

async def _finish_if_needed(s, st, log):
    if int(st["monster_hp"])<=0:
        # Claim phần thưởng đúng 1 lần. Nếu client spam action sau khi quái đã chết, UPDATE này chỉ thành công ở request đầu tiên.
        cur=await db._conn.execute("UPDATE chien_dau_state SET reward_claimed=1 WHERE user_id=? AND monster_hp<=0 AND COALESCE(reward_claimed,0)=0",(s["user_id"],))
        await db._conn.commit()
        if int(cur.rowcount or 0)<=0:
            await db.end_chien_dau(s["user_id"]); await clear_battle_skill_state(db,s["user_id"]); await db.reset_hoi_chieu_ky_nang_luot(s["user_id"])
            return {"ended":True,"win":True,"already_claimed":True}
        try:
            p=await db.get_player(s["user_id"])
            c=await db._conn.execute("SELECT * FROM quai WHERE id=? OR ten=?",(st["quai_id"],st["monster_name"])); q=await c.fetchone()
            raw_monster_exp=int(q["exp"]) if q else 0
            exp=await db.cong_thuong_danhquai(s["user_id"],raw_monster_exp,0)
            pet_gain=await grant_pet_exp(db,s["user_id"],raw_monster_exp)
            if pet_gain:
                log.append(f"🐾 Linh Thú nhận +{pet_gain['gain']:,} EXP." + (f" Tăng {pet_gain['up']} cấp/tầng." if pet_gain.get('up') else ''))
            rewards=await _grant_quai_items(s["user_id"],q["item_roi"] if q else '[]',q)
            rewards+=await roll_linh_can_drop(db,s["user_id"],q)
            reward_text=', '.join(f"{x['so_luong']:,} {x['ten']}" for x in rewards)
            log.append(f"🏆 Chiến thắng! +{exp:,} tu vi"+(f", nhận {reward_text}." if reward_text else "."))
            await finish_battle_history(db,s["user_id"],st,'thang',exp,rewards,log)
            await _quest_progress(s["user_id"],'diet_quai')
            thien_kiep=await record_thien_kiep_kill(db,1)
            if thien_kiep and thien_kiep.get('finished'):
                log.append('⚡ Thiên Kiếp đã được toàn server hóa giải!')
            ky_ngo=await maybe_trigger_ky_ngo(db,s["user_id"],"lich_luyen")
            return {"ended":True,"win":True,"rewards":rewards,"exp":exp,"thien_kiep":thien_kiep,"ky_ngo":ky_ngo}
        finally:
            await db.end_chien_dau(s["user_id"]); await clear_battle_skill_state(db,s["user_id"]); await db.reset_hoi_chieu_ky_nang_luot(s["user_id"])
    if int(st["player_hp"])<=0:
        p=await db.get_player(s["user_id"]); stats=await effective_stats(db,p)
        death=await death_and_respawn(db,s["user_id"],stats['hp_max'])
        phat=thong_bao_phat(await ghi_nhan_tu_vong(db,s["user_id"],'lich_luyen'))
        loss='; '.join(f"-{x['so_luong']} {x['ten']}" for x in death['mat_tien']) or 'Không mất tiền tệ'
        death_msg=f"💥 Bạn đã bị {st['monster_name']} đánh bại. Trở về {death['thanh_ten']}, hồi {death['hp']} HP ({float(death.get('hoi_hp_percent',10)):g}% Khí huyết tối đa). Tổn thất: {loss}."
        log.append(death_msg)
        if phat: log.append(phat)
        await finish_battle_history(db,s["user_id"],st,'thua',0,[],log)
        await db.end_chien_dau(s["user_id"]); await clear_battle_skill_state(db,s["user_id"]); await db.reset_hoi_chieu_ky_nang_luot(s["user_id"])
        return {"ended":True,"win":False,"death":death}
    return {"ended":False}
