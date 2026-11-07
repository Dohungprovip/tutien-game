import json
import random
import time
import uuid
from collections import defaultdict

from .city_service import SPECIAL_MINERAL_ID, match_recipe_with_wildcard, profession_info, ensure_profession_ready, craft_duration, finish_craft_profession, purity_id_from_percent, representative_purity
from src.core.player_locks import inventory_lock
from src.features.thien_phu.service import get_thien_phu_bonuses, get_thien_phu_skills
from src.features.thien_phu import skills as tp_skills

def _j(v, default=None):
    if default is None: default=[]
    if isinstance(v, (list,dict)): return v
    try: return json.loads(v or json.dumps(default))
    except Exception: return default

async def _cfg(db,key,default):
    return float(await db.get_cau_hinh_float(key,default))

# V32: random option chỉ sinh khi TRANG BỊ được luyện ra đạt Thượng/Cực phẩm.
# Hạ/Trung: 0 dòng; Thượng: đúng 1 dòng; Cực: đúng 2 dòng khác nhau.
async def _roll_forge_affixes(db, grade:int, purity:int):
    grade=max(1,min(11,int(grade))); purity=int(purity)
    count=1 if purity==3 else (2 if purity>=4 else 0)
    if count<=0:return []
    g=float(grade)
    true_damage=[1,2,4,7,12,20,35,55,85,130,200][grade-1]
    # (option id, weight, min, max, integer_value)
    pool=[
      (2,12,0.5+0.45*g,1.2+0.75*g,False),   # HP %
      (4,12,0.3+0.32*g,0.8+0.55*g,False),   # ATK %
      (6,12,0.4+0.36*g,0.9+0.60*g,False),   # DEF %
      (8,9,0.2+0.18*g,0.5+0.34*g,False),    # SPD %
      (9,8,0.15+0.12*g,0.35+0.25*g,False),  # crit %
      (10,8,0.8+0.55*g,1.8+1.00*g,False),   # crit dmg %
      (16,6,0.15+0.11*g,0.35+0.26*g,False), # hút nội năng %
      (17,6,0.15+0.11*g,0.35+0.26*g,False), # hút máu %
      (18,5,0.12+0.10*g,0.30+0.24*g,False), # liên kích %
      (19,5,0.35+0.24*g,0.80+0.50*g,False), # phản đòn % DEF
      (20,1,0.03+0.015*g,0.08+0.045*g,False), # bất tử - cực hiếm
      (21,5,0.4+0.33*g,0.9+0.70*g,False),   # tuvi %
      (22,5,5+18*g,20+55*g,True),            # may mắn
      (23,4,true_damage*0.65,true_damage*1.35,True), # sát thương chuẩn
    ]
    picked=[]; available=list(pool)
    for _ in range(count):
        total=sum(x[1] for x in available); roll=random.uniform(0,total); acc=0; chosen=available[-1]
        for x in available:
            acc+=x[1]
            if roll<=acc: chosen=x; break
        available.remove(chosen)
        oid,_,lo,hi,is_int=chosen; val=random.uniform(float(lo),float(hi))
        val=int(round(val)) if is_int else round(val,2)
        if val<=0: val=1 if is_int else 0.01
        picked.append({'id':int(oid),'value':val})
    return picked

async def init_forging(db):
    c=db._conn
    await c.executescript('''
    CREATE TABLE IF NOT EXISTS luyen_khi_cong_thuc(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      key TEXT NOT NULL UNIQUE,
      ten_cong_thuc TEXT NOT NULL,
      pham_cap_id INTEGER NOT NULL DEFAULT 1,
      nguyen_lieu TEXT NOT NULL DEFAULT '[]',
      thanh_pham_id INTEGER NOT NULL,
      ban_ve_id INTEGER,
      ti_le_thanh_cong REAL NOT NULL DEFAULT 100,
      so_luong_min INTEGER NOT NULL DEFAULT 1,
      so_luong_max INTEGER NOT NULL DEFAULT 1,
      mo_ta TEXT NOT NULL DEFAULT '',
      trang_thai INTEGER NOT NULL DEFAULT 1,
      FOREIGN KEY(pham_cap_id) REFERENCES pham_cap_vat_pham(id),
      FOREIGN KEY(thanh_pham_id) REFERENCES vat_pham_dinh_nghia(id_vp),
      FOREIGN KEY(ban_ve_id) REFERENCES vat_pham_dinh_nghia(id_vp)
    );
    CREATE TABLE IF NOT EXISTS lich_su_luyen_khi(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      player_id INTEGER NOT NULL,
      session_key TEXT NOT NULL,
      cong_thuc_id INTEGER,
      lo_vp_key TEXT NOT NULL,
      tran_phap_id INTEGER,
      nguyen_lieu_json TEXT NOT NULL DEFAULT '[]',
      ti_le_thanh_cong REAL NOT NULL DEFAULT 0,
      ket_qua TEXT NOT NULL,
      thanh_pham_id INTEGER,
      so_luong_nhan INTEGER NOT NULL DEFAULT 0,
      do_tinh_khiet_thanh_pham INTEGER NOT NULL DEFAULT 1,
      created_at INTEGER NOT NULL,
      UNIQUE(player_id,session_key),
      FOREIGN KEY(player_id) REFERENCES nguoi_choi(user_id),
      FOREIGN KEY(cong_thuc_id) REFERENCES luyen_khi_cong_thuc(id),
      FOREIGN KEY(tran_phap_id) REFERENCES tran_phap(id_tran_phap)
    );
    ''')
    # V11: mỗi công thức Luyện Khí bắt buộc tham chiếu một Bản Vẽ.
    cols={r['name'] for r in await (await c.execute('PRAGMA table_info(luyen_khi_cong_thuc)')).fetchall()}
    if 'ban_ve_id' not in cols:
        await c.execute('ALTER TABLE luyen_khi_cong_thuc ADD COLUMN ban_ve_id INTEGER')

    # Dynamic item type for forge furnace.
    r=await (await c.execute("SELECT id_type FROM type_vp WHERE ten_type='lo_luyen_khi'")).fetchone()
    if not r:
        nr=await (await c.execute('SELECT COALESCE(MAX(id_type),0)+1 id FROM type_vp')).fetchone()
        await c.execute('INSERT INTO type_vp(id_type,ten_type,mo_ta) VALUES(?,?,?)',(int(nr['id']),'lo_luyen_khi','Lò luyện khí dùng để rèn pháp bảo'))
    # Bản vẽ là vật phẩm thường trong Nhẫn Không Gian, ID lấy động từ DB.
    rv=await (await c.execute("SELECT id_type FROM type_vp WHERE ten_type='ban_ve'")).fetchone()
    if not rv:
        nr=await (await c.execute('SELECT COALESCE(MAX(id_type),0)+1 id FROM type_vp')).fetchone()
        await c.execute('INSERT INTO type_vp(id_type,ten_type,mo_ta) VALUES(?,?,?)',(int(nr['id']),'ban_ve','Bản vẽ bắt buộc để Luyện Khí một pháp bảo cụ thể'))
    type_ids={r['ten_type']:int(r['id_type']) for r in await (await c.execute('SELECT id_type,ten_type FROM type_vp')).fetchall()}
    # Configurable rates.
    for k,v in [('luyen_khi_so_o_nguyen_lieu','10'),('luyen_khi_ti_le_co_ban','80'),('luyen_khi_bonus_tinh_khiet_moi_bac','3')]:
        await c.execute('INSERT OR IGNORE INTO cau_hinh(key,value) VALUES(?,?)',(k,v))
    # V32 catalog đã có 240 khoáng vật + 1600 bản vẽ/công thức. Không tái tạo bộ mẫu V10/V11.
    v32=await (await c.execute("SELECT value FROM cau_hinh WHERE key='v32_vo_luyen_catalog_seeded' LIMIT 1")).fetchone()
    if v32 and str(v32['value'])=='1':
        loc=await (await c.execute("SELECT id,menu_json FROM dia_diem_thanh WHERE key='luyen_khi_cac'")).fetchone()
        if loc:
            menu=[x for x in _j(loc['menu_json'],[]) if x.get('key')!='luyen_khi' and x.get('kieu')!='forge']
            await c.execute('UPDATE dia_diem_thanh SET menu_json=? WHERE id=?',(json.dumps(menu,ensure_ascii=False),int(loc['id'])))
        await c.commit()
        return
    # Sample ore + furnace, using actual dynamic IDs.
    async def ensure_item(key,ten,type_name,pham=1,purity=2,stack=1,desc=''):
        x=await (await c.execute('SELECT id_vp FROM vat_pham_dinh_nghia WHERE key=?',(key,))).fetchone()
        if x:return int(x['id_vp'])
        await c.execute('''INSERT INTO vat_pham_dinh_nghia(key,ten,type,do_tinh_khiet,canh_gioi_yeu_cau,tao_boi_admin,drop_rate,admin_only,hidden,cho_phep_stack,mo_ta,pham_cap_id,do_tinh_khiet_id)
                           VALUES(?,?,?,100,0,0,1,0,0,?,?,?,?)''',(key,ten,type_ids[type_name],stack,desc,pham,purity))
        x=await (await c.execute('SELECT id_vp FROM vat_pham_dinh_nghia WHERE key=?',(key,))).fetchone();return int(x['id_vp'])
    huyen=await ensure_item('huyen_thiet_khoang','Huyền Thiết Khoáng','khoang_vat',1,2,1,'Khoáng vật dùng cho Luyện Khí.')
    tinh=await ensure_item('tinh_thiet_khoang','Tinh Thiết Khoáng','khoang_vat',1,2,1,'Tinh thiết dùng để ổn định pháp khí.')
    lo=await ensure_item('thanh_dong_luyen_khi_lo','Thanh Đồng Luyện Khí Lô','lo_luyen_khi',1,2,0,'Lò luyện khí nhập môn.')
    banve=await ensure_item('ban_ve_sinh_thiet_kiem','Bản Vẽ Sinh Thiết Kiếm','ban_ve',1,1,1,'Bản vẽ bắt buộc để luyện Sinh Thiết Kiếm.')
    # Output uses existing Sinh Thiết Kiếm if present to avoid duplicate equipment templates.
    out=await (await c.execute("SELECT id_vp FROM vat_pham_dinh_nghia WHERE key='vu_khi_0_cuong' LIMIT 1")).fetchone()
    if out:
        f=await (await c.execute("SELECT id FROM luyen_khi_cong_thuc WHERE key='sinh_thiet_kiem_ct'")).fetchone()
        if not f:
            mats=[{'vat_pham_id':huyen,'so_luong':2,'pham_cap_toi_thieu':1,'do_tinh_khiet_toi_thieu':1},{'vat_pham_id':tinh,'so_luong':1,'pham_cap_toi_thieu':1,'do_tinh_khiet_toi_thieu':1}]
            await c.execute('''INSERT INTO luyen_khi_cong_thuc(key,ten_cong_thuc,pham_cap_id,nguyen_lieu,thanh_pham_id,ban_ve_id,ti_le_thanh_cong,so_luong_min,so_luong_max,mo_ta)
                               VALUES(?,?,?,?,?,?,85,1,1,?)''',('sinh_thiet_kiem_ct','Sinh Thiết Kiếm',1,json.dumps(mats,ensure_ascii=False),int(out['id_vp']),banve,'Bắt buộc có đúng Bản Vẽ; không xét thứ tự nguyên liệu.'))
    await c.execute("UPDATE luyen_khi_cong_thuc SET ban_ve_id=? WHERE key='sinh_thiet_kiem_ct' AND (ban_ve_id IS NULL OR ban_ve_id=0)",(banve,))
    # V11: Luyện Khí Các KHÔNG còn nút 'Luyện khí'; việc rèn thực hiện ở mục Luyện Khí trong trang Tu Luyện.
    loc=await (await c.execute("SELECT id,menu_json FROM dia_diem_thanh WHERE key='luyen_khi_cac'")).fetchone()
    if loc:
        menu=[x for x in _j(loc['menu_json'],[]) if x.get('key')!='luyen_khi' and x.get('kieu')!='forge']
        await c.execute('UPDATE dia_diem_thanh SET menu_json=? WHERE id=?',(json.dumps(menu,ensure_ascii=False),int(loc['id'])))
    # Ensure sample materials (khoáng vật + lò) are sold in Trân Bảo Các so the feature is testable.
    tab=await (await c.execute("SELECT id_tab_shop FROM tab_shop WHERE key='khoang_vat' LIMIT 1")).fetchone()
    if tab:
        for vid,cost in [(huyen,20),(tinh,12),(lo,150)]:
            await c.execute('INSERT OR IGNORE INTO itemshop(tab_id,temp_id,cost,vp_mua,trang_thai,is_active) VALUES(?,?,?,?,1,1)',(int(tab['id_tab_shop']),vid,cost,900001))
    # V11: Bản Vẽ bán riêng tại quầy "Mua bản vẽ" của Luyện Khí Các (không còn gộp chung khoáng vật).
    loc2=await (await c.execute("SELECT id FROM dia_diem_thanh WHERE key='luyen_khi_cac'")).fetchone()
    if loc2:
        bvtab=await (await c.execute("SELECT id_tab_shop FROM tab_shop WHERE key='ban_ve'")).fetchone()
        if bvtab:
            bv_tab_id=int(bvtab['id_tab_shop'])
            await c.execute("UPDATE tab_shop SET ten_tab_shop='Bản vẽ',dia_diem_id=?,menu_key='mua_ban_ve',is_active=1 WHERE id_tab_shop=?",(int(loc2['id']),bv_tab_id))
        else:
            cur=await c.execute("INSERT INTO tab_shop(key,ten_tab_shop,dia_diem_id,menu_key,thu_tu,is_active) VALUES('ban_ve','Bản vẽ',?,'mua_ban_ve',5,1)",(int(loc2['id']),))
            bv_tab_id=cur.lastrowid
        await c.execute('INSERT OR IGNORE INTO itemshop(tab_id,temp_id,cost,vp_mua,trang_thai,is_active) VALUES(?,?,?,?,1,1)',(bv_tab_id,banve,80,900001))
        # Xóa Bản Vẽ khỏi quầy khoáng vật cũ (nếu còn từ bản trước) để tránh trùng lặp.
        if tab:
            await c.execute('DELETE FROM itemshop WHERE tab_id=? AND temp_id=?',(int(tab['id_tab_shop']),banve))
    # Permanently clean stale display suffixes from older DB rows.
    rows=await (await c.execute('SELECT id,ten FROM kha_nang_tao_kn')).fetchall()
    import re
    for x in rows:
        clean=re.sub(r'\s*\[[^\]]+\]\s*$','',str(x['ten'] or '')).strip()
        if clean!=str(x['ten'] or ''): await c.execute('UPDATE kha_nang_tao_kn SET ten=? WHERE id=?',(clean,int(x['id'])))
    await c.commit()

async def _owned(db,user_id):
    inv=await db._get_player_items(user_id,'nhan_khong_gian')
    result=[]
    for item in inv:
        dn=await db.get_dinh_nghia_vat_pham(int(item.get('id_vp',-1)))
        if not dn: continue
        d=dict(dn)
        q=await (await db._conn.execute('SELECT ten,thu_tu FROM do_tinh_khiet_vat_pham WHERE id=?',(int(item.get('do_tinh_khiet_id') or d.get('do_tinh_khiet_id') or 1),))).fetchone()
        pc=await db.def_fetchone('SELECT ten FROM pham_cap_vat_pham WHERE id=?',(int(item.get('pham_cap_id') or d.get('pham_cap_id') or 1),))
        pid=int(item.get('do_tinh_khiet_id') or d.get('do_tinh_khiet_id') or 1)
        result.append({'vp_key':str(item.get('vp_key')),'id_vp':int(item.get('id_vp')),'so_luong':int(item.get('so_luong',1)),'opts':item.get('opts',[]) or [],'type':int(d.get('type') or 0),'ten':d.get('ten','Vật phẩm'),'pham_cap_id':int(item.get('pham_cap_id') or d.get('pham_cap_id') or 1),'pham_cap_ten':pc['ten'] if pc else '','do_tinh_khiet_id':pid,'do_tinh_khiet':int(item.get('do_tinh_khiet') or d.get('do_tinh_khiet') or representative_purity(pid)),'do_tinh_khiet_ten':q['ten'] if q else '','tran_phap_id':d.get('tran_phap_id')})
    return result

async def forging_payload(db,user_id):
    p=await db.get_player(user_id)
    items=await _owned(db,user_id)
    tids=await db.get_type_vp_ids()
    mats=[x for x in items if x['type']==tids.get('khoang_vat',-1)]
    furnaces=[x for x in items if x['type']==tids.get('lo_luyen_khi',-1)]
    blueprints=[x for x in items if x['type']==tids.get('ban_ve',-1)]
    forms=[]
    for x in items:
        if x['type']==tids.get('tran_phap',-1) and x.get('tran_phap_id'):
            tr=await (await db._conn.execute(
                'SELECT linh_vuc FROM tran_phap WHERE id_tran_phap=? AND trang_thai=1',
                (int(x['tran_phap_id']),)
            )).fetchone()
            if tr and str(tr['linh_vuc'] or '')=='luyen_khi':
                forms.append(x)

    # Gắn trực tiếp công thức Luyện Khí vào từng Bản Vẽ để frontend có thể
    # tự tạo đúng số ô và tự nạp khoáng vật đang sở hữu.
    for bp in blueprints:
        bp['cong_thuc']=None
        formula=await (await db._conn.execute(
            '''SELECT * FROM luyen_khi_cong_thuc
               WHERE trang_thai=1 AND ban_ve_id=?
               ORDER BY id LIMIT 1''',
            (int(bp['id_vp']),)
        )).fetchone()
        if not formula:
            continue

        requirements=[]
        for req in _j(formula['nguyen_lieu'],[]):
            item_id=int(req.get('vat_pham_id',0) or 0)
            if item_id<=0:
                continue
            dn=await db.get_dinh_nghia_vat_pham(item_id)
            need=max(1,int(req.get('so_luong',1) or 1))
            min_grade=max(1,int(req.get('pham_cap_toi_thieu',1) or 1))
            min_purity=max(1,int(req.get('do_tinh_khiet_toi_thieu',1) or 1))
            eligible=[x for x in mats
                      if int(x.get('id_vp',-1))==item_id
                      and int(x.get('pham_cap_id',1) or 1)>=min_grade
                      and int(x.get('do_tinh_khiet_id',1) or 1)>=min_purity]
            have=sum(max(0,int(x.get('so_luong',0) or 0)) for x in eligible)
            requirements.append({
                'id_vp':item_id,
                'ten':str(dn['ten'] if dn else f'Khoáng vật {item_id}'),
                'so_luong':need,
                'pham_cap_toi_thieu':min_grade,
                'do_tinh_khiet_toi_thieu':min_purity,
                'so_luong_dang_co':have,
            })

        out=await db.get_dinh_nghia_vat_pham(int(formula['thanh_pham_id']))
        bp['cong_thuc']={
            'id':int(formula['id']),
            'key':str(formula['key']),
            'ten':str(formula['ten_cong_thuc']),
            'thanh_pham_id':int(formula['thanh_pham_id']),
            'thanh_pham_ten':str(out['ten'] if out else formula['ten_cong_thuc']),
            'ti_le_thanh_cong':float(formula['ti_le_thanh_cong'] or 0),
            'nguyen_lieu':requirements,
        }

    return {
        'materials':mats,
        'furnaces':furnaces,
        'blueprints':blueprints,
        'formations':forms,
        'can_start':bool(p and not p['is_retreating']),
        'retreating':bool(p and p['is_retreating']),
        'max_slots':int(await _cfg(db,'luyen_khi_so_o_nguyen_lieu',10)),
        'profession':await profession_info(db,user_id,'luyen_khi'),
        'base_duration_seconds':1800,
    }

def _totals_selected(selected):
    d=defaultdict(int)
    for x in selected:d[int(x['id_vp'])]+=int(x['so_luong'])
    return dict(d)

def _totals_recipe(recipe):
    d=defaultdict(int)
    for x in _j(recipe.get('nguyen_lieu'),[]):d[int(x.get('vat_pham_id',0))]+=int(x.get('so_luong',0))
    return dict(d)

async def start_forging(db,user_id,lo_vp_key,ban_ve_vp_key,tran_phap_vp_key,ingredients,session_key):
    async with inventory_lock(int(user_id)):
        if not session_key: session_key='forge_'+uuid.uuid4().hex
        old=await (await db._conn.execute('SELECT * FROM lich_su_luyen_khi WHERE player_id=? AND session_key=?',(user_id,session_key))).fetchone()
        if old:return {'ok':True,'duplicate':True,'message':'Phiên Luyện Khí này đã được xử lý trước đó.','result':dict(old)}
        p=await db.get_player(user_id)
        if not p or p['is_retreating']: return {'ok':False,'message':'Đang Bế Quan, không thể Luyện Khí.'}
        ready,profession=await ensure_profession_ready(db,user_id,'luyen_khi')
        if not ready:return {'ok':False,'message':f"Khí Đạo đang vận hành, còn {profession['remaining']} giây mới có thể luyện lần tiếp theo.",'profession':profession}
        inv=await db._get_player_items(user_id,'nhan_khong_gian'); imap={str(x.get('vp_key')):x for x in inv}
        tids=await db.get_type_vp_ids(); furnace=imap.get(str(lo_vp_key))
        if not furnace:return {'ok':False,'message':'Không tìm thấy Lò Luyện Khí.'}
        fdn=await db.get_dinh_nghia_vat_pham(int(furnace.get('id_vp',-1)))
        if not fdn or int(fdn['type'])!=int(tids.get('lo_luyen_khi',-999)):return {'ok':False,'message':'Vật phẩm đã chọn không phải Lò Luyện Khí.'}
        blueprint=imap.get(str(ban_ve_vp_key))
        if not blueprint:return {'ok':False,'message':'Luyện Khí bắt buộc phải có Bản Vẽ.'}
        bdn=await db.get_dinh_nghia_vat_pham(int(blueprint.get('id_vp',-1)))
        if not bdn or int(bdn['type'])!=int(tids.get('ban_ve',-999)):return {'ok':False,'message':'Vật phẩm đã chọn không phải Bản Vẽ Luyện Khí.'}
        if not ingredients or len(ingredients)>int(await _cfg(db,'luyen_khi_so_o_nguyen_lieu',10)):return {'ok':False,'message':'Số ô nguyên liệu không hợp lệ.'}
        selected=[]; use_by_key=defaultdict(int)
        for req in ingredients:
            key=str(req.get('vp_key','')); qty=int(req.get('so_luong',0)); it=imap.get(key)
            if not it or qty<1:return {'ok':False,'message':'Nguyên liệu không hợp lệ.'}
            dn=await db.get_dinh_nghia_vat_pham(int(it.get('id_vp',-1)))
            if not dn or int(dn['type'])!=int(tids.get('khoang_vat',-999)):return {'ok':False,'message':'Luyện Khí hiện chỉ nhận Khoáng Vật làm nguyên liệu.'}
            use_by_key[key]+=qty
            if use_by_key[key]>int(it.get('so_luong',1)):return {'ok':False,'message':f"Không đủ {dn['ten']}."}
            pid=int(it.get('do_tinh_khiet_id') or dn['do_tinh_khiet_id'] or 1)
            selected.append({'vp_key':key,'id_vp':int(it['id_vp']),'so_luong':qty,'ten':dn['ten'],'pham_cap_id':int(it.get('pham_cap_id') or dn['pham_cap_id'] or 1),'do_tinh_khiet_id':pid,'do_tinh_khiet':int(it.get('do_tinh_khiet') or dn['do_tinh_khiet'] or representative_purity(pid))})
        formulas=[dict(r) for r in await (await db._conn.execute('SELECT * FROM luyen_khi_cong_thuc WHERE trang_thai=1')).fetchall()]
        totals=_totals_selected(selected)
        formula=next((f for f in formulas if int(f.get('ban_ve_id') or 0)==int(blueprint.get('id_vp',-1)) and match_recipe_with_wildcard(_totals_recipe(f),totals,SPECIAL_MINERAL_ID)),None)
        valid=bool(formula)
        if formula:
            for req in _j(formula['nguyen_lieu'],[]):
                for x in [z for z in selected if int(z['id_vp'])==int(req.get('vat_pham_id',0))]:
                    if req.get('pham_cap_toi_thieu') is not None and x['pham_cap_id']<int(req['pham_cap_toi_thieu']): valid=False
                    if req.get('do_tinh_khiet_toi_thieu') is not None and x['do_tinh_khiet_id']<int(req['do_tinh_khiet_toi_thieu']): valid=False
        formation=None;formation_opts=[]
        if tran_phap_vp_key:
            formation=imap.get(str(tran_phap_vp_key))
            if not formation:return {'ok':False,'message':'Không sở hữu Trận Pháp đã chọn.'}
            trdn=await db.get_dinh_nghia_vat_pham(int(formation.get('id_vp',-1)))
            if not trdn or int(trdn['type'])!=int(tids.get('tran_phap',-1)) or not trdn['tran_phap_id']:
                return {'ok':False,'message':'Vật phẩm đã chọn không phải Trận Pháp hợp lệ.'}
            tr=await (await db._conn.execute('SELECT * FROM tran_phap WHERE id_tran_phap=? AND trang_thai=1',(int(trdn['tran_phap_id']),))).fetchone()
            if not tr or str(tr['linh_vuc'] or '')!='luyen_khi':return {'ok':False,'message':'Trận Pháp này không thuộc Khí Đạo.'}
            formation={'tran_phap_id':int(trdn['tran_phap_id']),'row':dict(formation)};formation_opts=_j(tr['opts'],[])
        option_names={int(r['id_chi_so']):str(r['tac_dung']) for r in await (await db._conn.execute('SELECT id_chi_so,tac_dung FROM vat_pham_chi_so')).fetchall()}
        def opt_sum(opts,name):
            return sum(float(x.get('value',0)) for x in (opts or []) if option_names.get(int(x.get('id',0)))==name)
        rate=float(formula['ti_le_thanh_cong']) if formula and valid else 0.0
        if formula and valid:
            avg_pct=sum(x['do_tinh_khiet']*x['so_luong'] for x in selected)/max(1,sum(x['so_luong'] for x in selected))
            rate+=max(0,avg_pct-20)/20.0*await _cfg(db,'luyen_khi_bonus_tinh_khiet_moi_bac',3)
            rate+=opt_sum(furnace.get('opts',[]),'ti_le_luyen_khi')+opt_sum(formation_opts,'ti_le_luyen_khi')
        duration_seconds=await craft_duration(db,formation,'luyen_khi')
        # V108: Thiên Phú Khí Đạo: cộng tỷ lệ thành công; mỗi loại nguyên liệu có cơ hội được hoàn lại.
        talent=await get_thien_phu_bonuses(db,int(user_id))
        if formula and valid: rate+=float(talent.get('forge_success',0))
        refund_pct=float(talent.get('forge_refund',0))
        refunded={k for k in use_by_key if refund_pct>0 and random.random()*100<refund_pct}
        luck=await db.get_may_man_hieu_luc(user_id); rate=max(0,min(100,rate+luck*0.001)); success=bool(formula and valid and random.random()*100<rate)
        # Kỹ năng Đại Đạo (Khí Đạo): Bảo Phôi giữ nguyên liệu khi hỏng, Khai Văn / Khí Linh nâng thành phẩm.
        tp_sk=await get_thien_phu_skills(db,int(user_id)); skill_notes=[]
        if formula and valid and not success and tp_skills.roll(tp_sk,'bao_phoi',tp_skills.BAO_PHOI_CHANCE):
            refunded=set(use_by_key); skill_notes.append('Bảo Phôi giữ nguyên toàn bộ nguyên liệu.')
        try:
            await db._conn.execute('BEGIN IMMEDIATE')
            # consume selected materials regardless of success, like forging attempt.
            for key,qty in use_by_key.items():
                if key in refunded: continue
                rem=qty
                for it in list(inv):
                    if str(it.get('vp_key'))!=key: continue
                    q=int(it.get('so_luong',1)); take=min(q,rem);q-=take;rem-=take
                    if q<=0:inv.remove(it)
                    else:it['so_luong']=q
                    if rem<=0:break
            out_id=None; out_qty=0; purity=1; purity_pct=20
            if success:
                out_id=int(formula['thanh_pham_id']);out_qty=random.randint(int(formula['so_luong_min']),int(formula['so_luong_max']))
                purity_pct=round(sum(x['do_tinh_khiet']*x['so_luong'] for x in selected)/max(1,sum(x['so_luong'] for x in selected)))
                purity_pct+=int(round(opt_sum(furnace.get('opts',[]),'tang_pham_chat_luyen_khi')+opt_sum(formation_opts,'tang_pham_chat_luyen_khi')))
                purity_pct=max(1,min(120,purity_pct))
                if tp_skills.roll(tp_sk,'khi_linh',tp_skills.KHI_LINH_CHANCE):
                    purity_pct=120; skill_notes.append('Khí Linh giáng thế: Thần Phẩm!')
                purity=purity_id_from_percent(purity_pct)
                dn=await db.get_dinh_nghia_vat_pham(out_id);base_opts=await db.get_option_mac_dinh(out_id)
                for _ in range(out_qty):
                    random_opts=await _roll_forge_affixes(db,int(formula['pham_cap_id']),purity)
                    if tp_skills.roll(tp_sk,'khai_van',tp_skills.KHAI_VAN_CHANCE):
                        have={int(x.get('id',-1)) for x in list(base_opts)+random_opts}
                        extra=[x for x in await _roll_forge_affixes(db,int(formula['pham_cap_id']),4) if int(x['id']) not in have]
                        if extra: random_opts.append(extra[0]); skill_notes.append('Khai Văn mở thêm một dòng thuộc tính phụ.')
                    final_opts=[dict(x) for x in base_opts]+[dict(x) for x in random_opts]
                    inv.append({'vp_key':'vp_'+uuid.uuid4().hex,'id_vp':out_id,'so_luong':1,
                                'opts':final_opts,'base_opts':[dict(x) for x in base_opts],'random_opts':random_opts,
                                'pham_cap_id':int(formula['pham_cap_id']),'do_tinh_khiet_id':purity,'do_tinh_khiet':purity_pct})
            await db._conn.execute('UPDATE nguoi_choi SET nhan_khong_gian=?,inventory_version=COALESCE(inventory_version,0)+1 WHERE user_id=?',(json.dumps(inv,ensure_ascii=False,separators=(',',':')),user_id))
            await db._conn.execute('''INSERT INTO lich_su_luyen_khi(player_id,session_key,cong_thuc_id,lo_vp_key,tran_phap_id,nguyen_lieu_json,ti_le_thanh_cong,ket_qua,thanh_pham_id,so_luong_nhan,do_tinh_khiet_thanh_pham,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',(user_id,session_key,int(formula['id']) if formula else None,str(lo_vp_key),int(formation['tran_phap_id']) if formation else None,json.dumps(selected,ensure_ascii=False),rate,'THANH_CONG' if success else 'THAT_BAI',out_id,out_qty,purity,int(time.time())))
            profession_gain=await finish_craft_profession(db,user_id,'luyen_khi',duration_seconds,commit=False)
            await db._conn.commit()
            refund_names=sorted({x['ten'] for x in selected if x['vp_key'] in refunded})
            refund_note=f" Thiên Phú Khí Đạo hoàn lại: {', '.join(refund_names)}." if refund_names else ''
            if skill_notes: refund_note+=' '+' '.join(dict.fromkeys(skill_notes))
            if success:
                dn=await db.get_dinh_nghia_vat_pham(out_id)
                q=await (await db._conn.execute('SELECT ten FROM do_tinh_khiet_vat_pham WHERE id=?',(purity,))).fetchone()
                return {'ok':True,'ket_qua':'THANH_CONG','message':f"Luyện khí thành công: nhận {out_qty} {dn['ten']} ({q['ten'] if q else ''} {purity_pct}%)."+refund_note,'hoan_nguyen_lieu':refund_names,'thanh_pham':dn['ten'],'so_luong':out_qty,'do_tinh_khiet':q['ten'] if q else '','do_tinh_khiet_percent':purity_pct,'ti_le':rate,'duration_seconds':duration_seconds,'profession':profession_gain}
            return {'ok':True,'ket_qua':'THAT_BAI','message':('Luyện khí thất bại. Nguyên liệu đã bị tiêu hao.' if not refunded else 'Luyện khí thất bại.')+refund_note,'hoan_nguyen_lieu':refund_names,'ti_le':rate,'duration_seconds':duration_seconds,'profession':profession_gain}
        except Exception as e:
            await db._conn.rollback();return {'ok':False,'message':str(e)}
