import json
import re

FLAG_KEY='v56_skill_reward_rebalance'
MAIN_REWARDS={1: {'linh_thach': 500, 'items': [{'item': 10001, 'sl': 1}, {'item': 111, 'sl': 2}]}, 2: {'linh_thach': 500, 'exp': 100, 'items': [{'item': 900010, 'sl': 1}]}, 3: {'linh_thach': 800, 'exp': 250, 'items': [{'item': 111, 'sl': 3}, {'item': 900008, 'sl': 2}]}, 4: {'linh_thach': 1000, 'exp': 300, 'items': [{'item': 30001, 'sl': 3}]}, 5: {'linh_thach': 800, 'co_duyen': 2, 'items': [{'item': 40001, 'sl': 1}]}, 6: {'linh_thach': 1000, 'items': [{'item': 111, 'sl': 3}]}, 7: {'linh_thach': 1500, 'exp': 500, 'items': [{'item': 60001, 'sl': 1}, {'item': 111, 'sl': 3}]}, 8: {'linh_thach': 2500, 'exp': 800, 'items': [{'item': 60002, 'sl': 1}, {'item': 900008, 'sl': 3}]}, 9: {'linh_thach': 1000, 'items': [{'item': 30001, 'sl': 2}]}, 10: {'linh_thach': 1500, 'items': [{'item': 10002, 'sl': 1}]}, 11: {'linh_thach': 1200, 'items': [{'item': 111, 'sl': 3}]}, 12: {'linh_thach': 1500, 'items': [{'item': 60003, 'sl': 1}, {'item': 60401, 'sl': 1}]}, 13: {'linh_thach': 1800, 'items': [{'item': 900008, 'sl': 3}]}, 14: {'linh_thach': 2000, 'exp': 600, 'items': [{'item': 60004, 'sl': 1}]}, 15: {'linh_thach': 1800, 'items': [{'item': 111, 'sl': 5}]}, 16: {'linh_thach': 2500, 'exp': 1000, 'items': [{'item': 40001, 'sl': 2}]}, 17: {'linh_thach': 1500, 'items': [{'item': 30002, 'sl': 3}]}, 18: {'linh_thach': 1800, 'items': [{'item': 20001, 'sl': 3}]}, 19: {'linh_thach': 1500, 'items': [{'item': 30001, 'sl': 5}, {'item': 30002, 'sl': 3}, {'item': 72001, 'sl': 1}, {'item': 900005, 'sl': 2}, {'item': 900006, 'sl': 1}, {'item': 900007, 'sl': 1}]}, 20: {'linh_thach': 2000, 'items': [{'item': 71001, 'sl': 1}, {'item': 900009, 'sl': 1}]}, 21: {'linh_thach': 3000, 'exp': 1200, 'items': [{'item': 40001, 'sl': 3}]}, 22: {'linh_thach': 1800, 'items': [{'item': 20001, 'sl': 5}, {'item': 20002, 'sl': 3}]}, 23: {'linh_thach': 3500, 'exp': 1200, 'items': [{'item': 50001, 'sl': 1}, {'item': 900018, 'sl': 1}]}, 24: {'linh_thach': 4000, 'items': [{'item': 940001, 'sl': 1}, {'item': 20001, 'sl': 5}]}, 25: {'linh_thach': 2500, 'items': [{'item': 30003, 'sl': 5}]}, 26: {'linh_thach': 3000, 'items': [{'item': 111, 'sl': 5}]}, 27: {'linh_thach': 2200, 'items': [{'item': 30004, 'sl': 5}]}, 28: {'linh_thach': 3000, 'items': [{'item': 900008, 'sl': 5}]}, 29: {'linh_thach': 3500, 'items': [{'item': 111, 'sl': 5}, {'item': 900008, 'sl': 5}]}, 30: {'linh_thach': 3000, 'exp': 1000, 'items': [{'item': 40002, 'sl': 2}]}, 31: {'linh_thach': 6000, 'exp': 3000, 'items': [{'item': 60005, 'sl': 1}, {'item': 40003, 'sl': 3}, {'item': 60402, 'sl': 1}]}, 32: {'linh_thach': 2500, 'items': [{'item': 111, 'sl': 3}]}, 33: {'linh_thach': 3500, 'exp': 1200, 'items': [{'item': 60006, 'sl': 1}]}, 34: {'linh_thach': 4000, 'items': [{'item': 900010, 'sl': 1}]}, 35: {'linh_thach': 3500, 'items': [{'item': 20003, 'sl': 5}]}, 36: {'linh_thach': 4500, 'exp': 2500, 'items': [{'item': 40004, 'sl': 3}]}, 37: {'linh_thach': 10000, 'exp': 5000, 'co_duyen': 5, 'items': [{'item': 60007, 'sl': 1}, {'item': 60403, 'sl': 1}]}, 38: {'linh_thach': 15000, 'exp': 8000, 'co_duyen': 10, 'items': [{'item': 60008, 'sl': 1}, {'item': 940001, 'sl': 1}]}}
DAILY_REWARDS={'diet_quai': {'linh_thach': 1500, 'exp': 500, 'items': [{'item': 111, 'sl': 2}]}, 'che_tao': {'linh_thach': 2000, 'items': [{'item': 30001, 'sl': 3}, {'item': 20001, 'sl': 3}]}, 'bi_canh': {'linh_thach': 3000, 'exp': 1000, 'items': [{'item': 900008, 'sl': 2}]}, 'tong_mon': {'linh_thach': 1800, 'items': [{'item': 40001, 'sl': 1}]}, 'tu_luyen': {'linh_thach': 2500, 'exp': 800, 'items': [{'item': 30002, 'sl': 2}]}}
CHECKIN_REWARDS = [
    {'linh_thach': 1000, 'items': [{'item': 111, 'sl': 3}]},
    {'linh_thach': 1200, 'items': [{'item': 900008, 'sl': 2}]},
    {'exp': 500, 'items': [{'item': 30001, 'sl': 3}]},
    {'linh_thach': 1500, 'items': [{'item': 20001, 'sl': 3}]},
    {'linh_thach': 1800, 'items': [{'item': 40001, 'sl': 2}, {'item': 111, 'sl': 3}]},
    {'exp': 800, 'items': [{'item': 71001, 'sl': 1}]},
    {'linh_thach': 3000, 'exp': 1000, 'items': [{'item': 40001, 'sl': 2}]},
    {'linh_thach': 2000, 'items': [{'item': 111, 'sl': 5}, {'item': 900008, 'sl': 3}]},
    {'exp': 1200, 'items': [{'item': 30002, 'sl': 4}]},
    {'linh_thach': 2500, 'items': [{'item': 20002, 'sl': 4}]},
    {'linh_thach': 2800, 'items': [{'item': 900010, 'sl': 1}, {'item': 900008, 'sl': 3}]},
    {'exp': 1500, 'items': [{'item': 50001, 'sl': 1}]},
    {'linh_thach': 3200, 'items': [{'item': 900009, 'sl': 1}]},
    {'linh_thach': 3500, 'exp': 1800, 'items': [{'item': 40002, 'sl': 3}]},
    {'linh_thach': 5000, 'items': [{'item': 40003, 'sl': 3}, {'item': 111, 'sl': 5}]},
    {'exp': 2200, 'items': [{'item': 30003, 'sl': 5}]},
    {'linh_thach': 4000, 'items': [{'item': 20003, 'sl': 5}]},
    {'linh_thach': 4500, 'items': [{'item': 71002, 'sl': 1}]},
    {'exp': 2600, 'items': [{'item': 900010, 'sl': 1}]},
    {'linh_thach': 5000, 'items': [{'item': 900018, 'sl': 1}]},
    {'linh_thach': 6500, 'exp': 3000, 'items': [{'item': 940001, 'sl': 1}, {'item': 40002, 'sl': 3}]},
    {'linh_thach': 5500, 'items': [{'item': 111, 'sl': 8}, {'item': 900008, 'sl': 5}]},
    {'exp': 3500, 'items': [{'item': 30004, 'sl': 6}]},
    {'linh_thach': 6000, 'items': [{'item': 20004, 'sl': 6}]},
    {'linh_thach': 7000, 'items': [{'item': 50002, 'sl': 1}, {'item': 40003, 'sl': 3}]},
    {'exp': 4200, 'items': [{'item': 50002, 'sl': 1}]},
    {'linh_thach': 8000, 'items': [{'item': 40003, 'sl': 5}]},
    {'linh_thach': 9000, 'exp': 5000, 'items': [{'item': 940002, 'sl': 1}, {'item': 40004, 'sl': 3}]},
    {'linh_thach': 10000, 'items': [{'item': 940001, 'sl': 1}, {'item': 30005, 'sl': 5}]},
    {'linh_thach': 15000, 'exp': 8000, 'co_duyen': 5, 'items': [{'item': 940002, 'sl': 1}, {'item': 40004, 'sl': 5}, {'item': 20005, 'sl': 5}]},
]

def _skill_coeff(row):
    old=max(0.0,float(row['thong_so'] or 0)); kind=int(row['kha_nang'] or 0); passive=int(row['loai_kn'] or 0)==1
    stat=str(row['chi_so_su_dung'] or '').lower(); realm=max(0,int(row['canh_gioi_yeu_cau'] or 0))
    # Crit rate/damage lưu dạng tỷ lệ trực tiếp (0.5 = 50%), không nhân như stat thường.
    if stat in ('ti_le_bao_kich','sat_thuong_bao_kich'):
        return old
    if kind==0:
        if passive:
            return round(min(8.0,max(1.0+realm*.08,old*1.30+.25)),3)
        return round(min(12.0,max(1.75+realm*.10,old*1.75+.75+realm*.05)),3)
    if kind in (1,2,3):
        if passive:
            return round(min(6.0,max(old,old*1.15+.10)),3)
        return round(min(8.0,max(old,old*1.30+.20)),3)
    return old

def _replace_desc(desc,old,new):
    text=str(desc or '')
    # Chỉ thay hệ số ở câu Dùng ... ×N; tránh đụng các con số cảnh giới/nội năng/hồi chiêu.
    pat=r'(Dùng\s+[^\n×]+×)'+re.escape(f'{old:g}')+r'(?=\s|$)'
    text=re.sub(pat,lambda m:m.group(1)+f'{new:g}',text,count=1)
    text=text.replace('Dùng ATK','Dùng Chiến lực').replace('Dùng HP','Dùng Khí huyết').replace('Dùng DEF','Dùng Phòng ngự').replace('Dùng Tốc độ','Dùng Thân pháp')
    return text

async def init_v56(db):
    c=db._conn
    # Điểm danh dùng cùng cấu trúc thuong_json với nhiệm vụ; giữ items_json để tương thích dữ liệu cũ.
    cols={r['name'] for r in await (await c.execute('PRAGMA table_info(diem_danh_phan_thuong)')).fetchall()}
    if 'thuong_json' not in cols:
        await c.execute("ALTER TABLE diem_danh_phan_thuong ADD COLUMN thuong_json TEXT NOT NULL DEFAULT '{}'")
    hcols={r['name'] for r in await (await c.execute('PRAGMA table_info(lich_su_diem_danh)')).fetchall()}
    if 'thuong_json' not in hcols:
        await c.execute("ALTER TABLE lich_su_diem_danh ADD COLUMN thuong_json TEXT NOT NULL DEFAULT '{}'")
    flag=await (await c.execute('SELECT value FROM cau_hinh WHERE key=?',(FLAG_KEY,))).fetchone()
    if flag and str(flag['value'])=='1':
        await c.commit(); return

    # Nâng thong_so một lần. Kỹ năng tấn công tăng mạnh hơn; buff/hồi/khiên tăng vừa phải.
    rows=await (await c.execute('SELECT * FROM ky_nang_dinh_nghia WHERE enabled=1')).fetchall()
    for r in rows:
        old=float(r['thong_so'] or 0); new=_skill_coeff(r)
        if abs(new-old)>1e-9:
            await c.execute('UPDATE ky_nang_dinh_nghia SET thong_so=?,mo_ta=? WHERE key=?',(new,_replace_desc(r['mo_ta'],old,new),r['key']))
        else:
            desc=_replace_desc(r['mo_ta'],old,new)
            if desc!=str(r['mo_ta'] or ''): await c.execute('UPDATE ky_nang_dinh_nghia SET mo_ta=? WHERE key=?',(desc,r['key']))

    tables={str(r['name']) for r in await (await c.execute("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()}
    # DB cũ có bảng nhiệm vụ cốt truyện dạng hàng; DB mới dùng JSON/event progress và không tạo lại bảng legacy.
    if 'nhiem_vu_cot_truyen' in tables:
        for qid,reward in MAIN_REWARDS.items():
            await c.execute('UPDATE nhiem_vu_cot_truyen SET thuong_json=? WHERE id=?',(json.dumps(reward,ensure_ascii=False,separators=(',',':')),qid))
    if 'nhiem_vu_hang_ngay_cau_hinh' in tables:
        for key,reward in DAILY_REWARDS.items():
            await c.execute('UPDATE nhiem_vu_hang_ngay_cau_hinh SET thuong_json=? WHERE key=?',(json.dumps(reward,ensure_ascii=False,separators=(',',':')),key))
    for day,reward in enumerate(CHECKIN_REWARDS,1):
        payload=json.dumps(reward,ensure_ascii=False,separators=(',',':'))
        await c.execute("INSERT INTO diem_danh_phan_thuong(ngay_thu,items_json,thuong_json,active) VALUES(?,'[]',?,1) ON CONFLICT(ngay_thu) DO UPDATE SET thuong_json=excluded.thuong_json,active=1",(day,payload))

    await c.execute('INSERT INTO cau_hinh(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(FLAG_KEY,'1'))
    await c.commit()
