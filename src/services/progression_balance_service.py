"""V40 - exact self-cultivation scale + exact monster multipliers.

Tu vi CỘNG THẲNG theo tầng: các cột tieu_*/dai_*_bonus của cultivation_realm lưu số điểm
chỉ số cộng vào mỗi lần thăng tầng / đột phá (không phải tỷ lệ nhân lên chỉ số gốc).

Player base at character creation:
  HP 10,000 / ATK 1,000 / DEF 700 / Mana 5,000
Cultivation-only at Đại Đế stage 1 (before gear/buffs/dao-lu/tribulation):
  HP 1,000,000 / ATK 100,000 / DEF 70,000 / Mana 50,000

Monster multipliers at the same cultivation position:
  Normal x2 / Elite x5 / Boss x10.
"""

BASE_HP = 10_000
BASE_ATK = 1_000
BASE_DEF = 700
BASE_NN = 5_000
TARGET_HP = 1_000_000
TARGET_ATK = 100_000
TARGET_DEF = 70_000
TARGET_NN = 50_000


def _realm_weight(order:int)->float:
    # Later realms gain a little more per breakthrough while preserving smooth growth.
    return 1.0 + 1.2 * (max(1,min(15,int(order)))-1) / 14.0


async def _set_exact_realm_scale(db):
    rows=await (await db._conn.execute('SELECT id,realm_order,max_stage FROM cultivation_realm ORDER BY realm_order')).fetchall()
    # The additive cultivation engine sums each minor bonus and every completed major bonus.
    weight_total=0.0
    for r in rows:
        order=int(r['realm_order']); w=_realm_weight(order)
        weight_total += max(0,int(r['max_stage'])-1)*w
        if order < 15:
            weight_total += 3.0*w

    # Tổng điểm cộng thẳng cần đạt từ Thối Thể tầng 1 tới Đại Đế tầng 1.
    hp_total=float(TARGET_HP-BASE_HP)     # 990.000
    atk_total=float(TARGET_ATK-BASE_ATK)  # 99.000
    def_total=float(TARGET_DEF-BASE_DEF)  # 69.300
    nn_total=float(TARGET_NN-BASE_NN)     # 45.000

    for r in rows:
        order=int(r['realm_order']); w=_realm_weight(order)
        minor_hp=hp_total*w/weight_total
        minor_atk=atk_total*w/weight_total
        minor_def=def_total*w/weight_total
        minor_nn=nn_total*w/weight_total
        if order < 15:
            major_hp=hp_total*3.0*w/weight_total
            major_atk=atk_total*3.0*w/weight_total
            major_def=def_total*3.0*w/weight_total
            major_nn=nn_total*3.0*w/weight_total
        else:
            major_hp=major_atk=major_def=major_nn=0.0
        t_spd=1 if order<=8 else 2
        d_spd=3 if order<=8 and order<15 else (5 if order<15 else 0)
        await db._conn.execute('''UPDATE cultivation_realm SET
          tieu_hp_bonus=?,tieu_noi_nang_bonus=?,tieu_atk_bonus=?,tieu_def_bonus=?,
          dai_hp_bonus=?,dai_noi_nang_bonus=?,dai_atk_bonus=?,dai_def_bonus=?,
          tieu_canh_gioi_stat_bonus=?,dai_canh_gioi_stat_bonus=?,
          tieu_spd_bonus=?,dai_spd_bonus=? WHERE id=?''',(
            minor_hp,minor_nn,minor_atk,minor_def,
            major_hp,major_nn,major_atk,major_def,
            minor_atk,major_atk,t_spd,d_spd,int(r['id'])
        ))


async def _position_self_stats(db,realm:int,stage:int):
    row=await db.def_fetchone('SELECT id FROM cultivation_realm WHERE realm_order=?',(int(realm),))
    if not row:
        return BASE_HP,BASE_NN,BASE_ATK,BASE_DEF
    b=await db.get_cultivation_position_bonuses(int(row['id']),int(stage))
    hp=min(TARGET_HP,max(1,int(round(BASE_HP+float(b['hp'])))))
    nn=min(TARGET_NN,max(1,int(round(BASE_NN+float(b['noi_nang'])))))
    atk=min(TARGET_ATK,max(1,int(round(BASE_ATK+float(b['atk'])))))
    de=min(TARGET_DEF,max(0,int(round(BASE_DEF+float(b['def'])))))
    return hp,nn,atk,de


async def _rebalance_monsters_exact(db):
    rows=await (await db._conn.execute('SELECT id,canh_gioi,tang,type,loai FROM quai')).fetchall()
    # Exact legacy design: normal x2, elite x5, leader/boss x10.
    multipliers={0:2,1:5,2:10}
    for r in rows:
        realm=max(1,min(15,int(r['canh_gioi'] or 1)))
        max_stage_row=await db.def_fetchone('SELECT max_stage FROM cultivation_realm WHERE realm_order=?',(realm,))
        max_stage=int(max_stage_row['max_stage'] if max_stage_row else 1)
        stage=max(1,min(max_stage,int(r['tang'] or 1)))
        hp,nn,atk,de=await _position_self_stats(db,realm,stage)
        qtype=int(r['type'] if r['type'] is not None else (2 if int(r['loai'] or 0) in (2,3) else 0))
        mul=multipliers.get(qtype,2)
        await db._conn.execute('UPDATE quai SET hp=?,noi_nang=?,atk=?,def=?,mo_ta=REPLACE(REPLACE(REPLACE(mo_ta,\'×4\',\'×10\'),\'×5\',\'×5\'),\'×2\',\'×2\') WHERE id=?',
                               (hp*mul,nn*mul,atk*mul,0 if realm<=6 else de*mul,int(r['id'])))


async def init_progression_balance(db):
    # Always enforce the scale formula so DB edits from older startup code cannot restore V39 values.
    # Nâng nhân vật legacy còn đúng ATK gốc cũ lên ATK gốc mới, không đụng người đã được admin chỉnh riêng.
    await db._conn.execute('UPDATE nguoi_choi SET atk=? WHERE atk=100',(BASE_ATK,))
    await _set_exact_realm_scale(db)
    await _rebalance_monsters_exact(db)
    cfg={
      'v40_base_hp':'10000','v40_base_atk':'1000','v40_base_def':'700','v40_base_noi_nang':'5000',
      'v40_self_max_hp':'1000000','v40_self_max_atk':'100000','v40_self_max_def':'70000','v40_self_max_noi_nang':'50000',
      'v40_quai_thuong_multiplier':'2','v40_quai_tinh_anh_multiplier':'5','v40_quai_thu_linh_multiplier':'10'
    }
    for k,v in cfg.items():
        await db._conn.execute('INSERT OR REPLACE INTO cau_hinh(key,value) VALUES(?,?)',(k,v))
    await db._conn.commit()
