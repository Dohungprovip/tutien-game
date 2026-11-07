from .event_service import cultivation_exp_multiplier
from .dong_phu_service import get_dong_phu_bonuses
from .pill_service import get_active_pill_bonuses
from src.features.the_chat.service import get_the_chat_bonuses
from src.core.tribulation_backlash import backlash_active, backlash_status, BACKLASH_EXP_MULTIPLIER
import asyncio, random, time
from collections import defaultdict

_locks = defaultdict(asyncio.Lock)

async def _one(db, sql, args=()):
    c=await db._conn.execute(sql,args); return await c.fetchone()
async def _all(db, sql, args=()):
    c=await db._conn.execute(sql,args); return await c.fetchall()

def _pct(v): return max(0.0,min(1.0,float(v)))

async def _demon_exp_penalty(db,user_id,r):
    """Phạt EXP khi Nhập Ma, giảm theo kỹ năng Ma Tâm của Ma Đạo."""
    from src.features.thien_phu.service import get_thien_phu_skills
    from src.features.thien_phu.skills import DEMON_RELIEF
    pen=float(r['demon_exp_penalty'])
    return pen*(1.0-DEMON_RELIEF*(await get_thien_phu_skills(db,int(user_id))).get('ma_tam',0.0))

async def _dao_lu_online(db,user_id):
    now=int(time.time())
    row=await (await db._conn.execute("""SELECT n.last_online FROM quan_he_nguoi_choi q JOIN nguoi_choi n
      ON n.user_id=CASE WHEN q.user_id_1=? THEN q.user_id_2 ELSE q.user_id_1 END
      WHERE q.loai_quan_he=1 AND (q.user_id_1=? OR q.user_id_2=?) LIMIT 1""",(user_id,user_id,user_id))).fetchone()
    return bool(row and int(row['last_online'] or 0)>=now-120)

async def realm(db, realm_id): return await _one(db,'SELECT * FROM cultivation_realm WHERE id=?',(realm_id,))
async def stage(db, realm_id, st): return await _one(db,'SELECT * FROM cultivation_stage WHERE realm_id=? AND stage=?',(realm_id,st))


async def init_retreat_history(db):
    await db._conn.executescript("""
    CREATE TABLE IF NOT EXISTS lich_su_be_quan(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id INTEGER NOT NULL,
      bat_dau_luc INTEGER NOT NULL,
      ket_thuc_du_kien INTEGER NOT NULL,
      xuat_quan_luc INTEGER NOT NULL,
      thoi_luong_phut INTEGER NOT NULL,
      xuat_quan_som INTEGER NOT NULL DEFAULT 0,
      exp_nhan INTEGER NOT NULL DEFAULT 0,
      exp_bi_tru INTEGER NOT NULL DEFAULT 0,
      so_tieu_canh_tang INTEGER NOT NULL DEFAULT 0,
      so_dai_canh_tang INTEGER NOT NULL DEFAULT 0,
      so_lan_dot_pha_that_bai INTEGER NOT NULL DEFAULT 0,
      mo_ta TEXT NOT NULL DEFAULT '',
      created_at INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_lich_su_be_quan_user ON lich_su_be_quan(user_id,created_at DESC);
    """)
    await db._conn.commit()

async def retreat_history(db,user_id,limit=80):
    rows=await (await db._conn.execute('SELECT * FROM lich_su_be_quan WHERE user_id=? ORDER BY id DESC LIMIT ?',(user_id,limit))).fetchall()
    return [dict(x) for x in rows]

async def cultivation_payload(db,user_id):
    p=await db.get_player(user_id); r=await realm(db,p['cultivation_realm_id']); s=await stage(db,r['id'],p['cultivation_stage'])
    home=await get_dong_phu_bonuses(db,user_id)
    cd_red=max(0.0,min(80.0,float(home.get('cultivation_cd_reduction_percent',0) or 0)))
    base_cd=max(1,int(r['cultivation_cooldown']))
    effective_cd=max(1,int(round(base_cd*(1.0-cd_red/100.0))))
    now=int(time.time()); cd=max(0,effective_cd-(now-int(p['last_cultivation_time'] or 0)))
    exp=int(p['cultivation_exp']); need=int(s['required_exp']); final=int(p['cultivation_stage'])>=int(r['max_stage'])
    ready=exp>=need
    action='max' if r['realm_order']>=15 and final and ready else ('cultivate' if not ready else ('breakthrough' if final else 'stage_up'))
    breakthrough_location_ok=True
    breakthrough_block_reason=''
    if final and ready and int(r['realm_order'])<15:
        breakthrough_location_ok,breakthrough_block_reason,_=await db.kiem_tra_vi_tri_dot_pha(user_id,int(r['realm_order'])+1)

    lc_detail=await db.chi_tiet_he_so_tu_luyen_linh_can(user_id)
    lc_factor=max(0.0,float(lc_detail.get('he_so_hieu_luc',100) or 100)/100.0)
    equip_bonus_map=await db.tinh_bonus_trang_bi(user_id); equip_pct=max(0.0,float(equip_bonus_map.get('tuvi',0) or 0))
    server_row=await (await db._conn.execute('SELECT exp_percent FROM server_admin_config WHERE id=1')).fetchone()
    server_factor=max(0.0,float(server_row['exp_percent'] if server_row else 100)/100.0)
    demon_factor=max(0.0,1.0-await _demon_exp_penalty(db,user_id,r)) if p['is_demonized'] else 1.0
    vip_until=int(p['vip_until'] or 0) if 'vip_until' in p.keys() else 0
    vip_active=int(p['isvip'] or 0)==1 and (vip_until<=0 or vip_until>now)
    vip_pct=30.0 if vip_active else 0.0
    dao_pct=10.0 if await _dao_lu_online(db,user_id) else 0.0
    event_mult=float(await cultivation_exp_multiplier(db)); event_pct=(event_mult-1.0)*100.0
    from .sect_service import formation_bonus
    sect_pct=max(0.0,float(await formation_bonus(db,user_id)))
    pill_map=await get_active_pill_bonuses(db,user_id,commit_cleanup=False); pill_pct=max(0.0,float(pill_map.get('cultivation_exp_percent',0) or 0))
    body_map=await get_the_chat_bonuses(db,user_id); body_pct=float(body_map.get('cultivation_exp_percent',0) or 0); body_factor=max(0.05,1.0+body_pct/100.0)
    pre_factor=lc_factor*(1.0+equip_pct/100.0)*server_factor*demon_factor*body_factor
    positive_factor=max(0.0,pre_factor*(1.0+(vip_pct+dao_pct+sect_pct+pill_pct)/100.0))
    if event_mult < 1.0:
        total_factor=max(0.0,positive_factor*event_mult)
    else:
        total_factor=max(0.0,pre_factor*(1.0+(vip_pct+dao_pct+event_pct+sect_pct+pill_pct)/100.0))
    backlash = backlash_status(p, now)
    if backlash['active']:
        total_factor *= BACKLASH_EXP_MULTIPLIER
    cultivation_bonus={'total_percent':(total_factor-1.0)*100.0,'multiplier':total_factor,'linh_can_percent':(lc_factor-1.0)*100.0,'linh_can_he_so':int(lc_detail.get('he_so_hieu_luc',100) or 100),'linh_can_best':lc_detail.get('linh_can_tot_nhat'),'equipment_percent':equip_pct,'server_percent':(server_factor-1.0)*100.0,'demon_percent':(demon_factor-1.0)*100.0,'vip_percent':vip_pct,'dao_lu_percent':dao_pct,'event_percent':event_pct,'tong_mon_percent':sect_pct,'pill_percent':pill_pct,'the_chat_percent':body_pct,'thien_loi_phan_phe_percent':-20.0 if backlash['active'] else 0.0}
    retreat=None
    if p['is_retreating']:
        retreat={'active':True,'start':p['retreat_start_time'],'end':p['retreat_end_time'],'remaining':max(0,int(p['retreat_end_time'])-now),'elapsed':max(0,now-int(p['retreat_start_time'])),'duration':max(1,int(p['retreat_end_time'])-int(p['retreat_start_time']))}
    return {'realm_id':r['id'],'realm_order':r['realm_order'],'realm_name':r['name'],'stage':p['cultivation_stage'],'max_stage':r['max_stage'],
            'display_name':r['name'] if r['max_stage']==1 else f"{r['name']} Tầng {p['cultivation_stage']}", 'exp':exp,'required_exp':need,
            'fate':p['cultivation_fate'],'fate_max':100,'cooldown':cd,'action':action,'can_breakthrough':bool(final and ready and p['cultivation_fate']>=100 and r['realm_order']<15 and breakthrough_location_ok),
            'breakthrough_location_ok':bool(breakthrough_location_ok),'breakthrough_block_reason':breakthrough_block_reason,
            'is_demonized':bool(p['is_demonized']),'tribulation_bonus':float(p['tribulation_bonus']),'stat_bonus':float(p['cultivation_stat_bonus'] or 0),'retreat':retreat,
            'dong_phu_cooldown_reduction_percent':cd_red,'effective_cultivation_cooldown':effective_cd,
            'dong_phu_retreat_exp_bonus_percent':float(home.get('retreat_exp_bonus_percent',0) or 0),'cultivation_exp_bonus':cultivation_bonus,
            'thien_loi_phan_phe':backlash}

async def cultivate(db,user_id):
    async with _locks[user_id]:
        p=await db.get_player(user_id)
        if p['is_retreating']: return {'ok':False,'message':'Đang Bế Quan, không thể tu luyện chủ động.'}
        r=await realm(db,p['cultivation_realm_id']); s=await stage(db,r['id'],p['cultivation_stage']); now=int(time.time())
        home=await get_dong_phu_bonuses(db,user_id)
        cd_red=max(0.0,min(80.0,float(home.get('cultivation_cd_reduction_percent',0) or 0)))
        effective_cd=max(1,int(round(max(1,int(r['cultivation_cooldown']))*(1.0-cd_red/100.0))))
        left=effective_cd-(now-int(p['last_cultivation_time'] or 0))
        if left>0:return {'ok':False,'message':f'Cần chờ {left} giây.'}
        if p['cultivation_exp']>=s['required_exp']:return {'ok':False,'message':'EXP đã đầy. Hãy thăng tầng hoặc chuẩn bị đột phá.'}

        # EXP nền không gộp VIP/Đạo Lữ/Sự Kiện vào trước. Mỗi nguồn bonus được tính riêng
        # để cultivation_exp tăng đúng và giao diện có thể hiển thị chính xác từng phần.
        base_gain=random.randint(int(s['exp_min']),int(s['exp_max']))
        base_gain=await db.ap_dung_exp_linh_can(user_id,base_gain)
        base_gain=await db.ap_dung_bonus_tuvi_trang_bi(user_id,base_gain)
        base_gain=int(base_gain*(1-await _demon_exp_penalty(db,user_id,r) if p['is_demonized'] else 1))
        base_gain=max(1,int(await db.ap_dung_exp_toan_server(max(1,base_gain))))
        body_map=await get_the_chat_bonuses(db,user_id)
        body_percent=float(body_map.get('cultivation_exp_percent',0) or 0)
        base_before_body=int(base_gain)
        base_gain=max(1,int(round(base_before_body*max(0.05,1.0+body_percent/100.0))))
        body_bonus_exp=int(base_gain-base_before_body)

        vip_until=int(p['vip_until'] or 0) if 'vip_until' in p.keys() else 0
        vip_active=int(p['isvip'] or 0)==1 and (vip_until<=0 or vip_until>now)
        if int(p['isvip'] or 0)==1 and not vip_active:
            await db._conn.execute('UPDATE nguoi_choi SET isvip=0,vip_until=0 WHERE user_id=?',(user_id,))
        vip_percent=30.0 if vip_active else 0.0
        vip_bonus=max(0,int(base_gain*vip_percent/100.0))

        event_mult=float(await cultivation_exp_multiplier(db))
        event_percent=(event_mult-1.0)*100.0
        event_bonus=0

        dao_lu=await _dao_lu_online(db,user_id)
        dao_lu_bonus=max(0,int(base_gain*0.10)) if dao_lu else 0

        from .sect_service import formation_bonus
        tm_bonus=max(0.0,float(await formation_bonus(db,user_id)))
        tm_bonus_exp=max(0,int(base_gain*tm_bonus/100.0))

        pill_bonus_map=await get_active_pill_bonuses(db,user_id,commit_cleanup=True)
        pill_percent=max(0.0,float(pill_bonus_map.get('cultivation_exp_percent',0) or 0))
        pill_bonus_exp=max(0,int(base_gain*pill_percent/100.0))

        subtotal=max(1,int(base_gain)+int(vip_bonus)+int(dao_lu_bonus)+int(tm_bonus_exp)+int(pill_bonus_exp))
        if event_mult < 1.0:
            total_gain=max(1,int(subtotal*event_mult))
            event_bonus=total_gain-subtotal
        else:
            event_bonus=max(0,int(base_gain*event_percent/100.0))
            total_gain=max(1,subtotal+event_bonus)
        backlash_active_now = backlash_active(p, now)
        backlash_loss = 0
        if backlash_active_now:
            before_backlash = total_gain
            total_gain = max(1, int(total_gain * BACKLASH_EXP_MULTIPLIER))
            backlash_loss = max(0, before_backlash - total_gain)
        old_exp=int(p['cultivation_exp']); required=int(s['required_exp'])
        new=min(required,old_exp+total_gain); actual_total=max(0,new-old_exp)

        # Phân bổ thông báo. Sự kiện có thể là buff (+) hoặc Thiên Kiếp debuff (-).
        remain=actual_total
        actual_base=min(int(base_gain),remain); remain-=actual_base
        actual_vip=min(int(vip_bonus),remain); remain-=actual_vip
        actual_dao=min(int(dao_lu_bonus),remain); remain-=actual_dao
        actual_event=int(event_bonus)
        actual_tm=min(int(tm_bonus_exp),max(0,remain)); remain-=actual_tm
        actual_pill=min(int(pill_bonus_exp),max(0,remain))

        await db._conn.execute('UPDATE nguoi_choi SET cultivation_exp=?,last_cultivation_time=?,last_tuluyen=? WHERE user_id=?',(new,now,now,user_id))
        await db._conn.commit()

        msg=f'Nhận {actual_base:,} EXP tu luyện.'
        bonus_parts=[]
        if vip_active and actual_vip>0: bonus_parts.append(f'nhận thêm {actual_vip:,} từ 30% VIP')
        if dao_lu and actual_dao>0: bonus_parts.append(f'nhận thêm {actual_dao:,} từ 10% Đạo Lữ')
        if actual_event>0 and event_percent>0: bonus_parts.append(f'nhận thêm {actual_event:,} từ {event_percent:g}% Sự Kiện')
        if actual_event<0 and event_percent<0: bonus_parts.append(f'bị giảm {abs(actual_event):,} do Thiên Kiếp ({abs(event_percent):g}%)')
        if actual_tm>0 and tm_bonus>0: bonus_parts.append(f'nhận thêm {actual_tm:,} từ {tm_bonus:g}% Trận Pháp Tông Môn')
        if body_bonus_exp>0: bonus_parts.append(f'Thể Chất +{body_percent:g}% EXP')
        elif body_bonus_exp<0: bonus_parts.append(f'Thể Chất {body_percent:g}% EXP')
        if actual_pill>0 and pill_percent>0: bonus_parts.append(f'nhận thêm {actual_pill:,} từ {pill_percent:g}% Linh Đan')
        if backlash_active_now and backlash_loss>0: bonus_parts.append(f'bị Thiên Lôi Phản Phệ giảm {backlash_loss:,} EXP (-20%)')
        if bonus_parts: msg+=' ' + ', '.join(bonus_parts) + '.'
        return {
            'ok':True,'title':'Tu luyện thành công','message':msg,'exp_gain':actual_total,
            'base_exp_gain':actual_base,'vip_bonus_exp':actual_vip,'vip_bonus_percent':30 if vip_active else 0,
            'dao_lu_bonus_exp':actual_dao,'dao_lu_bonus_percent':10 if dao_lu else 0,
            'event_bonus_exp':actual_event,'event_bonus_percent':event_percent,
            'tong_mon_bonus_exp':actual_tm,'tong_mon_bonus_percent':tm_bonus,
            'pill_bonus_exp':actual_pill,'pill_bonus_percent':pill_percent,
            'the_chat_bonus_exp':body_bonus_exp,'the_chat_bonus_percent':body_percent
        }

async def _fate_reward(db,r,user_id=None):
    luck=(await db.get_may_man_hieu_luc(user_id)) if user_id is not None else 0
    chance=min(1.0,_pct(r['fate_trigger_rate'])+luck*0.00001)
    if random.random()>=chance:return 0
    rows=await _all(db,'SELECT * FROM cultivation_fate_reward WHERE active=1 ORDER BY id'); total=sum(float(x['weight']) for x in rows)
    if total<=0:return 0
    pick=random.random()*total; acc=0
    for x in rows:
        acc+=float(x['weight'])
        if pick<=acc:return random.randint(int(x['min_value']),int(x['max_value']))
    return 0

async def stage_up(db,user_id):
    async with _locks[user_id]:
        p=await db.get_player(user_id)
        if p['is_retreating']:return {'ok':False,'message':'Đang Bế Quan.'}
        r=await realm(db,p['cultivation_realm_id']); s=await stage(db,r['id'],p['cultivation_stage'])
        if p['cultivation_stage']>=r['max_stage']:return {'ok':False,'message':'Đây là tầng cuối, cần Đột Phá hoặc Độ Kiếp.'}
        if p['cultivation_exp']<s['required_exp']:return {'ok':False,'message':'EXP chưa đủ để thăng tầng.'}
        fate=await _fate_reward(db,r,user_id); nf=min(100,int(p['cultivation_fate'])+fate)
        stat_gain=float(r['tieu_canh_gioi_stat_bonus'])
        hp_gain=float(r['tieu_hp_bonus']); atk_gain=float(r['tieu_atk_bonus']); def_gain=float(r['tieu_def_bonus'])
        speed_gain=int(await db.get_cau_hinh_float('tieu_canh_gioi_speed_gain',1))
        await db._conn.execute('UPDATE nguoi_choi SET cultivation_stage=cultivation_stage+1,cultivation_exp=0,cultivation_fate=?,cultivation_stat_bonus=cultivation_stat_bonus+?,cultivation_speed_bonus=cultivation_speed_bonus+? WHERE user_id=?',(nf,stat_gain,speed_gain,user_id)); await db._conn.commit()
        await db.hoi_day_hp_noi_nang_sau_tang_chi_so(user_id)
        from src.features.skill_system.service import grant_enlightenment_points
        ep=await grant_enlightenment_points(db,user_id,1,'thang_tang')
        from src.features.thien_phu.service import sync_peak
        tp_gain=await sync_peak(db,user_id)
        return {'ok':True,'title':'Thăng tầng thành công','message':f"Đã lên {r['name']} Tầng {p['cultivation_stage']+1}. HP +{hp_gain:,.0f}, Nội năng +{float(r['tieu_noi_nang_bonus']):,.0f}, ATK +{atk_gain:,.0f}, DEF +{def_gain:,.0f}, SPD +{speed_gain}. HP và Nội năng đã hồi đầy. Điểm Lĩnh Ngộ +1."+(f' Điểm Thiên Phú +{tp_gain}.' if tp_gain else '')+(f' Cơ Duyên +{fate}.' if fate else ' Không nhận Cơ Duyên.'),'thien_phu_gain':tp_gain,'fate_gain':fate,'stat_gain':stat_gain,'diem_linh_ngo_gain':1,'diem_linh_ngo':ep.get('total',0)}

async def advance_realm(db,user_id,tribulation=False,override_rate:float|None=None,force_success:bool=False):
    async with _locks[user_id]:
        p=await db.get_player(user_id); r=await realm(db,p['cultivation_realm_id']); s=await stage(db,r['id'],p['cultivation_stage'])
        if p['is_retreating']:return {'ok':False,'message':'Đang Bế Quan.'}
        if p['cultivation_stage']<r['max_stage'] or p['cultivation_exp']<s['required_exp']:return {'ok':False,'message':'Chưa đạt tầng cuối hoặc chưa đủ EXP.'}
        if p['cultivation_fate']<100:return {'ok':False,'message':f"Cần đủ 100 Cơ Duyên. Hiện có {p['cultivation_fate']}/100."}
        nr=await _one(db,'SELECT * FROM cultivation_realm WHERE realm_order=?',(int(r['realm_order'])+1,))
        if not nr:return {'ok':False,'message':'Đã đạt cảnh giới cao nhất.'}
        location_ok,location_message,_=await db.kiem_tra_vi_tri_dot_pha(user_id,int(nr['realm_order']))
        if not location_ok:
            return {'ok':False,'message':location_message,'needs_move':True}
        rate=float(r['tribulation_rate'] if tribulation else r['breakthrough_rate'])
        luck=await db.get_may_man_hieu_luc(user_id)
        raw_pill_break=max(0.0,float(p['dot_pha_bonus'] or 0))
        pill_target=max(0,int(p['dot_pha_bonus_muc_tieu'] or 0)) if 'dot_pha_bonus_muc_tieu' in p.keys() else 0
        # Đan phá cảnh không tác động tới Độ Kiếp. Đan theo cảnh giới chỉ kích hoạt
        # khi cảnh giới đích khớp đúng lần Đột Phá hiện tại.
        pill_break=0.0
        if not tribulation and raw_pill_break>0 and (pill_target==0 or pill_target==int(nr['realm_order'])):
            pill_break=raw_pill_break
        effective_rate=min(1.0,_pct(override_rate)) if override_rate is not None else min(1.0,_pct(rate)+pill_break+luck*0.00001)
        success=True if force_success else (random.random()<effective_rate)
        # Chỉ tiêu hao khi bonus thực sự được áp vào Đột Phá. Gọi Độ Kiếp sẽ
        # không được cộng và cũng không làm mất hiệu lực đang chờ.
        if pill_break>0:
            await db.reset_dot_pha_bonus(user_id,commit=False)
            await db._conn.execute("DELETE FROM linh_dan_buff_nguoi_choi WHERE user_id=? AND effect_key='breakthrough_bonus_percent'",(int(user_id),))
            await db._conn.commit()
        if success:
            # Nếu Độ Kiếp thành công và vượt luôn cảnh giới đích của viên đan đang chờ,
            # xóa buff cũ để không để lại hiệu lực vô dụng. Bonus này vẫn KHÔNG tham gia tỷ lệ Độ Kiếp.
            if tribulation and raw_pill_break>0 and pill_target>0 and pill_target==int(nr['realm_order']):
                await db.reset_dot_pha_bonus(user_id,commit=False)
                await db._conn.execute("DELETE FROM linh_dan_buff_nguoi_choi WHERE user_id=? AND effect_key='breakthrough_bonus_percent'",(int(user_id),))
                await db._conn.commit()
            bonus=float(p['tribulation_bonus'])+(float(r['tribulation_stat_bonus']) if tribulation else 0)
            realm_stat_gain=float(r['dai_canh_gioi_stat_bonus'])
            realm_hp_gain=float(r['dai_hp_bonus']); realm_atk_gain=float(r['dai_atk_bonus']); realm_def_gain=float(r['dai_def_bonus'])
            clear_demon=bool(p['is_demonized'] and int(nr['id'])>=int(p['demonized_original_realm'] or 999999))
            speed_gain=int(await db.get_cau_hinh_float('dai_canh_gioi_speed_gain',10)); crit_gain=float(await db.get_cau_hinh_float('dai_canh_gioi_crit_gain',0.02))
            await db._conn.execute("""UPDATE nguoi_choi SET cultivation_realm_id=?,cultivation_stage=1,cultivation_exp=0,cultivation_fate=0,tribulation_bonus=?,cultivation_stat_bonus=cultivation_stat_bonus+?,cultivation_speed_bonus=cultivation_speed_bonus+?,cultivation_crit_rate_bonus=cultivation_crit_rate_bonus+?,is_demonized=?,demonized_original_realm=CASE WHEN ? THEN NULL ELSE demonized_original_realm END WHERE user_id=?""",(nr['id'],bonus,realm_stat_gain,speed_gain,crit_gain,0 if clear_demon else p['is_demonized'],1 if clear_demon else 0,user_id)); await db._conn.commit()
            await db.hoi_day_hp_noi_nang_sau_tang_chi_so(user_id)
            extra=f" HP +{realm_hp_gain:,.0f}, Nội năng +{float(r['dai_noi_nang_bonus']):,.0f}, ATK +{realm_atk_gain:,.0f}, DEF +{realm_def_gain:,.0f}, SPD +{speed_gain}, Tỷ lệ bạo kích +{crit_gain*100:.0f}%. HP và Nội năng đã hồi đầy."
            if tribulation: extra+=f" Độ Kiếp cộng thêm +{r['tribulation_stat_bonus']*100:.0f}% toàn bộ chỉ số."
            from src.features.skill_system.service import grant_enlightenment_points
            point_gain=5 if tribulation else 3
            ep=await grant_enlightenment_points(db,user_id,point_gain,'do_kiep' if tribulation else 'dot_pha')
            extra+=f" Điểm Lĩnh Ngộ +{point_gain}."
            from src.features.thien_phu.service import sync_peak
            tp_gain=await sync_peak(db,user_id)
            if tp_gain: extra+=f" Điểm Thiên Phú +{tp_gain}."
            return {'ok':True,'title':'Độ Kiếp thành công!' if tribulation else 'Đột Phá thành công!','message':f"Tiến vào {nr['name']} Tầng 1."+extra,'rate':effective_rate*100,'base_rate':rate*100,'luck_bonus_percent':luck*0.001,'pill_breakthrough_bonus_percent':pill_break*100,'stat_gain':realm_stat_gain,'diem_linh_ngo_gain':point_gain,'diem_linh_ngo':ep.get('total',0)}
        remain=max(0,round(int(p['cultivation_exp'])*(1-float(r['failure_exp_loss_percent'])))); fate=max(0,int(p['cultivation_fate'])-int(r['failure_fate_loss']))
        demon_chance=max(0.0,_pct(r['demonization_rate'])-luck*0.00001); demon=random.random()<demon_chance and int(r['realm_order'])>1
        if demon:
            prev=await _one(db,'SELECT * FROM cultivation_realm WHERE realm_order=?',(int(r['realm_order'])-1,))
            stat_bonus,spd_bonus,crit_bonus=await _bonuses_for_position(db,int(prev['id']),1)
            await db._conn.execute('''UPDATE nguoi_choi SET cultivation_realm_id=?,cultivation_stage=1,cultivation_exp=0,cultivation_fate=?,is_demonized=1,demonized_original_realm=?,cultivation_stat_bonus=?,cultivation_speed_bonus=?,cultivation_crit_rate_bonus=? WHERE user_id=?''',(prev['id'],fate,r['id'],stat_bonus,spd_bonus,crit_bonus,user_id)); await db._conn.commit()
            return {'ok':False,'title':'Nhập Ma!','message':f"Thất bại và rơi xuống {prev['name']} Tầng 1. EXP nhận -{r['demon_exp_penalty']*100:.0f}%, ATK/HP/DEF bị giảm theo cấu hình.",'rate':effective_rate*100,'base_rate':rate*100,'luck_bonus_percent':luck*0.001,'pill_breakthrough_bonus_percent':pill_break*100}
        await db._conn.execute('UPDATE nguoi_choi SET cultivation_exp=?,cultivation_fate=? WHERE user_id=?',(remain,fate,user_id)); await db._conn.commit()
        return {'ok':False,'title':'Độ Kiếp thất bại' if tribulation else 'Đột Phá thất bại','message':f"Mất {r['failure_exp_loss_percent']*100:.0f}% EXP.",'rate':effective_rate*100,'base_rate':rate*100,'luck_bonus_percent':luck*0.001,'pill_breakthrough_bonus_percent':pill_break*100}

async def _global_progress_points(db, p):
    total=0
    rr=await _all(db,'SELECT id,realm_order,max_stage FROM cultivation_realm ORDER BY realm_order')
    current_order=next((int(x['realm_order']) for x in rr if int(x['id'])==int(p['cultivation_realm_id'])),1)
    for r in rr:
        if int(r['realm_order'])>current_order: break
        stages=await _all(db,'SELECT stage,required_exp FROM cultivation_stage WHERE realm_id=? ORDER BY stage',(r['id'],))
        if int(r['realm_order'])<current_order:
            total+=sum(int(x['required_exp']) for x in stages)
        else:
            for x in stages:
                if int(x['stage'])<int(p['cultivation_stage']): total+=int(x['required_exp'])
            total+=int(p['cultivation_exp'])
    return max(0,total)

async def _bonuses_for_position(db, realm_id, stage_no):
    current = await realm(db, realm_id)
    current_order = int(current['realm_order'])
    stage_no = max(1, int(stage_no))
    stat_bonus = 0.0
    minor_count = 0
    major_count = max(0, current_order - 1)
    realms = await _all(db, 'SELECT * FROM cultivation_realm ORDER BY realm_order')
    for r in realms:
        ro = int(r['realm_order'])
        if ro > current_order:
            break
        if ro < current_order:
            ups = max(0, int(r['max_stage']) - 1)
            minor_count += ups
            stat_bonus += ups * float(r['tieu_canh_gioi_stat_bonus'])
            stat_bonus += float(r['dai_canh_gioi_stat_bonus'])
        else:
            ups = max(0, min(stage_no, int(r['max_stage'])) - 1)
            minor_count += ups
            stat_bonus += ups * float(r['tieu_canh_gioi_stat_bonus'])
    minor_spd = int(await db.get_cau_hinh_float('tieu_canh_gioi_speed_gain',1))
    major_spd = int(await db.get_cau_hinh_float('dai_canh_gioi_speed_gain',10))
    major_crit = float(await db.get_cau_hinh_float('dai_canh_gioi_crit_gain',0.02))
    return stat_bonus, minor_count * minor_spd + major_count * major_spd, major_count * major_crit

async def _set_global_progress(db,user_id,target):
    target=max(0,int(target)); rows=await _all(db,'SELECT * FROM cultivation_realm ORDER BY realm_order')
    rid=1; st=1; exp=0
    for r in rows:
        stages=await _all(db,'SELECT * FROM cultivation_stage WHERE realm_id=? ORDER BY stage',(r['id'],))
        for ss in stages:
            req=int(ss['required_exp'])
            rid=int(r['id']); st=int(ss['stage'])
            if target<req:
                exp=target
                stat_bonus,spd_bonus,crit_bonus=await _bonuses_for_position(db,rid,st)
                await db._conn.execute('UPDATE nguoi_choi SET cultivation_realm_id=?,cultivation_stage=?,cultivation_exp=?,cultivation_stat_bonus=?,cultivation_speed_bonus=?,cultivation_crit_rate_bonus=? WHERE user_id=?',(rid,st,exp,stat_bonus,spd_bonus,crit_bonus,user_id))
                return rid,st,exp
            target-=req
    last=rows[-1]; lastst=int(last['max_stage']); ss=await stage(db,last['id'],lastst); exp=int(ss['required_exp'])
    stat_bonus,spd_bonus,crit_bonus=await _bonuses_for_position(db,int(last['id']),lastst)
    await db._conn.execute('UPDATE nguoi_choi SET cultivation_realm_id=?,cultivation_stage=?,cultivation_exp=?,cultivation_stat_bonus=?,cultivation_speed_bonus=?,cultivation_crit_rate_bonus=? WHERE user_id=?',(int(last['id']),lastst,exp,stat_bonus,spd_bonus,crit_bonus,user_id))
    return int(last['id']),lastst,exp

async def start_retreat(db,user_id,minutes):
    async with _locks[user_id]:
        p=await db.get_player(user_id)
        if p['is_retreating']:return {'ok':False,'message':'Bạn đang Bế Quan.'}
        if await db.get_chien_dau_state(user_id):return {'ok':False,'message':'Đang chiến đấu, không thể Bế Quan.'}
        bc=await (await db._conn.execute('SELECT tang FROM bicanh_state WHERE user_id=?',(user_id,))).fetchone()
        if bc and int(bc['tang'] or 0)>0:return {'ok':False,'message':'Đang trong Bí Cảnh, không thể Bế Quan.'}
        # Không cho né Tâm Ma/Thiên Kiếp bằng cách vào Bế Quan giữa thử thách.
        try:
            tm=await (await db._conn.execute("SELECT 1 FROM tam_ma_thu_thach WHERE user_id=? AND trang_thai='pending' LIMIT 1",(user_id,))).fetchone()
            tk=await (await db._conn.execute("SELECT 1 FROM thien_kiep_thu_thach WHERE user_id=? AND trang_thai='pending' LIMIT 1",(user_id,))).fetchone()
            if tm:return {'ok':False,'message':'Tâm Ma đang quấy nhiễu, hãy giải quyết trước khi Bế Quan.'}
            if tk:return {'ok':False,'message':'Thiên Kiếp đang chờ, không thể Bế Quan để né thử thách.'}
        except Exception:
            pass
        minm=int(await db.get_cau_hinh_float('retreat_min_minutes',240)); maxm=int(await db.get_cau_hinh_float('retreat_max_minutes_v11',480))
        minutes=int(minutes)
        if minutes<minm or minutes>maxm:return {'ok':False,'message':f'Bế Quan chỉ cho phép từ {minm//60} đến {maxm//60} giờ.'}
        now=int(time.time()); end=now+minutes*60
        await db._conn.execute('UPDATE nguoi_choi SET is_retreating=1,retreat_start_time=?,retreat_end_time=?,retreat_realm_id=cultivation_realm_id,retreat_stage=cultivation_stage,retreat_claimed_until=? WHERE user_id=?',(now,end,now,user_id)); await db._conn.commit()
        return {'ok':True,'message':f'Bắt đầu Bế Quan {minutes/60:g} giờ. Trong thời gian này không thể thao tác chức năng khác.'}

async def _simulate_retreat(db,user_id,p,turns):
    rid=int(p['cultivation_realm_id']); st=int(p['cultivation_stage']); exp=int(p['cultivation_exp']); fate=int(p['cultivation_fate'])
    stat_bonus=float(p['cultivation_stat_bonus'] or 0); spd_bonus=int(p['cultivation_speed_bonus'] or 0); crit_bonus=float(p['cultivation_crit_rate_bonus'] or 0)
    trib=float(p['tribulation_bonus'] or 0); demon=int(p['is_demonized'] or 0); demon_orig=p['demonized_original_realm']
    home=await get_dong_phu_bonuses(db,user_id)
    home_pct=max(0.0,min(200.0,float(home.get('retreat_exp_bonus_percent',0) or 0)))
    body_map=await get_the_chat_bonuses(db,user_id); body_pct=float(body_map.get('cultivation_exp_percent',0) or 0); body_factor=max(0.05,1.0+body_pct/100.0)
    gained=0; home_bonus_gained=0; stageups=0; realmups=0; fails=0
    now=int(time.time()); vip_until=int(p['vip_until'] or 0) if 'vip_until' in p.keys() else 0
    vip_active=int(p['isvip'] or 0)==1 and (vip_until<=0 or vip_until>now)
    retreat_start = int(p['retreat_start_time'] or now) if 'retreat_start_time' in p.keys() else now
    current_interval = max(1, int((await realm(db, rid))['retreat_interval'] or 1))
    for turn_index in range(int(turns)):
        r=await realm(db,rid); ss=await stage(db,rid,st); req=int(ss['required_exp'])
        if exp<req:
            g=random.randint(int(ss['exp_min']),int(ss['exp_max']))
            g=await db.ap_dung_exp_linh_can(user_id,g)
            g=await db.ap_dung_bonus_tuvi_trang_bi(user_id,g)
            g=int(g*(1-await _demon_exp_penalty(db,user_id,r) if demon else 1))
            g=max(1,int(g*(1.30 if vip_active else 1.0)))
            g=max(1,int(await db.ap_dung_exp_toan_server(g)))
            g=max(1,int(g*await cultivation_exp_multiplier(db)))
            g=max(1,int(round(g*body_factor)))
            turn_time = retreat_start + (turn_index + 1) * current_interval
            if backlash_active(p, turn_time):
                g=max(1,int(g*BACKLASH_EXP_MULTIPLIER))
            base_effective=max(1,g)
            boosted=max(1,int(base_effective*(1.0+home_pct/100.0))) if home_pct>0 else base_effective
            base_real=min(req,exp+base_effective)-exp
            ne=min(req,exp+boosted)
            real=ne-exp
            home_bonus_gained+=max(0,real-base_real)
            gained+=real; exp=ne
        if exp<req: continue
        if st<int(r['max_stage']):
            fate=min(100,fate+await _fate_reward(db,r)); st+=1; exp=0; stageups+=1
            stat_bonus+=float(r['tieu_canh_gioi_stat_bonus']); spd_bonus+=int(await db.get_cau_hinh_float('tieu_canh_gioi_speed_gain',1)); continue
        # V72.1: Bế Quan chỉ tự tu luyện và thăng TIỂU cảnh giới.
        # Tại tầng cuối, dừng ở EXP đầy để người chơi tự xử lý Đạo Tâm/Tâm Ma/Thiên Kiếp.
        # Như vậy Bế Quan không còn bypass hệ Phá Cảnh mới.
        break
    await db._conn.execute('UPDATE nguoi_choi SET cultivation_realm_id=?,cultivation_stage=?,cultivation_exp=?,cultivation_fate=?,cultivation_stat_bonus=?,cultivation_speed_bonus=?,cultivation_crit_rate_bonus=?,tribulation_bonus=?,is_demonized=?,demonized_original_realm=? WHERE user_id=?',(rid,st,exp,fate,stat_bonus,spd_bonus,crit_bonus,trib,demon,demon_orig,user_id))
    return {'gained':gained,'dong_phu_bonus_exp':home_bonus_gained,'dong_phu_bonus_percent':home_pct,'stageups':stageups,'realmups':realmups,'fails':fails}


async def auto_finish_retreat_if_ready(db, user_id):
    async with _locks[user_id]:
        p = await db.get_player(user_id)
        if not p or not int(p['is_retreating'] or 0):
            return None

        now = int(time.time())
        start = int(p['retreat_start_time'] or 0)
        end = int(p['retreat_end_time'] or 0)
        if start <= 0:
            return None

        r = await realm(db, int(p['cultivation_realm_id']))
        s = await stage(db, int(r['id']), int(p['cultivation_stage']))
        if not s:
            return None

        required = max(1, int(s['required_exp'] or 1))
        current_exp = max(0, int(p['cultivation_exp'] or 0))

        if current_exp >= required:
            stop_at = min(now, end) if end > 0 else now
            msg = f"Bế Quan tự kết thúc: EXP tầng hiện tại đã đầy ({required:,}/{required:,}). Hãy thăng tầng hoặc Đột Phá."
            await db._conn.execute(
                """INSERT INTO lich_su_be_quan(
                    user_id,bat_dau_luc,ket_thuc_du_kien,xuat_quan_luc,
                    thoi_luong_phut,xuat_quan_som,exp_nhan,exp_bi_tru,
                    so_tieu_canh_tang,so_dai_canh_tang,so_lan_dot_pha_that_bai,
                    mo_ta,created_at
                ) VALUES(?,?,?,?,?,0,0,0,0,0,0,?,?)""",
                (user_id,start,end,stop_at,max(1,(stop_at-start)//60),msg,now)
            )
            await db._conn.execute(
                """UPDATE nguoi_choi
                   SET is_retreating=0,retreat_claimed_until=?,
                       retreat_start_time=0,retreat_end_time=0
                   WHERE user_id=?""",
                (stop_at,user_id)
            )
            await db._conn.commit()
            return {'ok':True,'auto':True,'reached_exp_cap':True,'exp_gain':0,'duration_minutes':max(0,(stop_at-start)//60),'final_exp':int(required),'required_exp':int(required),'message':msg,'stop_at':stop_at}

        interval = max(1, int(r['retreat_interval'] or 1))
        effective_end = min(now, end) if end > 0 else now
        available_turns = max(0, (effective_end - start) // interval)
        if available_turns <= 0:
            return None

        home = await get_dong_phu_bonuses(db,user_id)
        home_pct = max(0.0,min(200.0,float(home.get('retreat_exp_bonus_percent',0) or 0)))
        body_map = await get_the_chat_bonuses(db,user_id)
        body_pct = float(body_map.get('cultivation_exp_percent',0) or 0)
        body_factor = max(0.05,1.0+body_pct/100.0)
        vip_until = int(p['vip_until'] or 0) if 'vip_until' in p.keys() else 0
        vip_active = int(p['isvip'] or 0)==1 and (vip_until<=0 or vip_until>now)

        exp = current_exp
        gained = 0
        home_bonus_gained = 0
        used_turns = 0

        for turn_index in range(int(available_turns)):
            if exp >= required:
                break
            g = random.randint(int(s['exp_min']), int(s['exp_max']))
            g = await db.ap_dung_exp_linh_can(user_id, g)
            g = await db.ap_dung_bonus_tuvi_trang_bi(user_id, g)
            g = int(g * (1 - await _demon_exp_penalty(db,user_id,r) if p['is_demonized'] else 1))
            g = max(1, int(g * (1.30 if vip_active else 1.0)))
            g = max(1, int(await db.ap_dung_exp_toan_server(g)))
            g = max(1, int(g * await cultivation_exp_multiplier(db)))
            g = max(1, int(round(g * body_factor)))
            turn_time = start + (turn_index + 1) * interval
            if backlash_active(p, turn_time):
                g = max(1, int(g * BACKLASH_EXP_MULTIPLIER))

            base_effective = max(1, g)
            boosted = max(1, int(base_effective * (1.0 + home_pct/100.0))) if home_pct > 0 else base_effective

            before = exp
            base_after = min(required, before + base_effective)
            exp = min(required, before + boosted)
            real = exp - before
            base_real = base_after - before
            gained += real
            home_bonus_gained += max(0, real - base_real)
            used_turns += 1
            if exp >= required:
                break

        if exp < required:
            return None

        stop_at = min(effective_end, start + used_turns * interval)
        duration_minutes = max(1, (stop_at - start) // 60)
        msg = f"Bế Quan tự kết thúc sau {used_turns} lượt: nhận {gained:,} EXP, đã đạt {exp:,}/{required:,} EXP tầng hiện tại. Hãy thăng tầng hoặc Đột Phá."
        if home_bonus_gained > 0:
            msg += f" Trong đó nhận thêm {home_bonus_gained:,} EXP từ Dạ Linh Châu (+{home_pct:g}%)."

        await db._conn.execute(
            """UPDATE nguoi_choi
               SET cultivation_exp=?,is_retreating=0,retreat_claimed_until=?,
                   retreat_start_time=0,retreat_end_time=0
               WHERE user_id=?""",
            (exp,stop_at,user_id)
        )
        await db._conn.execute(
            """INSERT INTO lich_su_be_quan(
                user_id,bat_dau_luc,ket_thuc_du_kien,xuat_quan_luc,
                thoi_luong_phut,xuat_quan_som,exp_nhan,exp_bi_tru,
                so_tieu_canh_tang,so_dai_canh_tang,so_lan_dot_pha_that_bai,
                mo_ta,created_at
            ) VALUES(?,?,?,?,?,0,?,0,0,0,0,?,?)""",
            (user_id,start,end,stop_at,duration_minutes,gained,msg,now)
        )
        await db._conn.commit()

        return {
            'ok':True,'auto':True,'reached_exp_cap':True,
            'exp_gain':int(gained),
            'dong_phu_bonus_exp':int(home_bonus_gained),
            'dong_phu_bonus_percent':float(home_pct),
            'used_turns':int(used_turns),
            'duration_minutes':int(duration_minutes),
            'final_exp':int(exp),
            'required_exp':int(required),
            'stop_at':int(stop_at),
            'message':msg
        }


async def claim_retreat(db,user_id):
    async with _locks[user_id]:
        p=await db.get_player(user_id)
        if not p['is_retreating']:return {'ok':False,'message':'Không có phiên Bế Quan.'}
        now=int(time.time()); start=int(p['retreat_start_time']); end=int(p['retreat_end_time']); duration=max(1,end-start); elapsed=max(0,now-start); ratio=elapsed/duration
        threshold=float(await db.get_cau_hinh_float('retreat_early_exit_threshold',0.90))
        # Xuất quan trước 90%: không nhận bất kỳ EXP Bế Quan nào và mất 40% tổng tiến độ tu vi quy đổi.
        if ratio<threshold:
            total=await _global_progress_points(db,p); pct=float(await db.get_cau_hinh_float('retreat_early_exit_exp_penalty',0.40)); remain=max(0,int(total*(1-pct))); lost=max(0,total-remain)
            old_r=int(p['cultivation_realm_id']); old_s=int(p['cultivation_stage']); nr,ns,ne=await _set_global_progress(db,user_id,remain)
            msg=f'Xuất Quan sớm trước {threshold*100:.0f}% thời gian: không nhận EXP Bế Quan và mất {pct*100:.0f}% tổng tiến độ tu vi.'
            down=(nr<old_r or (nr==old_r and ns<old_s))
            if down: msg+=' Cảnh giới đã bị hạ do EXP còn lại không đủ.'
            await db._conn.execute('''INSERT INTO lich_su_be_quan(user_id,bat_dau_luc,ket_thuc_du_kien,xuat_quan_luc,thoi_luong_phut,xuat_quan_som,exp_nhan,exp_bi_tru,mo_ta,created_at) VALUES(?,?,?,?,?,1,0,?,?,?)''',(user_id,start,end,now,max(1,duration//60),lost,msg,now))
            await db._conn.execute('UPDATE nguoi_choi SET is_retreating=0,retreat_claimed_until=?,retreat_start_time=0,retreat_end_time=0 WHERE user_id=?',(now,user_id)); await db._conn.commit()
            return {'ok':True,'early':True,'exp_gain':0,'message':msg}
        effective=min(now,end); r=await realm(db,p['cultivation_realm_id']); interval=max(1,int(r['retreat_interval']))
        turns=max(0,(effective-start)//interval)
        result=await _simulate_retreat(db,user_id,p,turns)
        await db._conn.execute('UPDATE nguoi_choi SET is_retreating=0,retreat_claimed_until=?,retreat_start_time=0,retreat_end_time=0 WHERE user_id=?',(effective,user_id))
        await db.hoi_day_hp_noi_nang_sau_tang_chi_so(user_id)
        msg=f"Xuất Quan: nhận {result['gained']:,} EXP từ {turns} lượt"
        if int(result.get('dong_phu_bonus_exp',0) or 0)>0:
            msg+=f", trong đó nhận thêm {int(result['dong_phu_bonus_exp']):,} từ Dạ Linh Châu (+{float(result.get('dong_phu_bonus_percent',0)):g}%)"
        if result['stageups']: msg+=f", tự thăng {result['stageups']} tiểu cảnh giới"
        if result['realmups']: msg+=f", tự đột phá thành công {result['realmups']} đại cảnh giới"
        if result['fails']: msg+=f", đột phá thất bại {result['fails']} lần (tỷ lệ thất bại +5%, mức mất EXP chỉ bằng một nửa bình thường)"
        msg+='.'
        await db._conn.execute('''INSERT INTO lich_su_be_quan(user_id,bat_dau_luc,ket_thuc_du_kien,xuat_quan_luc,thoi_luong_phut,xuat_quan_som,exp_nhan,exp_bi_tru,so_tieu_canh_tang,so_dai_canh_tang,so_lan_dot_pha_that_bai,mo_ta,created_at) VALUES(?,?,?,?,?,0,?,0,?,?,?,?,?)''',(user_id,start,end,now,max(1,duration//60),int(result['gained']),int(result['stageups']),int(result['realmups']),int(result['fails']),msg,now))
        await db._conn.commit()
        # Bế Quan đủ lâu giúp ngộ đạo: mỗi giờ hoàn chỉnh nhận 1 Điểm Lĩnh Ngộ, tối đa 3/phiên.
        point_gain=min(3,max(0,duration//3600))
        if point_gain>0:
            from src.features.skill_system.service import grant_enlightenment_points
            ep=await grant_enlightenment_points(db,user_id,point_gain,'be_quan')
            msg+=f' Ngộ đạo +{point_gain} Điểm Lĩnh Ngộ (hiện có {ep["total"]}).'
        return {'ok':True,'early':False,'exp_gain':result['gained'],'dong_phu_bonus_exp':int(result.get('dong_phu_bonus_exp',0) or 0),'dong_phu_bonus_percent':float(result.get('dong_phu_bonus_percent',0) or 0),'diem_linh_ngo_gain':point_gain,'message':msg}
