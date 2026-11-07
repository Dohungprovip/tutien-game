"""Kỹ năng đặc biệt của Đại Đạo (Thiên Phú): chiến đấu PvE, PvP, luyện đan, luyện khí.

Mỗi kỹ năng có sức mạnh `s` trong (0, 1] (bậc đã học / bậc tối đa của ô): xác suất và hệ số dưới đây là giá trị
ở bậc cuối, nhân với `s`. Trạng thái riêng của một trận (tầng Thể Phách, Kiếm Ý, cờ dùng một lần, hiệu ứng đang
chạy) lưu ở cột nguoi_choi.tp_trang_thai, được xóa khi bắt đầu và khi kết thúc mỗi trận PvE/PvP.
"""
from __future__ import annotations

import json
import random

# --- Chiến Thể
THE_PHACH_PER_STACK = 0.015
THE_PHACH_MAX_STACKS = 10
PHAN_CHAN_REFLECT = 0.12
PHAN_CHAN_BLOCK = 0.15
BAT_KHUAT_HEAL = 0.30
# --- Sát Đạo
PHA_GIAP_IGNORE = 0.25
KET_LIEU_EXECUTE = 0.15
KET_LIEU_BOSS_BONUS = 0.30
KET_LIEU_PVP_HP = 0.30          # PvP: không chém chết ngay, chỉ thêm sát thương lên đối thủ dưới ngưỡng này
KET_LIEU_PVP_BONUS = 0.30
KIEM_Y_STACKS = 5
KIEM_Y_EXTRA_HIT = 0.5
# --- Ma Đạo
KHAT_MAU_MAX = 0.40             # +40% sát thương khi sắp chết
MA_TAM_BURN_CHANCE = 0.15
BURN_RATIO = 0.20               # mỗi lượt cháy = 20% đòn gây ra
BURN_TURNS = 3
MA_THE_HP = 0.30
MA_THE_TURNS = 3
MA_THE_DMG = 0.50
MA_THE_LIFESTEAL = 25.0         # % hút máu
MA_THE_RECV = 0.20              # sát thương nhận thêm khi Ma Thể
DEMON_RELIEF = 0.30             # Ma Tâm: giảm hình phạt Nhập Ma
# --- Thú Đạo
LINH_TINH_DMG = 20.0            # % sát thương Linh Thú
THE_THAN_CHANCE = 0.20
THE_THAN_SHARE = 0.50
# --- Phật Đạo
TU_QUANG_REGEN = 0.02
DO_HOA_STUN_PVE = 0.10
DO_HOA_STUN_PVP = 0.05
KARMA_RELIEF = 0.30             # Độ Hóa: giảm Nghiệp Lực nhận thêm từ kỳ ngộ
KIM_THAN_HP = 0.40
KIM_THAN_TURNS = 3
KIM_THAN_REDUCE = 0.50
KIM_THAN_HEAL = 0.05
# --- Đan Đạo / Khí Đạo
DUOC_LINH_BONUS = 0.30
DUOC_LINH_MAX_PILLS = 5
GIU_LUA_CHANCE = 0.5
DAN_VAN_CHANCE = 0.25
BAO_PHOI_CHANCE = 0.35
KHAI_VAN_CHANCE = 0.25
KHI_LINH_CHANCE = 0.06

PET_SKILLS = ('linh_tinh', 'the_than', 'song_thu')

# --- Thể Chất Thượng phẩm: mỗi loại một nội tại chiến đấu riêng (PvE và PvP), dùng chung bộ máy với Đại Đạo.
THANH_KHU_REDUCE = 0.15         # Hoang Cổ Thánh Thể
THANH_KHU_REGEN = 0.02
DAO_VAN_SKILL_DMG = 0.30        # Tiên Thiên Đạo Thể
DAO_VAN_SKILL_LIFESTEAL = 10.0
PHE_THIEN_IGNORE = 0.20         # Hỗn Độn Thần Thể
PHE_THIEN_CRIT_LIFESTEAL = 0.15
NGU_HANH = {                    # Ngũ Hành Thánh Thể: mỗi lượt một hệ, hiệu ứng trong lượt đó
    'kim': ('Kim', 'sát thương +20%'), 'moc': ('Mộc', 'hồi 4% Khí huyết'), 'thuy': ('Thủy', 'giảm 15% sát thương nhận'),
    'hoa': ('Hỏa', 'sát thương +12%, hút máu +8%'), 'tho': ('Thổ', 'giảm 25% sát thương nhận'),
}
VO_CUC_EXTRA_CHANCE = 0.20      # Thái Sơ Vô Cực Thể
VO_CUC_EXTRA_HIT = 0.60
VO_CUC_ALL = 0.10
THE_CHAT_SKILLS = {
    'hoang_co_thanh_the': {'skill': 'thanh_khu', 'name': 'Hoang Cổ Thánh Khu',
                           'desc': 'Giảm 15% mọi sát thương nhận vào; đầu mỗi lượt của bạn hồi 2% Khí huyết tối đa.'},
    'tien_thien_dao_the': {'skill': 'dao_van', 'name': 'Tiên Thiên Đạo Vận',
                           'desc': 'Kỹ năng chủ động gây thêm 30% sát thương và hút 10% sát thương kỹ năng thành Khí huyết.'},
    'hon_don_than_the': {'skill': 'phe_thien', 'name': 'Hỗn Độn Phệ Thiên',
                         'desc': 'Đòn thường luôn bỏ qua 20% phòng thủ; mỗi đòn bạo kích hút 15% sát thương gây ra thành Khí huyết.'},
    'ngu_hanh_thanh_the': {'skill': 'ngu_hanh', 'name': 'Ngũ Hành Luân Chuyển',
                           'desc': 'Đầu mỗi lượt ngẫu nhiên nhận một hệ: Kim sát thương +20%, Mộc hồi 4% Khí huyết, Thủy giảm 15% sát thương nhận, '
                                   'Hỏa sát thương +12% và hút máu +8%, Thổ giảm 25% sát thương nhận. Đối Chiến: không bao giờ bị Ngũ Hành khắc chế.'},
    'thai_so_vo_cuc_the': {'skill': 'vo_cuc', 'name': 'Vô Cực Quy Nguyên',
                           'desc': 'Sát thương gây ra +10%, sát thương nhận -10%; đòn thường 20% cơ hội tung thêm một nhát 60% sát thương.'},
}


async def combat_skills(db, user_id: int) -> dict[str, float]:
    """Kỹ năng chiến đấu đang có: Đại Đạo (Thiên Phú) + nội tại Thể Chất Thượng phẩm đang dùng."""
    from src.features.thien_phu.service import get_thien_phu_skills
    sk = dict(await get_thien_phu_skills(db, user_id))
    try:
        from src.features.the_chat.service import get_the_chat_row
        row = await get_the_chat_row(db, user_id)
        special = THE_CHAT_SKILLS.get(str(row['key'])) if row else None
        if special:
            sk[special['skill']] = 1.0
    except Exception:
        pass
    return sk


# ------------------------------------------------------------------ trạng thái trong trận (nguoi_choi.tp_trang_thai)
async def load_state(db, user_id: int) -> dict:
    try:
        row = await (await db._conn.execute('SELECT tp_trang_thai FROM nguoi_choi WHERE user_id=?', (int(user_id),))).fetchone()
        data = json.loads(row['tp_trang_thai'] or '{}') if row else {}
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


async def save_state(db, user_id: int, state: dict, commit: bool = True):
    await db._conn.execute('UPDATE nguoi_choi SET tp_trang_thai=? WHERE user_id=?',
                           (json.dumps(state, separators=(',', ':')), int(user_id)))
    if commit:
        await db._conn.commit()


async def clear_state(db, *user_ids: int, commit: bool = True):
    for uid in user_ids:
        try:
            await db._conn.execute("UPDATE nguoi_choi SET tp_trang_thai='{}' WHERE user_id=?", (int(uid),))
        except Exception:
            return          # DB chưa chạy lại init_v108: chưa có cột thì không có gì để xóa
    if commit:
        await db._conn.commit()


async def monster_is_boss(db, st) -> bool:
    try:
        qid = int(st['quai_id']) if st['quai_id'] is not None else 0
    except (IndexError, KeyError, TypeError):
        qid = 0
    if not qid:
        return False
    q = await (await db._conn.execute('SELECT type FROM quai WHERE id=?', (qid,))).fetchone()
    return bool(q and int(q['type'] or 0) == 2)


# ------------------------------------------------------------------ đầu lượt: hồi phục, hiệu ứng đang chạy
def turn_tick(sk: dict, state: dict, hp: int, hp_max: int, log: list[str]) -> tuple[int, int]:
    """Gọi ở đầu lượt của chính người chơi. Trả (HP mới, sát thương Đốt Hồn gây lên đối thủ)."""
    if state.get('stun_immune', 0) > 0:
        state['stun_immune'] -= 1
    if state.get('mt_turns', 0) > 0:
        state['mt_turns'] -= 1
    if hp > 0 and 'ma_the' in sk and not state.get('mt_used') and hp <= MA_THE_HP * hp_max:
        state['mt_used'] = 1
        state['mt_turns'] = MA_THE_TURNS
        log.append(f'😈 Ma Thể giáng thế: {MA_THE_TURNS} lượt sát thương +{int(MA_THE_DMG * 100)}%, hút máu +{int(MA_THE_LIFESTEAL)}%, nhưng nhận thêm {int(MA_THE_RECV * 100)}% sát thương.')
    if hp > 0 and 'tu_quang' in sk:
        heal = min(hp_max - hp, int(hp_max * TU_QUANG_REGEN * sk['tu_quang']))
        if heal > 0:
            hp += heal
            log.append(f'🪷 Từ Quang hồi {heal:,} HP.')
    if hp > 0 and 'thanh_khu' in sk:
        heal = min(hp_max - hp, int(hp_max * THANH_KHU_REGEN))
        if heal > 0:
            hp += heal
            log.append(f'🗿 Hoang Cổ Thánh Khu hồi {heal:,} HP.')
    if 'ngu_hanh' in sk:
        state['nh'] = random.choice(list(NGU_HANH))
        name, effect = NGU_HANH[state['nh']]
        log.append(f'☯ Ngũ Hành Luân Chuyển: lượt này hệ {name} ({effect}).')
        if hp > 0 and state['nh'] == 'moc':
            heal = min(hp_max - hp, int(hp_max * 0.04))
            if heal > 0:
                hp += heal
    if state.get('kt_turns', 0) > 0:
        state['kt_turns'] -= 1
        heal = min(hp_max - hp, int(hp_max * KIM_THAN_HEAL))
        if hp > 0 and heal > 0:
            hp += heal
            log.append(f'☸️ Kim Thân La Hán hồi {heal:,} HP.')
    burn = 0
    if state.get('burn_turns', 0) > 0:
        state['burn_turns'] -= 1
        burn = max(0, int(state.get('burn_dmg', 0)))
        if burn:
            log.append(f'🔥 Đốt Hồn thiêu đối thủ {burn:,} sát thương.')
    return hp, burn


# ------------------------------------------------------------------ nhận đòn
def reduce_incoming(sk: dict, tps: dict, dmg: int, log: list[str], has_pet: bool = False) -> tuple[int, int]:
    """Trả (sát thương sau giảm, sát thương phản lại kẻ tấn công). Sửa tps tại chỗ."""
    if tps.get('bk_shield'):
        tps['bk_shield'] = 0
        log.append('🛡️ Bất Khuất: vòng hộ thể nuốt trọn đòn này.')
        return 0, 0
    if 'phan_chan' in sk and random.random() < PHAN_CHAN_BLOCK * sk['phan_chan']:
        log.append('🛡️ Phản Chấn: bạn chặn hẳn đòn đánh!')
        return 0, 0
    reduce = (THANH_KHU_REDUCE if 'thanh_khu' in sk else 0.0) + (VO_CUC_ALL if 'vo_cuc' in sk else 0.0)
    if 'ngu_hanh' in sk:
        reduce += {'thuy': 0.15, 'tho': 0.25}.get(tps.get('nh', ''), 0.0)
    if reduce > 0:
        dmg = max(1, int(dmg * (1.0 - min(0.6, reduce))))
    if tps.get('kt_turns', 0) > 0:
        dmg = max(1, int(dmg * (1.0 - KIM_THAN_REDUCE)))
    if tps.get('mt_turns', 0) > 0:
        dmg = int(dmg * (1.0 + MA_THE_RECV))
    if 'the_than' in sk and has_pet and random.random() < THE_THAN_CHANCE * sk['the_than']:
        dmg = max(1, int(dmg * THE_THAN_SHARE))
        log.append('🐾 Thế Thân: Linh Thú lao ra đỡ đòn thay bạn.')
    if 'the_phach' in sk:
        stacks = int(tps.get('tp_stacks', 0))
        if stacks:
            dmg = max(1, int(dmg * (1.0 - THE_PHACH_PER_STACK * stacks * sk['the_phach'])))
        tps['tp_stacks'] = min(THE_PHACH_MAX_STACKS, stacks + 1)
    reflect = max(0, int(dmg * PHAN_CHAN_REFLECT * sk['phan_chan'])) if 'phan_chan' in sk else 0
    return dmg, reflect


def second_wind(sk: dict, tps: dict, php: int, hp_max: int, log: list[str]) -> int:
    """Bất Khuất: một lần mỗi trận, đòn chí tử không hạ được người chơi."""
    if php <= 0 and 'bat_khuat' in sk and not tps.get('bk_used'):
        tps['bk_used'] = 1
        tps['bk_shield'] = 1
        php = max(1, int(hp_max * BAT_KHUAT_HEAL * sk['bat_khuat']))
        log.append(f'🔥 Bất Khuất kích hoạt! Bạn gượng dậy với {php:,} HP và được miễn một đòn kế tiếp.')
    return php


def after_hit(sk: dict, tps: dict, php: int, hp_max: int, log: list[str]):
    """Sau khi bị đánh mà còn sống: Kim Thân La Hán tự kích hoạt khi máu xuống thấp."""
    if 'kim_than' in sk and not tps.get('kt_used') and 0 < php <= KIM_THAN_HP * hp_max:
        tps['kt_used'] = 1
        tps['kt_turns'] = KIM_THAN_TURNS
        log.append(f'☸️ Kim Thân La Hán: {KIM_THAN_TURNS} lượt giảm {int(KIM_THAN_REDUCE * 100)}% sát thương nhận và hồi {int(KIM_THAN_HEAL * 100)}% HP mỗi lượt.')


# ------------------------------------------------------------------ ra đòn
def out_damage_mult(sk: dict, state: dict, hp: int, hp_max: int) -> float:
    """Khát Máu (theo máu đã mất) và Ma Thể đang chạy."""
    mult = 1.0
    if 'khat_mau' in sk and hp_max > 0:
        mult += KHAT_MAU_MAX * sk['khat_mau'] * (1.0 - min(max(hp, 0), hp_max) / hp_max)
    if state.get('mt_turns', 0) > 0:
        mult += MA_THE_DMG
    if 'vo_cuc' in sk:
        mult += VO_CUC_ALL
    if 'ngu_hanh' in sk:
        mult += {'kim': 0.20, 'hoa': 0.12}.get(state.get('nh', ''), 0.0)
    return mult


def out_lifesteal(state: dict) -> float:
    return (MA_THE_LIFESTEAL if state.get('mt_turns', 0) > 0 else 0.0) + (8.0 if state.get('nh') == 'hoa' else 0.0)


def ignore_defense(sk: dict, mdef: int, crit: bool) -> int:
    """Phá Giáp (đòn bạo kích) và Hỗn Độn Phệ Thiên (mọi đòn thường) bỏ qua một phần phòng thủ."""
    keep = 1.0
    if crit and 'pha_giap' in sk:
        keep *= 1.0 - PHA_GIAP_IGNORE * sk['pha_giap']
    if 'phe_thien' in sk:
        keep *= 1.0 - PHE_THIEN_IGNORE
    return int(mdef * keep)


def crit_lifesteal(sk: dict, hits: list[tuple[int, bool]]) -> int:
    """Hỗn Độn Phệ Thiên: hút máu từ các đòn bạo kích."""
    if 'phe_thien' not in sk:
        return 0
    return int(sum(d for d, c in hits if c) * PHE_THIEN_CRIT_LIFESTEAL)


def extra_strike(sk: dict, first_hit: int, log: list[str]) -> int:
    """Vô Cực Quy Nguyên: đòn thường có cơ hội tung thêm một nhát."""
    if 'vo_cuc' in sk and random.random() < VO_CUC_EXTRA_CHANCE:
        dmg = max(1, int(first_hit * VO_CUC_EXTRA_HIT))
        log.append(f'♾️ Vô Cực Quy Nguyên: thêm một nhát {dmg:,} sát thương.')
        return dmg
    return 0


def skill_damage_mult(sk: dict) -> float:
    return 1.0 + (DAO_VAN_SKILL_DMG if 'dao_van' in sk else 0.0)


def skill_lifesteal(sk: dict) -> float:
    return DAO_VAN_SKILL_LIFESTEAL if 'dao_van' in sk else 0.0


def wuxing_guard(sk_attacker: dict, sk_defender: dict, mult: float) -> float:
    """Ngũ Hành Luân Chuyển: người có nó không bao giờ bị khắc (đánh ra không bị giảm, nhận vào không bị tăng)."""
    if 'ngu_hanh' in sk_attacker:
        mult = max(1.0, mult)
    if 'ngu_hanh' in sk_defender:
        mult = min(1.0, mult)
    return mult


def kiem_y_ready(sk: dict, tps: dict) -> bool:
    return 'kiem_y' in sk and int(tps.get('ky_stacks', 0)) >= KIEM_Y_STACKS


def outgoing_bonus(sk: dict, tps: dict, hits: list[tuple[int, bool]], forced: bool,
                   mon_hp: int, mon_hp_max: int, is_boss: bool, log: list[str], pvp: bool = False) -> int:
    """Sát thương cộng thêm sau các đòn thường (Kiếm Ý, Kết Liễu). hits = [(sát thương, bạo kích)]."""
    total = sum(d for d, _ in hits)
    extra = 0
    if forced:
        tps['ky_stacks'] = 0
        extra += max(1, int(hits[0][0] * KIEM_Y_EXTRA_HIT))
        log.append(f'🗡️ Kiếm Ý bộc phát: nhát phụ gây thêm {extra:,} sát thương!')
    elif 'kiem_y' in sk:
        crits = sum(1 for _, c in hits if c)
        if crits:
            tps['ky_stacks'] = min(KIEM_Y_STACKS, int(tps.get('ky_stacks', 0)) + crits)
            log.append(f"🗡️ Kiếm Ý {tps['ky_stacks']}/{KIEM_Y_STACKS}.")
    if 'ket_lieu' in sk:
        if pvp:
            if mon_hp <= KET_LIEU_PVP_HP * mon_hp_max:
                bonus = int((total + extra) * KET_LIEU_PVP_BONUS * sk['ket_lieu'])
                if bonus > 0:
                    extra += bonus
                    log.append(f'💀 Kết Liễu: đối thủ kiệt sức, chịu thêm {bonus:,} sát thương.')
        elif is_boss:
            bonus = int((total + extra) * KET_LIEU_BOSS_BONUS * sk['ket_lieu'])
            if bonus > 0:
                extra += bonus
                log.append(f'💀 Kết Liễu: Boss chịu thêm {bonus:,} sát thương.')
        else:
            left = mon_hp - total - extra
            if 0 < left <= mon_hp_max * KET_LIEU_EXECUTE * sk['ket_lieu']:
                extra += left
                log.append('💀 Kết Liễu: một nhát chém kết thúc đối thủ!')
    return extra


def apply_burn(sk: dict, state: dict, dealt: int, log: list[str]):
    """Ma Tâm: đòn thường có cơ hội châm Đốt Hồn (sát thương mỗi lượt, tính trên đòn vừa gây)."""
    if dealt > 0 and roll(sk, 'ma_tam', MA_TAM_BURN_CHANCE):
        state['burn_turns'] = BURN_TURNS
        state['burn_dmg'] = max(1, int(dealt * BURN_RATIO))
        log.append(f"🔥 Ma Tâm châm Đốt Hồn: {state['burn_dmg']:,} sát thương mỗi lượt trong {BURN_TURNS} lượt.")


def roll_stun(sk: dict, pvp: bool, target_state: dict | None = None) -> bool:
    """Độ Hóa: đòn thường có cơ hội làm đối thủ mất lượt. PvP: xác suất thấp hơn và đối thủ miễn choáng 1 lượt sau đó."""
    if 'do_hoa' not in sk:
        return False
    if pvp and target_state is not None and target_state.get('stun_immune', 0) > 0:
        return False
    if random.random() < (DO_HOA_STUN_PVP if pvp else DO_HOA_STUN_PVE) * sk['do_hoa']:
        if pvp and target_state is not None:
            target_state['stun_immune'] = 1
        return True
    return False


# ------------------------------------------------------------------ Linh Thú (Thú Đạo)
def allowed_pets(sk: dict) -> int:
    """Số Linh Thú được đeo cùng lúc: Song Thú cho thêm một."""
    return 2 if 'song_thu' in sk else 1


def pvp_pet_enabled(sk: dict) -> bool:
    return any(k in sk for k in PET_SKILLS)


# ------------------------------------------------------------------ đan dược (Đan Đạo)
async def pill_boost(db, user_id: int, vp_key: str, hp_before: int, log: list[str]) -> bool:
    """Dược Linh sau viên đan đầu tiên của một lần dùng: hồi thêm, và nếu là lần miễn lượt của trận thì uống tiếp
    tối đa DUOC_LINH_MAX_PILLS viên cùng loại (dừng khi đầy máu hoặc hết đan). True nếu cả lần dùng không mất lượt."""
    from src.features.thien_phu.service import get_thien_phu_skills
    from src.services.game_service import effective_stats
    from src.services.pill_service import use_pill
    sk = await get_thien_phu_skills(db, user_id)
    if 'duoc_linh' not in sk:
        return False
    st = await db.get_chien_dau_state(user_id)
    if not st:
        return False
    tps = await load_state(db, user_id)
    free = not tps.get('dl_used')
    hp_max = int((await effective_stats(db, await db.get_player(user_id)))['hp_max'])
    used = 1
    while True:
        st = await db.get_chien_dau_state(user_id)
        gain = int(st['player_hp']) - int(hp_before)
        if gain <= 0:                      # đan không hồi máu: không tính miễn lượt
            free = free and used > 1
            break
        extra = min(max(0, hp_max - int(st['player_hp'])), int(gain * DUOC_LINH_BONUS * sk['duoc_linh']))
        if extra > 0:
            await db.update_chien_dau(user_id, player_hp=int(st['player_hp']) + extra)
            await db.set_hp_noinang(user_id, hp=int(st['player_hp']) + extra)
            log.append(f'🌿 Dược Linh: đan phát huy thêm, hồi thêm {extra:,} HP.')
        if not free or used >= DUOC_LINH_MAX_PILLS:
            break
        hp_before = int(st['player_hp']) + max(0, extra)
        try:
            pr = await use_pill(db, user_id, vp_key, 'combat')
        except ValueError:                 # đầy máu hoặc hết đan
            break
        used += 1
        log.append(f"🧪 Dược Linh: uống thêm viên thứ {used}: {pr['message']}")
    if free:
        tps['dl_used'] = 1
        await save_state(db, user_id, tps)
    return free


def alchemy_refund(sk: dict, selected: list[dict], current_inv: list[dict], new_inv: list[dict]) -> list[str]:
    """Giữ Lửa: hoàn một nửa dược liệu vào new_inv; trả tên các dược liệu được hoàn."""
    names = []
    for sel in selected:
        back = int(sel['so_luong']) // 2
        if back <= 0:
            continue
        key = str(sel['vp_key'])
        target = next((x for x in new_inv if str(x.get('vp_key')) == key), None)
        if target is not None:
            target['so_luong'] = int(target.get('so_luong', 1)) + back
        else:
            orig = next((x for x in current_inv if str(x.get('vp_key')) == key), None)
            if orig is None:
                continue
            clone = json.loads(json.dumps(orig))
            clone['so_luong'] = back
            new_inv.append(clone)
        names.append(str(sel.get('ten') or key))
    return names


def roll(sk: dict, skill: str, chance: float) -> bool:
    return skill in sk and random.random() < chance * sk[skill]
