import json, math, time

V33_FLAG='v33_world_skill_monster_seeded_v2'
BASE_HP=10_000
BASE_NN=5_000
BASE_ATK=100
BASE_DEF=700
BASE_SPD=100
MAX_NN=50_000

MONSTER_BASES=[
'Hắc Phong Lang','Xích Viêm Hổ','Thanh Mộc Viên','Thiết Giáp Tê','Huyết Nha Ưng','Bích Nhãn Mãng','Lôi Văn Báo','Băng Tinh Hồ',
'Liệt Địa Hùng','Kim Giác Tê','Hỏa Vân Sư','Phong Ảnh Lang','U Minh Hạt','Độc Giác Mãng','Ngân Nguyệt Hồ','Tử Điện Điêu',
'Huyền Thủy Quy','Thạch Giáp Viên','Liệt Diễm Điểu','Hàn Băng Mãng','Kim Vũ Ưng','Xích Huyết Lang','Thôn Linh Thú','Hư Không Điệp',
'Tinh Không Cự Mãng','Cổ Ma Thú','Long Huyết Giao','Phượng Viêm Điểu','Thánh Linh Bạch Hổ','Hư Vương Ma Chu','Đạo Nguyên Cổ Thú','Đế Uy Thiên Bằng',
'Hỗn Độn Thôn Thiên Thú','Thái Hư Long Tê','Càn Khôn Linh Viên','Vạn Yêu Huyết Sư','Ma Diễm Cự Tích','Thiên Lôi Kim Điêu','Tinh Thần Cự Quy','Hư Không Thiên Lang',
'Xích Vĩ Tử Lôi Thú','Lôi Viêm Phi Tích','Bích Nhãn Huyễn Thú','Huyết Giao','Địa Ma Thú','Cốt Ma Chiến Thú','Thạch Khôi','Tinh Không Thú',
'Hư Không Dị Thú','Phệ Hồn Trùng','Hỏa Linh Thú','Huyết Thú','Cổ Ma Huyết Thú','Yêu Trùng Mẫu Thể','Thánh Linh Hậu Duệ','Long Tức Cổ Thú',
'Phượng Hỏa Linh Điểu','Côn Ngư Dị Thú','Ma Huyết Lang','Tinh Vân Yêu Xà','Hư Không Lôi Thú','Cổ Hoang Thiết Viên','Thái Dương Kim Ô Thú','Thái Âm Nguyệt Hồ',
'Không Gian Liệp Thú','Huyết Ngục Ma Chu','Đế Cốt Khôi Lỗi','Đạo Nguyên Thạch Linh','Hư Vương Tinh Thú','Thánh Vương Lôi Bằng','Phản Hư Huyết Giao','Tinh Hải Cự Kình'
]
ELITE_PREFIX=['Biến Dị','Huyết Mạch','Cổ Chủng','Vương Huyết','Thái Cổ','Dị Huyết']
BOSS_PREFIX=['Yêu Vương','Thú Vương','Cổ Thú Vương','Thánh Thú','Ma Thú Chúa','Hoang Cổ Thủ Lĩnh']

SKILL_PREFIX=['Lăng Tiêu','Hư Không','Tinh Hà','Cửu Thiên','Huyết Chiến','Phong Vũ','Thiên Lôi','Băng Phách','Xích Viêm','Huyền Minh','Càn Khôn','Đạo Nguyên','Đế Uy','Thánh Linh','Tử Điện','Kim Ô','Ngân Nguyệt','Thái Hư','Hỗn Nguyên','Vô Cực']
ACTIVE_CORE=['Phá Thiên Trảm','Toái Tinh Kích','Liệt Không Chưởng','Trấn Nhạc Quyền','Huyết Hải Ấn','Phong Lôi Chỉ','Hư Không Nhận','Tinh Thần Kiếm','Cửu Dương Chưởng','Huyền Âm Chỉ','Long Khiếu Quyền','Phượng Viêm Trảm','Thiên Cương Kích','Địa Sát Chưởng','Vạn Kiếm Quy Tông','Thái Hư Phá','Hỗn Nguyên Nhất Kích','Càn Khôn Định','Đế Quang Trảm','Thánh Linh Phá']
PASSIVE_CORE=['Bất Diệt Thể','Hộ Thể Cương Khí','Tụ Linh Quyết','Ngưng Thần Pháp','Thiên Cương Thể','Địa Mạch Thể','Long Huyết Thể','Phượng Tủy Thể','Tinh Thần Thể','Hư Không Thể','Kim Cương Thể','Băng Tâm Quyết','Liệt Dương Quyết','Phong Linh Bộ','Lôi Đình Bộ','Thánh Linh Hộ Thể','Đạo Nguyên Chân Thân','Đế Uy Chân Thân','Hỗn Nguyên Thể','Thái Hư Tâm Pháp']
ROMAN=['Nhất Thức','Nhị Thức','Tam Thức','Tứ Thức','Ngũ Thức','Lục Thức','Thất Thức','Bát Thức','Cửu Thức','Viên Mãn']


def _grade_for_realm(realm:int)->int:
    if realm<=2:return 1
    if realm==3:return 2
    if realm==4:return 3
    if realm==5:return 4
    if realm==6:return 5
    if realm==7:return 6
    if realm<=9:return 7
    if realm==10:return 8
    if realm==11:return 9
    if realm==12:return 10
    return 11


def _currency_for_realm(realm:int)->int:
    if realm<=6:return 900001
    if realm<=9:return 900002
    if realm<=13:return 900003
    return 900003


def _skill_counts(realm:int, stage:int, qtype:int, realm_max_stage:dict[int,int]):
    """Số kỹ năng (chủ động, bị động) gắn cho quái theo đúng nhịp người dùng yêu cầu.

    - Dưới Chân Nguyên: quái thường 0/0; Tinh Anh và Thủ Lĩnh đều 1/1.
    - Chân Nguyên -> Siêu Phàm: thường 1/1, Tinh Anh 2/2, Thủ Lĩnh 3/3.
    - Nhập Thánh -> Phản Hư: mỗi đại cảnh giới tăng thêm 1/1.
    - Sau Phản Hư: mỗi *tiểu cảnh giới* tăng thêm 1/1. Tinh Anh +1/1, Thủ Lĩnh +2/2.
    """
    realm=max(1,int(realm)); stage=max(1,int(stage)); qtype=int(qtype)
    if realm < 5:
        return (0,0) if qtype == 0 else (1,1)
    if realm <= 7:
        normal=1
    elif realm <= 10:
        normal=1+(realm-7)   # Nhập Thánh 2, Thánh Vương 3, Phản Hư 4
    else:
        # Phản Hư tầng cuối kết thúc ở 4/4. Từ Hư Vương trở đi mỗi tầng +1/1.
        normal=4
        for ro in range(11, realm):
            normal += max(1,int(realm_max_stage.get(ro,1)))
        normal += stage
    if qtype == 1:
        normal += 1
    elif qtype == 2:
        normal += 2
    return normal, normal


async def _position_bonus(conn, realm:int, stage:int):
    rows=await (await conn.execute('SELECT * FROM cultivation_realm WHERE realm_order<=? ORDER BY realm_order',(realm,))).fetchall()
    cur=next((r for r in rows if int(r['realm_order'])==realm),None)
    if not cur:return {'hp':0,'nn':0,'atk':0,'def':0,'spd':0}
    out={'hp':0.0,'nn':0.0,'atk':0.0,'def':0.0,'spd':0}
    for r in rows:
        ro=int(r['realm_order'])
        if ro<realm:
            n=max(0,int(r['max_stage'])-1)
            out['hp'] += n*float(r['tieu_hp_bonus'] or 0)+float(r['dai_hp_bonus'] or 0)
            out['nn'] += n*float(r['tieu_noi_nang_bonus'] or 0)+float(r['dai_noi_nang_bonus'] or 0)
            out['atk'] += n*float(r['tieu_atk_bonus'] or 0)+float(r['dai_atk_bonus'] or 0)
            out['def'] += n*float(r['tieu_def_bonus'] or 0)+float(r['dai_def_bonus'] or 0)
            out['spd'] += n*int(r['tieu_spd_bonus'] or 0)+int(r['dai_spd_bonus'] or 0)
        else:
            n=max(0,min(stage,int(r['max_stage']))-1)
            out['hp'] += n*float(r['tieu_hp_bonus'] or 0)
            out['nn'] += n*float(r['tieu_noi_nang_bonus'] or 0)
            out['atk'] += n*float(r['tieu_atk_bonus'] or 0)
            out['def'] += n*float(r['tieu_def_bonus'] or 0)
            out['spd'] += n*int(r['tieu_spd_bonus'] or 0)
    return out


async def _seed_skills(conn):
    # Deterministic V33 catalog only. Preserve player-created/legacy skills.
    await conn.execute("DELETE FROM vat_pham_dinh_nghia WHERE id_vp BETWEEN 60001 AND 60800")
    await conn.execute("DELETE FROM ky_nang_dinh_nghia WHERE key LIKE 'v33_cd_%' OR key LIKE 'v33_bd_%'")
    now=int(time.time())
    rows=[]; books=[]
    elements=['vo','kim','moc','thuy','hoa','tho']
    # 400 active
    for i in range(400):
        realm_req=min(14,(i*15)//400)
        grade=_grade_for_realm(realm_req+1)
        power=round(0.55 + ((i*37)%446)/100.0,2) # 0.55..5.00
        power=min(5.0,power)
        kind=[0,0,0,1,2,3,4][i%7]
        if kind==0: stat=['atk','atk','toc_do','def'][i%4]
        elif kind==1: stat='hp'
        elif kind==2: stat='def'
        elif kind==3: stat=['atk','def','toc_do','ti_le_bao_kich','sat_thuong_bao_kich'][i%5]
        else: stat='toc_do'
        # Crit buffs must stay decimal-friendly.
        if stat in ('ti_le_bao_kich','sat_thuong_bao_kich'): power=round(0.02+((i*11)%24)/100.0,2)
        cd=max(1,int(math.ceil((power if power>0.3 else 1.0)*(3 if power>=3.0 else 2))))
        realm_mana_caps=[500,750,1_100,1_600,2_400,3_600,5_400,8_000,11_500,16_000,22_000,29_000,36_000,43_000,50_000]
        cap_mana=realm_mana_caps[max(0,min(14,realm_req))]
        mana_pct=0.008 + 0.0115*max(0.55,min(5.0,power))
        mana=max(5,int(round(cap_mana*mana_pct)))
        key=f'v33_cd_{i+1:03d}'
        name=f"{SKILL_PREFIX[i%len(SKILL_PREFIX)]} {ACTIVE_CORE[(i*7)%len(ACTIVE_CORE)]} · {ROMAN[(i//20)%len(ROMAN)]} {i+1}"
        he=elements[i%len(elements)]
        desc=f'Chủ động. Hệ số {power:g}, tối đa không vượt 5. Nội năng {mana:,}, hồi chiêu {cd} lượt; uy lực càng cao càng tiêu hao lớn.'
        rows.append((key,name,kind,stat,power,realm_req,cd,desc,1,now,mana,0,he,he))
        bid=60001+i
        books.append((bid,f'sach_{key}',f'Võ Kinh · {name}',15,100,realm_req,0,0,0,0,1,f'Ngọc giản ghi lại {name}. Lĩnh hội để học võ kỹ chủ động; uy lực và tiêu hao đều tăng theo cảnh giới.',grade,1,key))
    # 400 passive
    for i in range(400):
        realm_req=min(14,(i*15)//400)
        grade=_grade_for_realm(realm_req+1)
        power=round(0.03 + ((i*29)%498)/100.0,2); power=min(5.0,power)
        kind=[3,3,2,1,0,4][i%6]
        stat=['atk','def','toc_do','hp','noi_nang'][i%5]
        if kind==1: stat='hp'
        elif kind==2: stat='def'
        elif kind==0: stat='atk'
        # Keep many passive buffs moderate but allow rare high-end coefficients.
        if i%5 in (0,1,2) and kind==3: power=min(power,0.75)
        cd=max(1,int(math.ceil(max(1.0,power)*(3 if power>=3 else 2))))
        key=f'v33_bd_{i+1:03d}'
        name=f"{SKILL_PREFIX[(i+6)%len(SKILL_PREFIX)]} {PASSIVE_CORE[(i*9)%len(PASSIVE_CORE)]} · {ROMAN[(i//20)%len(ROMAN)]} {i+1}"
        he=elements[(i+3)%len(elements)]
        desc=f'Bị động. Hệ số {power:g}, tối đa 5; tự kích hoạt khi đủ điều kiện, hồi {cd} lượt. Không tiêu hao Nội năng theo cơ chế bị động.'
        rows.append((key,name,kind,stat,power,realm_req,cd,desc,1,now,0,1,he,he))
        bid=60401+i
        books.append((bid,f'sach_{key}',f'Tâm Pháp · {name}',15,100,realm_req,0,0,0,0,1,f'Bí quyển tâm pháp chứa {name}. Lĩnh hội để học võ kỹ bị động, thích hợp phối hợp cùng công pháp chủ động.',grade,1,key))
    await conn.executemany('''INSERT INTO ky_nang_dinh_nghia(key,ten,kha_nang,chi_so_su_dung,thong_so,canh_gioi_yeu_cau,hoi_chieu,mo_ta,enabled,created_at,noinang,loai_kn,linh_can_can,he_ky_nang)
                              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',rows)
    await conn.executemany('''INSERT INTO vat_pham_dinh_nghia(id_vp,key,ten,type,do_tinh_khiet,canh_gioi_yeu_cau,tao_boi_admin,drop_rate,admin_only,hidden,cho_phep_stack,mo_ta,pham_cap_id,do_tinh_khiet_id,ky_nang_key)
                              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',books)


async def _seed_monsters(conn):
    # Map gets a precise minor-stage target for monster balance.
    cols={r['name'] for r in await (await conn.execute('PRAGMA table_info(ban_do)')).fetchall()}
    if 'canh_gioi_tang' not in cols:
        await conn.execute('ALTER TABLE ban_do ADD COLUMN canh_gioi_tang INTEGER NOT NULL DEFAULT 1')
    await conn.execute('DELETE FROM quai_ban_do')
    await conn.execute('DELETE FROM quai')

    realms={int(r['realm_order']):r for r in await (await conn.execute('SELECT * FROM cultivation_realm ORDER BY realm_order')).fetchall()}
    maps=await (await conn.execute('SELECT b.id,b.ten,b.canh_gioi_thap_nhat,b.loai_map,t.ten AS the_gioi_ten FROM ban_do b JOIN the_gioi t ON t.id=b.the_gioi_id ORDER BY b.the_gioi_id,COALESCE(b.khu_vuc_id,0),b.thu_tu,b.id')).fetchall()
    name_counts={}
    for mm in maps:
        if int(mm['loai_map'])==1: name_counts[str(mm['ten'])]=name_counts.get(str(mm['ten']),0)+1
    per_realm={}
    for m in maps:
        if int(m['loai_map'])!=1: continue
        per_realm.setdefault(int(m['canh_gioi_thap_nhat'] or 1),[]).append(m)
    # source pools by grade for drop ecosystem
    herbs={g:[int(r['id_vp']) for r in await (await conn.execute('SELECT id_vp FROM vat_pham_dinh_nghia WHERE type=9 AND id_vp BETWEEN 30001 AND 30300 AND pham_cap_id=? ORDER BY id_vp',(g,))).fetchall()] for g in range(1,12)}
    minerals={g:[int(r['id_vp']) for r in await (await conn.execute('SELECT id_vp FROM vat_pham_dinh_nghia WHERE type=13 AND id_vp BETWEEN 20001 AND 20240 AND pham_cap_id=? ORDER BY id_vp',(g,))).fetchall()] for g in range(1,12)}
    active_by_realm={}; passive_by_realm={}
    skills=await (await conn.execute("SELECT key,loai_kn,canh_gioi_yeu_cau,kha_nang FROM ky_nang_dinh_nghia WHERE enabled=1 AND (key LIKE 'v33_cd_%' OR key LIKE 'v33_bd_%') ORDER BY key")).fetchall()
    for realm in range(1,16):
        active_by_realm[realm]=[r['key'] for r in skills if int(r['loai_kn'])==0 and int(r['canh_gioi_yeu_cau'])<=realm-1 and int(r['kha_nang'])==0]
        passive_by_realm[realm]=[r['key'] for r in skills if int(r['loai_kn'])==1 and int(r['canh_gioi_yeu_cau'])<=realm-1]

    source_map={} # item id -> list(source strings)
    grade_sources={g:[] for g in range(1,12)}  # grade -> (quai_id, source text)
    qid_counter=0
    for realm, arr in sorted(per_realm.items()):
        realm=max(1,min(15,realm)); max_stage=int(realms[realm]['max_stage'])
        for mi,m in enumerate(arr):
            stage=1+(mi%max_stage)
            await conn.execute('UPDATE ban_do SET canh_gioi_tang=? WHERE id=?',(stage,int(m['id'])))
            b=await _position_bonus(conn,realm,stage)
            player_stats={
                'hp':max(1,int(BASE_HP+b['hp'])),
                'nn':min(MAX_NN,max(1,int(BASE_NN+b['nn']))),
                'atk':max(1,int(BASE_ATK+b['atk'])),
                'def':max(0,int(BASE_DEF+b['def'])),
                'spd':max(1,int(BASE_SPD+b['spd'])),
            }
            grade=_grade_for_realm(realm); hpool=herbs.get(grade) or []; mpool=minerals.get(grade) or []
            currency=_currency_for_realm(realm)
            # 6 normal, 2 elite, 1 boss templates per combat map.
            for qtype,count,mul in ((0,6,2),(1,2,5),(2,1,10)):
                ac,pc=_skill_counts(realm,stage,qtype,{k:int(v['max_stage']) for k,v in realms.items()})
                ap=active_by_realm[realm] or []; pp=passive_by_realm[realm] or []
                for variant in range(count):
                    qid_counter+=1
                    base_name=MONSTER_BASES[(int(m['id'])*7+variant*5+realm*3)%len(MONSTER_BASES)]
                    if qtype==1: base_name=f"{ELITE_PREFIX[(variant+realm)%len(ELITE_PREFIX)]} {base_name}"
                    elif qtype==2: base_name=f"{BOSS_PREFIX[(realm+int(m['id']))%len(BOSS_PREFIX)]} · {base_name}"
                    map_suffix=(f' · {m["the_gioi_ten"]}' if name_counts.get(str(m['ten']),0)>1 else '')
                    name=f'{base_name} · {m["ten"]}{map_suffix} {variant+1}'
                    # deterministic skill slice; list contains both active/passive keys.
                    act=[ap[(qid_counter*5+k*11)%len(ap)] for k in range(min(ac,len(ap)))] if ap else []
                    pas=[pp[(qid_counter*7+k*13)%len(pp)] for k in range(min(pc,len(pp)))] if pp else []
                    skill_keys=[]
                    for k in act+pas:
                        if k not in skill_keys: skill_keys.append(k)
                    # currency + one herb + one mineral of matching tier.
                    curqty=max(1,realm*stage*(2 if qtype==0 else (5 if qtype==1 else 10)))
                    if realm>13: curqty*=10
                    drops=[[currency,curqty]]
                    if hpool:
                        hid=hpool[(qid_counter*3)%len(hpool)]; drops.append([hid,1+(qtype>0)]); source_map.setdefault(hid,[]).append(f'{base_name} · map {m["ten"]}')
                    if mpool:
                        mid=mpool[(qid_counter*5)%len(mpool)]; drops.append([mid,1+(qtype==2)]); source_map.setdefault(mid,[]).append(f'{base_name} · map {m["ten"]}')
                    # EXP reward follows current stage scale but remains lower than a direct cultivate click.
                    strow=await (await conn.execute('SELECT exp_min,exp_max FROM cultivation_stage WHERE realm_id=? AND stage=?',(realm,stage))).fetchone()
                    emin=int(strow['exp_min'] or 1) if strow else 1
                    exp=max(1,int(emin*(0.35 if qtype==0 else (0.9 if qtype==1 else 1.8))))
                    desc=(f'{"Quái thường" if qtype==0 else "Tinh Anh" if qtype==1 else "Thủ Lĩnh"} tại {m["ten"]}, '
                          f'{realms[realm]["name"]} tầng {stage}. Chỉ số nền được cân bằng theo tu vi nhân vật cùng tầng ×{mul}.')
                    cur=await conn.execute('''INSERT INTO quai(ten,mo_ta,loai,cap,canh_gioi,tang,hp,noi_nang,atk,def,toc_do,chi_mang,sat_thuong_chi_mang,exp,type,item_roi,ky_nang,trang_thai)
                                              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)''',
                        (name,desc,qtype,realm,realm,stage,player_stats['hp']*mul,player_stats['nn']*mul,player_stats['atk']*mul,player_stats['def']*mul,player_stats['spd']*mul,0.05,1.5,exp,qtype,json.dumps(drops,separators=(',',':')),json.dumps(skill_keys,separators=(',',':'))))
                    qid=int(cur.lastrowid)
                    grade_sources.setdefault(grade,[]).append((qid,f'{base_name} · map {m["ten"]}'))
                    await conn.execute('INSERT INTO quai_ban_do(ban_do_id,quai_id,thu_tu,ti_le_xuat_hien,so_luong_toi_thieu,so_luong_toi_da,la_boss,trang_thai) VALUES(?,?,?,?,1,1,?,1)',(int(m['id']),qid,1+variant,qtype==0 and 1.0 or (0.10 if qtype==1 else 0.05),1 if qtype==2 else 0))
    # Bảo đảm MỌI khoáng vật/thảo dược V32 có ít nhất một nguồn rơi thật ở quái đồng phẩm.
    for grade in range(1,12):
        sources=grade_sources.get(grade) or []
        if not sources: continue
        for pool in (herbs.get(grade) or [], minerals.get(grade) or []):
            for idx,iid in enumerate(pool):
                if iid in source_map: continue
                qid,src=sources[idx%len(sources)]
                row=await (await conn.execute('SELECT item_roi FROM quai WHERE id=?',(qid,))).fetchone()
                try: drops=json.loads(row['item_roi'] or '[]') if row else []
                except Exception: drops=[]
                if not any(isinstance(x,list) and int(x[0])==iid for x in drops if x):
                    drops.append([iid,1])
                    await conn.execute('UPDATE quai SET item_roi=? WHERE id=?',(json.dumps(drops,separators=(',',':')),qid))
                source_map.setdefault(iid,[]).append(src)
    # Rewrite mineral/herb descriptions with real monster/map source references.
    for iid,sources in source_map.items():
        row=await (await conn.execute('SELECT type,ten,pham_cap_id FROM vat_pham_dinh_nghia WHERE id_vp=?',(iid,))).fetchone()
        if not row: continue
        unique=[]
        for s in sources:
            if s not in unique: unique.append(s)
            if len(unique)>=4: break
        if int(row['type'])==9:
            intro=f'{row["ten"]} hấp thu linh khí thiên địa, là dược liệu quý dùng trong đan đạo và các phương thuốc tu luyện.'
        else:
            intro=f'{row["ten"]} kết tinh trong địa mạch, chứa linh tính bền chắc, thích hợp rèn pháp khí và bí bảo bằng Luyện Khí.'
        src='; '.join(unique)
        await conn.execute('UPDATE vat_pham_dinh_nghia SET mo_ta=? WHERE id_vp=?',(f'{intro} (Rơi từ quái: {src}).',iid))


async def _rewrite_item_descriptions(conn):
    """Viết lại mô tả catalog V32/V33 theo từng nhóm vật phẩm.
    Dược thảo/khoáng vật sẽ được bổ sung nguồn rơi thật sau khi seed quái.
    """
    slot_text={
      1:'binh khí thiên về sát phạt, linh văn trên thân dẫn khí cực nhanh và thích hợp cho những võ giả lấy công làm thủ',
      2:'đầu khôi bảo vệ thần thức, khí hải và kinh mạch vùng đầu, thường được khắc trận văn trấn tâm',
      3:'chiến giáp lấy hộ thân làm trọng, từng lớp linh văn giúp phân tán lực va chạm và ổn định chân nguyên',
      4:'hộ uyển dẫn lực qua kinh mạch hai tay, trợ quyền chưởng, binh khí và khả năng chống đỡ khi cận chiến',
      5:'linh hài khắc phong văn, giúp thân pháp nhẹ hơn, đổi vị nhanh hơn và giữ thế trong giao tranh kéo dài',
      6:'pháp bảo nuôi bằng thần niệm, có thể dung hợp công thủ cùng nhiều huyền hiệu hiếm khó gặp'
    }
    rows=await (await conn.execute('SELECT id_vp,ten,type,pham_cap_id FROM vat_pham_dinh_nghia WHERE id_vp BETWEEN 10001 AND 11600 ORDER BY id_vp')).fetchall()
    for r in rows:
        typ=int(r['type'])
        desc=f"{r['ten']} là {slot_text.get(typ,'bí bảo được luyện từ linh tài tinh tuyển')}."
        await conn.execute('UPDATE vat_pham_dinh_nghia SET mo_ta=? WHERE id_vp=?',(desc,int(r['id_vp'])))
    rows=await (await conn.execute('SELECT id_vp,ten FROM vat_pham_dinh_nghia WHERE type=17 AND id_vp BETWEEN 50001 AND 51600')).fetchall()
    for r in rows:
        await conn.execute('UPDATE vat_pham_dinh_nghia SET mo_ta=? WHERE id_vp=?',(f"{r['ten']} ghi đầy đủ linh văn, hỏa hậu và tỷ lệ khoáng vật để luyện ra đúng bí bảo tương ứng. Bản vẽ là truyền thừa kỹ nghệ, không bị tiêu hao khi rèn.",int(r['id_vp'])))
    rows=await (await conn.execute('SELECT id_vp,ten,pham_cap_id FROM vat_pham_dinh_nghia WHERE type=10 AND id_vp BETWEEN 40001 AND 40200')).fetchall()
    for r in rows:
        await conn.execute('UPDATE vat_pham_dinh_nghia SET mo_ta=? WHERE id_vp=?',(f"{r['ten']} cô đọng dược lực từ linh thảo đồng cấp, hương đan thanh khiết và linh khí ổn định; dùng đúng lúc có thể hỗ trợ tu luyện, hồi phục hoặc vượt qua những giai đoạn khó khăn.",int(r['id_vp'])))


async def seed_v33_world_skills(conn):
    flag=await (await conn.execute('SELECT value FROM cau_hinh WHERE key=?',(V33_FLAG,))).fetchone()
    if flag and str(flag['value'])=='1':
        # _init_map_system của các bản cũ có thể chèn lại 30 quái mẫu mỗi lần restart.
        # Dọn đúng các tên legacy này để catalog V33 luôn idempotent và không làm map phình quái.
        legacy=await (await conn.execute("SELECT id FROM quai WHERE ten LIKE 'Yêu Thú Cảnh Giới %' OR ten LIKE 'Thủ Lĩnh Cảnh Giới %'")).fetchall()
        ids=[int(r['id']) for r in legacy]
        if ids:
            marks=','.join('?' for _ in ids)
            await conn.execute(f'DELETE FROM quai_ban_do WHERE quai_id IN ({marks})',tuple(ids))
            await conn.execute(f'DELETE FROM quai WHERE id IN ({marks})',tuple(ids))
            await conn.commit()
        return
    await _seed_skills(conn)
    await _rewrite_item_descriptions(conn)
    await _seed_monsters(conn)
    await conn.execute("INSERT INTO cau_hinh(key,value) VALUES(?, '1') ON CONFLICT(key) DO UPDATE SET value=excluded.value",(V33_FLAG,))
    await conn.commit()
