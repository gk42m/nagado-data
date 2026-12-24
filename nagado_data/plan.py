"""언제 무엇을 묻나 — 상태(지난번에 받은 발표 시각)를 보고 이번에 물을 것만 고른다.

GitHub Actions 예약은 늦거나 빠질 수 있어 「몇 시에 돈다」가 아니라 「아직 안 받은 발표가 있나」로 정한다.
시각은 모두 한국 시각의 벽시계(tzinfo 없는 datetime).
"""
from datetime import datetime, timedelta

# 실황: 5~22시는 매시간, 밤에는 3시간마다(0 · 3시).
NCST_HOURS = frozenset(list(range(5, 23)) + [0, 3])
# 초단기예보(앞 6시간): 낮에, 단기예보가 나오는 시간(8 · 11 · 14 · 17)을 비켜서.
ULTRA_HOURS = frozenset([7, 9, 10, 12, 13, 15, 16, 18])
VILAGE_HOURS = (2, 5, 8, 11, 14, 17, 20, 23)


def ymd(t):
    return t.strftime('%Y%m%d')


def ncst_base(now):
    """정시 자료는 HH:10 부터(활용가이드 2610) → 12분 여유."""
    return (now - timedelta(minutes=12)).replace(minute=0, second=0, microsecond=0)


def ultra_base(now):
    """HH:30 발표가 HH:45 부터 → 47분."""
    t = now - timedelta(minutes=47)
    return t.replace(minute=30, second=0, microsecond=0)


def vilage_base(now):
    """02 · 05 · … · 23시 발표가 10분 뒤부터 → 12분 여유."""
    t = now - timedelta(minutes=12)
    for h in reversed(VILAGE_HOURS):
        b = t.replace(hour=h, minute=0, second=0, microsecond=0)
        if b <= t:
            return b
    return (t - timedelta(days=1)).replace(hour=23, minute=0, second=0, microsecond=0)


def _t(s):
    return datetime.fromisoformat(s) if s else datetime.min


def due_ncst(now, have):
    b = ncst_base(now)
    return b if b.hour in NCST_HOURS and _t(have) < b else None


def due_ultra(now, have):
    slot = (now - timedelta(minutes=12)).replace(minute=0, second=0, microsecond=0)
    if slot.hour not in ULTRA_HOURS or _t(have) >= slot - timedelta(minutes=30):
        return None
    return ultra_base(now)


def due_vilage(now, have):
    b = vilage_base(now)
    return b if _t(have) < b else None


def forecasts_ahead(now):
    """오늘 남은 예보(단기 · 초단기) 받을 때의 수 — 이만큼의 몫은 실황이 쓰지 못한다."""
    t = now - timedelta(minutes=12)
    return sum(1 for h in VILAGE_HOURS if h > t.hour) + sum(1 for h in ULTRA_HOURS if h > t.hour)


def older(now, got, minutes):
    return now - _t(got) >= timedelta(minutes=minutes) if got else True


def uv_base(now):
    return now.replace(hour=now.hour - now.hour % 3, minute=0, second=0, microsecond=0)


def mid_issues(now):
    """아직 받을 수 있는 06 · 18시 발표(새것부터, 어제 06시까지 — 그 앞은 조회가 안 된다)."""
    out = []
    for back in (0, 1):
        for h in (18, 6):
            t = (now - timedelta(days=back)).replace(hour=h, minute=0, second=0, microsecond=0)
            if t + timedelta(minutes=10) <= now:
                out.append(t)
    return out


def pollen_kinds(now):
    """기상청 제공 기간에만 묻는다(참나무 · 소나무 3~6월, 잡초류 8~10월)."""
    if 3 <= now.month <= 6:
        return [('getOakPollenRiskIdxV3', '참나무'), ('getPinePollenRiskIdxV3', '소나무')]
    if 8 <= now.month <= 10:
        return [('getWeedsPollenRiskndxV3', '잡초류')]
    return []
