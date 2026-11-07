from .title_service import equipped_title
from src.core.player_locks import lock_players
import time
import unicodedata
import json
import uuid
from datetime import datetime, timezone, timedelta
try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None

ONLINE_WINDOW = 120

async def init_social(db):
    c = await db._conn.execute('PRAGMA table_info(nguoi_choi)')
    cols = {r['name'] for r in await c.fetchall()}
    for name, ddl in {
        'quan_he':'INTEGER NOT NULL DEFAULT 0',
        'gioi_tinh':'INTEGER NOT NULL DEFAULT 0',
        'last_online':'INTEGER NOT NULL DEFAULT 0',
    }.items():
        if name not in cols:
            await db._conn.execute(f'ALTER TABLE nguoi_choi ADD COLUMN {name} {ddl}')
    await db._conn.executescript('''
    CREATE TABLE IF NOT EXISTS type_quan_he(
      id INTEGER PRIMARY KEY,
      key TEXT NOT NULL UNIQUE,
      ten TEXT NOT NULL,
      mo_ta TEXT NOT NULL DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS quan_he_nguoi_choi(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id_1 INTEGER NOT NULL,
      user_id_2 INTEGER NOT NULL,
      loai_quan_he INTEGER NOT NULL,
      created_at INTEGER NOT NULL,
      UNIQUE(user_id_1,user_id_2),
      FOREIGN KEY(loai_quan_he) REFERENCES type_quan_he(id)
    );
    CREATE TABLE IF NOT EXISTS yeu_cau_quan_he(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      nguoi_gui INTEGER NOT NULL,
      nguoi_nhan INTEGER NOT NULL,
      loai_quan_he INTEGER NOT NULL,
      created_at INTEGER NOT NULL,
      UNIQUE(nguoi_gui,nguoi_nhan,loai_quan_he)
    );
    CREATE TABLE IF NOT EXISTS chat_the_gioi(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id INTEGER NOT NULL,
      noi_dung TEXT NOT NULL,
      created_at INTEGER NOT NULL
    );
    CREATE TABLE IF NOT EXISTS ban_list(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      tu_cam TEXT NOT NULL UNIQUE,
      is_active INTEGER NOT NULL DEFAULT 1,
      ghi_chu TEXT NOT NULL DEFAULT '',
      created_at INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS ban_list_ten(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      tu_cam TEXT NOT NULL UNIQUE,
      is_active INTEGER NOT NULL DEFAULT 1,
      ghi_chu TEXT NOT NULL DEFAULT '',
      created_at INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS chat_rieng(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      nguoi_gui INTEGER NOT NULL,
      nguoi_nhan INTEGER NOT NULL,
      noi_dung TEXT NOT NULL,
      created_at INTEGER NOT NULL,
      read_at INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS giao_dich_phien(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      nguoi_1 INTEGER NOT NULL,
      nguoi_2 INTEGER NOT NULL,
      trang_thai TEXT NOT NULL DEFAULT 'cho_phan_hoi',
      xac_nhan_1 INTEGER NOT NULL DEFAULT 0,
      xac_nhan_2 INTEGER NOT NULL DEFAULT 0,
      created_at INTEGER NOT NULL,
      updated_at INTEGER NOT NULL,
      expires_at INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS giao_dich_phien_vat_pham(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      phien_id INTEGER NOT NULL,
      chu_so_huu INTEGER NOT NULL,
      item_json TEXT NOT NULL,
      created_at INTEGER NOT NULL,
      FOREIGN KEY(phien_id) REFERENCES giao_dich_phien(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS social_system_state(
      key TEXT PRIMARY KEY,
      value TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX IF NOT EXISTS idx_chat_rieng_pair ON chat_rieng(nguoi_gui,nguoi_nhan,id);
    CREATE INDEX IF NOT EXISTS idx_chat_rieng_receiver ON chat_rieng(nguoi_nhan,read_at,id);
    CREATE INDEX IF NOT EXISTS idx_giao_dich_phien_1 ON giao_dich_phien(nguoi_1,trang_thai,id DESC);
    CREATE INDEX IF NOT EXISTS idx_giao_dich_phien_2 ON giao_dich_phien(nguoi_2,trang_thai,id DESC);
    CREATE INDEX IF NOT EXISTS idx_giao_dich_phien_items ON giao_dich_phien_vat_pham(phien_id,chu_so_huu,id);
    CREATE INDEX IF NOT EXISTS idx_chat_the_gioi_created ON chat_the_gioi(created_at DESC);
    CREATE INDEX IF NOT EXISTS idx_qh_user1 ON quan_he_nguoi_choi(user_id_1,loai_quan_he);
    CREATE INDEX IF NOT EXISTS idx_qh_user2 ON quan_he_nguoi_choi(user_id_2,loai_quan_he);
    CREATE TRIGGER IF NOT EXISTS trg_mot_dao_lu_insert
    BEFORE INSERT ON quan_he_nguoi_choi
    WHEN NEW.loai_quan_he=1 AND EXISTS(
      SELECT 1 FROM quan_he_nguoi_choi q WHERE q.loai_quan_he=1 AND
      (q.user_id_1 IN (NEW.user_id_1,NEW.user_id_2) OR q.user_id_2 IN (NEW.user_id_1,NEW.user_id_2))
    )
    BEGIN SELECT RAISE(ABORT,'Mỗi người chỉ được có 1 Đạo Lữ'); END;
    CREATE TRIGGER IF NOT EXISTS trg_mot_dao_lu_update
    BEFORE UPDATE OF loai_quan_he ON quan_he_nguoi_choi
    WHEN NEW.loai_quan_he=1 AND OLD.loai_quan_he<>1 AND EXISTS(
      SELECT 1 FROM quan_he_nguoi_choi q WHERE q.loai_quan_he=1 AND q.id<>NEW.id AND
      (q.user_id_1 IN (NEW.user_id_1,NEW.user_id_2) OR q.user_id_2 IN (NEW.user_id_1,NEW.user_id_2))
    )
    BEGIN SELECT RAISE(ABORT,'Mỗi người chỉ được có 1 Đạo Lữ'); END;
    ''')
    await db._conn.executemany('INSERT OR IGNORE INTO type_quan_he(id,key,ten,mo_ta) VALUES(?,?,?,?)',[
        (0,'dao_huu','Đạo hữu','Bạn bè/đạo hữu'),
        (1,'dao_lu','Đạo lữ','Quan hệ đạo lữ'),
        (2,'ke_thu','Kẻ thù','Người chơi bị đánh dấu là kẻ thù'),
    ])
    # V49: tạo ban-list riêng cho tên; dữ liệu hiện tại chỉ được copy bằng INSERT OR IGNORE.
    await db._conn.execute("""INSERT OR IGNORE INTO ban_list_ten(tu_cam,is_active,ghi_chu,created_at)
        SELECT tu_cam,is_active,
               CASE WHEN TRIM(ghi_chu)='' THEN 'Nhập từ ban_list khi nâng V49' ELSE ghi_chu END,
               created_at
        FROM ban_list WHERE TRIM(tu_cam)<>''""")
    # V90: option khóa giao dịch. ID 36 nối tiếp schema hiện tại; logic runtime tìm theo tac_dung nên không phụ thuộc cứng ID.
    await db._conn.execute("""INSERT INTO vat_pham_chi_so(id_chi_so,tac_dung,mo_ta)
        VALUES(36,'khong_the_giao_dich','Vật phẩm có option này không thể đặt vào giao dịch giữa người chơi.')
        ON CONFLICT(id_chi_so) DO UPDATE SET tac_dung=excluded.tac_dung,mo_ta=excluded.mo_ta""")
    # Xóa bảng giao dịch bán/mua cũ cùng toàn bộ cột mồ côi (gia_linh_thach, nguoi_ban, nguoi_mua...).
    await db._conn.execute('DROP TABLE IF EXISTS giao_dich_nguoi_choi')
    await db._conn.commit()

_LAST_TOUCH: dict[int, int] = {}
TOUCH_INTERVAL = 30   # V108: giây; ONLINE_WINDOW là 120 nên ghi thưa hơn vẫn đúng trạng thái online


async def touch_online(db,user_id,force=False):
    # V108: trước đây mọi request API đều UPDATE + COMMIT; nay mỗi người chơi ghi tối đa 30 giây/lần.
    now=int(time.time()); uid=int(user_id)
    if not force and now-_LAST_TOUCH.get(uid,0)<TOUCH_INTERVAL:
        return
    _LAST_TOUCH[uid]=now
    if len(_LAST_TOUCH)>50000:
        for k in [k for k,t in _LAST_TOUCH.items() if now-t>ONLINE_WINDOW]: _LAST_TOUCH.pop(k,None)
    await db._conn.execute('UPDATE nguoi_choi SET last_online=? WHERE user_id=?',(now,uid))
    await db._conn.commit()

async def dao_lu_online(db,user_id):
    now=int(time.time())
    row=await (await db._conn.execute('''SELECT n.last_online FROM quan_he_nguoi_choi q JOIN nguoi_choi n
      ON n.user_id=CASE WHEN q.user_id_1=? THEN q.user_id_2 ELSE q.user_id_1 END
      WHERE q.loai_quan_he=1 AND (q.user_id_1=? OR q.user_id_2=?) LIMIT 1''',(user_id,user_id,user_id))).fetchone()
    return bool(row and int(row['last_online'] or 0)>=now-ONLINE_WINDOW)

def _pair(a,b):
    return (a,b) if a<b else (b,a)

async def _progress_tuple(db,user_id):
    p=await db.get_player(user_id)
    return (int(p['cultivation_realm_id'] or 1),int(p['cultivation_stage'] or 1),int(p['cultivation_exp'] or 0))

async def _realm_display(db,p):
    r=await db.def_fetchone('SELECT name FROM cultivation_realm WHERE id=?',(p['cultivation_realm_id'],))
    so={1:'Nhất',2:'Nhị',3:'Tam',4:'Tứ',5:'Ngũ',6:'Lục',7:'Thất',8:'Bát',9:'Cửu'}
    name=r['name'] if r else 'Không rõ'; name=name if 'Cảnh' in name else name+' Cảnh'; return f"{name} {so.get(int(p['cultivation_stage'] or 1),str(p['cultivation_stage']))} tầng"

async def search_players(db,viewer_id,keyword):
    keyword=(keyword or '').strip()
    if not keyword:return []
    rows=await (await db._conn.execute('''SELECT user_id,ten,gioi_tinh,last_online,cultivation_realm_id,cultivation_stage,cultivation_exp
      FROM nguoi_choi WHERE user_id<>? AND ten LIKE ? COLLATE NOCASE ORDER BY ten LIMIT 20''',(viewer_id,f'%{keyword}%'))).fetchall()
    vp=await _progress_tuple(db,viewer_id); now=int(time.time())
    out=[]
    for p in rows:
        tp=(int(p['cultivation_realm_id'] or 1),int(p['cultivation_stage'] or 1),int(p['cultivation_exp'] or 0))
        q=await (await db._conn.execute('SELECT loai_quan_he FROM quan_he_nguoi_choi WHERE user_id_1=? AND user_id_2=?',_pair(viewer_id,p['user_id']))).fetchone()
        out.append({'user_id':p['user_id'],'ten':p['ten'],'gioi_tinh':int(p['gioi_tinh'] or 0),'online':int(p['last_online'] or 0)>=now-ONLINE_WINDOW,
                    'quan_he':int(q['loai_quan_he']) if q else None,'tu_vi_hien_thi':await _realm_display(db,p) if vp>tp else 'bị thiên đạo che mờ'})
    return out

async def relationship_list(db,viewer_id,loai):
    rows=await (await db._conn.execute('''SELECT n.* FROM quan_he_nguoi_choi q JOIN nguoi_choi n
      ON n.user_id=CASE WHEN q.user_id_1=? THEN q.user_id_2 ELSE q.user_id_1 END
      WHERE q.loai_quan_he=? AND (q.user_id_1=? OR q.user_id_2=?) ORDER BY n.ten''',(viewer_id,loai,viewer_id,viewer_id))).fetchall()
    vp=await _progress_tuple(db,viewer_id); now=int(time.time()); out=[]
    for p in rows:
        tp=(int(p['cultivation_realm_id'] or 1),int(p['cultivation_stage'] or 1),int(p['cultivation_exp'] or 0))
        out.append({'user_id':p['user_id'],'ten':p['ten'],'gioi_tinh':int(p['gioi_tinh'] or 0),'online':int(p['last_online'] or 0)>=now-ONLINE_WINDOW,
                    'tu_vi_hien_thi':await _realm_display(db,p) if vp>tp else 'bị thiên đạo che mờ'})
    return out

async def send_request(db,src,dst,loai):
    if src==dst:return False,'Không thể gửi yêu cầu cho chính mình.'
    if loai not in (0,1):return False,'Loại yêu cầu không hợp lệ.'
    a=await db.get_player(src); b=await db.get_player(dst)
    if not b:return False,'Không tìm thấy người chơi.'
    pair=_pair(src,dst)
    existing=await (await db._conn.execute('SELECT loai_quan_he FROM quan_he_nguoi_choi WHERE user_id_1=? AND user_id_2=?',pair)).fetchone()
    if loai==1:
        if int(a['gioi_tinh'] or 0)==int(b['gioi_tinh'] or 0):return False,'Chỉ có thể gửi yêu cầu kết Đạo Lữ cho người khác giới tính.'
        mine=await (await db._conn.execute('SELECT 1 FROM quan_he_nguoi_choi WHERE loai_quan_he=1 AND (user_id_1=? OR user_id_2=?)',(src,src))).fetchone()
        theirs=await (await db._conn.execute('SELECT 1 FROM quan_he_nguoi_choi WHERE loai_quan_he=1 AND (user_id_1=? OR user_id_2=?)',(dst,dst))).fetchone()
        if mine or theirs:return False,'Một trong hai người đã có Đạo Lữ.'
        if not existing or int(existing['loai_quan_he'])!=0:return False,'Phải là Đạo Hữu trước khi kết Đạo Lữ.'
    elif existing:return False,'Hai người đã có quan hệ.'
    await db._conn.execute('INSERT OR REPLACE INTO yeu_cau_quan_he(nguoi_gui,nguoi_nhan,loai_quan_he,created_at) VALUES(?,?,?,?)',(src,dst,loai,int(time.time())))
    await db._conn.commit(); return True,'Đã gửi yêu cầu.'

async def accept_request(db,user_id,request_id):
    # BEGIN IMMEDIATE giúp hai request kết Đạo Lữ đồng thời không thể tạo 2 Đạo Lữ.
    await db._conn.execute('BEGIN IMMEDIATE')
    try:
        req=await (await db._conn.execute('SELECT * FROM yeu_cau_quan_he WHERE id=? AND nguoi_nhan=?',(request_id,user_id))).fetchone()
        if not req:
            await db._conn.rollback(); return False,'Yêu cầu không tồn tại.'
        src=int(req['nguoi_gui']); loai=int(req['loai_quan_he']); a,b=_pair(src,user_id)
        if loai==1:
            pa=await db.get_player(src); pb=await db.get_player(user_id)
            if int(pa['gioi_tinh'] or 0)==int(pb['gioi_tinh'] or 0):
                await db._conn.rollback(); return False,'Không còn đáp ứng điều kiện khác giới tính.'
            mine=await (await db._conn.execute('SELECT 1 FROM quan_he_nguoi_choi WHERE loai_quan_he=1 AND (user_id_1=? OR user_id_2=?) LIMIT 1',(src,src))).fetchone()
            theirs=await (await db._conn.execute('SELECT 1 FROM quan_he_nguoi_choi WHERE loai_quan_he=1 AND (user_id_1=? OR user_id_2=?) LIMIT 1',(user_id,user_id))).fetchone()
            if mine or theirs:
                await db._conn.rollback(); return False,'Một trong hai người đã có Đạo Lữ. Mỗi người chỉ được có 1 Đạo Lữ.'
            cur=await (await db._conn.execute('SELECT loai_quan_he FROM quan_he_nguoi_choi WHERE user_id_1=? AND user_id_2=?',(a,b))).fetchone()
            if not cur or int(cur['loai_quan_he'])!=0:
                await db._conn.rollback(); return False,'Hai người phải đang là Đạo Hữu trước khi kết Đạo Lữ.'
            await db._conn.execute('UPDATE quan_he_nguoi_choi SET loai_quan_he=1,created_at=? WHERE user_id_1=? AND user_id_2=?',(int(time.time()),a,b))
            # Xóa các lời mời Đạo Lữ khác của cả hai.
            await db._conn.execute('DELETE FROM yeu_cau_quan_he WHERE loai_quan_he=1 AND (nguoi_gui IN (?,?) OR nguoi_nhan IN (?,?))',(src,user_id,src,user_id))
            await _sync_quan_he_summary(db,src); await _sync_quan_he_summary(db,user_id)
        else:
            await db._conn.execute('INSERT OR REPLACE INTO quan_he_nguoi_choi(user_id_1,user_id_2,loai_quan_he,created_at) VALUES(?,?,0,?)',(a,b,int(time.time())))
            await db._conn.execute('DELETE FROM yeu_cau_quan_he WHERE id=?',(request_id,))
        await db._conn.commit(); return True,'Đã chấp nhận yêu cầu.'
    except Exception:
        await db._conn.rollback(); raise

async def reject_request(db,user_id,request_id):
    await db._conn.execute('DELETE FROM yeu_cau_quan_he WHERE id=? AND nguoi_nhan=?',(request_id,user_id)); await db._conn.commit()

async def mark_enemy(db,user_id,target):
    if user_id==target:return False,'Không thể tự đánh dấu chính mình.'
    if not await db.get_player(target):return False,'Không tìm thấy người chơi.'
    a,b=_pair(user_id,target)
    await db._conn.execute('INSERT OR REPLACE INTO quan_he_nguoi_choi(user_id_1,user_id_2,loai_quan_he,created_at) VALUES(?,?,2,?)',(a,b,int(time.time())))
    await db._conn.commit(); return True,'Đã thêm vào Kẻ Thù.'

async def _sync_quan_he_summary(db, user_id):
    # Cột nguoi_choi.quan_he chỉ là trạng thái tóm tắt; quan hệ thật nằm ở quan_he_nguoi_choi.
    spouse = await (await db._conn.execute(
        "SELECT 1 FROM quan_he_nguoi_choi WHERE loai_quan_he=1 AND (user_id_1=? OR user_id_2=?) LIMIT 1",
        (user_id, user_id)
    )).fetchone()
    if spouse:
        v = 1
    else:
        enemy = await (await db._conn.execute(
            "SELECT 1 FROM quan_he_nguoi_choi WHERE loai_quan_he=2 AND (user_id_1=? OR user_id_2=?) LIMIT 1",
            (user_id, user_id)
        )).fetchone()
        v = 2 if enemy else 0
    await db._conn.execute('UPDATE nguoi_choi SET quan_he=? WHERE user_id=?', (v, user_id))

async def remove_relationship(db, user_id, target_id, expected_type=None):
    if int(user_id) == int(target_id):
        return False, 'Không thể xóa quan hệ với chính mình.'
    a, b = _pair(int(user_id), int(target_id))
    row = await (await db._conn.execute(
        'SELECT loai_quan_he FROM quan_he_nguoi_choi WHERE user_id_1=? AND user_id_2=?', (a,b)
    )).fetchone()
    if not row:
        return False, 'Hai người hiện không có quan hệ.'
    loai = int(row['loai_quan_he'])
    if expected_type is not None and loai != int(expected_type):
        return False, 'Quan hệ đã thay đổi, vui lòng tải lại danh sách.'
    await db._conn.execute('DELETE FROM quan_he_nguoi_choi WHERE user_id_1=? AND user_id_2=?', (a,b))
    # Xóa mọi lời mời còn treo giữa hai người để tránh quan hệ cũ tự quay lại.
    await db._conn.execute('DELETE FROM yeu_cau_quan_he WHERE (nguoi_gui=? AND nguoi_nhan=?) OR (nguoi_gui=? AND nguoi_nhan=?)',
                           (user_id,target_id,target_id,user_id))
    await _sync_quan_he_summary(db, user_id)
    await _sync_quan_he_summary(db, target_id)
    await db._conn.commit()
    ten = {0:'Đạo Hữu',1:'Đạo Lữ',2:'Kẻ Thù'}.get(loai,'quan hệ')
    return True, f'Đã xóa {ten}.'

async def pending_requests(db,user_id):
    rows=await (await db._conn.execute('''SELECT y.id,y.loai_quan_he,y.nguoi_gui,n.ten FROM yeu_cau_quan_he y JOIN nguoi_choi n ON n.user_id=y.nguoi_gui WHERE y.nguoi_nhan=? ORDER BY y.created_at DESC''',(user_id,))).fetchall()
    return [dict(x) for x in rows]

def _ban_fold(value: str) -> str:
    raw = unicodedata.normalize('NFKC', str(value or '')).casefold()
    raw = raw.replace('đ', 'd')
    raw = ''.join(c for c in unicodedata.normalize('NFD', raw) if unicodedata.category(c) != 'Mn')
    return ''.join(c for c in raw if c.isalnum())


def _ban_fold_with_positions(value: str):
    src = str(value or '')
    folded=[]
    positions=[]
    for idx,ch in enumerate(src):
        piece=unicodedata.normalize('NFKC',ch).casefold().replace('đ','d')
        piece=''.join(c for c in unicodedata.normalize('NFD',piece) if unicodedata.category(c)!='Mn')
        for c in piece:
            if c.isalnum():
                folded.append(c)
                positions.append(idx)
    return ''.join(folded),positions


async def _banned_words_from(db, table: str):
    if table not in ('ban_list','ban_list_ten'):
        return []
    try:
        rows=await (await db._conn.execute(
            f"SELECT tu_cam FROM {table} WHERE is_active=1 AND TRIM(tu_cam)<>'' ORDER BY LENGTH(tu_cam) DESC,id"
        )).fetchall()
    except Exception:
        return []
    out=[]
    seen=set()
    for r in rows:
        word=unicodedata.normalize('NFKC',str(r['tu_cam'] or '').strip())
        key=_ban_fold(word)
        if key and key not in seen:
            seen.add(key)
            out.append((word,key))
    out.sort(key=lambda x: len(x[1]), reverse=True)
    return out


async def contains_banned_name(db,text):
    folded=_ban_fold(text)
    if not folded:
        return None
    for word,key in await _banned_words_from(db,'ban_list_ten'):
        if key in folded:
            return word
    return None


async def censor_banned_words(db,text):
    src=str(text or '')
    if not src:
        return src
    chars=list(src)
    folded,pos=_ban_fold_with_positions(src)
    if not folded:
        return src
    for _word,key in await _banned_words_from(db,'ban_list'):
        if not key:
            continue
        start=0
        while True:
            at=folded.find(key,start)
            if at<0:
                break
            last=at+len(key)-1
            if at < len(pos) and last < len(pos):
                a,b=pos[at],pos[last]
                for i in range(a,b+1):
                    if not chars[i].isspace():
                        chars[i]='*'
            start=at+max(1,len(key))
    return ''.join(chars)


async def chat_list(db,limit=60,after_id=0):
    """Lấy chat theo delta để tránh query/serialize lại 60 dòng mỗi 3 giây."""
    await cleanup_world_chat_if_due(db)
    limit=max(1,min(100,int(limit or 60)))
    after=max(0,int(after_id or 0))
    if after:
        rows=await (await db._conn.execute('''SELECT c.id,c.user_id,c.noi_dung,c.created_at,n.ten FROM chat_the_gioi c JOIN nguoi_choi n ON n.user_id=c.user_id WHERE c.id>? ORDER BY c.id ASC LIMIT ?''',(after,limit))).fetchall()
    else:
        rows=await (await db._conn.execute('''SELECT * FROM (SELECT c.id,c.user_id,c.noi_dung,c.created_at,n.ten FROM chat_the_gioi c JOIN nguoi_choi n ON n.user_id=c.user_id ORDER BY c.id DESC LIMIT ?) x ORDER BY id ASC''',(limit,))).fetchall()
    out=[]
    for x in rows:
        d=dict(x);d['noi_dung']=await censor_banned_words(db,d.get('noi_dung',''))
        d['danh_hieu']=await equipped_title(db,int(d['user_id']))
        out.append(d)
    return out

async def send_chat(db,user_id,text):
    await cleanup_world_chat_if_due(db)
    text=' '.join((text or '').strip().split())
    if not text:return False,'Tin nhắn trống.'
    if len(text)>200:return False,'Tin nhắn tối đa 200 ký tự.'
    text=await censor_banned_words(db,text)
    last=await (await db._conn.execute('SELECT created_at FROM chat_the_gioi WHERE user_id=? ORDER BY id DESC LIMIT 1',(user_id,))).fetchone()
    now=int(time.time())
    if last and now-int(last['created_at'])<5:return False,'Hãy chờ 5 giây trước khi chat tiếp.'
    await db._conn.execute('INSERT INTO chat_the_gioi(user_id,noi_dung,created_at) VALUES(?,?,?)',(user_id,text,now)); await db._conn.commit()
    return True,'Đã gửi.'


# ===== V47: Chat riêng Đạo Hữu + Giao dịch trực tiếp + dọn Chat Thế Giới 22:00 =====
try:
    VIETNAM_TZ = ZoneInfo('Asia/Ho_Chi_Minh') if ZoneInfo else timezone(timedelta(hours=7))
except Exception:
    # Windows/Python có thể thiếu tzdata; Việt Nam dùng UTC+7 cố định.
    VIETNAM_TZ = timezone(timedelta(hours=7))

async def _co_quan_he_chat(db, user_a:int, user_b:int) -> bool:
    if int(user_a)==int(user_b): return False
    a,b=_pair(int(user_a),int(user_b))
    r=await (await db._conn.execute(
        'SELECT loai_quan_he FROM quan_he_nguoi_choi WHERE user_id_1=? AND user_id_2=?',(a,b)
    )).fetchone()
    return bool(r and int(r['loai_quan_he']) in (0,1))

async def cleanup_world_chat_if_due(db):
    now=datetime.now(VIETNAM_TZ)
    if now.hour < 22:
        return False
    today=now.date().isoformat()
    row=await (await db._conn.execute("SELECT value FROM social_system_state WHERE key='world_chat_cleanup_day'")).fetchone()
    if row and str(row['value'] or '')==today:
        return False
    await db._conn.execute('DELETE FROM chat_the_gioi')
    await db._conn.execute("INSERT INTO social_system_state(key,value) VALUES('world_chat_cleanup_day',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(today,))
    await db._conn.commit()
    return True

async def private_chat_contacts(db,user_id:int):
    now=int(time.time())
    rows=await (await db._conn.execute('''
      SELECT n.user_id,n.ten,n.gioi_tinh,n.last_online,q.loai_quan_he,
        (SELECT COUNT(*) FROM chat_rieng c WHERE c.nguoi_gui=n.user_id AND c.nguoi_nhan=? AND c.read_at=0) unread,
        (SELECT c.id FROM chat_rieng c WHERE (c.nguoi_gui=? AND c.nguoi_nhan=n.user_id) OR (c.nguoi_gui=n.user_id AND c.nguoi_nhan=?) ORDER BY c.id DESC LIMIT 1) last_message_id,
        (SELECT c.noi_dung FROM chat_rieng c WHERE (c.nguoi_gui=? AND c.nguoi_nhan=n.user_id) OR (c.nguoi_gui=n.user_id AND c.nguoi_nhan=?) ORDER BY c.id DESC LIMIT 1) last_message,
        (SELECT c.created_at FROM chat_rieng c WHERE (c.nguoi_gui=? AND c.nguoi_nhan=n.user_id) OR (c.nguoi_gui=n.user_id AND c.nguoi_nhan=?) ORDER BY c.id DESC LIMIT 1) last_time
      FROM quan_he_nguoi_choi q
      JOIN nguoi_choi n ON n.user_id=CASE WHEN q.user_id_1=? THEN q.user_id_2 ELSE q.user_id_1 END
      WHERE q.loai_quan_he IN (0,1) AND (q.user_id_1=? OR q.user_id_2=?)
      ORDER BY COALESCE(last_time,0) DESC,n.ten
    ''',(user_id,user_id,user_id,user_id,user_id,user_id,user_id,user_id,user_id,user_id))).fetchall()
    out=[]
    for r in rows:
        out.append({'user_id':int(r['user_id']),'ten':r['ten'],'gioi_tinh':int(r['gioi_tinh'] or 0),
             'online':int(r['last_online'] or 0)>=now-ONLINE_WINDOW,'loai_quan_he':int(r['loai_quan_he']),
             'unread':int(r['unread'] or 0),'last_message_id':int(r['last_message_id'] or 0),
             'last_message':await censor_banned_words(db,r['last_message'] or ''),'last_time':int(r['last_time'] or 0)})
    return out

async def private_chat_messages(db,user_id:int,target_id:int,after_id:int=0,limit:int=100):
    if not await _co_quan_he_chat(db,user_id,target_id):
        raise ValueError('Chỉ có thể chat riêng với Đạo Hữu hoặc Đạo Lữ.')
    after=max(0,int(after_id or 0)); limit=max(1,min(100,int(limit or 100)))
    if after:
        rows=await (await db._conn.execute('''SELECT id,nguoi_gui,nguoi_nhan,noi_dung,created_at,read_at FROM chat_rieng
          WHERE id>? AND ((nguoi_gui=? AND nguoi_nhan=?) OR (nguoi_gui=? AND nguoi_nhan=?)) ORDER BY id ASC LIMIT ?''',
          (after,user_id,target_id,target_id,user_id,limit))).fetchall()
    else:
        rows=await (await db._conn.execute('''SELECT * FROM (SELECT id,nguoi_gui,nguoi_nhan,noi_dung,created_at,read_at FROM chat_rieng
          WHERE (nguoi_gui=? AND nguoi_nhan=?) OR (nguoi_gui=? AND nguoi_nhan=?) ORDER BY id DESC LIMIT ?) x ORDER BY id ASC''',
          (user_id,target_id,target_id,user_id,limit))).fetchall()
    now=int(time.time())
    await db._conn.execute('UPDATE chat_rieng SET read_at=? WHERE nguoi_gui=? AND nguoi_nhan=? AND read_at=0',(now,target_id,user_id))
    await db._conn.commit()
    out=[]
    for r in rows:
        d=dict(r); d['noi_dung']=await censor_banned_words(db,d.get('noi_dung','')); out.append(d)
    latest=max([int(x['id']) for x in out],default=after)
    return {'rows':out,'latest_id':latest}

async def send_private_chat(db,user_id:int,target_id:int,text:str):
    if not await _co_quan_he_chat(db,user_id,target_id):
        raise ValueError('Chỉ có thể chat riêng với Đạo Hữu hoặc Đạo Lữ.')
    text=' '.join(str(text or '').strip().split())
    if not text: raise ValueError('Tin nhắn trống.')
    if len(text)>300: raise ValueError('Tin nhắn riêng tối đa 300 ký tự.')
    text=await censor_banned_words(db,text)
    now=int(time.time())
    last=await (await db._conn.execute('SELECT created_at FROM chat_rieng WHERE nguoi_gui=? ORDER BY id DESC LIMIT 1',(user_id,))).fetchone()
    if last and now-int(last['created_at'] or 0)<1: raise ValueError('Bạn gửi tin nhắn quá nhanh.')
    cur=await db._conn.execute('INSERT INTO chat_rieng(nguoi_gui,nguoi_nhan,noi_dung,created_at,read_at) VALUES(?,?,?,?,0)',(user_id,target_id,text,now))
    await db._conn.commit()
    return {'id':int(cur.lastrowid),'nguoi_gui':user_id,'nguoi_nhan':target_id,'noi_dung':text,'created_at':now,'read_at':0}


async def _trade_nontrade_option_id(db):
    row=await (await db._conn.execute("SELECT id_chi_so FROM vat_pham_chi_so WHERE tac_dung='khong_the_giao_dich' LIMIT 1")).fetchone()
    return int(row['id_chi_so']) if row else 0

async def _trade_item_locked(db,item:dict)->bool:
    iid=int(item.get('id_vp',-1) or -1)
    if iid in (900001,900002,900003,900004):
        # Tiền tệ không đặt như item vào hai ô giao dịch.
        return True
    oid=await _trade_nontrade_option_id(db)
    if oid<=0:return False
    for opt in (item.get('opts') or []):
        try:
            if int(opt.get('id',opt.get('id_chi_so',0)) or 0)==oid and float(opt.get('value',opt.get('gia_tri',1)) or 0)!=0:
                return True
        except Exception:pass
    row=await (await db._conn.execute('SELECT gia_tri FROM vat_pham_option_mac_dinh WHERE temp_id=? AND id_chi_so=?',(iid,oid))).fetchone()
    return bool(row and float(row['gia_tri'] or 0)!=0)

def _trade_stack_match(a,b):
    keys=('id_vp','opts','base_opts','random_opts','pham_cap_id','do_tinh_khiet_id','do_tinh_khiet')
    return all(a.get(k)==b.get(k) for k in keys)

async def _trade_put_back(db,user_id:int,item:dict,commit=False):
    p=await db.get_player(user_id)
    if not p:return
    inv=db._json_list(p['nhan_khong_gian'])
    qty=max(1,int(item.get('so_luong',1) or 1))
    dn=await db.def_fetchone('SELECT cho_phep_stack FROM vat_pham_dinh_nghia WHERE id_vp=?',(int(item.get('id_vp',-1)),))
    stack=bool(dn and int(dn['cho_phep_stack'] or 0))
    if stack:
        dest=next((x for x in inv if isinstance(x,dict) and _trade_stack_match(x,item)),None)
        if dest:dest['so_luong']=int(dest.get('so_luong',0) or 0)+qty
        else:
            cp=dict(item);cp['vp_key']='vp_'+uuid.uuid4().hex;inv.append(cp)
    else:
        cp=dict(item);cp['so_luong']=1;cp['vp_key']='vp_'+uuid.uuid4().hex;inv.append(cp)
    await db._conn.execute('UPDATE nguoi_choi SET nhan_khong_gian=?,inventory_version=COALESCE(inventory_version,0)+1 WHERE user_id=?',(json.dumps(inv,ensure_ascii=False,separators=(',',':')),user_id))
    if commit:await db._conn.commit()

async def _trade_return_escrow(db,session_id:int):
    rows=await (await db._conn.execute('SELECT * FROM giao_dich_phien_vat_pham WHERE phien_id=? ORDER BY id',(session_id,))).fetchall()
    for r in rows:
        try:item=json.loads(r['item_json'] or '{}')
        except Exception:item={}
        if item:await _trade_put_back(db,int(r['chu_so_huu']),item,commit=False)
    await db._conn.execute('DELETE FROM giao_dich_phien_vat_pham WHERE phien_id=?',(session_id,))

async def trade_cleanup_expired(db):
    """Thu hồi escrow hết hạn trong một transaction nguyên tử."""
    now=int(time.time())
    await db._conn.execute('BEGIN IMMEDIATE')
    try:
        rows=await (await db._conn.execute("SELECT id FROM giao_dich_phien WHERE trang_thai IN ('cho_phan_hoi','dang_giao_dich') AND expires_at>0 AND expires_at<?",(now,))).fetchall()
        for r in rows:
            sid=int(r['id'])
            await _trade_return_escrow(db,sid)
            await db._conn.execute("UPDATE giao_dich_phien SET trang_thai='het_han',xac_nhan_1=0,xac_nhan_2=0,updated_at=?,expires_at=0 WHERE id=?",(now,sid))
        await db._conn.commit()
    except Exception:
        await db._conn.rollback()
        raise


async def trade_inventory(db,user_id:int,target_id:int=0):
    if target_id and not await _co_quan_he_chat(db,user_id,target_id):
        raise ValueError('Chỉ có thể giao dịch với Đạo Hữu hoặc Đạo Lữ.')
    p=await db.get_player(user_id)
    inv=db._json_list(p['nhan_khong_gian']) if p else []
    out=[]
    for it in inv:
        if not isinstance(it,dict) or int(it.get('so_luong',0) or 0)<=0:continue
        iid=int(it.get('id_vp',-1) or -1)
        dn=await db.def_fetchone('SELECT id_vp,ten,cho_phep_stack FROM vat_pham_dinh_nghia WHERE id_vp=?',(iid,))
        if not dn:continue
        locked=await _trade_item_locked(db,it)
        if locked:continue
        out.append({'vp_key':str(it.get('vp_key','')),'id_vp':iid,'ten':str(dn['ten']),
                    'so_luong':int(it.get('so_luong',1) or 1),'stack':bool(int(dn['cho_phep_stack'] or 0)),
                    'pham_cap_id':int(it.get('pham_cap_id',0) or 0),'do_tinh_khiet':int(it.get('do_tinh_khiet',0) or 0)})
    return out

async def _trade_active_for_user(db,user_id:int):
    return await (await db._conn.execute("SELECT * FROM giao_dich_phien WHERE (nguoi_1=? OR nguoi_2=?) AND trang_thai IN ('cho_phan_hoi','dang_giao_dich') ORDER BY id DESC LIMIT 1",(user_id,user_id))).fetchone()

async def create_trade_request(db,user_id:int,target_id:int):
    await trade_cleanup_expired(db)
    if user_id==target_id:raise ValueError('Không thể tự giao dịch với chính mình.')
    if not await _co_quan_he_chat(db,user_id,target_id):raise ValueError('Chỉ có thể giao dịch với Đạo Hữu hoặc Đạo Lữ.')
    async with lock_players(user_id,target_id):
        await db._conn.execute('BEGIN IMMEDIATE')
        try:
            if await _trade_active_for_user(db,user_id):raise ValueError('Bạn đang có một phiên giao dịch chưa kết thúc.')
            if await _trade_active_for_user(db,target_id):raise ValueError('Người chơi này đang có một phiên giao dịch khác.')
            now=int(time.time())
            cur=await db._conn.execute("INSERT INTO giao_dich_phien(nguoi_1,nguoi_2,trang_thai,xac_nhan_1,xac_nhan_2,created_at,updated_at,expires_at) VALUES(?,?,'cho_phan_hoi',0,0,?,?,?)",(user_id,target_id,now,now,now+300))
            await db._conn.commit()
            return int(cur.lastrowid)
        except Exception:
            await db._conn.rollback()
            raise


async def trade_sessions(db,user_id:int,limit:int=30):
    await trade_cleanup_expired(db)
    cur=await db._conn.execute('''SELECT g.*,p1.ten ten_1,p2.ten ten_2 FROM giao_dich_phien g
      JOIN nguoi_choi p1 ON p1.user_id=g.nguoi_1 JOIN nguoi_choi p2 ON p2.user_id=g.nguoi_2
      WHERE (g.nguoi_1=? OR g.nguoi_2=?)
        AND g.trang_thai IN ('cho_phan_hoi','dang_giao_dich')
      ORDER BY g.id DESC LIMIT ?''',(user_id,user_id,max(1,min(100,int(limit)))))
    rows=await cur.fetchall()
    return [dict(r) for r in rows]

async def respond_trade_request(db,user_id:int,session_id:int,accept:bool):
    await db._conn.execute('BEGIN IMMEDIATE')
    try:
        row=await (await db._conn.execute("SELECT * FROM giao_dich_phien WHERE id=? AND nguoi_2=? AND trang_thai='cho_phan_hoi'",(session_id,user_id))).fetchone()
        if not row:raise ValueError('Yêu cầu giao dịch không còn hiệu lực.')
        now=int(time.time())
        if not accept:
            await db._conn.execute("UPDATE giao_dich_phien SET trang_thai='tu_choi',updated_at=?,expires_at=0 WHERE id=?",(now,session_id))
            await db._conn.commit();return False
        if not await _co_quan_he_chat(db,int(row['nguoi_1']),int(row['nguoi_2'])):raise ValueError('Hai người không còn là Đạo Hữu/Đạo Lữ.')
        await db._conn.execute("UPDATE giao_dich_phien SET trang_thai='dang_giao_dich',xac_nhan_1=0,xac_nhan_2=0,updated_at=?,expires_at=? WHERE id=?",(now,now+1200,session_id))
        await db._conn.commit();return True
    except Exception:
        await db._conn.rollback();raise

async def trade_session_state(db,user_id:int,session_id:int=0):
    await trade_cleanup_expired(db)
    if session_id:
        s=await (await db._conn.execute('SELECT * FROM giao_dich_phien WHERE id=? AND (nguoi_1=? OR nguoi_2=?)',(session_id,user_id,user_id))).fetchone()
    else:s=await _trade_active_for_user(db,user_id)
    if not s:return None
    sid=int(s['id']); other=int(s['nguoi_2'] if int(s['nguoi_1'])==user_id else s['nguoi_1'])
    op=await db.get_player(other); me=await db.get_player(user_id)
    rows=await (await db._conn.execute('SELECT * FROM giao_dich_phien_vat_pham WHERE phien_id=? ORDER BY id',(sid,))).fetchall()
    mine=[];theirs=[]
    for r in rows:
        try:item=json.loads(r['item_json'] or '{}')
        except Exception:item={}
        iid=int(item.get('id_vp',-1));dn=await db.def_fetchone('SELECT ten FROM vat_pham_dinh_nghia WHERE id_vp=?',(iid,))
        out={'escrow_id':int(r['id']),'owner_id':int(r['chu_so_huu']),'vp_key':str(item.get('vp_key','')),'id_vp':iid,'ten':str(dn['ten'] if dn else f'VP #{iid}'),'so_luong':int(item.get('so_luong',1) or 1),'pham_cap_id':int(item.get('pham_cap_id',0) or 0),'do_tinh_khiet':int(item.get('do_tinh_khiet',0) or 0)}
        (mine if int(r['chu_so_huu'])==user_id else theirs).append(out)
    my_confirm=bool(int(s['xac_nhan_1'] if int(s['nguoi_1'])==user_id else s['xac_nhan_2']))
    other_confirm=bool(int(s['xac_nhan_2'] if int(s['nguoi_1'])==user_id else s['xac_nhan_1']))
    return {'id':sid,'status':str(s['trang_thai']),'me':{'user_id':user_id,'ten':str(me['ten'] if me else '')},'other':{'user_id':other,'ten':str(op['ten'] if op else '')},'mine':mine,'theirs':theirs,'my_confirmed':my_confirm,'other_confirmed':other_confirm,'expires_at':int(s['expires_at'] or 0)}

async def trade_add_item(db,user_id:int,session_id:int,vp_key:str,quantity:int):
    quantity=max(1,int(quantity))
    await db._conn.execute('BEGIN IMMEDIATE')
    try:
        s=await (await db._conn.execute("SELECT * FROM giao_dich_phien WHERE id=? AND (nguoi_1=? OR nguoi_2=?) AND trang_thai='dang_giao_dich'",(session_id,user_id,user_id))).fetchone()
        if not s:raise ValueError('Phiên giao dịch không còn hoạt động.')
        p=await (await db._conn.execute('SELECT * FROM nguoi_choi WHERE user_id=?',(user_id,))).fetchone();inv=db._json_list(p['nhan_khong_gian'])
        item=next((x for x in inv if isinstance(x,dict) and str(x.get('vp_key'))==str(vp_key)),None)
        if not item:raise ValueError('Vật phẩm không còn trong Giới Chỉ.')
        if await _trade_item_locked(db,item):raise ValueError('Vật phẩm này có option Không Thể Giao Dịch.')
        iid=int(item.get('id_vp',-1));have=max(1,int(item.get('so_luong',1) or 1))
        if quantity>have:raise ValueError(f'Bạn chỉ có {have} vật phẩm này.')
        dn=await db.def_fetchone('SELECT ten,cho_phep_stack FROM vat_pham_dinh_nghia WHERE id_vp=?',(iid,))
        if not dn:raise ValueError('Không tìm thấy định nghĩa vật phẩm.')
        if not int(dn['cho_phep_stack'] or 0) and quantity!=1:raise ValueError('Vật phẩm không cộng dồn chỉ có thể đặt 1 món.')
        count=await (await db._conn.execute('SELECT COUNT(*) n FROM giao_dich_phien_vat_pham WHERE phien_id=? AND chu_so_huu=?',(session_id,user_id))).fetchone()
        if int(count['n'] or 0)>=12:raise ValueError('Mỗi bên chỉ được đặt tối đa 12 dòng vật phẩm.')
        moved=dict(item);moved['so_luong']=quantity
        if have==quantity:inv.remove(item)
        else:item['so_luong']=have-quantity
        await db._conn.execute('UPDATE nguoi_choi SET nhan_khong_gian=?,inventory_version=COALESCE(inventory_version,0)+1 WHERE user_id=?',(json.dumps(inv,ensure_ascii=False,separators=(',',':')),user_id))
        now=int(time.time())
        await db._conn.execute('INSERT INTO giao_dich_phien_vat_pham(phien_id,chu_so_huu,item_json,created_at) VALUES(?,?,?,?)',(session_id,user_id,json.dumps(moved,ensure_ascii=False,separators=(',',':')),now))
        await db._conn.execute('UPDATE giao_dich_phien SET xac_nhan_1=0,xac_nhan_2=0,updated_at=?,expires_at=? WHERE id=?',(now,now+1200,session_id))
        await db._conn.commit()
    except Exception:
        await db._conn.rollback();raise

async def trade_remove_item(db,user_id:int,session_id:int,escrow_id:int):
    await db._conn.execute('BEGIN IMMEDIATE')
    try:
        s=await (await db._conn.execute("SELECT * FROM giao_dich_phien WHERE id=? AND (nguoi_1=? OR nguoi_2=?) AND trang_thai='dang_giao_dich'",(session_id,user_id,user_id))).fetchone()
        if not s:raise ValueError('Phiên giao dịch không còn hoạt động.')
        r=await (await db._conn.execute('SELECT * FROM giao_dich_phien_vat_pham WHERE id=? AND phien_id=? AND chu_so_huu=?',(escrow_id,session_id,user_id))).fetchone()
        if not r:raise ValueError('Vật phẩm không còn trong ô giao dịch.')
        item=json.loads(r['item_json'] or '{}');await _trade_put_back(db,user_id,item,commit=False)
        await db._conn.execute('DELETE FROM giao_dich_phien_vat_pham WHERE id=?',(escrow_id,))
        now=int(time.time());await db._conn.execute('UPDATE giao_dich_phien SET xac_nhan_1=0,xac_nhan_2=0,updated_at=?,expires_at=? WHERE id=?',(now,now+1200,session_id))
        await db._conn.commit()
    except Exception:
        await db._conn.rollback();raise

async def trade_cancel_session(db,user_id:int,session_id:int):
    await db._conn.execute('BEGIN IMMEDIATE')
    try:
        s=await (await db._conn.execute("SELECT * FROM giao_dich_phien WHERE id=? AND (nguoi_1=? OR nguoi_2=?) AND trang_thai IN ('cho_phan_hoi','dang_giao_dich')",(session_id,user_id,user_id))).fetchone()
        if not s:raise ValueError('Phiên giao dịch đã kết thúc.')
        await _trade_return_escrow(db,session_id)
        now=int(time.time());await db._conn.execute("UPDATE giao_dich_phien SET trang_thai='da_huy',xac_nhan_1=0,xac_nhan_2=0,updated_at=?,expires_at=0 WHERE id=?",(now,session_id))
        await db._conn.commit()
    except Exception:
        await db._conn.rollback();raise

async def _trade_transfer_item(db,to_user:int,item:dict):
    p=await (await db._conn.execute('SELECT * FROM nguoi_choi WHERE user_id=?',(to_user,))).fetchone();inv=db._json_list(p['nhan_khong_gian'])
    iid=int(item.get('id_vp',-1));qty=max(1,int(item.get('so_luong',1) or 1));dn=await db.def_fetchone('SELECT cho_phep_stack FROM vat_pham_dinh_nghia WHERE id_vp=?',(iid,));stack=bool(dn and int(dn['cho_phep_stack'] or 0))
    moved=dict(item);moved['vp_key']='trade_'+uuid.uuid4().hex
    if stack:
        dest=next((x for x in inv if isinstance(x,dict) and _trade_stack_match(x,moved)),None)
        if dest:dest['so_luong']=int(dest.get('so_luong',0) or 0)+qty
        else:inv.append(moved)
    else:inv.append(moved)
    await db._conn.execute('UPDATE nguoi_choi SET nhan_khong_gian=?,inventory_version=COALESCE(inventory_version,0)+1 WHERE user_id=?',(json.dumps(inv,ensure_ascii=False,separators=(',',':')),to_user))

async def trade_confirm(db,user_id:int,session_id:int):
    await db._conn.execute('BEGIN IMMEDIATE')
    try:
        s=await (await db._conn.execute("SELECT * FROM giao_dich_phien WHERE id=? AND (nguoi_1=? OR nguoi_2=?) AND trang_thai='dang_giao_dich'",(session_id,user_id,user_id))).fetchone()
        if not s:raise ValueError('Phiên giao dịch không còn hoạt động.')
        mine=await (await db._conn.execute('SELECT COUNT(*) n FROM giao_dich_phien_vat_pham WHERE phien_id=? AND chu_so_huu=?',(session_id,user_id))).fetchone()
        if int(mine['n'] or 0)<=0:raise ValueError('Bạn chưa đặt vật phẩm nào vào giao dịch.')
        now=int(time.time())
        col='xac_nhan_1' if int(s['nguoi_1'])==user_id else 'xac_nhan_2'
        await db._conn.execute(f'UPDATE giao_dich_phien SET {col}=1,updated_at=?,expires_at=? WHERE id=?',(now,now+1200,session_id))
        s=await (await db._conn.execute('SELECT * FROM giao_dich_phien WHERE id=?',(session_id,))).fetchone()
        if not (int(s['xac_nhan_1']) and int(s['xac_nhan_2'])):
            await db._conn.commit();return {'completed':False}
        rows=await (await db._conn.execute('SELECT * FROM giao_dich_phien_vat_pham WHERE phien_id=? ORDER BY id',(session_id,))).fetchall()
        for r in rows:
            item=json.loads(r['item_json'] or '{}')
            if await _trade_item_locked(db,item):raise ValueError('Phát hiện vật phẩm Không Thể Giao Dịch. Phiên đã bị chặn.')
            owner=int(r['chu_so_huu']);target=int(s['nguoi_2'] if owner==int(s['nguoi_1']) else s['nguoi_1'])
            await _trade_transfer_item(db,target,item)
        await db._conn.execute('DELETE FROM giao_dich_phien_vat_pham WHERE phien_id=?',(session_id,))
        await db._conn.execute("UPDATE giao_dich_phien SET trang_thai='hoan_tat',updated_at=?,expires_at=0 WHERE id=?",(now,session_id))
        await db._conn.commit();return {'completed':True}
    except Exception:
        await db._conn.rollback();raise
