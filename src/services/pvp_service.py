import asyncio, json, math, random, time, uuid
from src.core import config
from src.core.combat_math import giam_theo_phong_thu
from .cultivation_service import _global_progress_points, _set_global_progress
from .game_service import effective_stats, chance_with_luck, roll_with_luck
from src.features.skill_system.service import (
    gain_skill_usage, combo_multiplier, apply_skill_effects, target_def_multiplier,
    process_target_effects, pvp_target_key
)

from src.features.thien_phu import skills as tp_skills
from .pet_service import pet_combat_attack, has_active_pet
from .newbie_service import is_protected
from .tu_vong_service import ly_do_cam_chien_dau
from src.features.skill_system.service import buff_effect, buff_columns


def _pvp_buffs(b, n) -> dict:
    return {'atk': float(b[f'buff_atk_{n}'] or 0), 'def': float(b[f'buff_def_{n}'] or 0), 'speed': float(b[f'buff_speed_{n}'] or 0),
            'crit_rate': float(b[f'buff_crit_rate_{n}'] or 0), 'crit_damage': float(b[f'buff_crit_damage_{n}'] or 0)}

_PVP_LOCK = asyncio.Lock()

_WUXING_OVERCOMES = {"moc":"tho", "tho":"thuy", "thuy":"hoa", "hoa":"kim", "kim":"moc"}
_WUXING_LABEL = {"kim":"Kim", "moc":"Mộc", "thuy":"Thủy", "hoa":"Hỏa", "tho":"Thổ"}

def _turn_damage_multiplier(turn_no:int) -> int:
    turn=max(1,int(turn_no or 1))
    if turn>100: return 10
    if turn>75: return 4
    if turn>50: return 2
    return 1


async def _pvp_wuxing_multiplier(db, defender_id:int, skill):
    """Khắc chế Ngũ Hành chỉ áp dụng cho sát thương kỹ năng PvP.
    Có cả hệ bị khắc và hệ khắc lại trong đa Linh Căn thì hai hiệu ứng triệt tiêu nhau.
    """
    he=str(skill['he_ky_nang'] or 'vo').strip().lower()
    if he not in _WUXING_OVERCOMES:
        return 1.0, ''
    roots={str(x['he']).strip().lower() for x in await db.get_linh_can_player(int(defender_id))}
    if not roots:
        return 1.0, ''
    weak=_WUXING_OVERCOMES[he]
    strong=next((k for k,v in _WUXING_OVERCOMES.items() if v==he), None)
    has_weak=weak in roots
    has_strong=strong in roots if strong else False
    pct=max(0.0,min(50.0,float(await db.get_cau_hinh_float('ngu_hanh_pvp_counter_percent',10.0))))/100.0
    if has_weak and has_strong:
        return 1.0, ' Ngũ Hành đa Linh Căn cân bằng khắc chế.'
    if has_weak:
        return 1.0+pct, f' {_WUXING_LABEL.get(he,he)} khắc {_WUXING_LABEL.get(weak,weak)}: sát thương +{pct*100:g}%.'
    if has_strong:
        return 1.0-pct, f' {_WUXING_LABEL.get(strong,strong)} khắc {_WUXING_LABEL.get(he,he)}: sát thương nhận -{pct*100:g}%.'
    return 1.0, ''
QUEUE_TTL = 30
TURN_SECONDS = 15

async def init_pvp(db):
    c=db._conn
    await c.executescript('''
    CREATE TABLE IF NOT EXISTS pvp_hang_cho(
      user_id INTEGER PRIMARY KEY,
      realm_order INTEGER NOT NULL,
      bat_dau_luc INTEGER NOT NULL,
      cap_nhat_luc INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_pvp_hang_cho_realm ON pvp_hang_cho(realm_order,cap_nhat_luc);

    CREATE TABLE IF NOT EXISTS pvp_tran_dau(
      battle_key TEXT PRIMARY KEY,
      player_1 INTEGER NOT NULL,
      player_2 INTEGER NOT NULL,
      hp_1 INTEGER NOT NULL,
      hp_1_max INTEGER NOT NULL,
      hp_2 INTEGER NOT NULL,
      hp_2_max INTEGER NOT NULL,
      noi_nang_1 INTEGER NOT NULL,
      noi_nang_1_max INTEGER NOT NULL,
      noi_nang_2 INTEGER NOT NULL,
      noi_nang_2_max INTEGER NOT NULL,
      turn_user_id INTEGER NOT NULL,
      turn_no INTEGER NOT NULL DEFAULT 1,
      turn_deadline INTEGER NOT NULL,
      first_reason TEXT NOT NULL DEFAULT '',
      log_json TEXT NOT NULL DEFAULT '[]',
      trang_thai TEXT NOT NULL DEFAULT 'active',
      winner_id INTEGER,
      loser_id INTEGER,
      reward_json TEXT NOT NULL DEFAULT '{}',
      created_at INTEGER NOT NULL,
      finished_at INTEGER NOT NULL DEFAULT 0,
      timeout_count_1 INTEGER NOT NULL DEFAULT 0,
      timeout_count_2 INTEGER NOT NULL DEFAULT 0,
      result_seen_1 INTEGER NOT NULL DEFAULT 0,
      result_seen_2 INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX IF NOT EXISTS idx_pvp_player1 ON pvp_tran_dau(player_1,trang_thai);
    CREATE INDEX IF NOT EXISTS idx_pvp_player2 ON pvp_tran_dau(player_2,trang_thai);

    CREATE TABLE IF NOT EXISTS lich_su_doi_chien(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      battle_key TEXT NOT NULL UNIQUE,
      player_1 INTEGER NOT NULL,
      player_2 INTEGER NOT NULL,
      winner_id INTEGER NOT NULL,
      loser_id INTEGER NOT NULL,
      so_luot INTEGER NOT NULL DEFAULT 0,
      ly_do_di_truoc TEXT NOT NULL DEFAULT '',
      phan_thuong_json TEXT NOT NULL DEFAULT '{}',
      log_json TEXT NOT NULL DEFAULT '[]',
      created_at INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_lich_su_doi_chien_p1 ON lich_su_doi_chien(player_1,created_at DESC);
    CREATE INDEX IF NOT EXISTS idx_lich_su_doi_chien_p2 ON lich_su_doi_chien(player_2,created_at DESC);
    CREATE TABLE IF NOT EXISTS pvp_vat_pham_cau_hinh(
      vp_id INTEGER PRIMARY KEY,
      hieu_ung TEXT NOT NULL,
      gia_tri_co_dinh INTEGER NOT NULL DEFAULT 0,
      gia_tri_percent REAL NOT NULL DEFAULT 0,
      is_active INTEGER NOT NULL DEFAULT 1,
      FOREIGN KEY(vp_id) REFERENCES vat_pham_dinh_nghia(id_vp)
    );
    ''')
    cols={r['name'] for r in await (await c.execute('PRAGMA table_info(pvp_tran_dau)')).fetchall()}
    for col in ('timeout_count_1','timeout_count_2','result_seen_1','result_seen_2'):
        if col not in cols:
            await c.execute(f'ALTER TABLE pvp_tran_dau ADD COLUMN {col} INTEGER NOT NULL DEFAULT 0')
    # V25: vật phẩm dùng trong PvP đọc từ bảng cấu hình; có thể mở rộng bằng DB.
    for key,effect,pct in [('hoi_mau_dan','hp',0.30),('hoi_nguyen_dan','noi_nang',0.30)]:
        row=await (await c.execute('SELECT id_vp FROM vat_pham_dinh_nghia WHERE key=?',(key,))).fetchone()
        if row:
            await c.execute('INSERT OR IGNORE INTO pvp_vat_pham_cau_hinh(vp_id,hieu_ung,gia_tri_percent,is_active) VALUES(?,?,?,1)',(int(row['id_vp']),effect,pct))
    await c.executemany('INSERT OR IGNORE INTO cau_hinh(key,value) VALUES(?,?)',[
        ('pvp_match_realm_diff','1'),('pvp_turn_seconds','15'),('pvp_currency_steal_percent','0.10'),('pvp_fate_threshold','10'),('pvp_timeout_forfeit_count','3')
    ])
    await c.commit()

async def _realm_order(db,p):
    r=await db.def_fetchone('SELECT realm_order FROM cultivation_realm WHERE id=?',(int(p['cultivation_realm_id'] or 1),))
    return int(r['realm_order'] if r else 1)


async def _active_battle(db,user_id):
    return await (await db._conn.execute("SELECT * FROM pvp_tran_dau WHERE trang_thai='active' AND (player_1=? OR player_2=?) ORDER BY created_at DESC LIMIT 1",(user_id,user_id))).fetchone()

async def _finished_unseen_battle(db,user_id):
    return await (await db._conn.execute('''SELECT * FROM pvp_tran_dau WHERE trang_thai='finished' AND finished_at>=? AND
      ((player_1=? AND COALESCE(result_seen_1,0)=0) OR (player_2=? AND COALESCE(result_seen_2,0)=0))
      ORDER BY finished_at DESC LIMIT 1''',(int(time.time())-300,user_id,user_id))).fetchone()

async def _mark_result_seen(db,b,user_id):
    if not b:return
    mine=1 if int(user_id)==int(b['player_1']) else 2
    await db._conn.execute(f'UPDATE pvp_tran_dau SET result_seen_{mine}=1 WHERE battle_key=?',(b['battle_key'],))
    await db._conn.commit()

async def _eligible(db,p):
    if not p or int(p['is_retreating'] or 0): return False
    if await ly_do_cam_chien_dau(db,int(p['user_id'])): return False
    if await db.get_chien_dau_state(int(p['user_id'])): return False
    bc=await (await db._conn.execute('SELECT tang FROM bicanh_state WHERE user_id=?',(int(p['user_id']),))).fetchone()
    if bc and int(bc['tang'] or 0)>0: return False
    if await _active_battle(db,int(p['user_id'])): return False
    return True

async def start_search(db,user_id):
    async with _PVP_LOCK:
        p=await db.get_player(user_id)
        cam=await ly_do_cam_chien_dau(db,user_id)
        if cam: return {'ok':False,'message':cam}
        if not await _eligible(db,p): return {'ok':False,'message':'Hiện tại không thể tìm đối thủ.'}
        now=int(time.time()); ro=await _realm_order(db,p)
        await db._conn.execute('DELETE FROM pvp_hang_cho WHERE cap_nhat_luc<?',(now-QUEUE_TTL,))
        existing=await (await db._conn.execute('SELECT * FROM pvp_hang_cho WHERE user_id=?',(user_id,))).fetchone()
        started=int(existing['bat_dau_luc']) if existing else now
        await db._conn.execute('INSERT OR REPLACE INTO pvp_hang_cho(user_id,realm_order,bat_dau_luc,cap_nhat_luc) VALUES(?,?,?,?)',(user_id,ro,started,now))
        diff=max(0,int(await db.get_cau_hinh_float('pvp_match_realm_diff',1)))
        cand=await (await db._conn.execute('''SELECT q.*,n.* FROM pvp_hang_cho q JOIN nguoi_choi n ON n.user_id=q.user_id
            WHERE q.user_id<>? AND q.cap_nhat_luc>=? AND ABS(q.realm_order-?)<=? ORDER BY q.bat_dau_luc ASC LIMIT 20''',(user_id,now-QUEUE_TTL,ro,diff))).fetchall()
        other=None; me_protected=await is_protected(db,p)
        for x in cand:
            if await _eligible(db,x) and await is_protected(db,x)==me_protected: other=x; break
        if not other:
            await db._conn.commit(); return {'ok':True,'status':'searching','started_at':started}
        battle=await _create_battle(db,p,other)
        await db._conn.execute('DELETE FROM pvp_hang_cho WHERE user_id IN (?,?)',(user_id,int(other['user_id'])))
        await db._conn.commit()
        return {'ok':True,'status':'matched','battle':await _battle_payload(db,battle,user_id)}

async def start_direct_battle(db,attacker_id,target_id):
    """V104 · Chiến Trường: khiêu chiến trực tiếp người chơi đứng gần trên cùng bản đồ."""
    async with _PVP_LOCK:
        p1=await db.get_player(int(attacker_id)); p2=await db.get_player(int(target_id))
        if not p1 or not p2: raise ValueError('Không tìm thấy đối thủ.')
        cam=await ly_do_cam_chien_dau(db,int(attacker_id))
        if cam: raise ValueError(cam)
        if not await _eligible(db,p1): raise ValueError('Bạn hiện không thể khiêu chiến (đang chiến đấu, Bế Quan hoặc ở Bí Cảnh).')
        if not await _eligible(db,p2): raise ValueError(f'{p2["ten"]} đang bận chiến đấu, không thể khiêu chiến.')
        if await is_protected(db,p2): raise ValueError(f'{p2["ten"]} đang được Bảo hộ tân thủ, không thể khiêu chiến.')
        if await is_protected(db,p1): raise ValueError('Bạn đang được Bảo hộ tân thủ nên chưa thể khiêu chiến người khác. Hãy vào Đối Chiến để gặp đạo hữu cùng được bảo hộ.')
        diff=max(0,int(await db.get_cau_hinh_float('chien_truong_pvp_realm_diff',await db.get_cau_hinh_float('pvp_match_realm_diff',1))))
        r1=await _realm_order(db,p1); r2=await _realm_order(db,p2)
        if abs(r1-r2)>diff: raise ValueError(f'Chênh lệch cảnh giới quá lớn (tối đa {diff} đại cảnh giới), Thiên Đạo không cho phép ra tay.')
        await db._conn.execute('DELETE FROM pvp_hang_cho WHERE user_id IN (?,?)',(int(attacker_id),int(target_id)))
        battle=await _create_battle(db,p1,p2)
        await db._conn.commit()
        return await _battle_payload(db,battle,int(attacker_id))

async def cancel_search(db,user_id):
    await db._conn.execute('DELETE FROM pvp_hang_cho WHERE user_id=?',(user_id,)); await db._conn.commit()
    return {'ok':True,'message':'Đã hủy tìm trận.'}

async def _create_battle(db,p1,p2):
    s1=await effective_stats(db,p1); s2=await effective_stats(db,p2)
    sp1=int(s1['toc_do']); sp2=int(s2['toc_do'])
    if sp1>sp2: first=int(p1['user_id']); reason=f'{p1["ten"]} có SPD cao hơn ({sp1} > {sp2}) nên đi trước.'
    elif sp2>sp1: first=int(p2['user_id']); reason=f'{p2["ten"]} có SPD cao hơn ({sp2} > {sp1}) nên đi trước.'
    else:
        r1=await _realm_order(db,p1); r2=await _realm_order(db,p2)
        t1=(r1,int(p1['cultivation_stage'] or 1)); t2=(r2,int(p2['cultivation_stage'] or 1))
        if t1>t2: first=int(p1['user_id']); reason=f'SPD bằng nhau; {p1["ten"]} có tu vi cao hơn nên đi trước.'
        elif t2>t1: first=int(p2['user_id']); reason=f'SPD bằng nhau; {p2["ten"]} có tu vi cao hơn nên đi trước.'
        else:
            first=random.choice([int(p1['user_id']),int(p2['user_id'])]); nm=p1['ten'] if first==int(p1['user_id']) else p2['ten']; reason=f'SPD và tu vi bằng nhau; Thiên Đạo chọn ngẫu nhiên {nm} đi trước.'
    now=int(time.time()); sec=max(5,int(await db.get_cau_hinh_float('pvp_turn_seconds',TURN_SECONDS)))
    key='pvp_'+uuid.uuid4().hex
    # Không mang trạng thái combo/debuff từ trận cũ sang trận mới.
    await db._conn.execute('DELETE FROM chien_dau_hieu_ung WHERE user_id IN (?,?)',(int(p1['user_id']),int(p2['user_id'])))
    await db._conn.execute('DELETE FROM chien_dau_combo_state WHERE user_id IN (?,?)',(int(p1['user_id']),int(p2['user_id'])))
    await tp_skills.clear_state(db,int(p1['user_id']),int(p2['user_id']),commit=False)
    logs=[{'luot':0,'hanh_dong':'bat_dau','noi_dung':reason,'created_at':now}]
    await db._conn.execute('''INSERT INTO pvp_tran_dau(battle_key,player_1,player_2,hp_1,hp_1_max,hp_2,hp_2_max,noi_nang_1,noi_nang_1_max,noi_nang_2,noi_nang_2_max,turn_user_id,turn_no,turn_deadline,first_reason,log_json,created_at)
      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(key,int(p1['user_id']),int(p2['user_id']),int(s1['hp_max']),int(s1['hp_max']),int(s2['hp_max']),int(s2['hp_max']),int(s1['noi_nang']),int(s1['noi_nang_max']),int(s2['noi_nang']),int(s2['noi_nang_max']),first,1,now+sec,reason,json.dumps(logs,ensure_ascii=False),now))
    return await (await db._conn.execute('SELECT * FROM pvp_tran_dau WHERE battle_key=?',(key,))).fetchone()

async def _battle_payload(db,b,user_id):
    if not b:return None
    p1=await db.get_player(int(b['player_1'])); p2=await db.get_player(int(b['player_2']))
    mine=1 if int(user_id)==int(b['player_1']) else 2
    opp=p2 if mine==1 else p1
    return {'battle_key':b['battle_key'],'status':b['trang_thai'],'turn_no':int(b['turn_no']),'turn_user_id':int(b['turn_user_id']),
      'my_turn':int(b['turn_user_id'])==int(user_id) and b['trang_thai']=='active','deadline':int(b['turn_deadline']),'first_reason':b['first_reason'],
      'me':{'user_id':user_id,'ten':(p1['ten'] if mine==1 else p2['ten']),'hp':int(b[f'hp_{mine}']),'hp_max':int(b[f'hp_{mine}_max']),'noi_nang':int(b[f'noi_nang_{mine}']),'noi_nang_max':int(b[f'noi_nang_{mine}_max'])},
      'opponent':{'user_id':int(opp['user_id']),'ten':opp['ten'],'hp':int(b[f'hp_{2 if mine==1 else 1}']),'hp_max':int(b[f'hp_{2 if mine==1 else 1}_max'])},
      'logs':json.loads(b['log_json'] or '[]'),'winner_id':b['winner_id'],'loser_id':b['loser_id'],'reward':json.loads(b['reward_json'] or '{}'),
      'my_timeouts':int(b[f'timeout_count_{mine}'] or 0),'opponent_timeouts':int(b[f'timeout_count_{2 if mine==1 else 1}'] or 0)}

async def search_status(db,user_id):
    async with _PVP_LOCK:
        b=await _active_battle(db,user_id)
        if b:
            b=await _process_timeout_locked(db,b)
            return {'status':'matched' if b['trang_thai']=='active' else 'finished','battle':await _battle_payload(db,b,user_id)}
        finished=await _finished_unseen_battle(db,user_id)
        if finished:
            payload=await _battle_payload(db,finished,user_id)
            # Không đánh dấu đã xem ngay khi poll; chỉ đánh dấu khi client bấm X đóng kết quả.
            return {'status':'finished','battle':payload}
        now=int(time.time()); q=await (await db._conn.execute('SELECT * FROM pvp_hang_cho WHERE user_id=?',(user_id,))).fetchone()
        if q:
            if now-int(q['cap_nhat_luc'])>QUEUE_TTL:
                await db._conn.execute('DELETE FROM pvp_hang_cho WHERE user_id=?',(user_id,)); await db._conn.commit(); return {'status':'idle'}
            await db._conn.execute('UPDATE pvp_hang_cho SET cap_nhat_luc=? WHERE user_id=?',(now,user_id)); await db._conn.commit()
            return {'status':'searching','started_at':int(q['bat_dau_luc'])}
        return {'status':'idle'}

async def _append_log(db,b,entry):
    logs=json.loads(b['log_json'] or '[]'); logs.append(entry)
    await db._conn.execute('UPDATE pvp_tran_dau SET log_json=? WHERE battle_key=?',(json.dumps(logs,ensure_ascii=False),b['battle_key']))

async def _process_timeout_locked(db,b):
    if not b or b['trang_thai']!='active': return b
    now=int(time.time())
    if now<int(b['turn_deadline']): return b
    uid=int(b['turn_user_id'])
    mine=1 if uid==int(b['player_1']) else 2
    limit=max(1,int(await db.get_cau_hinh_float('pvp_timeout_forfeit_count',3)))
    count=int(b[f'timeout_count_{mine}'] or 0)+1
    await db._conn.execute(f'UPDATE pvp_tran_dau SET timeout_count_{mine}=? WHERE battle_key=?',(count,b['battle_key']))
    p=await db.get_player(uid)
    if count>=limit:
        other=int(b['player_2']) if uid==int(b['player_1']) else int(b['player_1'])
        await _append_log(db,b,{'luot':int(b['turn_no']),'nguon':uid,'hanh_dong':'xu_thua_timeout','noi_dung':f'⏱️ {p["ten"]} đã hết thời gian thao tác {count}/{limit} lần và bị xử thua.','created_at':now})
        fresh=await (await db._conn.execute('SELECT * FROM pvp_tran_dau WHERE battle_key=?',(b['battle_key'],))).fetchone()
        await _finish_locked(db,fresh,other,uid)
        await db._conn.commit()
    else:
        # Hai lần đầu vẫn tự động đánh thường; lần thứ ba bị xử thua ngay.
        fresh=await (await db._conn.execute('SELECT * FROM pvp_tran_dau WHERE battle_key=?',(b['battle_key'],))).fetchone()
        await _do_normal_locked(db,fresh,uid,auto=True)
    return await (await db._conn.execute('SELECT * FROM pvp_tran_dau WHERE battle_key=?',(b['battle_key'],))).fetchone()

async def _next_turn(db,b,actor_id):
    other=int(b['player_2']) if int(actor_id)==int(b['player_1']) else int(b['player_1'])
    sec=max(5,int(await db.get_cau_hinh_float('pvp_turn_seconds',TURN_SECONDS)))
    await db._conn.execute('UPDATE pvp_tran_dau SET turn_user_id=?,turn_no=turn_no+1,turn_deadline=? WHERE battle_key=?',(other,int(time.time())+sec,b['battle_key']))

async def _pvp_turn_effects_locked(db,b,user_id):
    """Xử lý DOT/khống chế đầu lượt PvP. Trả `(battle, handled)`.

    `handled=True` nghĩa là lượt đã bị kết thúc do chết bởi DOT hoặc bị khống chế.
    """
    if not b or b['trang_thai']!='active' or int(b['turn_user_id'])!=int(user_id):
        return b,False
    mine=1 if int(user_id)==int(b['player_1']) else 2
    enemy=2 if mine==1 else 1
    enemy_id=int(b[f'player_{enemy}'])
    target=pvp_target_key(str(b['battle_key']),int(user_id))
    owner=await db.get_player(enemy_id)
    owner_stats=await effective_stats(db,owner) if owner else {'atk':1}
    tick=await process_target_effects(db,enemy_id,target,int(b[f'hp_{mine}']),int(owner_stats.get('atk',1)))
    new_hp=int(tick.get('target_hp',b[f'hp_{mine}']))
    if new_hp!=int(b[f'hp_{mine}']):
        await db._conn.execute(f'UPDATE pvp_tran_dau SET hp_{mine}=? WHERE battle_key=?',(new_hp,b['battle_key']))
    if tick.get('log'):
        actor=await db.get_player(user_id)
        await _append_log(db,b,{'luot':int(b['turn_no']),'nguon':enemy_id,'hanh_dong':'hieu_ung_ky_nang',
          'noi_dung':f"☯ Hiệu ứng trên {actor['ten'] if actor else user_id}: "+' '.join(tick['log']),'created_at':int(time.time())})
    fresh=await (await db._conn.execute('SELECT * FROM pvp_tran_dau WHERE battle_key=?',(b['battle_key'],))).fetchone()
    if new_hp<=0:
        await _finish_locked(db,fresh,enemy_id,int(user_id)); await db._conn.commit()
        return await (await db._conn.execute('SELECT * FROM pvp_tran_dau WHERE battle_key=?',(b['battle_key'],))).fetchone(),True
    # Bị động khống chế đặt cờ 'bi_khong_che' lên người bị đánh; hiệu ứng (Choáng, Đóng Băng) qua tick.
    # Vừa mất lượt vì khống chế thì miễn khống chế ở lượt kế tiếp (stun_immune, giảm khi tự ra đòn).
    me_state=await tp_skills.load_state(db,user_id)
    stunned=bool(tick.get('stunned') or me_state.pop('bi_khong_che',0))
    if stunned and me_state.get('stun_immune',0)>0:
        stunned=False
        actor=await db.get_player(user_id)
        await _append_log(db,fresh,{'luot':int(fresh['turn_no']),'nguon':enemy_id,'hanh_dong':'khang_khong_che',
          'noi_dung':f"💢 {actor['ten'] if actor else user_id} vừa thoát khống chế, kháng hiệu ứng khống chế lượt này.",'created_at':int(time.time())})
    elif stunned:
        me_state['stun_immune']=1
    await tp_skills.save_state(db,user_id,me_state,commit=False)
    if stunned:
        actor=await db.get_player(user_id)
        await _append_log(db,fresh,{'luot':int(fresh['turn_no']),'nguon':enemy_id,'hanh_dong':'khong_che',
          'noi_dung':f"🌀 {actor['ten'] if actor else user_id} bị khống chế và mất lượt.",'created_at':int(time.time())})
        await db.giam_hoi_chieu_ky_nang_mot_luot(user_id)
        fresh=await (await db._conn.execute('SELECT * FROM pvp_tran_dau WHERE battle_key=?',(b['battle_key'],))).fetchone()
        await _next_turn(db,fresh,user_id); await db._conn.commit()
        return await (await db._conn.execute('SELECT * FROM pvp_tran_dau WHERE battle_key=?',(b['battle_key'],))).fetchone(),True
    await db._conn.commit()
    return fresh,False

async def _pvp_passives_locked(db,b,user_id):
    """Kỹ năng bị động của người đang tới lượt tự thi triển khi hết hồi chiêu (như khi đánh quái).

    Gây sát thương / hồi máu / buff (làm mới, không cộng dồn) / khống chế. Khống chế đặt cờ 'bi_khong_che' lên đối thủ:
    đối thủ mất lượt kế tiếp, trừ khi vừa bị khống chế (stun_immune). Trả `(battle, handled)`; handled=True khi trận kết thúc.
    """
    mine=1 if int(user_id)==int(b['player_1']) else 2; enemy=2 if mine==1 else 1; enemy_id=int(b[f'player_{enemy}'])
    p=await db.get_player(user_id); ep=await db.get_player(enemy_id)
    if not p or not ep: return b,False
    st=await effective_stats(db,p); est=await effective_stats(db,ep); realm=await _realm_order(db,p)
    rows=[r for r in await db.get_ky_nang_da_hoc_db(user_id,chi_trang_bi=True) if int(r['loai_kn'] or 0)==1 and int(r['da_trang_bi'] or 0)]
    if not rows: return b,False
    mult=_turn_damage_multiplier(int(b['turn_no'])); buffs=_pvp_buffs(b,mine)
    hp_me=int(b[f'hp_{mine}']); hp_max=int(b[f'hp_{mine}_max']); hp_en=int(b[f'hp_{enemy}']); stt_en=None; logs=[]
    for sk in rows:
        if realm-1<int(sk['canh_gioi_yeu_cau'] or 0) or not await db.co_the_hoc_ky_nang_linh_can(user_id,sk): continue
        if int(sk.get('hoi_chieu_con_lai') or 0)>0: continue
        atk=min(config.MAX_ATK,st['atk']+buffs['atk']); df=min(config.MAX_DEF,st['def']+buffs['def']); spd=st['toc_do']+buffs['speed']
        sources={'atk':atk,'def':df,'hp':st['hp_max'],'toc_do':spd,'speed':spd,'may_man':st['may_man'],'noi_nang':int(b[f'noi_nang_{mine}'])}
        value=max(0,int(db.tinh_gia_tri_ky_nang(sk,sources)*await db.lay_he_so_uy_luc_linh_can(user_id,sk)/100)); kind=int(sk['kha_nang'])
        dealt=0
        if kind==0:
            en_def=max(0,min(config.MAX_DEF,int(est['def']+float(b[f'buff_def_{enemy}']))))
            en_def=max(0,int(en_def*await target_def_multiplier(db,user_id,pvp_target_key(str(b['battle_key']),enemy_id))))
            dealt=(giam_theo_phong_thu(value,en_def)+int(st.get('sat_thuong_chuan',0)))*mult; hp_en=max(0,hp_en-dealt)
            logs.append(f"🌟 Bị động {sk['ten']} gây {dealt:,} sát thương.")
        elif kind==1:
            heal=min(hp_max-hp_me,value); hp_me+=max(0,heal); logs.append(f"🌟 Bị động {sk['ten']} hồi {max(0,heal):,} HP.")
        elif kind in (2,3):
            res,desc=buff_effect(kind,sk,value,buffs,{'atk':st['atk'],'def':st['def'],'hp':hp_me,'hp_max':hp_max,
                                                      'noi_nang':int(b[f'noi_nang_{mine}']),'noi_nang_max':int(b[f'noi_nang_{mine}_max'])})
            buffs.update({k:v for k,v in res.items() if k in buffs}); hp_me=int(res.get('hp',hp_me))
            if 'noi_nang' in res: await db._conn.execute(f'UPDATE pvp_tran_dau SET noi_nang_{mine}=? WHERE battle_key=?',(int(res['noi_nang']),b['battle_key']))
            logs.append(f"🌟 Bị động {sk['ten']}: {desc}.")
        else:
            stt_en=stt_en if stt_en is not None else await tp_skills.load_state(db,enemy_id)
            if stt_en.get('stun_immune',0)>0 or stt_en.get('bi_khong_che'):
                logs.append(f"🌟 Bị động {sk['ten']}: {ep['ten']} kháng khống chế.")
            else:
                stt_en['bi_khong_che']=1; logs.append(f"🌟 Bị động {sk['ten']}: {ep['ten']} sẽ mất lượt kế tiếp.")
        await db.danh_dau_da_dung_ky_nang(user_id,sk['key'],sk.get('hoi_chieu'))
        await gain_skill_usage(db,user_id,str(sk['key']),dealt,base_exp=10)
        if hp_en<=0: break
    if not logs: return b,False
    cols={**buff_columns(buffs,f'_{mine}'),f'hp_{mine}':hp_me,f'hp_{enemy}':hp_en}
    await db._conn.execute('UPDATE pvp_tran_dau SET '+','.join(f'{k}=?' for k in cols)+' WHERE battle_key=?',tuple(cols.values())+(b['battle_key'],))
    if stt_en is not None: await tp_skills.save_state(db,enemy_id,stt_en,commit=False)
    fresh=await (await db._conn.execute('SELECT * FROM pvp_tran_dau WHERE battle_key=?',(b['battle_key'],))).fetchone()
    await _append_log(db,fresh,{'luot':int(fresh['turn_no']),'nguon':user_id,'hanh_dong':'bi_dong','noi_dung':f"{p['ten']}: "+' '.join(logs),'created_at':int(time.time())})
    if hp_en<=0:
        await _finish_locked(db,fresh,user_id,enemy_id); await db._conn.commit()
        return await (await db._conn.execute('SELECT * FROM pvp_tran_dau WHERE battle_key=?',(b['battle_key'],))).fetchone(),True
    await db._conn.commit()
    return await (await db._conn.execute('SELECT * FROM pvp_tran_dau WHERE battle_key=?',(b['battle_key'],))).fetchone(),False

async def _do_normal_locked(db,b,user_id,auto=False):
    if int(b['turn_user_id'])!=int(user_id): raise ValueError('Chưa tới lượt của bạn.')
    b,handled=await _pvp_turn_effects_locked(db,b,user_id)
    if handled:return
    b,handled=await _pvp_passives_locked(db,b,user_id)
    if handled:return
    mine=1 if int(user_id)==int(b['player_1']) else 2; enemy=2 if mine==1 else 1
    p=await db.get_player(user_id); ep=await db.get_player(int(b[f'player_{enemy}'])); st=await effective_stats(db,p); est=await effective_stats(db,ep)
    enemy_id=int(ep['user_id']); my_max=int(b[f'hp_{mine}_max']); en_max=int(b[f'hp_{enemy}_max'])
    # Kỹ năng Đại Đạo (Thiên Phú) của cả hai bên; trạng thái từng người lưu ở nguoi_choi.tp_trang_thai.
    sk_me=await tp_skills.combat_skills(db,user_id); sk_en=await tp_skills.combat_skills(db,enemy_id)
    stt_me=await tp_skills.load_state(db,user_id); stt_en=await tp_skills.load_state(db,enemy_id); tp_log=[]
    my_cur,burn=tp_skills.turn_tick(sk_me,stt_me,int(b[f'hp_{mine}']),my_max,tp_log)
    en_cur=max(0,int(b[f'hp_{enemy}'])-burn)
    out_mult=tp_skills.out_damage_mult(sk_me,stt_me,my_cur,my_max); forced=tp_skills.kiem_y_ready(sk_me,stt_me)
    atk=max(1,min(config.MAX_ATK,int(st['atk']+float(b[f'buff_atk_{mine}']))))
    defense=max(0,min(config.MAX_DEF,int(est['def']+float(b[f'buff_def_{enemy}']))))
    defense=max(0,int(defense*await target_def_multiplier(db,user_id,pvp_target_key(str(b['battle_key']),int(ep['user_id'])))))
    cd=max(1.0,float(st['sat_thuong_bao_kich'])+float(b[f'buff_crit_damage_{mine}']))
    def one_hit(force=False):
        cr=chance_with_luck(float(st['ti_le_bao_kich'])+float(b[f'buff_crit_rate_{mine}']),st['may_man'],.95)
        crit=force or random.random()<cr; dmg=giam_theo_phong_thu(atk,tp_skills.ignore_defense(sk_me,defense,crit)); dmg=(max(1,int(dmg*(cd if crit else 1.0)*out_mult))+int(st.get('sat_thuong_chuan',0)))*_turn_damage_multiplier(int(b['turn_no'])); return dmg,crit
    total=0; hit_logs=[]; d,c=one_hit(forced); total+=d; hit_logs.append((d,c))
    combo=roll_with_luck(float(st.get('lien_kich',0))/100.0,st['may_man'])
    if combo:
        d2,c2=one_hit(); total+=d2; hit_logs.append((d2,c2))
    total+=tp_skills.extra_strike(sk_me,hit_logs[0][0],tp_log)
    total+=tp_skills.outgoing_bonus(sk_me,stt_me,hit_logs,forced,en_cur,en_max,False,tp_log,pvp=True)
    if tp_skills.pvp_pet_enabled(sk_me):      # Thú Đạo: Linh Thú cùng ra đòn trong PvP
        _php,pet_act=await pet_combat_attack(db,user_id,max(1,en_cur),defense)
        if pet_act:
            mult=_turn_damage_multiplier(int(b['turn_no'])); pet_dmg=int(pet_act['damage'])*mult; total+=pet_dmg
            tp_log.append(pet_act['text'] if mult==1 else f"🐾 {pet_act['pet']} gây {pet_dmg:,} sát thương ⚠️ Cuồng Bạo x{mult}.")
    tp_skills.apply_burn(sk_me,stt_me,total,tp_log)
    has_pet_en=bool('the_than' in sk_en and await has_active_pet(db,enemy_id))
    total,tp_reflect=tp_skills.reduce_incoming(sk_en,stt_en,total,tp_log,has_pet_en)
    hp=max(0,en_cur-total); now=int(time.time())
    hp=tp_skills.second_wind(sk_en,stt_en,hp,en_max,tp_log); tp_skills.after_hit(sk_en,stt_en,hp,en_max,tp_log)
    immortal=False
    if hp<=0 and roll_with_luck(float(est.get('bat_tu',0))/100.0,est['may_man']): hp=1; immortal=True
    # Phản đòn dựa trên DEF của người bị đánh.
    reflected=max(0,int(defense*float(est.get('phan_don',0))/100.0))*_turn_damage_multiplier(int(b['turn_no']))+tp_reflect; myhp=max(0,my_cur-reflected)
    myhp=tp_skills.second_wind(sk_me,stt_me,myhp,my_max,tp_log)
    if myhp<=0 and reflected>0 and roll_with_luck(float(st.get('bat_tu',0))/100.0,st['may_man']): myhp=1
    heal=min(max(0,my_max-myhp),max(0,int(total*(float(st.get('hut_mau',0))+tp_skills.out_lifesteal(stt_me))/100.0))+tp_skills.crit_lifesteal(sk_me,hit_logs)); myhp+=heal
    stunned=hp>0 and myhp>0 and tp_skills.roll_stun(sk_me,True,stt_en)
    mana=int(b[f'noi_nang_{mine}']); mana_max=int(b[f'noi_nang_{mine}_max']); mregen=min(max(0,mana_max-mana),max(0,int(total*float(st.get('hut_noi_nang',0))/100.0))); mana+=mregen
    await db._conn.execute(f'UPDATE pvp_tran_dau SET hp_{enemy}=?,hp_{mine}=?,noi_nang_{mine}=? WHERE battle_key=?',(hp,myhp,mana,b['battle_key']))
    await tp_skills.save_state(db,user_id,stt_me,commit=False); await tp_skills.save_state(db,enemy_id,stt_en,commit=False)
    prefix=(f'⏱️ Hết 15 giây, {p["ten"]} tự động đánh thường' if auto else f'⚔️ {p["ten"]} đánh thường')
    txt=prefix+f' gây tổng {total:,} sát thương'+(' (Liên kích).' if combo else '.')
    if immortal: txt+=' Đối thủ kích hoạt Bất Tử và còn 1 HP.'
    if reflected: txt+=f' Phản đòn {reflected:,}.'
    if heal: txt+=f' Hút {heal:,} HP.'
    if mregen: txt+=f' Hút {mregen:,} Nội năng.'
    if tp_log: txt+=' '+' '.join(tp_log)
    if stunned: txt+=f' ☸️ Độ Hóa: {ep["ten"]} bị khống chế và mất lượt.'
    await _append_log(db,b,{'luot':int(b['turn_no']),'nguon':user_id,'hanh_dong':'danh_thuong_tu_dong' if auto else 'tan_cong','sat_thuong':total,'noi_dung':txt,'created_at':now})
    if hp<=0: await _finish_locked(db,b,user_id,int(ep['user_id']))
    elif myhp<=0: await _finish_locked(db,b,int(ep['user_id']),user_id)
    elif stunned:
        sec=max(5,int(await db.get_cau_hinh_float('pvp_turn_seconds',TURN_SECONDS)))
        await db._conn.execute('UPDATE pvp_tran_dau SET turn_user_id=?,turn_no=turn_no+2,turn_deadline=? WHERE battle_key=?',(user_id,int(time.time())+sec,b['battle_key']))
    else:
        b2=await (await db._conn.execute('SELECT * FROM pvp_tran_dau WHERE battle_key=?',(b['battle_key'],))).fetchone(); await _next_turn(db,b2,user_id)
    await db._conn.commit()

async def pvp_normal(db,user_id):
    async with _PVP_LOCK:
        b=await _active_battle(db,user_id)
        if not b:return {'ok':False,'message':'Không có trận đối chiến đang diễn ra.'}
        b=await _process_timeout_locked(db,b)
        if b['trang_thai']!='active': return {'ok':True,'battle':await _battle_payload(db,b,user_id)}
        try: await _do_normal_locked(db,b,user_id,False)
        except ValueError as e:return {'ok':False,'message':str(e)}
        nb=await (await db._conn.execute('SELECT * FROM pvp_tran_dau WHERE battle_key=?',(b['battle_key'],))).fetchone()
        return {'ok':True,'battle':await _battle_payload(db,nb,user_id)}

async def pvp_skills(db,user_id):
    b=await _active_battle(db,user_id)
    if not b:return []
    mine=1 if int(user_id)==int(b['player_1']) else 2
    rows=await db.get_ky_nang_da_hoc_db(user_id,chi_trang_bi=True); out=[]
    for r in rows:
        if str(r.get('phan_loai') or '') not in ('chu_dong','than_thong') or not int(r['da_trang_bi'] or 0):continue
        cd=await db.get_hoi_chieu_ky_nang(user_id,r['key'])
        out.append({'key':r['key'],'ten':r['ten'],'kha_nang':int(r['kha_nang']),'chi_so':r['chi_so_su_dung'],'thong_so':r['thong_so'],'noinang':int(r['noinang']),'hoi_chieu':int(r['hoi_chieu']),'cooldown_left':int(cd['con_lai']),'he_ky_nang':str(r['he_ky_nang'] or 'vo'),'phan_loai':r.get('phan_loai'),'phan_loai_ten':r.get('phan_loai_ten'),'cap_do':int(r.get('cap_do') or 1),'bac_linh_ngo_ten':r.get('bac_linh_ngo_ten'),'usable':int(b[f'noi_nang_{mine}'])>=int(r['noinang']) and cd['san_sang']})
    return out

async def pvp_skill(db,user_id,key):
    async with _PVP_LOCK:
        b=await _active_battle(db,user_id)
        if not b:return {'ok':False,'message':'Không có trận đối chiến đang diễn ra.'}
        b=await _process_timeout_locked(db,b)
        if b['trang_thai']!='active':return {'ok':True,'battle':await _battle_payload(db,b,user_id)}
        if int(b['turn_user_id'])!=int(user_id):return {'ok':False,'message':'Chưa tới lượt của bạn.'}
        b,handled=await _pvp_turn_effects_locked(db,b,user_id)
        if handled:return {'ok':True,'battle':await _battle_payload(db,b,user_id),'message':'Hiệu ứng kỹ năng đã xử lý lượt này.'}
        b,handled=await _pvp_passives_locked(db,b,user_id)
        if handled:return {'ok':True,'battle':await _battle_payload(db,b,user_id),'message':'Kỹ năng bị động đã kết thúc trận.'}
        rows=await db.get_ky_nang_da_hoc_db(user_id,chi_trang_bi=True); sk=next((r for r in rows if r['key']==key and str(r.get('phan_loai') or '') in ('chu_dong','than_thong') and int(r['da_trang_bi'] or 0)==1),None)
        if not sk:return {'ok':False,'message':'Kỹ năng không hợp lệ.'}
        mine=1 if int(user_id)==int(b['player_1']) else 2; enemy=2 if mine==1 else 1
        cd=await db.get_hoi_chieu_ky_nang(user_id,key)
        if not cd['san_sang']:return {'ok':False,'message':f"Kỹ năng còn hồi {cd['con_lai']} lượt."}
        cost=int(sk['noinang']); energy=int(b[f'noi_nang_{mine}'])
        if energy<cost:return {'ok':False,'message':'Không đủ nội năng.'}
        p=await db.get_player(user_id); ep=await db.get_player(int(b[f'player_{enemy}'])); st=await effective_stats(db,p); est=await effective_stats(db,ep)
        enemy_id=int(ep['user_id']); en_max=int(b[f'hp_{enemy}_max'])
        sk_me=await tp_skills.combat_skills(db,user_id); sk_en=await tp_skills.combat_skills(db,enemy_id)
        stt_me=await tp_skills.load_state(db,user_id); stt_en=await tp_skills.load_state(db,enemy_id); tp_log=[]
        my_cur,burn=tp_skills.turn_tick(sk_me,stt_me,int(b[f'hp_{mine}']),int(b[f'hp_{mine}_max']),tp_log)
        if my_cur!=int(b[f'hp_{mine}']) or burn:
            await db._conn.execute(f'UPDATE pvp_tran_dau SET hp_{mine}=?,hp_{enemy}=? WHERE battle_key=?',(my_cur,max(0,int(b[f'hp_{enemy}'])-burn),b['battle_key']))
            b=await (await db._conn.execute('SELECT * FROM pvp_tran_dau WHERE battle_key=?',(b['battle_key'],))).fetchone()
        out_mult=tp_skills.out_damage_mult(sk_me,stt_me,int(b[f'hp_{mine}']),int(b[f'hp_{mine}_max']))
        has_pet_en=bool('the_than' in sk_en and await has_active_pet(db,enemy_id))
        tp_reflect=0; kc_ok=False
        sources={'atk':min(config.MAX_ATK,st['atk']+float(b[f'buff_atk_{mine}'])),'def':min(config.MAX_DEF,st['def']+float(b[f'buff_def_{mine}'])),'hp':st['hp_max'],'speed':st['toc_do']+float(b[f'buff_speed_{mine}']),'toc_do':st['toc_do']+float(b[f'buff_speed_{mine}']),'noi_nang':energy,'may_man':st['may_man']}
        value=max(0,int(db.tinh_gia_tri_ky_nang(sk,sources))); kind=int(sk['kha_nang']); now=int(time.time()); log=''; progression_damage=0
        updates={f'noi_nang_{mine}':energy-cost}
        if kind==0:
            target=pvp_target_key(str(b['battle_key']),int(b[f'player_{enemy}']))
            enemy_def=max(0,min(config.MAX_DEF,int(est['def']+float(b[f'buff_def_{enemy}']))))
            enemy_def=max(0,int(enemy_def*await target_def_multiplier(db,user_id,target)))
            raw_dmg=giam_theo_phong_thu(value,enemy_def)+int(st.get('sat_thuong_chuan',0))
            wuxing_mult,wuxing_log=await _pvp_wuxing_multiplier(db,int(b[f'player_{enemy}']),sk)
            combo_mult,combo_logs=await combo_multiplier(db,user_id,sk,target=target)
            wuxing_mult=tp_skills.wuxing_guard(sk_me,sk_en,wuxing_mult)
            dmg=max(1,int(round(raw_dmg*wuxing_mult*combo_mult*out_mult*tp_skills.skill_damage_mult(sk_me))))*_turn_damage_multiplier(int(b['turn_no']))
            dmg,tp_reflect=tp_skills.reduce_incoming(sk_en,stt_en,dmg,tp_log,has_pet_en); progression_damage=dmg; enemy_hp=max(0,int(b[f'hp_{enemy}'])-dmg)
            enemy_hp=tp_skills.second_wind(sk_en,stt_en,enemy_hp,en_max,tp_log); tp_skills.after_hit(sk_en,stt_en,enemy_hp,en_max,tp_log)
            immortal=False
            if enemy_hp<=0 and roll_with_luck(float(est.get('bat_tu',0))/100.0,est.get('may_man',0)): enemy_hp=1; immortal=True
            updates[f'hp_{enemy}']=enemy_hp
            reflected=max(0,int(enemy_def*float(est.get('phan_don',0))/100.0))*_turn_damage_multiplier(int(b['turn_no']))+tp_reflect; myhp=max(0,int(b[f'hp_{mine}'])-reflected)
            if myhp<=0 and reflected and roll_with_luck(float(st.get('bat_tu',0))/100.0,st.get('may_man',0)): myhp=1
            heal=min(max(0,int(b[f'hp_{mine}_max'])-myhp),max(0,int(dmg*(float(st.get('hut_mau',0))+tp_skills.out_lifesteal(stt_me)+tp_skills.skill_lifesteal(sk_me))/100.0))); updates[f'hp_{mine}']=myhp+heal
            mregen=min(max(0,int(b[f'noi_nang_{mine}_max'])-(energy-cost)),max(0,int(dmg*float(st.get('hut_noi_nang',0))/100.0))); updates[f'noi_nang_{mine}']=energy-cost+mregen
            effect_logs=await apply_skill_effects(db,user_id,sk,target=target)
            log=f'✨ {p["ten"]} dùng {sk["ten"]}, gây {dmg:,} sát thương.'+wuxing_log+(' '+' '.join(combo_logs) if combo_logs else '')+(' '+' '.join(effect_logs) if effect_logs else '')+(f' Hút {heal:,} HP.' if heal else '')+(f' Hút {mregen:,} Nội năng.' if mregen else '')+(f' Phản đòn {reflected:,}.' if reflected else '')+(' Đối thủ kích hoạt Bất Tử.' if immortal else '')
        elif kind==1:
            nh=min(int(b[f'hp_{mine}_max']),int(b[f'hp_{mine}'])+value); updates[f'hp_{mine}']=nh; log=f'💚 {p["ten"]} dùng {sk["ten"]}, hồi {nh-int(b[f"hp_{mine}"]):,} HP.'
        elif kind in (2,3):
            # Buff chỉ làm mới lên mức mạnh nhất, không cộng dồn theo số lần dùng.
            res,desc=buff_effect(kind,sk,value,_pvp_buffs(b,mine),{'atk':st['atk'],'def':st['def'],'hp':int(b[f'hp_{mine}']),'hp_max':int(b[f'hp_{mine}_max']),
                                                                    'noi_nang':energy-cost,'noi_nang_max':int(b[f'noi_nang_{mine}_max'])})
            updates.update(buff_columns(res,f'_{mine}',f'hp_{mine}'))
            if 'noi_nang' in res: updates[f'noi_nang_{mine}']=res['noi_nang']
            log=f'🔥 {p["ten"]} dùng {sk["ten"]}: {desc}.'
        else:
            # Khống chế: đối thủ mất lượt, trừ khi vừa bị khống chế lượt trước (miễn 1 lượt).
            if stt_en.get('stun_immune',0)>0:
                kc_ok=False; log=f'🌀 {p["ten"]} dùng {sk["ten"]}, nhưng {ep["ten"]} vừa thoát khống chế nên kháng được.'
            else:
                kc_ok=True; stt_en['stun_immune']=1; log=f'🌀 {p["ten"]} dùng {sk["ten"]}, khống chế đối thủ trong một lượt.'
        if tp_log: log += ' '+' '.join(tp_log)
        await tp_skills.save_state(db,user_id,stt_me,commit=False); await tp_skills.save_state(db,enemy_id,stt_en,commit=False)
        await db._conn.execute('UPDATE pvp_tran_dau SET '+','.join(f'{k}=?' for k in updates)+' WHERE battle_key=?',tuple(updates.values())+(b['battle_key'],))
        await db.giam_hoi_chieu_ky_nang_mot_luot(user_id); await db.danh_dau_da_dung_ky_nang(user_id,key,sk.get('hoi_chieu'))
        prog=await gain_skill_usage(db,user_id,key,progression_damage,base_exp=22)
        if int(prog.get('level_up',0) or 0)>0: log += f" Kỹ năng tăng lên Lv.{prog.get('level')}."
        if int(prog.get('cong_phap_tang_up',0) or 0)>0: log += f" Công Pháp tăng {prog.get('cong_phap_tang_up')} tầng."
        await _append_log(db,b,{'luot':int(b['turn_no']),'nguon':user_id,'hanh_dong':'dung_ky_nang','ky_nang':sk['ten'],'noi_dung':log,'created_at':now})
        nb=await (await db._conn.execute('SELECT * FROM pvp_tran_dau WHERE battle_key=?',(b['battle_key'],))).fetchone()
        if int(nb[f'hp_{enemy}'])<=0:await _finish_locked(db,nb,user_id,int(ep['user_id']))
        else:
            if kind==4 and kc_ok:
                sec=max(5,int(await db.get_cau_hinh_float('pvp_turn_seconds',TURN_SECONDS)))
                await db._conn.execute('UPDATE pvp_tran_dau SET turn_user_id=?,turn_no=turn_no+2,turn_deadline=? WHERE battle_key=?',(user_id,int(time.time())+sec,b['battle_key']))
            else:await _next_turn(db,nb,user_id)
        await db._conn.commit(); nb=await (await db._conn.execute('SELECT * FROM pvp_tran_dau WHERE battle_key=?',(b['battle_key'],))).fetchone()
        return {'ok':True,'battle':await _battle_payload(db,nb,user_id)}

async def pvp_items(db,user_id):
    b=await _active_battle(db,user_id)
    if not b:return []
    inv=await db._get_player_items(user_id,'nhan_khong_gian')
    rows=await (await db._conn.execute("""SELECT c.*,v.key,v.ten FROM pvp_vat_pham_cau_hinh c
      JOIN vat_pham_dinh_nghia v ON v.id_vp=c.vp_id WHERE c.is_active=1 ORDER BY v.id_vp""")).fetchall()
    out=[]
    for r in rows:
        qty=sum(max(0,int(x.get('so_luong',0))) for x in inv if isinstance(x,dict) and int(x.get('id_vp',-1))==int(r['vp_id']))
        if qty<=0:continue
        effect=str(r['hieu_ung']); pct=float(r['gia_tri_percent'] or 0); fixed=int(r['gia_tri_co_dinh'] or 0)
        out.append({'key':r['key'],'ten':r['ten'],'qty':qty,'effect':effect,'fixed':fixed,'percent':pct,
          'mo_ta':('Hồi HP' if effect=='hp' else 'Hồi Nội năng' if effect=='noi_nang' else effect)})
    return out

async def pvp_item(db,user_id,key):
    async with _PVP_LOCK:
        b=await _active_battle(db,user_id)
        if not b:return {'ok':False,'message':'Không có trận đối chiến đang diễn ra.'}
        b=await _process_timeout_locked(db,b)
        if b['trang_thai']!='active':return {'ok':True,'battle':await _battle_payload(db,b,user_id)}
        if int(b['turn_user_id'])!=int(user_id):return {'ok':False,'message':'Chưa tới lượt của bạn.'}
        b,handled=await _pvp_turn_effects_locked(db,b,user_id)
        if handled:return {'ok':True,'battle':await _battle_payload(db,b,user_id),'message':'Hiệu ứng kỹ năng đã xử lý lượt này.'}
        cfg=await (await db._conn.execute("""SELECT c.*,v.key,v.ten FROM pvp_vat_pham_cau_hinh c
          JOIN vat_pham_dinh_nghia v ON v.id_vp=c.vp_id WHERE v.key=? AND c.is_active=1""",(str(key),))).fetchone()
        if not cfg:return {'ok':False,'message':'Vật phẩm này không thể dùng trong Đối Chiến.'}
        have=await db.dem_vat_pham(user_id,int(cfg['vp_id']))
        if have<=0:return {'ok':False,'message':'Vật phẩm đã hết.'}
        mine=1 if int(user_id)==int(b['player_1']) else 2; effect=str(cfg['hieu_ung'])
        pct=max(0.0,float(cfg['gia_tri_percent'] or 0)); fixed=max(0,int(cfg['gia_tri_co_dinh'] or 0)); updates={}; gained=0
        if effect=='hp':
            cur=int(b[f'hp_{mine}']); mx=int(b[f'hp_{mine}_max']); amount=fixed+max(0,int(mx*pct)); nv=min(mx,cur+amount); gained=max(0,nv-cur); updates[f'hp_{mine}']=nv
        elif effect=='noi_nang':
            cur=int(b[f'noi_nang_{mine}']); mx=int(b[f'noi_nang_{mine}_max']); amount=fixed+max(0,int(mx*pct)); nv=min(mx,cur+amount); gained=max(0,nv-cur); updates[f'noi_nang_{mine}']=nv
        else:return {'ok':False,'message':'Hiệu ứng vật phẩm chưa được hỗ trợ.'}
        if gained<=0:return {'ok':False,'message':'Chỉ số đã đầy, chưa cần dùng vật phẩm này.'}
        if not await db.tieu_hao_vat_pham(user_id,str(cfg['key']),1):return {'ok':False,'message':'Vật phẩm đã hết.'}
        await db._conn.execute('UPDATE pvp_tran_dau SET '+','.join(f'{k}=?' for k in updates)+' WHERE battle_key=?',tuple(updates.values())+(b['battle_key'],))
        await db.giam_hoi_chieu_ky_nang_mot_luot(user_id)
        p=await db.get_player(user_id); now=int(time.time()); label='HP' if effect=='hp' else 'Nội năng'
        fresh=await (await db._conn.execute('SELECT * FROM pvp_tran_dau WHERE battle_key=?',(b['battle_key'],))).fetchone()
        await _append_log(db,fresh,{'luot':int(b['turn_no']),'nguon':user_id,'hanh_dong':'dung_vat_pham','vat_pham':cfg['ten'],'noi_dung':f'💊 {p["ten"]} dùng {cfg["ten"]}, hồi {gained:,} {label}.','created_at':now})
        fresh=await (await db._conn.execute('SELECT * FROM pvp_tran_dau WHERE battle_key=?',(b['battle_key'],))).fetchone(); await _next_turn(db,fresh,user_id); await db._conn.commit()
        nb=await (await db._conn.execute('SELECT * FROM pvp_tran_dau WHERE battle_key=?',(b['battle_key'],))).fetchone()
        return {'ok':True,'battle':await _battle_payload(db,nb,user_id)}

async def _finish_locked(db,b,winner_id,loser_id):
    winner=await db.get_player(winner_id); loser=await db.get_player(loser_id); reward={'co_duyen':0,'exp_tu_vi':0,'tien':[]}
    fate=max(0,int(loser['cultivation_fate'] or 0)); threshold=max(0,int(await db.get_cau_hinh_float('pvp_fate_threshold',10)))
    if await is_protected(db,loser):
        reward['bao_ho_tan_thu']=True   # người thua đang được Bảo hộ tân thủ: không bị cướp gì
    elif fate>=threshold:
        reward['co_duyen']=fate
        await db._conn.execute('UPDATE nguoi_choi SET cultivation_fate=cultivation_fate+? WHERE user_id=?',(fate,winner_id))
        await db._conn.execute('UPDATE nguoi_choi SET cultivation_fate=0 WHERE user_id=?',(loser_id,))
    else:
        # Cơ duyên ít hơn 10: cướp 10% mọi tiền tệ + toàn bộ tiến độ tu vi hiện có.
        currows=await (await db._conn.execute("SELECT v.id_vp,v.ten FROM vat_pham_dinh_nghia v JOIN type_vp tp ON tp.id_type=v.type WHERE tp.ten_type='tien_te' ORDER BY v.id_vp")).fetchall()
        winv=db._json_list(winner['nhan_khong_gian']); linv=db._json_list(loser['nhan_khong_gian'])
        # V102: cột linh_thach là nguồn chuẩn (xem raid_service).
        winv=db._set_currency_quantity(winv,900001,max(0,int(winner['linh_thach'] or 0))); linv=db._set_currency_quantity(linv,900001,max(0,int(loser['linh_thach'] or 0))); pct=max(0.0,float(await db.get_cau_hinh_float('pvp_currency_steal_percent',0.10)))
        for cr in currows:
            vid=int(cr['id_vp']); lq=sum(max(0,int(x.get('so_luong',0))) for x in linv if isinstance(x,dict) and int(x.get('id_vp',-1))==vid); take=max(0,min(lq,int(math.floor(lq*pct))))
            if take<=0:continue
            wq=sum(max(0,int(x.get('so_luong',0))) for x in winv if isinstance(x,dict) and int(x.get('id_vp',-1))==vid)
            linv=db._set_currency_quantity(linv,vid,lq-take); winv=db._set_currency_quantity(winv,vid,wq+take); reward['tien'].append({'vp_id':vid,'ten':cr['ten'],'so_luong':take})
        await db._conn.execute('UPDATE nguoi_choi SET nhan_khong_gian=?,inventory_version=COALESCE(inventory_version,0)+1 WHERE user_id=?',(json.dumps(winv,ensure_ascii=False,separators=(',',':')),winner_id))
        await db._conn.execute('UPDATE nguoi_choi SET nhan_khong_gian=?,inventory_version=COALESCE(inventory_version,0)+1 WHERE user_id=?',(json.dumps(linv,ensure_ascii=False,separators=(',',':')),loser_id))
        # mirror Linh Thạch
        if any(int(x['vp_id'])==900001 for x in reward['tien']):
            def qty(inv,vid):return sum(max(0,int(x.get('so_luong',0))) for x in inv if isinstance(x,dict) and int(x.get('id_vp',-1))==vid)
            await db._conn.execute('UPDATE nguoi_choi SET linh_thach=? WHERE user_id=?',(qty(winv,900001),winner_id)); await db._conn.execute('UPDATE nguoi_choi SET linh_thach=? WHERE user_id=?',(qty(linv,900001),loser_id))
        lt=await _global_progress_points(db,loser); wt=await _global_progress_points(db,winner); reward['exp_tu_vi']=lt
        await _set_global_progress(db,loser_id,0); await _set_global_progress(db,winner_id,wt+lt)
    now=int(time.time()); rb=json.dumps(reward,ensure_ascii=False)
    await db._conn.execute("UPDATE pvp_tran_dau SET trang_thai='finished',winner_id=?,loser_id=?,reward_json=?,finished_at=?,turn_deadline=0 WHERE battle_key=?",(winner_id,loser_id,rb,now,b['battle_key']))
    fb=await (await db._conn.execute('SELECT * FROM pvp_tran_dau WHERE battle_key=?',(b['battle_key'],))).fetchone(); logs=json.loads(fb['log_json'] or '[]'); logs.append({'luot':int(fb['turn_no']),'hanh_dong':'ket_thuc','noi_dung':f'{winner["ten"]} chiến thắng {loser["ten"]}.','created_at':now})
    await db._conn.execute('UPDATE pvp_tran_dau SET log_json=? WHERE battle_key=?',(json.dumps(logs,ensure_ascii=False),b['battle_key']))
    await db._conn.execute('''INSERT OR IGNORE INTO lich_su_doi_chien(battle_key,player_1,player_2,winner_id,loser_id,so_luot,ly_do_di_truoc,phan_thuong_json,log_json,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)''',(b['battle_key'],int(b['player_1']),int(b['player_2']),winner_id,loser_id,int(fb['turn_no']),b['first_reason'],rb,json.dumps(logs,ensure_ascii=False),now))
    # Trạng thái hiệu ứng/Combo chỉ tồn tại trong một trận PvP.
    await db._conn.execute('DELETE FROM chien_dau_hieu_ung WHERE user_id IN (?,?)',(int(b['player_1']),int(b['player_2'])))
    await db._conn.execute('DELETE FROM chien_dau_combo_state WHERE user_id IN (?,?)',(int(b['player_1']),int(b['player_2'])))
    await tp_skills.clear_state(db,int(b['player_1']),int(b['player_2']),commit=False)

async def mark_result_seen(db,user_id,battle_key:str=''):
    b=None
    if battle_key:
        b=await (await db._conn.execute("SELECT * FROM pvp_tran_dau WHERE battle_key=? AND trang_thai='finished' AND (player_1=? OR player_2=?)",(battle_key,user_id,user_id))).fetchone()
    if not b:
        b=await _finished_unseen_battle(db,user_id)
    if b: await _mark_result_seen(db,b,user_id)
    return {'ok':True}

async def pvp_history(db,user_id,limit=80):
    rows=await (await db._conn.execute('''SELECT h.*,p1.ten ten_1,p2.ten ten_2,w.ten ten_thang,l.ten ten_thua FROM lich_su_doi_chien h
      JOIN nguoi_choi p1 ON p1.user_id=h.player_1 JOIN nguoi_choi p2 ON p2.user_id=h.player_2 JOIN nguoi_choi w ON w.user_id=h.winner_id JOIN nguoi_choi l ON l.user_id=h.loser_id
      WHERE h.player_1=? OR h.player_2=? ORDER BY h.id DESC LIMIT ?''',(user_id,user_id,limit))).fetchall()
    out=[]
    for r in rows:
        d=dict(r); d['phan_thuong']=json.loads(d.pop('phan_thuong_json') or '{}'); d['logs']=json.loads(d.pop('log_json') or '[]'); d['ket_qua']='thang' if int(d['winner_id'])==int(user_id) else 'thua'; out.append(d)
    return out
