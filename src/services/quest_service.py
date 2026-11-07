import json
import time
from pathlib import Path

STATUS_LOCKED=0; STATUS_ACTIVE=1; STATUS_DONE=2; STATUS_CLAIMED=3

def _json(v, default):
    try:
        x=json.loads(v or '') if isinstance(v,str) else v
        return x if isinstance(x,type(default)) else default
    except Exception:return default


_REWARD_RESERVED_KEYS={'items','linh_thach','exp','co_duyen','pet_egg_grade'}

def _reward_items_raw(reward):
    reward=reward if isinstance(reward,dict) else {}
    out=[]
    items=reward.get('items',[])
    if isinstance(items,dict):
        for k,v in items.items():
            if str(k).isdigit(): out.append({'id_vp':int(k),'so_luong':max(1,int(v or 1))})
    elif isinstance(items,list):
        out.extend(dict(x) for x in items if isinstance(x,dict))
    for k,v in reward.items():
        if str(k) in _REWARD_RESERVED_KEYS: continue
        if str(k).isdigit(): out.append({'id_vp':int(k),'so_luong':max(1,int(v or 1))})
    return out

async def _display_reward(db,reward):
    reward=dict(reward or {})
    shown={k:reward[k] for k in ('linh_thach','exp','co_duyen','pet_egg_grade') if k in reward}
    shown['items']=[]
    for item in _reward_items_raw(reward):
        ref=item.get('id_vp',item.get('item',item.get('vp_key')))
        if ref is None: continue
        qty=max(1,int(item.get('so_luong',item.get('sl',1)) or 1))
        dn=await db.get_dinh_nghia_vat_pham(ref)
        if dn:
            iid=int(dn['id_vp'])
            if iid==900004:
                iid=900003; qty*=10; dn=await db.get_dinh_nghia_vat_pham(iid)
            shown['items'].append({'id_vp':iid,'item':iid,'so_luong':qty,'sl':qty,'ten':str(dn['ten'])})
        else:
            shown['items'].append({'id_vp':ref,'item':ref,'so_luong':qty,'sl':qty,'ten':f'Vật phẩm {ref}'})
    return shown

async def init_quest_system(db, sql_path:str|None=None):
    path=Path(sql_path) if sql_path else Path(__file__).with_name('nhiem_vu.sql')
    if path.exists(): await db._conn.executescript(path.read_text(encoding='utf-8'))
    # V59: lưu mọi sự kiện gameplay liên quan nhiệm vụ, kể cả khi nhiệm vụ đó chưa được mở.
    # Nhờ vậy người chơi làm đúng hành động trước khi nhận/claim nhiệm vụ vẫn được backend đối chiếu lại.
    await db._conn.executescript('''
    CREATE TABLE IF NOT EXISTS nhiem_vu_su_kien_nguoi_choi(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      player_id INTEGER NOT NULL,
      su_kien TEXT NOT NULL,
      gia_tri INTEGER NOT NULL DEFAULT 1,
      du_lieu_json TEXT NOT NULL DEFAULT '{}',
      created_at INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_nv_su_kien_player_event ON nhiem_vu_su_kien_nguoi_choi(player_id,su_kien,id);
    ''')
    cols={r['name'] for r in await (await db._conn.execute('PRAGMA table_info(nguoi_choi)')).fetchall()}
    if 'nhiem_vu_cot_truyen_json' not in cols:
        await db._conn.execute("ALTER TABLE nguoi_choi ADD COLUMN nhiem_vu_cot_truyen_json TEXT NOT NULL DEFAULT '{}'")
    await db._conn.commit()

async def _load_state(db,pid):
    r=await (await db._conn.execute('SELECT nhiem_vu_cot_truyen_json FROM nguoi_choi WHERE user_id=?',(pid,))).fetchone()
    return _json(r['nhiem_vu_cot_truyen_json'] if r else '{}',{})

async def _save_state(db,pid,state,commit=True):
    await db._conn.execute('UPDATE nguoi_choi SET nhiem_vu_cot_truyen_json=? WHERE user_id=?',(json.dumps(state,ensure_ascii=False,separators=(',',':')),pid))
    if commit: await db._conn.commit()

def _st(state,qid):
    return state.get(str(int(qid)),{})

async def ensure_player_quests(db,player_id:int):
    defs=await (await db._conn.execute('SELECT id,thu_tu,bat_buoc FROM nhiem_vu_cot_truyen WHERE is_active=1 ORDER BY thu_tu,id')).fetchall()
    if not defs:return {}
    state=await _load_state(db,player_id); changed=False; now=int(time.time())
    first=int(defs[0]['id'])
    for r in defs:
        k=str(int(r['id']))
        if k not in state:
            active=(int(r['id'])==first and not state)
            state[k]={'tien_do':0,'trang_thai':STATUS_ACTIVE if active else STATUS_LOCKED,'started_at':now if active else 0,'completed_at':0,'claimed_at':0}
            changed=True
    if changed: await _save_state(db,player_id,state)
    return state

async def _activate_next_required(db,state,current_order):
    rows=await (await db._conn.execute('SELECT id,thu_tu FROM nhiem_vu_cot_truyen WHERE is_active=1 AND bat_buoc=1 AND thu_tu>? ORDER BY thu_tu,id',(current_order,))).fetchall()
    for r in rows:
        s=_st(state,r['id'])
        if int(s.get('trang_thai',0))==STATUS_LOCKED:
            s['trang_thai']=STATUS_ACTIVE; s['started_at']=int(time.time()); state[str(int(r['id']))]=s; break

async def _activate_optional_up_to(db,state,current_order):
    rows=await (await db._conn.execute('SELECT id FROM nhiem_vu_cot_truyen WHERE is_active=1 AND bat_buoc=0 AND thu_tu<=?',(current_order+2,))).fetchall()
    now=int(time.time())
    for r in rows:
        s=_st(state,r['id'])
        if int(s.get('trang_thai',0))==STATUS_LOCKED:
            s['trang_thai']=STATUS_ACTIVE; s['started_at']=s.get('started_at') or now; state[str(int(r['id']))]=s

def _params_match(required,data):
    for k,expected in (required or {}).items():
        if k not in data:return False
        actual=data.get(k)
        if isinstance(expected,bool):
            if bool(actual)!=expected:return False
        elif str(actual).lower()!=str(expected).lower():return False
    return True

async def _record_event(db,player_id:int,event:str,amount:int,data:dict):
    amount=max(0,int(amount or 0))
    if amount<=0:return
    await db._conn.execute(
        'INSERT INTO nhiem_vu_su_kien_nguoi_choi(player_id,su_kien,gia_tri,du_lieu_json,created_at) VALUES(?,?,?,?,?)',
        (int(player_id),str(event),amount,json.dumps(data or {},ensure_ascii=False,separators=(',',':')),int(time.time()))
    )

async def _event_total(db,player_id:int,event:str,required:dict|None=None) -> int:
    rows=await (await db._conn.execute(
        'SELECT gia_tri,du_lieu_json FROM nhiem_vu_su_kien_nguoi_choi WHERE player_id=? AND su_kien=? ORDER BY id',
        (int(player_id),str(event))
    )).fetchall()
    total=0
    for row in rows:
        data=_json(row['du_lieu_json'],{})
        if _params_match(required or {},data):
            total+=max(0,int(row['gia_tri'] or 0))
    return total

async def progress_event(db,player_id:int,event:str,amount:int=1,data:dict|None=None):
    state=await ensure_player_quests(db,player_id); data=data or {}; amount=max(0,int(amount or 0)); now=int(time.time())
    # Ghi sự kiện trước khi xét nhiệm vụ đang ACTIVE. Đây là nguồn đối chiếu backend V59.
    await _record_event(db,player_id,event,amount,data)
    defs=await (await db._conn.execute('SELECT * FROM nhiem_vu_cot_truyen WHERE is_active=1 AND loai=? ORDER BY thu_tu,id',(event,))).fetchall()
    changed=[]
    for r in defs:
        s=_st(state,r['id'])
        if int(s.get('trang_thai',0))!=STATUS_ACTIVE:continue
        req=_json(r['tham_so_json'],{})
        if not _params_match(req,data):
            # Hành động hiện tại không khớp, nhưng một hành động khớp trước đó vẫn có thể đã tồn tại trong ledger.
            hist=await _event_total(db,player_id,event,req)
            if hist<=0:continue
        target=max(1,int(r['muc_tieu'] or 1)); old=int(s.get('tien_do',0))
        if event=='dat_canh_gioi':
            needed=int(req.get('realm_id',target)); current=int(data.get('realm_id',0)); new=target if current>=needed else old
        else:
            hist=await _event_total(db,player_id,event,req)
            new=min(target,max(old,hist))
        done=new>=target; s.update({'tien_do':new,'trang_thai':STATUS_DONE if done else STATUS_ACTIVE})
        if done:s['completed_at']=now
        state[str(int(r['id']))]=s
        await db._conn.execute('INSERT INTO lich_su_nhiem_vu(player_id,nhiem_vu_id,su_kien,gia_tri,du_lieu_json,created_at) VALUES(?,?,?,?,?,?)',(player_id,int(r['id']),event,amount,json.dumps(data,ensure_ascii=False,separators=(',',':')),now))
        changed.append({'id':int(r['id']),'key':r['key'],'done':done,'progress':new,'target':target})
    if changed: await _save_state(db,player_id,state,False)
    # Phải commit cả khi chưa có quest active, vì ledger cần giữ hành động để đối chiếu khi quest mở sau.
    await db._conn.commit()
    return changed

async def sync_active_stateful_quests(db,player_id:int):
    p=await db.get_player(player_id)
    if not p:return
    state=await ensure_player_quests(db,player_id); defs=await (await db._conn.execute('SELECT * FROM nhiem_vu_cot_truyen WHERE is_active=1')).fetchall(); changed=False; now=int(time.time())
    for r in defs:
        s=_st(state,r['id'])
        if int(s.get('trang_thai',0))!=STATUS_ACTIVE:continue
        req=_json(r['tham_so_json'],{}); target=max(1,int(r['muc_tieu'] or 1)); done=False; progress=int(s.get('tien_do',0) or 0); row_changed=False
        # Các trạng thái có thể đọc trực tiếp từ DB hiện tại.
        if r['loai']=='nhan_co_duyen' and int(p['cultivation_fate'] or 0)>0:done=True
        elif r['loai']=='dat_canh_gioi':done=int(p['cultivation_realm_id'] or 1)>=int(req.get('realm_id',1))
        elif r['loai']=='gia_nhap_tong' and p['mon_phai_id']:done=True
        elif r['loai']=='thuc_tinh_linh_can' and int(p['linh_can_da_thuc_tinh'] or 0):done=True
        else:
            # Đối chiếu toàn bộ sự kiện đã ghi, kể cả sự kiện xảy ra trước khi quest được mở.
            hist=await _event_total(db,player_id,str(r['loai']),req)
            if hist>progress:
                progress=min(target,hist); s['tien_do']=progress; row_changed=True
            done=progress>=target
        if done:
            s.update({'tien_do':target,'trang_thai':STATUS_DONE,'completed_at':now}); row_changed=True
        if row_changed:
            state[str(int(r['id']))]=s; changed=True
    if changed:await _save_state(db,player_id,state)

async def get_quest_payload(db,player_id:int):
    await ensure_player_quests(db,player_id); await sync_active_stateful_quests(db,player_id); state=await _load_state(db,player_id)
    defs=await (await db._conn.execute('SELECT * FROM nhiem_vu_cot_truyen WHERE is_active=1 ORDER BY thu_tu,id')).fetchall(); quests=[]
    for r in defs:
        d=dict(r); s=_st(state,r['id']); d.update({k:int(s.get(k,0) or 0) for k in ('tien_do','trang_thai','started_at','completed_at','claimed_at')}); d['tham_so']=_json(d.pop('tham_so_json'),{}); d['thuong']=await _display_reward(db,_json(d.pop('thuong_json'),{})); quests.append(d)
    current=next((q for q in quests if q['trang_thai'] in (STATUS_ACTIVE,STATUS_DONE) and q['bat_buoc']),None)
    optional=[q for q in quests if not q['bat_buoc'] and q['trang_thai'] in (STATUS_ACTIVE,STATUS_DONE)]
    return {'current':current,'optional':optional,'quests':quests,'completed':sum(1 for q in quests if q['trang_thai']==STATUS_CLAIMED),'total':len(quests)}

async def _grant_reward(db,player_id:int,reward:dict):
    granted=[]; lt=max(0,int(reward.get('linh_thach',0) or 0)); exp=max(0,int(reward.get('exp',0) or 0)); fate=max(0,int(reward.get('co_duyen',0) or 0))
    if lt: await db._conn.execute('UPDATE nguoi_choi SET linh_thach=linh_thach+? WHERE user_id=?',(lt,player_id)); granted.append(f'{lt} Linh Thạch')
    if exp: await db._conn.execute('UPDATE nguoi_choi SET cultivation_exp=cultivation_exp+? WHERE user_id=?',(exp,player_id)); granted.append(f'{exp} EXP')
    if fate: await db._conn.execute('UPDATE nguoi_choi SET cultivation_fate=MIN(100,cultivation_fate+?) WHERE user_id=?',(fate,player_id)); granted.append(f'{fate} Cơ Duyên')
    egg_grade=max(0,int(reward.get('pet_egg_grade',0) or 0))
    if egg_grade:
        egg_id={1:940001,2:940002,3:940003,4:940004}.get(egg_grade)
        if egg_id:
            dn=await db.get_dinh_nghia_vat_pham(egg_id)
            if dn: await db.them_vat_pham(player_id,egg_id,1); granted.append(f"{dn['ten']} x1")
    for item in _reward_items_raw(reward):
        ref=item.get('id_vp',item.get('item',item.get('vp_key'))); qty=max(1,int(item.get('so_luong',item.get('sl',1)) or 1))
        if ref is None:continue
        dn=await db.get_dinh_nghia_vat_pham(ref)
        if not dn:raise ValueError(f'Vật phẩm {ref} không tồn tại trong vat_pham_dinh_nghia.')
        iid=int(dn['id_vp'])
        if iid==900004: iid=900003; qty*=10; dn=await db.get_dinh_nghia_vat_pham(iid)
        if iid==900001: await db._conn.execute('UPDATE nguoi_choi SET linh_thach=linh_thach+? WHERE user_id=?',(qty,player_id))
        else: await db.them_vat_pham(player_id,iid,qty)
        granted.append(f"{dn['ten']} x{qty}")
    if hasattr(db,'dong_bo_linh_thach_inventory'): await db.dong_bo_linh_thach_inventory(player_id)
    return granted

async def claim_quest(db,player_id:int,quest_id:int):
    state=await ensure_player_quests(db,player_id); r=await (await db._conn.execute('SELECT * FROM nhiem_vu_cot_truyen WHERE id=?',(int(quest_id),))).fetchone()
    if not r:raise ValueError('Nhiệm vụ không tồn tại.')
    s=_st(state,quest_id)
    if int(s.get('trang_thai',0))!=STATUS_DONE:raise ValueError('Nhiệm vụ chưa hoàn thành hoặc đã nhận thưởng.')
    try:
        granted=await _grant_reward(db,player_id,_json(r['thuong_json'],{})); s['trang_thai']=STATUS_CLAIMED; s['claimed_at']=int(time.time()); state[str(int(quest_id))]=s
        if int(r['bat_buoc'] or 0): await _activate_next_required(db,state,int(r['thu_tu']))
        await _activate_optional_up_to(db,state,int(r['thu_tu'])); await _save_state(db,player_id,state,False); await db._conn.commit(); await sync_active_stateful_quests(db,player_id)
    except Exception: await db._conn.rollback(); raise
    return {'ok':True,'message':'Đã nhận thưởng nhiệm vụ.','reward':granted}
