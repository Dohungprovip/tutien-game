import time
from .social_service import censor_banned_words
from .title_service import equipped_title

async def init_sect_chat(db):
    await db._conn.executescript('''
    CREATE TABLE IF NOT EXISTS chat_tong_mon(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      mon_phai_id INTEGER NOT NULL,
      user_id INTEGER NOT NULL,
      noi_dung TEXT NOT NULL,
      created_at INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_chat_tong_mon_mon_id ON chat_tong_mon(mon_phai_id,id DESC);
    '''); await db._conn.commit()

async def _sect_id(db,user_id):
    p=await db.get_player(user_id)
    return int(p['mon_phai_id']) if p and p['mon_phai_id'] else 0

async def sect_chat_list(db,user_id,limit=80):
    sid=await _sect_id(db,user_id)
    if not sid:raise ValueError('Bạn chưa có Tông Môn.')
    rows=await (await db._conn.execute('''SELECT c.id,c.user_id,c.noi_dung,c.created_at,n.ten FROM chat_tong_mon c JOIN nguoi_choi n ON n.user_id=c.user_id WHERE c.mon_phai_id=? ORDER BY c.id DESC LIMIT ?''',(sid,int(limit)))).fetchall()
    out=[]
    for x in reversed(rows):
        d=dict(x);d['noi_dung']=await censor_banned_words(db,d['noi_dung']);d['danh_hieu']=await equipped_title(db,int(d['user_id']));out.append(d)
    return out

async def send_sect_chat(db,user_id,text):
    sid=await _sect_id(db,user_id)
    if not sid:raise ValueError('Bạn chưa có Tông Môn.')
    text=' '.join(str(text or '').strip().split())
    if not text:raise ValueError('Tin nhắn trống.')
    if len(text)>300:raise ValueError('Tin nhắn Tông Môn tối đa 300 ký tự.')
    text=await censor_banned_words(db,text)
    now=int(time.time()); last=await (await db._conn.execute('SELECT created_at FROM chat_tong_mon WHERE mon_phai_id=? AND user_id=? ORDER BY id DESC LIMIT 1',(sid,user_id))).fetchone()
    if last and now-int(last['created_at'])<2:raise ValueError('Hãy chờ 2 giây trước khi chat tiếp.')
    await db._conn.execute('INSERT INTO chat_tong_mon(mon_phai_id,user_id,noi_dung,created_at) VALUES(?,?,?,?)',(sid,user_id,text,now));await db._conn.commit()
    return True
