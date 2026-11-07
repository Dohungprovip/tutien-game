import json
import time

PURITY = {
    1: {'name':'Hạ phẩm','min':1,'max':39,'mid':20,'factor':1.00,'duration':1.00},
    2: {'name':'Trung phẩm','min':40,'max':69,'mid':55,'factor':1.30,'duration':1.15},
    3: {'name':'Thượng phẩm','min':70,'max':100,'mid':85,'factor':1.70,'duration':1.35},
    4: {'name':'Cực phẩm','min':101,'max':120,'mid':110,'factor':2.20,'duration':1.60},
}
LABELS={
    'cultivation_exp_percent':'EXP Tu luyện','atk_percent':'Chiến lực','def_percent':'Phòng ngự','hp_percent':'Khí huyết tối đa',
    'speed_percent':'Thân pháp','crit_rate_percent':'Tỷ lệ bạo kích','crit_damage_percent':'Sát thương bạo kích',
    'luck_flat':'Khí vận','noi_nang_percent':'Nội năng tối đa','all_stats_percent':'Toàn bộ chỉ số chính',
    'hp_restore_percent':'Khí huyết','mana_restore_percent':'Nội năng','instant_exp':'EXP Tu luyện',
    'breakthrough_bonus_percent':'Tỷ lệ Đột Phá'
}


def _purity_values(item, dn):
    pid=max(1,min(4,int(item.get('do_tinh_khiet_id') or dn['do_tinh_khiet_id'] or 1)))
    cfg=PURITY[pid]
    pct=int(item.get('do_tinh_khiet') or 0)
    # Dữ liệu legacy có Hạ phẩm nhưng 100%; nếu % không thuộc khoảng của tier thì dùng midpoint tier.
    if pct<cfg['min'] or pct>cfg['max']: pct=cfg['mid']
    # Trong cùng tier, % cao hơn vẫn mạnh hơn một chút; tier mới là nguồn chênh lệch chính.
    within=(pct-cfg['min'])/max(1,cfg['max']-cfg['min'])
    factor=cfg['factor']*(0.92+within*.16)
    return pid,pct,cfg,factor



async def pill_effect_preview(db,item,dn):
    cfg=await (await db._conn.execute('SELECT effects_json,duration_seconds FROM dan_duoc_hieu_ung WHERE temp_id=? AND active=1',(int(dn['id_vp']),))).fetchone()
    if not cfg:return ''
    try: effects=json.loads(cfg['effects_json'] or '[]')
    except Exception: effects=[]
    if not effects:return ''
    pid,pct,pcfg,pfactor=_purity_values(item,dn)
    duration=max(0,int(cfg['duration_seconds'] or 0)); duration=int(round(duration*pcfg['duration'])) if duration else 0
    parts=[]
    for e in effects:
        key=str(e.get('key') or ''); base=float(e.get('value') or 0); val=base if bool(e.get('fixed')) else base*pfactor; label=LABELS.get(key,key)
        if key in ('instant_exp','luck_flat'):
            parts.append(f'{label} +{int(round(val)):,}')
        elif key in ('hp_restore_percent','mana_restore_percent'):
            parts.append(f'Hồi {min(95.0,max(1.0,val)):.1f}% {label}')
        elif key=='breakthrough_bonus_percent':
            target_name=str(e.get('target_realm_name') or '').strip()
            target_label=f'{label} vào {target_name}' if target_name else label
            parts.append(f'{target_label} +{min(40.0,max(.1,val)):.1f}%')
        elif val<0:
            parts.append(f'{label} {val:.1f}%')
        else:
            parts.append(f'{label} +{val:.1f}%')
    tail=f' · duy trì {max(1,duration//60)} phút' if duration else ''
    return f"Tác dụng thực tế [{pcfg['name']} {pct}%]: "+'; '.join(parts)+tail+'.'

async def cleanup_expired_pill_buffs(db,user_id=None):
    now=int(time.time())
    if user_id is None:
        await db._conn.execute('DELETE FROM linh_dan_buff_nguoi_choi WHERE expires_at>0 AND expires_at<=?',(now,))
    else:
        await db._conn.execute('DELETE FROM linh_dan_buff_nguoi_choi WHERE user_id=? AND expires_at>0 AND expires_at<=?',(int(user_id),now))
    await db._conn.commit()


async def get_active_pill_bonuses(db,user_id:int,commit_cleanup=False):
    now=int(time.time())
    if commit_cleanup:
        await cleanup_expired_pill_buffs(db,user_id)
    rows=await (await db._conn.execute('SELECT * FROM linh_dan_buff_nguoi_choi WHERE user_id=? AND (expires_at=0 OR expires_at>?)',(int(user_id),now))).fetchall()
    out={}
    for r in rows: out[str(r['effect_key'])]=out.get(str(r['effect_key']),0.0)+float(r['value'] or 0)
    allp=float(out.get('all_stats_percent',0) or 0)
    if allp:
        for k in ('atk_percent','def_percent','hp_percent','speed_percent'): out[k]=float(out.get(k,0) or 0)+allp
    return out


async def active_pill_payload(db,user_id:int):
    await cleanup_expired_pill_buffs(db,user_id)
    now=int(time.time())
    rows=await (await db._conn.execute('SELECT * FROM linh_dan_buff_nguoi_choi WHERE user_id=? AND (expires_at=0 OR expires_at>?) ORDER BY expires_at,source_name',(int(user_id),now))).fetchall()
    buffs=[]
    for r in rows:
        key=str(r['effect_key']); val=float(r['value'] or 0)
        suffix=f'+{val:.1f}%' if key not in ('luck_flat',) else f'+{int(round(val)):,}'
        target_order=int(r['target_realm_order'] or 0) if 'target_realm_order' in r.keys() else 0
        target_name=''
        if target_order>0:
            rr=await db.def_fetchone('SELECT name FROM cultivation_realm WHERE realm_order=?',(target_order,))
            target_name=str(rr['name']) if rr else ''
        label=LABELS.get(key,key)+(f' vào {target_name}' if key=='breakthrough_bonus_percent' and target_name else '')
        buffs.append({'key':key,'label':label,'value':val,'display':suffix,
                      'source':str(r['source_name'] or 'Linh Đan'),'purity_id':int(r['purity_id'] or 1),'purity_percent':int(r['purity_percent'] or 20),
                      'target_realm_order':target_order,'target_realm_name':target_name,
                      'expires_at':int(r['expires_at'] or 0),'seconds_left':max(0,int(r['expires_at'] or 0)-now) if int(r['expires_at'] or 0)>0 else 0})
    return {'buffs':buffs,'bonuses':await get_active_pill_bonuses(db,user_id)}


async def _consume_exact(db,user_id:int,vp_key:str):
    inv=await db._get_player_items(user_id,'nhan_khong_gian')
    idx=next((i for i,x in enumerate(inv) if str(x.get('vp_key'))==str(vp_key)),None)
    if idx is None:return False
    qty=max(1,int(inv[idx].get('so_luong',1)))
    if qty<=1: inv.pop(idx)
    else: inv[idx]['so_luong']=qty-1
    await db._save_json_items(user_id,'nhan_khong_gian',inv)
    return True


async def _realm_order(db,p):
    r=await db.def_fetchone('SELECT realm_order FROM cultivation_realm WHERE id=?',(int(p['cultivation_realm_id'] or 1),))
    return int(r['realm_order'] if r else 1)


async def use_pill(db,user_id:int,vp_key:str,context='normal'):
    p=await db.get_player(user_id)
    if not p: raise ValueError('Không tìm thấy nhân vật.')
    inv=await db._get_player_items(user_id,'nhan_khong_gian')
    item=next((x for x in inv if str(x.get('vp_key'))==str(vp_key)),None)
    if not item: raise ValueError('Linh Đan không còn trong Nhẫn Không Gian.')
    dn=await db.get_dinh_nghia_vat_pham(int(item['id_vp']))
    if not dn or not (int(dn['type'] or 0)==10 or str(dn['key'])=='hoi_mau_dan'):
        raise ValueError('Vật phẩm này không phải Linh Đan có thể sử dụng.')
    need=max(0,int(dn['canh_gioi_yeu_cau'] or 0))
    if (await _realm_order(db,p))-1 < need: raise ValueError('Cảnh giới hiện tại chưa đủ để dùng Linh Đan này.')
    cfg=await (await db._conn.execute('SELECT * FROM dan_duoc_hieu_ung WHERE temp_id=? AND active=1',(int(dn['id_vp']),))).fetchone()
    if not cfg: raise ValueError('Linh Đan này chưa được cấu hình hiệu ứng.')
    try: effects=json.loads(cfg['effects_json'] or '[]')
    except Exception: effects=[]
    if not effects: raise ValueError('Linh Đan này chưa có hiệu ứng.')
    pid,pct,pcfg,pfactor=_purity_values(item,dn)
    duration=max(0,int(cfg['duration_seconds'] or 0)); duration=int(round(duration*pcfg['duration'])) if duration else 0
    now=int(time.time()); messages=[]

    # Tính stat trước khi tiêu thụ để hồi theo max hiện tại.
    from .game_service import effective_stats
    stats=await effective_stats(db,p)
    for e in effects:
        key=str(e.get('key') or ''); base=float(e.get('value') or 0); value=base if bool(e.get('fixed')) else base*pfactor
        if key=='hp_restore_percent':
            value=min(90.0,max(1.0,value)); amount=max(1,int(stats['hp_max']*value/100.0))
            if context=='combat':
                st=await db.get_chien_dau_state(user_id)
                if not st: raise ValueError('Không có trận chiến đang diễn ra.')
                before=int(st['player_hp']); after=min(int(stats['hp_max']),before+amount)
                if after<=before: raise ValueError('Khí huyết đã đầy.')
                await db.update_chien_dau(user_id,player_hp=after); await db.set_hp_noinang(user_id,hp=after); gained=after-before
            elif context=='dungeon':
                st=await db.bicanh_get_state(user_id); before=int(st.get('player_hp',p['hp']))
                after=min(int(stats['hp_max']),before+amount)
                if after<=before: raise ValueError('Khí huyết đã đầy.')
                await db.bicanh_set_combat(user_id,after,int(st.get('quai_hp',0))); await db.set_hp_noinang(user_id,hp=after); gained=after-before
            else:
                before=int(p['hp']); after=min(int(stats['hp_max']),before+amount)
                if after<=before: raise ValueError('Khí huyết đã đầy.')
                await db.set_hp_noinang(user_id,hp=after); gained=after-before
            messages.append(f'hồi {gained:,} Khí huyết')
        elif key=='mana_restore_percent':
            value=min(95.0,max(1.0,value)); p2=await db.get_player(user_id); before=int(p2['noi_nang']); after=min(int(stats['noi_nang_max']),before+max(1,int(stats['noi_nang_max']*value/100.0)))
            if after<=before: raise ValueError('Nội năng đã đầy.')
            await db.set_hp_noinang(user_id,noi_nang=after); messages.append(f'hồi {after-before:,} Nội năng')
        elif key=='instant_exp':
            p2=await db.get_player(user_id)
            st=await db.def_fetchone('SELECT required_exp FROM cultivation_stage WHERE realm_id=? AND stage=?',(int(p2['cultivation_realm_id']),int(p2['cultivation_stage'] or 1)))
            cap=int(st['required_exp'] or 0) if st else 0
            before=int(p2['cultivation_exp'] or 0)
            wanted=max(1,int(round(value)))
            gain=min(wanted,max(0,cap-before)) if cap>0 else wanted
            if gain<=0: raise ValueError('EXP cảnh giới hiện tại đã đầy, hãy Thăng Tầng/Đột Phá trước khi dùng Linh Đan này.')
            await db._conn.execute('UPDATE nguoi_choi SET cultivation_exp=cultivation_exp+? WHERE user_id=?',(gain,int(user_id))); await db._conn.commit(); messages.append(f'+{gain:,} EXP Tu luyện')
        elif key=='breakthrough_bonus_percent':
            target_order=max(0,int(e.get('target_realm_order') or 0))
            target_name=str(e.get('target_realm_name') or '').strip()
            source_name=str(e.get('source_realm_name') or '').strip()
            current_order=await _realm_order(db,p)
            if target_order>0 and current_order+1!=target_order:
                raise ValueError(f"{dn['ten']} chỉ dùng khi đang ở {source_name or ('cảnh giới bậc '+str(target_order-1))} để chuẩn bị Đột Phá lên {target_name or ('cảnh giới bậc '+str(target_order))}.")
            # Đan theo cảnh giới cho bonus cố định, không nhân theo phẩm chất và không cộng dồn nhiều viên.
            # Hiệu lực chỉ được tiêu hao bởi Đột Phá đúng cảnh giới; Độ Kiếp không dùng bonus này.
            pct_bonus=max(.1,min(40.0,value))
            await db.dung_them_dan(user_id,pct_bonus/100.0,target_order)
            p_bonus=await db.get_player(user_id)
            total_pct=max(0.0,float(p_bonus['dot_pha_bonus'] or 0)*100.0)
            await db._conn.execute('''INSERT INTO linh_dan_buff_nguoi_choi(user_id,effect_key,value,expires_at,source_temp_id,source_name,purity_id,purity_percent,updated_at,target_realm_order)
                                      VALUES(?,?,?,0,?,?,?,?,?,?)
                                      ON CONFLICT(user_id,effect_key) DO UPDATE SET value=excluded.value,expires_at=0,
                                        source_temp_id=excluded.source_temp_id,source_name=excluded.source_name,purity_id=excluded.purity_id,purity_percent=excluded.purity_percent,updated_at=excluded.updated_at,target_realm_order=excluded.target_realm_order''',
                                   (int(user_id),key,total_pct,int(dn['id_vp']),str(dn['ten']),pid,pct,now,target_order))
            await db._conn.commit()
            target_text=f' vào {target_name}' if target_name else ''
            messages.append(f'+{pct_bonus:.1f}% tỷ lệ Đột Phá{target_text} cho lần kế tiếp')
        else:
            # Buff cùng loại không cộng vô hạn: viên mạnh hơn thay giá trị; dùng viên khác gia hạn nếu giá trị không thấp hơn.
            expires=now+max(60,duration)
            old=await (await db._conn.execute('SELECT value,expires_at FROM linh_dan_buff_nguoi_choi WHERE user_id=? AND effect_key=?',(int(user_id),key))).fetchone()
            new_value=value
            if old and float(old['value'] or 0)>new_value:
                # Không cho viên yếu ghi đè sức mạnh; vẫn có thể gia hạn thời gian bằng viên cùng nhóm.
                new_value=float(old['value'] or 0)
                expires=max(expires,int(old['expires_at'] or 0))
            await db._conn.execute('''INSERT INTO linh_dan_buff_nguoi_choi(user_id,effect_key,value,expires_at,source_temp_id,source_name,purity_id,purity_percent,updated_at)
                                      VALUES(?,?,?,?,?,?,?,?,?)
                                      ON CONFLICT(user_id,effect_key) DO UPDATE SET value=excluded.value,expires_at=excluded.expires_at,
                                        source_temp_id=excluded.source_temp_id,source_name=excluded.source_name,purity_id=excluded.purity_id,purity_percent=excluded.purity_percent,updated_at=excluded.updated_at''',
                                   (int(user_id),key,new_value,expires,int(dn['id_vp']),str(dn['ten']),pid,pct,now))
            await db._conn.commit()
            label=LABELS.get(key,key)
            if key=='luck_flat': messages.append(f'{label} +{int(round(new_value)):,} trong {max(1,(expires-now)//60)} phút')
            elif new_value<0: messages.append(f'{label} {new_value:.1f}% trong {max(1,(expires-now)//60)} phút')
            else: messages.append(f'{label} +{new_value:.1f}% trong {max(1,(expires-now)//60)} phút')
    if not await _consume_exact(db,user_id,vp_key): raise ValueError('Không thể trừ Linh Đan khỏi Nhẫn Không Gian.')
    return {'ok':True,'message':f"Dùng {dn['ten']} [{pcfg['name']} {pct}%]: "+'; '.join(messages)+'.',
            'purity_id':pid,'purity_percent':pct,'effects':messages,'buffs':await active_pill_payload(db,user_id)}
