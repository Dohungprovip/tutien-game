import json
from .v56_upgrade import CHECKIN_REWARDS

FLAG_KEY = 'v57_dong_phu_decor'

SUFFIXES = [
    'Thanh Phong','Tử Trúc','Huyền Thủy','Liệt Dương','Cửu U','Bạch Ngọc','Thanh Liên','Xích Hà','Hàn Nguyệt','Tinh Sa',
    'Vân Hải','Lôi Minh','Huyền Hoàng','Thiên Mộc','Địa Mạch','Long Văn','Phượng Vũ','Kim Ô','Ngân Hà','Bắc Đẩu',
    'Thái Hư','Vạn Tượng','Càn Khôn','Âm Dương','Ngũ Hành','Tử Vi','Hỗn Nguyên','Thiên Cơ','Linh Hư','Bích Lạc',
    'Hoàng Tuyền','Trường Sinh','Vô Cực','Chân Võ','Thái Sơ','Hồng Mông','Đạo Huyền','Linh Tiêu','Cửu Thiên','Vạn Cổ',
    'Băng Tâm','Xích Diễm','Phong Lôi','Tinh Vẫn','Nguyệt Hoa','Nhật Diệu','Thiên Sơn','Hải Tâm','Đế Quang','Tiên Vận'
]

QUALITY = {
    1: {'name':'Hạ phẩm','duration':3*86400,'currency':900001,'base_price':25000},
    2: {'name':'Trung phẩm','duration':7*86400,'currency':900001,'base_price':80000},
    3: {'name':'Thượng phẩm','duration':15*86400,'currency':900003,'base_price':200},
    4: {'name':'Cực phẩm','duration':60*86400,'currency':900004,'base_price':200},
}


def quality_for_index(i):
    # 50 món / loại: 20 Hạ, 15 Trung, 10 Thượng, 5 Cực.
    if i <= 20: return 1, i
    if i <= 35: return 2, i-20
    if i <= 45: return 3, i-35
    return 4, i-45


def lerp_int(lo, hi, pos, count):
    if count <= 1: return int(lo)
    return int(round(lo + (hi-lo) * (pos-1) / (count-1)))


def effect_values(kind, qid, pos):
    counts={1:20,2:15,3:10,4:5}; n=counts[qid]
    if kind=='tu_linh_tran':
        ranges={1:(5,12),2:(13,22),3:(23,35),4:(36,50)}; return {30:lerp_int(*ranges[qid],pos,n)}
    if kind=='da_linh_chau':
        ranges={1:(5,15),2:(16,30),3:(31,55),4:(60,100)}; return {31:lerp_int(*ranges[qid],pos,n)}
    if kind=='giuong':
        amount={1:(10,30),2:(35,60),3:(70,120),4:(150,250)}
        speed={1:(10,30),2:(35,60),3:(70,120),4:(150,250)}
        respawn={1:(5,10),2:(12,20),3:(25,40),4:(45,70)}
        return {32:lerp_int(*amount[qid],pos,n),33:lerp_int(*speed[qid],pos,n),34:lerp_int(*respawn[qid],pos,n)}
    if kind=='noi_that':
        ranges={1:(50,150),2:(200,400),3:(500,1000),4:(1500,3000)}; return {35:lerp_int(*ranges[qid],pos,n)}
    return {}


def price_for(qid, pos):
    if qid==1: return 25000 + (pos-1)*2500
    if qid==2: return 80000 + (pos-1)*6000
    if qid==3: return 200 + (pos-1)*35
    return 200 + (pos-1)*150


async def _ensure_type(c, name, desc):
    r=await (await c.execute('SELECT id_type FROM type_vp WHERE ten_type=?',(name,))).fetchone()
    if r: return int(r['id_type'])
    m=await (await c.execute('SELECT COALESCE(MAX(id_type),0) m FROM type_vp')).fetchone(); nid=int(m['m'])+1
    await c.execute('INSERT INTO type_vp(id_type,ten_type,mo_ta) VALUES(?,?,?)',(nid,name,desc)); return nid


async def init_v57(db):
    c=db._conn
    await c.executescript('''
    CREATE TABLE IF NOT EXISTS dong_phu_vat_pham_cau_hinh(
      temp_id INTEGER PRIMARY KEY,
      loai TEXT NOT NULL,
      do_tinh_khiet_id INTEGER NOT NULL,
      thoi_gian_ton_tai_giay INTEGER NOT NULL,
      gia INTEGER NOT NULL,
      vp_mua INTEGER NOT NULL,
      active INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS dong_phu_bai_tri(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id INTEGER NOT NULL,
      loai TEXT NOT NULL,
      temp_id INTEGER NOT NULL,
      ten TEXT NOT NULL,
      do_tinh_khiet_id INTEGER NOT NULL,
      opts_json TEXT NOT NULL DEFAULT '[]',
      bat_dau_luc INTEGER NOT NULL,
      het_han_luc INTEGER NOT NULL,
      UNIQUE(user_id,loai)
    );
    CREATE INDEX IF NOT EXISTS idx_dong_phu_bai_tri_user_end ON dong_phu_bai_tri(user_id,het_han_luc);
    ''')

    # Option IDs riêng cho Động Phủ.
    option_defs=[
      (30,'dong_phu_giam_cd_tu_luyen_percent','Giảm % thời gian chờ giữa hai lần Tu luyện khi đang bài trí trong Động Phủ.'),
      (31,'dong_phu_be_quan_exp_percent','Tăng % EXP nhận được từ Bế Quan khi Dạ Linh Châu còn hiệu lực.'),
      (32,'dong_phu_hoi_mau_ngoai_chien_percent','Tăng % lượng Khí huyết hồi thụ động ngoài chiến đấu mỗi nhịp.'),
      (33,'dong_phu_toc_do_hoi_mau_percent','Tăng % tốc độ hồi thụ động ngoài chiến đấu, làm ngắn khoảng cách giữa các nhịp hồi.'),
      (34,'dong_phu_hoi_sinh_hp_percent','Tăng thêm % Khí huyết tối đa được hồi khi thất bại và trở về thành.'),
      (35,'dong_phu_khi_van','Tăng Khí vận khi nội thất còn được bài trí trong Động Phủ.'),
    ]
    for oid,key,desc in option_defs:
        await c.execute('INSERT INTO vat_pham_chi_so(id_chi_so,tac_dung,mo_ta) VALUES(?,?,?) ON CONFLICT(id_chi_so) DO UPDATE SET tac_dung=excluded.tac_dung,mo_ta=excluded.mo_ta',(oid,key,desc))

    types={
      'tu_linh_tran': await _ensure_type(c,'dong_phu_tu_linh_tran','Tụ Linh Trận bài trí Động Phủ, giảm hồi chiêu Tu luyện.'),
      'da_linh_chau': await _ensure_type(c,'dong_phu_da_linh_chau','Dạ Linh Châu bài trí Động Phủ, tăng EXP Bế Quan.'),
      'giuong': await _ensure_type(c,'dong_phu_giuong','Linh Sàng/Giường Động Phủ, tăng hồi phục ngoài chiến đấu và hồi sinh khi thất bại.'),
      'noi_that': await _ensure_type(c,'dong_phu_noi_that','Nội thất Động Phủ, tăng Khí vận.'),
    }

    # Seed 200 vật phẩm, dùng khoảng ID riêng 960000-960349.
    defs={
      'tu_linh_tran':('Tụ Linh Trận',960000,types['tu_linh_tran'],'🧿'),
      'da_linh_chau':('Dạ Linh Châu',960100,types['da_linh_chau'],'🔮'),
      'giuong':('Linh Sàng',960200,types['giuong'],'🛏️'),
      'noi_that':('Nội Thất',960300,types['noi_that'],'🏮'),
    }
    for kind,(prefix,start,tid,icon) in defs.items():
        for i,suffix in enumerate(SUFFIXES,1):
            qid,pos=quality_for_index(i); q=QUALITY[qid]; iid=start+i
            effects=effect_values(kind,qid,pos)
            if kind=='tu_linh_tran': effect_desc=f"Giảm {effects[30]}% thời gian chờ Tu luyện."
            elif kind=='da_linh_chau': effect_desc=f"Tăng {effects[31]}% EXP Bế Quan."
            elif kind=='giuong': effect_desc=f"Hồi ngoài chiến đấu +{effects[32]}% lượng, +{effects[33]}% tốc độ; khi thất bại hồi thêm {effects[34]}% Khí huyết tối đa."
            else: effect_desc=f"Khí vận +{effects[35]}."
            name=f'{prefix} · {suffix}'
            desc=f"{icon} Đồ bài trí Động Phủ {q['name']}. {effect_desc} Sau khi bài trí tồn tại {q['duration']//86400} ngày rồi tiêu tán. Không có bản vẽ và không thể chế tạo."
            await c.execute('''INSERT INTO vat_pham_dinh_nghia(id_vp,key,ten,type,do_tinh_khiet,canh_gioi_yeu_cau,tao_boi_admin,drop_rate,admin_only,hidden,cho_phep_stack,mo_ta,pham_cap_id,do_tinh_khiet_id,thoi_gian_ap)
              VALUES(?,?,?,?,?,0,0,0,0,0,0,?,1,?,?)
              ON CONFLICT(id_vp) DO UPDATE SET key=excluded.key,ten=excluded.ten,type=excluded.type,do_tinh_khiet=excluded.do_tinh_khiet,drop_rate=0,admin_only=0,hidden=0,cho_phep_stack=0,mo_ta=excluded.mo_ta,pham_cap_id=1,do_tinh_khiet_id=excluded.do_tinh_khiet_id,thoi_gian_ap=excluded.thoi_gian_ap''',
              (iid,f'dong_phu_{kind}_{i:02d}',name,tid,{1:20,2:55,3:85,4:110}[qid],desc,qid,q['duration']))
            await c.execute('DELETE FROM vat_pham_option_mac_dinh WHERE temp_id=?',(iid,))
            for oid,val in effects.items():
                await c.execute('INSERT INTO vat_pham_option_mac_dinh(temp_id,id_chi_so,gia_tri) VALUES(?,?,?)',(iid,oid,float(val)))
            await c.execute('''INSERT INTO dong_phu_vat_pham_cau_hinh(temp_id,loai,do_tinh_khiet_id,thoi_gian_ton_tai_giay,gia,vp_mua,active)
              VALUES(?,?,?,?,?,?,1) ON CONFLICT(temp_id) DO UPDATE SET loai=excluded.loai,do_tinh_khiet_id=excluded.do_tinh_khiet_id,thoi_gian_ton_tai_giay=excluded.thoi_gian_ton_tai_giay,gia=excluded.gia,vp_mua=excluded.vp_mua,active=1''',
              (iid,kind,qid,q['duration'],price_for(qid,pos),q['currency']))

    # NPC/địa điểm + 4 tab shop. Hai món mỗi loại/ngày được xử lý trong ensure_city_stock().
    npc=await (await c.execute("SELECT id_npc FROM npc_template WHERE key='npc_dong_phu_cac'" )).fetchone()
    if npc:
        npc_id=int(npc['id_npc']); await c.execute("UPDATE npc_template SET ten_npc='Động Phủ Các Chưởng Quầy',avatar='🏡',loai_npc='dong_phu_cac',loi_chao='Động Phủ cũng là một phần đạo cơ. Mỗi ngày bổn các chỉ bày tám món kỳ vật: hai món cho mỗi loại bài trí.' WHERE id_npc=?",(npc_id,))
    else:
        cur=await c.execute("INSERT INTO npc_template(key,ten_npc,avatar,loai_npc,loi_chao,mo_ta) VALUES('npc_dong_phu_cac','Động Phủ Các Chưởng Quầy','🏡','dong_phu_cac','Động Phủ cũng là một phần đạo cơ. Mỗi ngày bổn các chỉ bày tám món kỳ vật: hai món cho mỗi loại bài trí.','Chuyên bán kỳ vật bài trí Động Phủ.')")
        npc_id=int(cur.lastrowid)
    loc=await (await c.execute("SELECT id FROM dia_diem_thanh WHERE key='dong_phu_cac'" )).fetchone()
    menu=json.dumps([{'key':'mua_bai_tri_dong_phu','ten':'Mua đồ bài trí Động Phủ','icon':'🏡','kieu':'shop'}],ensure_ascii=False,separators=(',',':'))
    if loc:
        loc_id=int(loc['id']); await c.execute('UPDATE dia_diem_thanh SET ten=?,npc_id=?,thu_tu=?,mo_ta=?,menu_json=? WHERE id=?',('Động Phủ Các',npc_id,5,'Kỳ vật bài trí và tăng cường Động Phủ.',menu,loc_id))
    else:
        cur=await c.execute('INSERT INTO dia_diem_thanh(key,ten,npc_id,thu_tu,mo_ta,menu_json) VALUES(?,?,?,?,?,?)',('dong_phu_cac','Động Phủ Các',npc_id,5,'Kỳ vật bài trí và tăng cường Động Phủ.',menu)); loc_id=int(cur.lastrowid)
    tabs=[
      (117,'Tụ Linh Trận','dong_phu_tu_linh_tran',types['tu_linh_tran']),
      (118,'Dạ Linh Châu','dong_phu_da_linh_chau',types['da_linh_chau']),
      (119,'Linh Sàng','dong_phu_giuong',types['giuong']),
      (120,'Nội Thất','dong_phu_noi_that',types['noi_that']),
    ]
    for order,(tab_id,name,key,tid) in enumerate(tabs,1):
        await c.execute('''INSERT INTO tab_shop(id_tab_shop,ten_tab_shop,key,dia_diem_id,type_vp_id,thu_tu,is_active,menu_key)
          VALUES(?,?,?,?,?,?,1,'mua_bai_tri_dong_phu') ON CONFLICT(id_tab_shop) DO UPDATE SET ten_tab_shop=excluded.ten_tab_shop,key=excluded.key,dia_diem_id=excluded.dia_diem_id,type_vp_id=excluded.type_vp_id,thu_tu=excluded.thu_tu,is_active=1,menu_key='mua_bai_tri_dong_phu' ''',(tab_id,name,key,loc_id,tid,order))

    # V57: điểm danh không phát Công Pháp/Sách Kỹ Năng. Ghi lại cả DB đã chạy V56 trước đó.
    for day,reward in enumerate(CHECKIN_REWARDS,1):
        payload=json.dumps(reward,ensure_ascii=False,separators=(',',':'))
        await c.execute("INSERT INTO diem_danh_phan_thuong(ngay_thu,items_json,thuong_json,active) VALUES(?,'[]',?,1) ON CONFLICT(ngay_thu) DO UPDATE SET items_json='[]',thuong_json=excluded.thuong_json,active=1",(day,payload))

    await c.execute('INSERT INTO cau_hinh(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(FLAG_KEY,'1'))
    await c.commit()
