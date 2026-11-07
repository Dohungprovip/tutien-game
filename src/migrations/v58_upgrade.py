import json
import time

PURITY_RANGES = {
    1: (1, 39, 'Hạ phẩm'),
    2: (40, 69, 'Trung phẩm'),
    3: (70, 100, 'Thượng phẩm'),
    4: (101, 120, 'Cực phẩm'),
}

_EFFECT_LABELS = {
    'cultivation_exp_percent': 'EXP Tu luyện',
    'atk_percent': 'Chiến lực',
    'def_percent': 'Phòng ngự',
    'hp_percent': 'Khí huyết tối đa',
    'speed_percent': 'Thân pháp',
    'crit_rate_percent': 'Tỷ lệ bạo kích',
    'crit_damage_percent': 'Sát thương bạo kích',
    'luck_flat': 'Khí vận',
    'noi_nang_percent': 'Nội năng tối đa',
    'all_stats_percent': 'Chiến lực/Phòng ngự/Khí huyết/Thân pháp',
    'hp_restore_percent': 'Hồi Khí huyết',
    'mana_restore_percent': 'Hồi Nội năng',
    'instant_exp': 'EXP Tu luyện tức thời',
    'breakthrough_bonus_percent': 'Tỷ lệ Đột Phá lần kế tiếp',
}


def _effect_recipe(prefix: str, scale: float, realm_req: int, grade: int, instant_exp: int):
    stat = min(28.0, 5.0 + 4.0 * scale)
    strong = min(42.0, 8.0 + 6.0 * scale)
    restore = min(55.0, 18.0 + realm_req * 1.7 + grade * 1.0)
    crit = min(24.0, 4.0 + 2.5 * scale)
    critd = min(60.0, 10.0 + 7.0 * scale)
    luck = int(40 + (realm_req + 1) * 55 + grade * 35)
    recipes = {
        'Tụ Linh Đan': [('cultivation_exp_percent', strong)],
        'Cường Thể Đan': [('hp_percent', strong)],
        'Hộ Mạch Đan': [('def_percent', strong)],
        'Thăng Linh Đan': [('instant_exp', instant_exp)],
        'Đế Tức Đan': [('atk_percent', strong)],
        'Hỏa Linh Đan': [('atk_percent', stat), ('crit_rate_percent', crit)],
        'Hồi Nguyên Đan': [('mana_restore_percent', restore)],
        'Phá Chướng Đan': [('breakthrough_bonus_percent', min(25.0, 2.0 + 2.2 * scale))],
        'Huyết Khí Đan': [('hp_restore_percent', restore)],
        'Long Huyết Đan': [('hp_percent', stat), ('atk_percent', stat * .75)],
        'Tinh Thần Đan': [('noi_nang_percent', strong)],
        'Ngưng Thần Đan': [('crit_rate_percent', min(30.0, crit * 1.25))],
        'Hư Không Đan': [('speed_percent', strong)],
        'Hồi Huyết Đan': [('hp_restore_percent', min(70.0, restore * 1.25))],
        'Dưỡng Hồn Đan': [('luck_flat', luck)],
        'Thông Huyền Đan': [('cultivation_exp_percent', min(50.0, strong * 1.2))],
        'Thánh Tức Đan': [('atk_percent', stat), ('crit_damage_percent', critd)],
        'Phượng Tủy Đan': [('hp_percent', stat), ('def_percent', stat)],
        'Thanh Tâm Đan': [('mana_restore_percent', restore), ('luck_flat', int(luck * .45))],
        'Tụ Khí Đan': [('instant_exp', max(1, int(instant_exp * .72)))],
        'Hư Linh Đan': [('speed_percent', stat), ('crit_rate_percent', crit * .65)],
        'Thiên Lôi Đan': [('atk_percent', stat), ('crit_damage_percent', critd * 1.15)],
        'Càn Khôn Đan': [('all_stats_percent', min(24.0, stat * .9))],
        'Dưỡng Mạch Đan': [('def_percent', strong), ('noi_nang_percent', stat * .65)],
        'Vạn Linh Đan': [('cultivation_exp_percent', stat), ('luck_flat', int(luck * .65))],
        'Tẩy Tủy Đan': [('hp_percent', stat), ('def_percent', stat * .8)],
        'Ngưng Nguyên Đan': [('noi_nang_percent', strong), ('cultivation_exp_percent', stat * .55)],
        'Đạo Nguyên Đan': [('cultivation_exp_percent', min(55.0, strong * 1.35))],
        'Bạo Nguyên Đan': [('atk_percent', min(55.0, strong * 1.35))],
        'Băng Tâm Đan': [('def_percent', stat), ('crit_rate_percent', crit * .85)],
        'Hồi Máu Đan': [('hp_restore_percent', max(20.0, restore))],
    }
    return recipes.get(prefix, [('cultivation_exp_percent', max(5.0, stat * .7))])


def _fmt_effect(key: str, value: float):
    label = _EFFECT_LABELS.get(key, key)
    if key in ('instant_exp', 'luck_flat'):
        return f'{label} +{int(round(value)):,}'
    if value < 0:
        return f'{label} {value:.1f}%'
    return f'{label} +{value:.1f}%'


async def init_v58(db):
    c = db._conn
    await c.executescript('''
    CREATE TABLE IF NOT EXISTS dan_duoc_hieu_ung(
      temp_id INTEGER PRIMARY KEY,
      effects_json TEXT NOT NULL DEFAULT '[]',
      duration_seconds INTEGER NOT NULL DEFAULT 0,
      mo_ta_hieu_ung TEXT NOT NULL DEFAULT '',
      active INTEGER NOT NULL DEFAULT 1,
      updated_at INTEGER NOT NULL DEFAULT 0,
      FOREIGN KEY(temp_id) REFERENCES vat_pham_dinh_nghia(id_vp)
    );
    CREATE TABLE IF NOT EXISTS linh_dan_buff_nguoi_choi(
      user_id INTEGER NOT NULL,
      effect_key TEXT NOT NULL,
      value REAL NOT NULL DEFAULT 0,
      expires_at INTEGER NOT NULL DEFAULT 0,
      source_temp_id INTEGER NOT NULL DEFAULT 0,
      source_name TEXT NOT NULL DEFAULT '',
      purity_id INTEGER NOT NULL DEFAULT 1,
      purity_percent INTEGER NOT NULL DEFAULT 20,
      target_realm_order INTEGER NOT NULL DEFAULT 0,
      updated_at INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY(user_id,effect_key)
    );
    CREATE INDEX IF NOT EXISTS idx_linh_dan_buff_expire ON linh_dan_buff_nguoi_choi(expires_at);
    ''')
    ddcols={r['name'] for r in await (await c.execute('PRAGMA table_info(diem_danh_phan_thuong)')).fetchall()}
    if 'do_tinh_khiet_id' not in ddcols:
        await c.execute('ALTER TABLE diem_danh_phan_thuong ADD COLUMN do_tinh_khiet_id INTEGER NOT NULL DEFAULT 1')
    if 'do_tinh_khiet' not in ddcols:
        await c.execute('ALTER TABLE diem_danh_phan_thuong ADD COLUMN do_tinh_khiet INTEGER NOT NULL DEFAULT 20')

    # Mỗi Linh Đan có hiệu lực thực tế. Sức mạnh tăng theo cảnh giới yêu cầu + phẩm cấp;
    # độ tinh khiết của INSTANCE được nhân tiếp tại thời điểm dùng.
    rows=await (await c.execute('''SELECT id_vp,key,ten,type,pham_cap_id,canh_gioi_yeu_cau,do_tinh_khiet_id
                                  FROM vat_pham_dinh_nghia
                                  WHERE type=10 OR key='hoi_mau_dan'
                                  ORDER BY id_vp''')).fetchall()
    now=int(time.time())
    for r in rows:
        temp_id=int(r['id_vp']); name=str(r['ten'] or 'Linh Đan')
        prefix=name.split(' · ',1)[0].strip()
        realm_req=max(0,int(r['canh_gioi_yeu_cau'] or 0)); grade=max(1,int(r['pham_cap_id'] or 1))
        scale=1.0 + realm_req*.18 + (grade-1)*.11
        rr=await (await c.execute('SELECT id FROM cultivation_realm WHERE realm_order=?',(realm_req+1,))).fetchone()
        stage_exp=1000
        if rr:
            sr=await (await c.execute('SELECT required_exp FROM cultivation_stage WHERE realm_id=? ORDER BY stage LIMIT 1',(int(rr['id']),))).fetchone()
            if sr: stage_exp=max(100,int(sr['required_exp'] or 1000))
        instant_exp=max(100,int(stage_exp*(.10 + min(.16,(grade-1)*.008))))
        effects=_effect_recipe(prefix,scale,realm_req,grade,instant_exp)
        # Buff tức thời không cần thời hạn; buff chỉ số/tăng EXP có thời hạn 30m + scale.
        only_instant=all(k in {'hp_restore_percent','mana_restore_percent','instant_exp','breakthrough_bonus_percent'} for k,_ in effects)
        duration=0 if only_instant else int(1800 + realm_req*300 + (grade-1)*120)
        desc='; '.join(_fmt_effect(k,float(v)) for k,v in effects)
        if duration>0: desc += f'. Hiệu lực cơ bản {max(1,duration//60)} phút.'
        desc += ' Trung/Thượng/Cực phẩm và % tinh khiết cao sẽ tăng mạnh hiệu lực.'
        payload=[{'key':k,'value':round(float(v),4)} for k,v in effects]
        existing=await (await c.execute('SELECT effects_json,duration_seconds,mo_ta_hieu_ung FROM dan_duoc_hieu_ung WHERE temp_id=?',(temp_id,))).fetchone()
        if not existing:
            await c.execute('''INSERT INTO dan_duoc_hieu_ung(temp_id,effects_json,duration_seconds,mo_ta_hieu_ung,active,updated_at)
                               VALUES(?,?,?,?,1,?)''',
                            (temp_id,json.dumps(payload,ensure_ascii=False,separators=(',',':')),duration,desc,now))
        else:
            # V58 chỉ seed lần đầu; chỉnh tay trong DB về sau sẽ không bị startup ghi đè.
            desc=str(existing['mo_ta_hieu_ung'] or desc)
        # Không đè tên/ID; chỉ bổ sung mô tả sử dụng cụ thể. Đồng thời chuẩn hóa % mặc định
        # cho đúng khoảng của phẩm tinh khiết (catalog legacy từng có Hạ phẩm nhưng do_tinh_khiet=100).
        dpid=int(r['do_tinh_khiet_id'] or 1) if 'do_tinh_khiet_id' in r.keys() else 1
        pmin,pmax,_=PURITY_RANGES.get(dpid,PURITY_RANGES[1])
        midpoint=(pmin+pmax)//2
        await c.execute('UPDATE vat_pham_dinh_nghia SET mo_ta=?,do_tinh_khiet=CASE WHEN do_tinh_khiet BETWEEN ? AND ? THEN do_tinh_khiet ELSE ? END WHERE id_vp=?',
                        (f'{name}. {desc}',pmin,pmax,midpoint,temp_id))

    # Chuẩn hóa các instance Linh Đan legacy đang nằm trong Nhẫn Không Gian.
    pill_ids={int(r['id_vp']) for r in rows}
    players=await (await c.execute('SELECT user_id,nhan_khong_gian FROM nguoi_choi')).fetchall()
    for pr in players:
        try: inv=json.loads(pr['nhan_khong_gian'] or '[]')
        except Exception: inv=[]
        changed=False
        for item in inv:
            try: iid=int(item.get('id_vp',-1))
            except Exception: continue
            if iid not in pill_ids: continue
            dnrow=await (await c.execute('SELECT do_tinh_khiet_id,do_tinh_khiet FROM vat_pham_dinh_nghia WHERE id_vp=?',(iid,))).fetchone()
            pid=max(1,min(4,int(item.get('do_tinh_khiet_id') or (dnrow['do_tinh_khiet_id'] if dnrow else 1) or 1)))
            lo,hi,_=PURITY_RANGES.get(pid,PURITY_RANGES[1]); mid=(lo+hi)//2
            pct=int(item.get('do_tinh_khiet') or (dnrow['do_tinh_khiet'] if dnrow else mid) or mid)
            if pct<lo or pct>hi: pct=mid
            if int(item.get('do_tinh_khiet_id') or 0)!=pid or int(item.get('do_tinh_khiet') or 0)!=pct:
                item['do_tinh_khiet_id']=pid; item['do_tinh_khiet']=pct; changed=True
        if changed:
            await c.execute('UPDATE nguoi_choi SET nhan_khong_gian=? WHERE user_id=?',(json.dumps(inv,ensure_ascii=False,separators=(',',':')),int(pr['user_id'])))

    # Chuẩn hóa cấu hình điểm danh cũ: nếu chưa có lựa chọn, dùng Hạ phẩm 20%.
    await c.execute('UPDATE diem_danh_phan_thuong SET do_tinh_khiet_id=COALESCE(NULLIF(do_tinh_khiet_id,0),1), do_tinh_khiet=CASE WHEN do_tinh_khiet BETWEEN 1 AND 120 THEN do_tinh_khiet ELSE 20 END')
    await c.commit()
