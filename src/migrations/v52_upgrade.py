async def init_v52(db):
    c=db._conn
    cols={r['name'] for r in await (await c.execute('PRAGMA table_info(san_vat_state)')).fetchall()}
    if cols and 'slot' not in cols:
        await c.executescript("""
        ALTER TABLE san_vat_state RENAME TO san_vat_state_v51_old;
        CREATE TABLE san_vat_state(user_id INTEGER NOT NULL,slot TEXT NOT NULL CHECK(slot IN ('player','pet')),loai TEXT NOT NULL,map_ten TEXT NOT NULL,pham_cap_id INTEGER NOT NULL,started_at INTEGER NOT NULL,finish_at INTEGER NOT NULL,reward_json TEXT NOT NULL DEFAULT '{}',linh_thu_id INTEGER,PRIMARY KEY(user_id,slot));
        INSERT OR REPLACE INTO san_vat_state(user_id,slot,loai,map_ten,pham_cap_id,started_at,finish_at,reward_json,linh_thu_id)
        SELECT user_id,CASE WHEN linh_thu_id IS NULL THEN 'player' ELSE 'pet' END,loai,map_ten,pham_cap_id,started_at,finish_at,reward_json,linh_thu_id FROM san_vat_state_v51_old;
        DROP TABLE san_vat_state_v51_old;
        """)
    elif not cols:
        await c.execute("CREATE TABLE IF NOT EXISTS san_vat_state(user_id INTEGER NOT NULL,slot TEXT NOT NULL CHECK(slot IN ('player','pet')),loai TEXT NOT NULL,map_ten TEXT NOT NULL,pham_cap_id INTEGER NOT NULL,started_at INTEGER NOT NULL,finish_at INTEGER NOT NULL,reward_json TEXT NOT NULL DEFAULT '{}',linh_thu_id INTEGER,PRIMARY KEY(user_id,slot))")
    await c.commit()
