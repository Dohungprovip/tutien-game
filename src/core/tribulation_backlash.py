import time

BACKLASH_STAT_MULTIPLIER = 0.80
BACKLASH_EXP_MULTIPLIER = 0.80
BACKLASH_MIN_SECONDS = 3 * 60 * 60
BACKLASH_MAX_SECONDS = 6 * 60 * 60
BACKLASH_EXP_LOSS_RATE = 0.90


def _value(row, key: str, default=0):
    try:
        if hasattr(row, 'keys') and key in row.keys():
            return row[key]
        if isinstance(row, dict):
            return row.get(key, default)
    except Exception:
        pass
    return default


def backlash_until(player) -> int:
    return max(0, int(_value(player, 'thien_loi_phan_phe_until', 0) or 0))


def backlash_started_at(player) -> int:
    return max(0, int(_value(player, 'thien_loi_phan_phe_started_at', 0) or 0))


def backlash_active(player, now: int | None = None) -> bool:
    now = int(time.time()) if now is None else int(now)
    return backlash_until(player) > now


def backlash_status(player, now: int | None = None) -> dict:
    now = int(time.time()) if now is None else int(now)
    until = backlash_until(player)
    start = backlash_started_at(player)
    remaining = max(0, until - now)
    return {
        'active': remaining > 0,
        'name': 'Thiên Lôi Phản Phệ',
        'started_at': start,
        'expires_at': until,
        'remaining_seconds': remaining,
        'stat_penalty_percent': 20,
        'cultivation_exp_penalty_percent': 20,
        'can_tribulate': remaining <= 0,
    }
