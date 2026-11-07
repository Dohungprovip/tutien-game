import json
import random

# V39 central rebalance + Bí Cảnh expansion.
# This module intentionally runs after V34/V38 startup initializers so it can normalize old databases too.

MAX_GRADE = 11
EQUIP_TYPES = {1,2,3,4,5,6}

# Base template stats by phẩm cấp after the global scale reduction.
# Final character caps are enforced in game_service.py; these values are intentionally modest
# so cultivation remains the main source of growth and equipment fills the last part of the curve.
ATK_BY_GRADE = [10,18,30,45,70,105,155,225,320,440,600]
DEF_BY_GRADE = [8,14,22,34,52,78,115,165,230,315,430]
HP_BY_GRADE  = [80,150,280,520,950,1800,3300,6000,11000,22000,45000]
SPD_BY_GRADE = [1,2,3,4,5,7,9,12,16,20,25]


def base_opts(slot:int, grade:int, variant:int=0):
    grade=max(1,min(MAX_GRADE,int(grade)))
    atk=ATK_BY_GRADE[grade-1]; de=DEF_BY_GRADE[grade-1]; hp=HP_BY_GRADE[grade-1]; spd=SPD_BY_GRADE[grade-1]
    # Keep catalog variants distinct but within a narrow ±8% band.
    scale=0.92 + ((int(variant)*13)%17)/100.0
    n=lambda v:max(1,int(round(float(v)*scale)))
    if slot==1:return [(3,n(atk)),(7,max(1,n(spd)//2))]
    if slot==2:return [(1,n(hp*.55)),(5,n(de*.65))]
    if slot==3:return [(1,n(hp)),(5,n(de))]
    if slot==4:return [(3,n(atk*.38)),(5,n(de*.55))]
    if slot==5:return [(1,n(hp*.35)),(7,n(spd))]
    return [(1,n(hp*.45)),(3,n(atk*.45)),(5,n(de*.35))]


def _buff_names():
    prefixes=[
        'Càn Khôn','Hư Không','Tinh Hà','Thái Hư','Vạn Kiếm','Thiên Lôi','Xích Viêm','Hàn Nguyệt','Thanh Mộc','Hậu Thổ',
        'Kim Dương','U Minh','Cửu Tiêu','Bất Diệt','Luân Hồi','Chân Long','Phượng Hoàng','Thương Khung','Vô Cực','Hỗn Độn'
    ]
    suffixes=[
        'Chi Ý','Chân Quyết','Đạo Ấn','Thần Văn','Cổ Pháp','Bí Thuật','Linh Quang','Huyền Mạch','Thánh Khí','Đế Uy',
        'Chiến Hồn','Thiên Mệnh','Đạo Tâm','Pháp Tướng','Kiếm Vực','Lôi Vực','Hỏa Vực','Hàn Vực','Tinh Thần','Bất Hủ'
    ]
    return [f'{a} {b}' for a in prefixes for b in suffixes]


def _effect_desc(effects):
    labels={
      'atk_percent':'Chiến lực','hp_percent':'Khí huyết tối đa','def_percent':'Phòng ngự','speed_percent':'Thân pháp',
      'crit_percent':'Bạo kích','crit_damage_percent':'Sát thương bạo kích','xuyen_giap_percent':'Xuyên giáp',
      'giam_st_percent':'Giảm sát thương nhận','hoi_moi_tang_percent':'Hồi Khí huyết khi qua tầng',
      'hoi_noi_nang_moi_tang_percent':'Hồi Nội năng khi qua tầng','hut_mau_percent':'Hút Máu',
      'hut_noi_nang_percent':'Hút Nội năng','lien_kich_percent':'Liên kích','phan_don_percent':'Phản đòn',
      'sat_thuong_chuan_flat':'Sát thương chuẩn','may_man_flat':'Khí vận','reward_tuvi_percent':'Tu vi Bí Cảnh',
      'reward_linhthach_percent':'Linh Thạch Bí Cảnh','drop_rate_percent':'Tỷ lệ rơi đồ Bí Cảnh',
      'monster_hp_reduction_percent':'Giảm Khí huyết Huyễn Thú','monster_atk_reduction_percent':'Giảm Chiến lực Huyễn Thú',
      'monster_def_reduction_percent':'Giảm Phòng ngự Huyễn Thú'
    }
    parts=[]
    for e in effects:
        vals=e.get('values') or [0]; v=float(vals[0])
        sign='+' if v>=0 else ''
        unit='' if e.get('stat') in ('sat_thuong_chuan_flat','may_man_flat') else '%'
        parts.append(f"{labels.get(e.get('stat'),e.get('stat'))} {sign}{v:g}{unit}")
    return ' · '.join(parts)+'. Hiệu lực chỉ trong lượt Bí Cảnh hiện tại.'


def build_400_buffs():
    names=_buff_names()  # exactly 400
    out=[]
    for i,name in enumerate(names,1):
        tier=1+((i-1)//80)  # 1..5
        kind=(i-1)%25
        # Values are deliberately meaningful because a run only gets a handful of picks.
        a=2*(tier-1)
        if kind==0: group='cong'; eff=[{'stat':'atk_percent','values':[18+a,12+a/2,8,5]}]
        elif kind==1: group='thu'; eff=[{'stat':'hp_percent','values':[22+a,14+a/2,9,6]}]
        elif kind==2: group='thu'; eff=[{'stat':'def_percent','values':[18+a,12+a/2,8,5]}]
        elif kind==3: group='cong'; eff=[{'stat':'crit_percent','values':[7+tier,5,3,2]}]
        elif kind==4: group='cong'; eff=[{'stat':'crit_damage_percent','values':[22+3*tier,16,10,6]}]
        elif kind==5: group='cong'; eff=[{'stat':'xuyen_giap_percent','values':[12+tier,9,6,4]}]
        elif kind==6: group='thu'; eff=[{'stat':'giam_st_percent','values':[10+tier,8,5,3]}]
        elif kind==7: group='thu'; eff=[{'stat':'hoi_moi_tang_percent','values':[8+tier,6,4,2]}]
        elif kind==8: group='dac_biet'; eff=[{'stat':'hoi_noi_nang_moi_tang_percent','values':[10+2*tier,8,5,3]}]
        elif kind==9: group='dac_biet'; eff=[{'stat':'speed_percent','values':[12+2*tier,9,6,4]}]
        elif kind==10: group='dac_biet'; eff=[{'stat':'hut_mau_percent','values':[3+tier,3,2,1]}]
        elif kind==11: group='dac_biet'; eff=[{'stat':'hut_noi_nang_percent','values':[3+tier,3,2,1]}]
        elif kind==12: group='cong'; eff=[{'stat':'lien_kich_percent','values':[3+tier,3,2,1]}]
        elif kind==13: group='thu'; eff=[{'stat':'phan_don_percent','values':[5+2*tier,6,4,2]}]
        elif kind==14: group='cong'; eff=[{'stat':'sat_thuong_chuan_flat','values':[12+18*tier,10+10*tier,8+6*tier,5]}]
        elif kind==15: group='dac_biet'; eff=[{'stat':'may_man_flat','values':[25+25*tier,20+10*tier,15,10]}]
        elif kind==16: group='dac_biet'; eff=[{'stat':'reward_tuvi_percent','values':[15+3*tier,12,8,5]}]
        elif kind==17: group='dac_biet'; eff=[{'stat':'reward_linhthach_percent','values':[15+3*tier,12,8,5]}]
        elif kind==18: group='dac_biet'; eff=[{'stat':'drop_rate_percent','values':[8+2*tier,7,5,3]}]
        elif kind==19: group='cong'; eff=[{'stat':'monster_hp_reduction_percent','values':[8+tier,7,5,3]}]
        elif kind==20: group='thu'; eff=[{'stat':'monster_atk_reduction_percent','values':[8+tier,7,5,3]}]
        elif kind==21: group='cong'; eff=[{'stat':'monster_def_reduction_percent','values':[10+tier,8,5,3]}]
        elif kind==22:
            group='dac_biet'; eff=[{'stat':'atk_percent','values':[25+2*tier,16,10,6]},{'stat':'hp_percent','values':[-8,-5,-3,-2]}]
        elif kind==23:
            group='thu'; eff=[{'stat':'hp_percent','values':[14+2*tier,10,7,4]},{'stat':'def_percent','values':[12+2*tier,9,6,4]},{'stat':'atk_percent','values':[-5,-3,-2,-1]}]
        else:
            group='dac_biet'; eff=[{'stat':'atk_percent','values':[8+tier,6,4,2]},{'stat':'hp_percent','values':[8+tier,6,4,2]},{'stat':'def_percent','values':[6+tier,5,3,2]}]
        out.append((f'v39_buff_{i:03d}',name,group,_effect_desc(eff),json.dumps(eff,ensure_ascii=False,separators=(',',':')),1000+i))
    return out


async def _rebalance_realms(db):
    rows=await (await db._conn.execute('SELECT id,realm_order,max_stage FROM cultivation_realm ORDER BY realm_order')).fetchall()
    for r in rows:
        order=int(r['realm_order'])
        # Smooth additive growth. At Đại Đế, cultivation alone lands well below the hard caps,
        # leaving room for equipment, purity and enhancement.
        t_hp=0.45+(order-1)*(0.70/14.0)
        t_ad=0.04+(order-1)*(0.05/14.0)
        d_hp=1.20+(order-1)*(1.30/14.0)
        d_ad=0.10+(order-1)*(0.12/14.0)
        t_spd=1 if order<=8 else 2
        d_spd=3 if order<=8 else 5
        # Final realm has no further breakthrough bonus.
        if order>=15: d_hp=d_ad=0.0; d_spd=0
        await db._conn.execute('''UPDATE cultivation_realm SET
          tieu_hp_bonus=?,tieu_noi_nang_bonus=?,tieu_atk_bonus=?,tieu_def_bonus=?,tieu_spd_bonus=?,
          dai_hp_bonus=?,dai_noi_nang_bonus=?,dai_atk_bonus=?,dai_def_bonus=?,dai_spd_bonus=?,
          tieu_canh_gioi_stat_bonus=?,dai_canh_gioi_stat_bonus=? WHERE id=?''',
          (round(t_hp,4),round(t_hp,4),round(t_ad,4),round(t_ad,4),t_spd,
           round(d_hp,4),round(d_hp,4),round(d_ad,4),round(d_ad,4),d_spd,
           round(t_ad,4),round(d_ad,4),int(r['id'])))


async def _rebalance_default_equipment_options(db):
    """Ghi lại option nền của toàn bộ trang bị theo scale V39, kể cả DB đã có cờ V32.
    Không đụng các option hiếm instance; chúng nằm trong JSON vật phẩm sở hữu.
    """
    rows=await (await db._conn.execute('SELECT id_vp,type,pham_cap_id FROM vat_pham_dinh_nghia WHERE type BETWEEN 1 AND 6')).fetchall()
    for r in rows:
        iid=int(r['id_vp']); slot=int(r['type']); grade=max(1,min(11,int(r['pham_cap_id'] or 1)))
        await db._conn.execute('DELETE FROM vat_pham_option_mac_dinh WHERE temp_id=?',(iid,))
        variant=iid % 997
        for oid,val in base_opts(slot,grade,variant):
            await db._conn.execute('INSERT INTO vat_pham_option_mac_dinh(temp_id,id_chi_so,gia_tri) VALUES(?,?,?)',(iid,int(oid),float(val)))


async def _rebalance_enhancement(db):
    rows=await (await db._conn.execute('SELECT cap,pham_cap_id FROM cau_hinh_cuong_hoa')).fetchall()
    for r in rows:
        cap=int(r['cap']); grade=int(r['pham_cap_id'])
        # 3% / level, small late-level bump; max ~1.50 at +15.
        mult=1.0+0.03*cap+0.005*max(0,cap-10)
        await db._conn.execute('UPDATE cau_hinh_cuong_hoa SET he_so_tang_chi_so=?,mo_ta=? WHERE cap=? AND pham_cap_id=?',
          (round(mult,4),'V39 scale thấp: base option tăng nhẹ theo cấp; random option Thượng/Cực vẫn +1% mỗi cấp.',cap,grade))


async def _normalize_owned_equipment(db):
    # Replace legacy base options with the newly seeded template options while keeping random affixes,
    # purity and enhancement level. This prevents old million-scale base stats from surviving in JSON.
    players=await (await db._conn.execute('SELECT user_id,nhan_khong_gian,da_trang_bi FROM nguoi_choi')).fetchall()
    for p in players:
        changed_cols={}
        for col in ('nhan_khong_gian','da_trang_bi'):
            try: items=json.loads(p[col] or '[]')
            except Exception: items=[]
            changed=False
            for item in items:
                try: dn=await db.get_dinh_nghia_vat_pham(int(item.get('id_vp',-1)))
                except Exception: dn=None
                if not dn or int(dn['type']) not in EQUIP_TYPES: continue
                base=[dict(x) for x in await db.get_option_mac_dinh(int(dn['id_vp']))]
                rnd=item.get('random_opts') if isinstance(item.get('random_opts'),list) else []
                # Preserve enhancement option id 11 from legacy opts if it was not split out.
                enh=[]
                for x in item.get('opts',[]) or []:
                    try:
                        if int(x.get('id'))==11: enh=[{'id':11,'value':int(float(x.get('value',0)))}]
                    except Exception: pass
                item['base_opts']=base
                item['random_opts']=rnd
                item['opts']=base+rnd+enh
                changed=True
            if changed: changed_cols[col]=json.dumps(items,ensure_ascii=False,separators=(',',':'))
        if changed_cols:
            sets=','.join(f'{k}=?' for k in changed_cols)
            await db._conn.execute(f'UPDATE nguoi_choi SET {sets} WHERE user_id=?',tuple(changed_cols.values())+(int(p['user_id']),))

    # Player-sold unique equipment also carries instance JSON.
    rows=await (await db._conn.execute('SELECT id,temp_id,item_json FROM shop_nguoi_choi_ban')).fetchall()
    for r in rows:
        try: item=json.loads(r['item_json'] or '{}')
        except Exception: continue
        dn=await db.get_dinh_nghia_vat_pham(int(r['temp_id']))
        if not dn or int(dn['type']) not in EQUIP_TYPES: continue
        base=[dict(x) for x in await db.get_option_mac_dinh(int(dn['id_vp']))]
        rnd=item.get('random_opts') if isinstance(item.get('random_opts'),list) else []
        enh=[x for x in (item.get('opts') or []) if isinstance(x,dict) and int(x.get('id',-1))==11]
        item['base_opts']=base; item['random_opts']=rnd; item['opts']=base+rnd+enh
        await db._conn.execute('UPDATE shop_nguoi_choi_ban SET item_json=? WHERE id=?',(json.dumps(item,ensure_ascii=False,separators=(',',':')),int(r['id'])))


async def _rebalance_monsters(db):
    rows=await (await db._conn.execute('SELECT id,canh_gioi,type,cap,tang FROM quai')).fetchall()
    type_mult={0:(1.0,1.0,1.0),1:(2.0,1.18,1.15),2:(4.0,1.38,1.25)}
    for r in rows:
        realm=max(1,min(15,int(r['canh_gioi'] or 1)))
        prog=(realm-1)/14.0
        hp_base=8000+172000*(prog**1.40)
        atk_base=800+8200*(prog**1.25)
        def_base=100+3000*(prog**1.30)
        # Keep some variety using cap/tang, but no exponential explosion.
        variant=0.94+(((int(r['id'])*17 + int(r['cap'] or 1)*3 + int(r['tang'] or 1))%13)/100.0)
        hm,am,dm=type_mult.get(int(r['type'] or 0),type_mult[0])
        hp=max(100,int(round(hp_base*hm*variant)))
        atk=max(10,int(round(atk_base*am*variant)))
        de=max(0,int(round(def_base*dm*variant)))
        await db._conn.execute('UPDATE quai SET hp=?,atk=?,def=? WHERE id=?',(hp,atk,de,int(r['id'])))


async def _seed_400_buffs(db):
    # Keep legacy keys usable for runs already in progress, add exactly 400 new V39 choices.
    await db._conn.execute("DELETE FROM bicanh_buff_dinh_nghia WHERE buff_key LIKE 'v39_buff_%'")
    await db._conn.executemany('''INSERT INTO bicanh_buff_dinh_nghia(buff_key,ten,nhom,mo_ta,hieu_ung_json,kich_hoat,thu_tu)
      VALUES(?,?,?,?,?,1,?)''',build_400_buffs())


async def _rebalance_skills(db):
    # New expected endgame mana pool: about 50k. Active-skill cost is 0.8%-6.5% of the
    # expected pool for its realm, scaled by skill power; high skills remain expensive but usable.
    caps=[500,750,1_100,1_600,2_400,3_600,5_400,8_000,11_500,16_000,22_000,29_000,36_000,43_000,50_000]
    rows=await (await db._conn.execute("SELECT key,thong_so,canh_gioi_yeu_cau,loai_kn,mo_ta FROM ky_nang_dinh_nghia WHERE enabled=1 AND loai_kn=0")).fetchall()
    import re
    for r in rows:
        realm=max(0,min(14,int(r['canh_gioi_yeu_cau'] or 0)))
        raw_power=float(r['thong_so'] or 1)
        power=max(.5,min(5.0,raw_power))
        pct=.008+.0115*power
        target=max(5,int(round(caps[realm]*pct)))
        desc=str(r['mo_ta'] or '')
        desc=re.sub(r'(Nội năng tiêu hao:\s*)[0-9.,]+',lambda m:f'{m.group(1)}{target}',desc)
        desc=re.sub(r'(Nội năng\s+)[0-9][0-9.,]*',lambda m:f'{m.group(1)}{target:,}',desc)
        await db._conn.execute('UPDATE ky_nang_dinh_nghia SET thong_so=?,noinang=?,mo_ta=? WHERE key=?',(power,target,desc,r['key']))


async def init_dungeon_system(db):
    flag=await (await db._conn.execute("SELECT value FROM cau_hinh WHERE key='v39_rebalance_applied' LIMIT 1")).fetchone()
    first_apply=not flag or str(flag['value'])!='1'
    if first_apply:
        await _rebalance_realms(db)
        await _rebalance_default_equipment_options(db)
        await _rebalance_enhancement(db)
        await _normalize_owned_equipment(db)
        await _rebalance_monsters(db)
        await _rebalance_skills(db)
        await _seed_400_buffs(db)
        # Đồng bộ các bonus legacy còn được dùng cho thông báo/lưu tiến trình.
        await db._conn.execute("INSERT OR REPLACE INTO cau_hinh(key,value) VALUES('tieu_canh_gioi_speed_gain','1')")
        await db._conn.execute("INSERT OR REPLACE INTO cau_hinh(key,value) VALUES('dai_canh_gioi_speed_gain','3')")
        await db._conn.execute("INSERT OR REPLACE INTO cau_hinh(key,value) VALUES('dai_canh_gioi_crit_gain','0.01')")
        # Stock generated before the rebalance may contain old prices/options; rebuild once.
        try: await db._conn.execute('DELETE FROM shop_thanh_stock')
        except Exception: pass
        await db._conn.execute("INSERT OR REPLACE INTO cau_hinh(key,value) VALUES('v39_rebalance_applied','1')")
    else:
        # Tự phục hồi catalog buff nếu admin lỡ xóa toàn bộ nhóm V39, nhưng không ghi đè chỉnh sửa thường xuyên.
        r=await (await db._conn.execute("SELECT COUNT(*) c FROM bicanh_buff_dinh_nghia WHERE buff_key LIKE 'v39_buff_%'")).fetchone()
        if not r or int(r['c'] or 0)<400:
            await _seed_400_buffs(db)
    cfg={
      'v39_max_hp':'2000000000','v39_max_atk':'2000000000','v39_max_def':'2000000000','v39_max_noi_nang':'2000000000',
      'bicanh_drop_base_percent':'18','bicanh_drop_per_floor_percent':'2.0','bicanh_drop_cap_percent':'45',
      'bicanh_drop_final_enemy_bonus_percent':'20','bicanh_dungeon_stat_cap_multiplier':'1.60',
      'ngu_hanh_pvp_counter_percent':'10'
    }
    for k,v in cfg.items():
        await db._conn.execute('INSERT OR IGNORE INTO cau_hinh(key,value) VALUES(?,?)',(k,v))
    # Clamp stored current HP/mana; effective combat stats are capped separately at calculation time.
    from src.core import config
    await db._conn.execute('UPDATE nguoi_choi SET hp=MIN(hp,?),noi_nang=MIN(noi_nang,?)',(config.MAX_HP,config.MAX_NOI_NANG))
    await db._conn.commit()


async def dungeon_drop_for_enemy(db,user_id:int,floor:int,enemy_no:int,bonus:dict|None=None):
    bonus=bonus or {}
    base=float(await db.get_cau_hinh_float('bicanh_drop_base_percent',18.0))
    per=float(await db.get_cau_hinh_float('bicanh_drop_per_floor_percent',2.0))
    cap=float(await db.get_cau_hinh_float('bicanh_drop_cap_percent',45.0))
    final_bonus=float(await db.get_cau_hinh_float('bicanh_drop_final_enemy_bonus_percent',20.0)) if int(enemy_no)>=10 else 0.0
    chance=min(cap,base+max(0,int(floor)-1)*per+final_bonus+float(bonus.get('drop_rate_percent',0.0)))/100.0
    if random.random()>=chance:return []
    p=await db.get_player(user_id)
    rr=await db.def_fetchone('SELECT realm_order FROM cultivation_realm WHERE id=?',(int(p['cultivation_realm_id']),))
    realm_order=int(rr['realm_order'] if rr else 1)
    from .city_service import max_grade_for_realm_order
    grade=max(1,min(11,max_grade_for_realm_order(realm_order)+(1 if int(floor)>=7 else 0)))
    # Higher floors bias toward current/high grade, but do not force every drop to be best-in-slot.
    min_grade=max(1,grade-(2 if int(floor)<6 else 1))
    allowed_types=(9,10,13,15,17)
    qs=','.join('?' for _ in allowed_types)
    cand=await (await db._conn.execute(f'''SELECT * FROM vat_pham_dinh_nghia WHERE type IN ({qs}) AND admin_only=0 AND hidden=0
      AND pham_cap_id BETWEEN ? AND ? ORDER BY id_vp''',tuple(allowed_types)+(min_grade,grade))).fetchall()
    # Blueprints Hư Vương+ remain excluded from all monster drops by prior design.
    cand=[x for x in cand if not (int(x['type'])==17 and int(x['pham_cap_id'] or 1)>=9)]
    if not cand:return []
    # V61: Bí Cảnh/quái không được rơi trang bị type 1-6. Nguyên liệu phổ biến, sách kỹ năng hiếm.
    weighted=[]
    for x in cand:
        t=int(x['type'])
        w=7 if t in (9,13) else (5 if t==10 else (3 if t==17 else 1))
        weighted.extend([x]*w)
    pick=random.choice(weighted)
    stack=bool(int(pick['cho_phep_stack'] or 0))
    qty=1
    if stack and int(pick['type']) in (9,13):qty=1+int(floor>=5)+int(floor>=9)
    elif stack and int(pick['type'])==10:qty=1+int(floor>=8)
    await db.them_vat_pham(user_id,int(pick['id_vp']),qty)
    return [{'id':int(pick['id_vp']),'ten':pick['ten'],'so_luong':qty,'pham_cap_id':int(pick['pham_cap_id'] or 1)}]
