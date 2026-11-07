from __future__ import annotations

import json
import time
from src.features.ky_ngo.seed import EVENTS

VERSION = 70


def _dump(v):
    return json.dumps(v, ensure_ascii=False, separators=(',', ':'))


async def _columns(db, table: str) -> set[str]:
    return {str(x['name']) for x in await (await db._conn.execute(f'PRAGMA table_info({table})')).fetchall()}


async def _seed(db):
    c = db._conn
    for event in EVENTS:
        await c.execute('''
            INSERT OR IGNORE INTO ky_ngo(
              key,ten,mo_ta,loai,nguon_json,canh_gioi_min,canh_gioi_max,map_id,khu_vuc_id,
              ti_le_co_ban,trong_so,cooldown_giay,gioi_han_ngay,chi_hen,dieu_kien_json,enabled
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)
        ''', (
            event['key'], event['ten'], event.get('mo_ta',''), event.get('loai','thuong'), _dump(event.get('sources',[])),
            int(event.get('realm_min',1)), int(event.get('realm_max',15)), event.get('map_id'), event.get('khu_vuc_id'),
            float(event.get('chance',0.1)), int(event.get('weight',100)), int(event.get('cooldown',1800)), int(event.get('daily',2)),
            int(event.get('chain_only',0)), _dump(event.get('conditions',{})),
        ))
        row = await (await c.execute('SELECT id FROM ky_ngo WHERE key=?', (event['key'],))).fetchone()
        if not row: continue
        eid = int(row['id'])
        for idx, choice in enumerate(event.get('choices',[]), 1):
            await c.execute('''
                INSERT OR IGNORE INTO ky_ngo_lua_chon(ky_ngo_id,key,ten,mo_ta,dieu_kien_json,chi_phi_json,thu_tu,enabled)
                VALUES(?,?,?,?,?,?,?,1)
            ''', (eid, choice['key'], choice['ten'], choice.get('mo_ta',''), _dump(choice.get('cond',{})), _dump(choice.get('cost',{})), idx))
            crow = await (await c.execute('SELECT id FROM ky_ngo_lua_chon WHERE ky_ngo_id=? AND key=?', (eid, choice['key']))).fetchone()
            if not crow: continue
            cid = int(crow['id'])
            for ridx, result in enumerate(choice.get('results',[]), 1):
                await c.execute('''
                    INSERT OR IGNORE INTO ky_ngo_ket_qua(
                      lua_chon_id,key,trong_so,noi_dung,phan_thuong_json,thay_doi_json,ky_ngo_tiep_key,delay_seconds,expire_seconds
                    ) VALUES(?,?,?,?,?,?,?,?,?)
                ''', (cid, result.get('key',f'ket_qua_{ridx}'), int(result.get('weight',100)), result.get('text',''),
                      _dump(result.get('reward',{})), _dump(result.get('changes',{})), result.get('next'),
                      int(result.get('delay',0)), int(result.get('expire',0))))


async def init_v70(db):
    c = db._conn
    cols = await _columns(db, 'nguoi_choi')
    if 'khi_van' not in cols:
        await c.execute('ALTER TABLE nguoi_choi ADD COLUMN khi_van INTEGER NOT NULL DEFAULT 10')
    if 'nghiep_luc' not in cols:
        await c.execute('ALTER TABLE nguoi_choi ADD COLUMN nghiep_luc INTEGER NOT NULL DEFAULT 0')
    await c.executescript('''
    CREATE TABLE IF NOT EXISTS ky_ngo(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      key TEXT NOT NULL UNIQUE,
      ten TEXT NOT NULL,
      mo_ta TEXT NOT NULL DEFAULT '',
      loai TEXT NOT NULL DEFAULT 'thuong',
      nguon_json TEXT NOT NULL DEFAULT '[]',
      canh_gioi_min INTEGER NOT NULL DEFAULT 1,
      canh_gioi_max INTEGER NOT NULL DEFAULT 15,
      map_id INTEGER,
      khu_vuc_id INTEGER,
      ti_le_co_ban REAL NOT NULL DEFAULT 0.1,
      trong_so INTEGER NOT NULL DEFAULT 100,
      cooldown_giay INTEGER NOT NULL DEFAULT 1800,
      gioi_han_ngay INTEGER NOT NULL DEFAULT 2,
      chi_hen INTEGER NOT NULL DEFAULT 0,
      dieu_kien_json TEXT NOT NULL DEFAULT '{}',
      enabled INTEGER NOT NULL DEFAULT 1
    );
    CREATE TABLE IF NOT EXISTS ky_ngo_lua_chon(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      ky_ngo_id INTEGER NOT NULL,
      key TEXT NOT NULL,
      ten TEXT NOT NULL,
      mo_ta TEXT NOT NULL DEFAULT '',
      dieu_kien_json TEXT NOT NULL DEFAULT '{}',
      chi_phi_json TEXT NOT NULL DEFAULT '{}',
      thu_tu INTEGER NOT NULL DEFAULT 0,
      enabled INTEGER NOT NULL DEFAULT 1,
      UNIQUE(ky_ngo_id,key),
      FOREIGN KEY(ky_ngo_id) REFERENCES ky_ngo(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS ky_ngo_ket_qua(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      lua_chon_id INTEGER NOT NULL,
      key TEXT NOT NULL,
      trong_so INTEGER NOT NULL DEFAULT 100,
      noi_dung TEXT NOT NULL DEFAULT '',
      phan_thuong_json TEXT NOT NULL DEFAULT '{}',
      thay_doi_json TEXT NOT NULL DEFAULT '{}',
      ky_ngo_tiep_key TEXT,
      delay_seconds INTEGER NOT NULL DEFAULT 0,
      expire_seconds INTEGER NOT NULL DEFAULT 0,
      UNIQUE(lua_chon_id,key),
      FOREIGN KEY(lua_chon_id) REFERENCES ky_ngo_lua_chon(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS nguoi_choi_ky_ngo(
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      user_id INTEGER NOT NULL,
      ky_ngo_id INTEGER NOT NULL,
      nguon TEXT NOT NULL DEFAULT '',
      trang_thai TEXT NOT NULL DEFAULT 'pending',
      triggered_at INTEGER NOT NULL,
      resolved_at INTEGER NOT NULL DEFAULT 0,
      lua_chon_id INTEGER,
      ket_qua_id INTEGER,
      ket_qua_json TEXT NOT NULL DEFAULT '{}',
      FOREIGN KEY(ky_ngo_id) REFERENCES ky_ngo(id)
    );
    CREATE TABLE IF NOT EXISTS ky_ngo_hen(
      user_id INTEGER NOT NULL,
      ky_ngo_key TEXT NOT NULL,
      available_at INTEGER NOT NULL,
      expires_at INTEGER NOT NULL DEFAULT 0,
      created_at INTEGER NOT NULL,
      PRIMARY KEY(user_id,ky_ngo_key)
    );
    CREATE INDEX IF NOT EXISTS idx_ky_ngo_player_status ON nguoi_choi_ky_ngo(user_id,trang_thai,id DESC);
    CREATE INDEX IF NOT EXISTS idx_ky_ngo_player_event_time ON nguoi_choi_ky_ngo(user_id,ky_ngo_id,triggered_at DESC);
    CREATE INDEX IF NOT EXISTS idx_ky_ngo_schedule_due ON ky_ngo_hen(user_id,available_at);
    CREATE TABLE IF NOT EXISTS schema_migrations(version INTEGER PRIMARY KEY,name TEXT NOT NULL,applied_at INTEGER NOT NULL);
    ''')
    await _seed(db)
    await c.execute('INSERT OR REPLACE INTO schema_migrations(version,name,applied_at) VALUES(?,?,?)', (VERSION,'ky_ngo_thien_menh',int(time.time())))
    await c.commit()
    return {'version': VERSION, 'events': len(EVENTS)}
