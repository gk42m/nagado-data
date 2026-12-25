"""받은 글 → 앱이 쓰는 모양. 값은 바꾸지 않는다(에어코리아는 공공누리 제3유형 — 변경 금지). 판단은 여기서 하지 않는다(앱의 rules.dart 하나)."""
import math
import re
from datetime import datetime, timedelta


GJ = '전남광주통합특별시'
GJ_GU = {'동구', '서구', '남구', '북구', '광산구'}

SIDO = {
    '서울특별시': '서울', '경기도': '경기', '인천광역시': '인천', '부산광역시': '부산', '대구광역시': '대구', '대전광역시': '대전',
    '울산광역시': '울산', '세종특별자치시': '세종', '강원특별자치도': '강원', '충청북도': '충북', '충청남도': '충남', '전북특별자치도': '전북',
    '경상북도': '경북', '경상남도': '경남', '제주특별자치도': '제주', GJ: '전남광주',
}


def num(s):
    """숫자 글자 → int/float, 아니면 None(「-」 · 빈 글자)."""
    try:
        v = float(str(s).strip())
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    return int(v) if v == int(v) else v


def kma(s):
    """기상청 값 — 결측(+900 이상 · -900 이하)도 None(활용가이드)."""
    v = num(s)
    return None if v is None or abs(v) >= 900 else v


def haversine(a, b, c, d):
    p = math.pi / 180
    h = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - b) * p / 2) ** 2
    return 12742000 * math.asin(math.sqrt(h))


def is_gwangju(region):
    return region['sido'] == GJ and region['name'] in GJ_GU


def stem(sgg):
    """「성남시 분당구」 → 「성남」, 「중구」 → 「중구」."""
    first = sgg.split(' ')[0]
    return first if len(first) <= 2 else re.sub(r'[시군구]$', '', first)


# ---------- 단기예보 ----------
HOUR_KEYS = ('t', 'w', 'h', 's', 'r', 'p')  # 기온 · 바람 · 습도 · 하늘 · 강수형태 · 강수확률
CATS = {'TMP': 't', 'T1H': 't', 'WSD': 'w', 'REH': 'h', 'SKY': 's', 'PTY': 'r', 'POP': 'p'}


def ncst(rows):
    """초단기실황 → {'t','w','h','r','rn'} 또는 None."""
    out = {}
    for f in rows:
        k, v = CATS.get(f.get('category')), f.get('obsrValue')
        if k:
            out[k] = kma(v)
        elif f.get('category') == 'RN1':
            out['rn'] = (v or '').strip()
    return out if out.get('t') is not None else None


def keep_past(past, at, t, hours=27):
    """지난 하루의 관측 기온 {'YYYY-MM-DDTHH': 도} — 「어제 이맘때」와 견주려고 하루 남짓만 남긴다."""
    out = {**(past or {}), at[:13]: t}
    first = (datetime.fromisoformat(at) - timedelta(hours=hours)).isoformat(timespec='hours')
    return {k: v for k, v in sorted(out.items()) if k >= first}


def pack_past(past):
    """→ {'from': 첫 시각, 't': [한 시간씩, 못 잰 때는 null]}. 없으면 None."""
    if not past:
        return None
    ks = sorted(past)
    a, b = datetime.fromisoformat(ks[0] + ':00'), datetime.fromisoformat(ks[-1] + ':00')
    n = int((b - a).total_seconds() // 3600) + 1
    return {'from': a.isoformat(timespec='minutes'), 't': [past.get((a + timedelta(hours=i)).isoformat(timespec='hours')) for i in range(n)]}


def forecast(rows):
    """초단기 · 단기예보 → {'YYYYMMDDHH': {t,w,h,s,r,p}}."""
    out = {}
    for f in rows:
        k = CATS.get(f.get('category'))
        d, t = f.get('fcstDate', ''), f.get('fcstTime', '')
        v = kma(f.get('fcstValue'))
        if k and len(d) == 8 and len(t) >= 2 and v is not None:
            out.setdefault(d + t[:2], {})[k] = v
    return out


def merge_hours(old, new, keep_from):
    """새 발표가 이긴다. 지난 시간은 오늘 0시까지만 남긴다(낮 최고 · 최저에 쓴다)."""
    out = {k: dict(v) for k, v in old.items() if k >= keep_from}
    for k, v in new.items():
        if k >= keep_from:
            out.setdefault(k, {}).update(v)
    return out


def pack_hours(hours):
    ks = sorted(k for k, v in hours.items() if v.get('t') is not None)
    if not ks:
        return None
    t0 = datetime.strptime(ks[0], '%Y%m%d%H')
    out = {'from': t0.isoformat(timespec='minutes'), 'i': [int((datetime.strptime(k, '%Y%m%d%H') - t0).total_seconds() // 3600) for k in ks]}
    for key in HOUR_KEYS:
        out[key] = [hours[k].get(key) for k in ks]
    return out


# ---------- 기상특보 ----------
SEOUL_ZONES = {
    '서울동남권': {'강남구', '서초구', '송파구', '강동구'},
    '서울동북권': {'성동구', '광진구', '동대문구', '중랑구', '성북구', '강북구', '도봉구', '노원구'},
    '서울서남권': {'강서구', '양천구', '구로구', '금천구', '영등포구', '동작구', '관악구'},
    '서울서북권': {'은평구', '서대문구', '마포구', '종로구', '중구', '용산구'},
}
# 제주 세부 구역은 시 경계와 다르다 — 이름으로 어림한 표(산지는 누구 동네도 아니라고 본다).
JEJU_ZONES = {'제주시': ('북부', '동부', '서부'), '서귀포시': ('남부', '동부', '서부')}
REGION_KEYS = {
    '서울': '서울', '인천': '인천', '경기도': '경기', '경기': '경기', '강원도': '강원', '강원': '강원', '강원특별자치도': '강원', '충청북도': '충북',
    '충청남도': '충남', '대전': '대전', '세종': '세종', '대구': '대구', '경상북도': '경북', '부산': '부산', '울산': '울산', '경상남도': '경남',
    '제주도': '제주', '제주': '제주',
}


def split_top(s):
    """괄호 밖 쉼표로 나눈다."""
    out, depth, cur = [], 0, ''
    for ch in s:
        depth += (ch == '(') - (ch == ')')
        if ch == ',' and depth == 0:
            out.append(cur.strip())
            cur = ''
        else:
            cur += ch
    return out + ([cur.strip()] if cur.strip() else [])


def region_key(top):
    t = top.strip()
    if '광주' in t or t.startswith('전라남') or t == '전남':
        return '전남광주'
    if t.startswith('전라북') or t.startswith('전북'):
        return '전북'
    return REGION_KEYS.get(t)


def _sub_hit(sub, region, key):
    if '제외' in sub and '(' not in sub:
        return False
    name = region['name']
    if sub in SEOUL_ZONES:
        return name in SEOUL_ZONES[sub]
    if key == '제주' and sub.startswith('제주도'):
        zone = sub[3:]
        return zone != '산지' and zone.startswith(JEJU_ZONES.get(name, ()))
    # 부산동부 · 울산서부처럼 경계를 모르는 광역시 권역은 놓치지 않는 쪽으로(글에 권역 이름이 그대로 보인다).
    if key in ('부산', '울산', '대구', '대전', '인천') and re.match(key + r'(동|서|남|북|중)', sub):
        return True
    if is_gwangju(region) and sub.startswith('광주'):
        return True
    st = stem(name)
    if is_gwangju(region) or not sub.startswith(st):
        return False
    # 「보령도서」 「군산어청도」(12-24 실측)는 섬만 — 뭍의 시내는 아니다.
    return not re.search(r'도서?$', sub[len(st):])


def match_regions(text, region):
    """지역 목록 중 우리 시도 몫 → (원문, 우리 시군구가 들었나). 우리 시도가 없으면 None."""
    key, first = SIDO[region['sido']], None
    for r in split_top(text):
        m = re.match(r'^([^(]+)(?:\((.*)\))?$', r)
        if not m:
            continue
        top, inner = m.group(1).strip(), (m.group(2) or '').strip()
        # 섬 구역은 그 군만 우리 동네다.
        if top == '서해5도':
            hit = region['name'] == '옹진군' if key == '인천' else None
        elif top.startswith('울릉도'):
            hit = region['name'] == '울릉군' if key == '경북' else None
        elif region_key(top) != key:
            continue
        else:
            hit = not inner or any(_sub_hit(s, region, key) for s in split_top(inner))
        if hit is None:
            continue
        if hit:
            return r, True
        first = first or (r, False)
    return first


def warn_lines(row):
    """특보 현황 한 줄 → ([(이름, 지역 글)], [(종류, 때, 지역 글)], 발표 시각)."""
    active, pre, kind = [], [], None
    for line in re.split(r'\r?\n', row.get('t6', '')):
        m = re.match(r'^\s*o\s*([^:]+?)\s*:\s*(.+)$', line)
        if m:
            active.append((m.group(1).strip(), m.group(2).strip()))
    for line in re.split(r'\r?\n', row.get('t7', '')):
        k = re.match(r'^\s*\(\d+\)\s*(\S+)\s*예비특보', line)
        if k:
            kind = k.group(1)
            continue
        m = re.match(r'^\s*o\s*(.+?)\s*:\s*(.+)$', line)
        if m and kind:
            pre.append((kind, m.group(1).strip(), m.group(2).strip()))
    return active, pre, stamp(row.get('tmFc', ''))


def warn_for(row, region):
    active, pre, issued = warn_lines(row)
    out = {'at': issued, 'on': [], 'pre': []}
    for name, where in active:
        hit = match_regions(where, region)
        if hit:
            out['on'].append({'n': name, 'w': hit[0], 'm': hit[1]})
    for kind, when, where in pre:
        hit = match_regions(where, region)
        if hit:
            out['pre'].append({'k': kind, 't': when, 'm': hit[1]})
    return out


def stamp(s):
    """「202612111830」 · 「20261211183000」 → 「2026-12-11T18:30」."""
    s = (s or '').strip()
    return f'{s[:4]}-{s[4:6]}-{s[6:8]}T{s[8:10]}:{s[10:12]}' if len(s) >= 12 and s[:12].isdigit() else None


# ---------- 에어코리아 ----------
def air_time(s):
    """「2026-12-24 24:00」(에어코리아는 자정을 24시로 준다) → 「2026-12-25T00:00」."""
    m = re.match(r'^(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2})$', (s or '').strip())
    if not m:
        return None
    y, mo, d, h, mi = map(int, m.groups())
    return (datetime(y, mo, d) + timedelta(hours=h, minutes=mi)).isoformat(timespec='minutes')


def stations(rows):
    """[[이름, 주소 앞말, 위도, 경도]] — 같은 이름이 시도마다 있어(「중구」) 주소 앞말로 가른다."""
    out = []
    for r in rows:
        lat, lon = num(r.get('dmX')), num(r.get('dmY'))
        if lat and lon and 32 < lat < 40 and 123 < lon < 133 and r.get('stationName'):
            out.append([r['stationName'], (r.get('addr') or '').split(' ')[0], lat, lon])
    return out


def air_rows(rows):
    """실시간 → {'측정소|시도': [시각, pm10, pm25, 등급10, 등급25, 오존 ppm, 오존 등급]} — 점검 중(둘 다 「-」)은 뺀다."""
    out = {}
    for r in rows:
        p10, p25 = num(r.get('pm10Value')), num(r.get('pm25Value'))
        if (p10 is None and p25 is None) or not r.get('stationName'):
            continue
        out[f'{r["stationName"]}|{r.get("sidoName", "")}'] = [air_time(r.get('dataTime')), p10, p25, num(r.get('pm10Grade')), num(r.get('pm25Grade')),
                                                               num(r.get('o3Value')), num(r.get('o3Grade'))]
    return out


def _same_sido(addr_head, sido_name):
    """측정소 주소 앞말(「서울」 「서울특별시」 「전남광주통합특별시」 「광주」)과 실시간 sidoName(「전남광주」)이 같은 곳인가."""
    a = SIDO.get(addr_head, addr_head)
    if a in ('광주', '전남', '광주광역시', '전라남도') or a.startswith('전남광주'):
        a = '전남광주'
    old = {'강원도': '강원', '전라북도': '전북', '세종시': '세종', '제주도': '제주'}
    a = old.get(a, a)
    return a[:2] == (sido_name or '')[:2] if a != '전남광주' else sido_name in ('전남광주', '광주', '전남')


def air_near(region, sts, live, limit=5, max_m=25000):
    """가까운 측정소부터 값이 있는 것 몇 개. 앱이 기기 안 좌표로 다시 가까운 순서를 고른다."""
    by_name = {}
    for k, v in live.items():
        n, s = k.split('|')
        by_name.setdefault(n, []).append((s, v))
    cand = sorted((haversine(region['lat'], region['lon'], la, lo), n, head, la, lo) for n, head, la, lo in sts)
    out = []
    for d, n, head, la, lo in cand:
        if d > max_m or len(out) >= limit:
            break
        hits = by_name.get(n, [])
        v = next((v for s, v in hits if _same_sido(head, s)), None)
        if v:
            a = {'n': n, 'la': round(la, 4), 'lo': round(lo, 4), 'at': v[0], 'p10': v[1], 'p25': v[2], 'g10': v[3], 'g25': v[4]}
            if len(v) > 6 and v[5] is not None:  # 12-25 앞에 받은 상태에는 오존이 없다
                a['o3'], a['go3'] = v[5], v[6]
            out.append(a)
    return out


GRADES = {'좋음': 1, '보통': 2, '나쁨': 3, '매우나쁨': 4}
GG_NORTH = {'고양', '파주', '김포', '의정부', '양주', '동두천', '포천', '연천', '가평', '남양주', '구리'}
GW_EAST = {'강릉', '동해', '속초', '삼척', '태백', '고성', '양양'}


def forecast_zone(region):
    """미세먼지 예보 권역 19곳 중 우리 것."""
    s, st = SIDO[region['sido']], stem(region['name'])
    if s == '전남광주':
        return '광주' if is_gwangju(region) else '전남'
    if s == '경기':
        return '경기북부' if st in GG_NORTH else '경기남부'
    if s == '강원':
        return '영동' if st in GW_EAST else '영서'
    return s


def dust_forecast(rows):
    """(항목, 날짜)마다 가장 늦은 발표 → {날짜: {'iss', 'PM10': {권역: 등급}, 'PM25': {…}}}."""
    latest = {}
    for r in rows:
        k = (r.get('informCode', ''), r.get('informData', ''))
        if k[0] in ('PM10', 'PM25') and (k not in latest or r.get('dataTime', '') > latest[k].get('dataTime', '')):
            latest[k] = r
    out = {}
    for (code, day), r in latest.items():
        g = {}
        for part in r.get('informGrade', '').split(','):
            a, _, b = part.partition(':')
            if b.strip() in GRADES:
                g[a.strip()] = GRADES[b.strip()]
        d = out.setdefault(day, {})
        d[code] = g
        d['iss'] = max(d.get('iss', ''), r.get('dataTime', ''))
    return out


def dust_days(fc, region):
    z = forecast_zone(region)
    return [{'d': day, 'z': z, 'p10': v.get('PM10', {}).get(z), 'p25': v.get('PM25', {}).get(z), 'iss': v.get('iss', '')} for day, v in sorted(fc.items())]


def alarms_on(rows, now):
    """해제되지 않은 미세먼지 경보 · 주의보(사흘 안)."""
    out = []
    for r in rows:
        if (r.get('clearDate') or '-').strip() not in ('', '-'):
            continue
        t = air_time(f'{r.get("issueDate", "")} {r.get("issueTime", "")}')
        if not t or now - datetime.fromisoformat(t) > timedelta(hours=72):
            continue
        out.append({'s': r.get('districtName', ''), 'z': r.get('moveName', ''), 'l': r.get('issueGbn') or '주의보', 'i': r.get('itemCode', ''),
                    'at': t, 'v': num(r.get('issueVal'))})
    return out


def alarms_for(alarms, region):
    s = SIDO[region['sido']]
    names = {s} if s != '전남광주' else ({'광주', '전남광주'} if is_gwangju(region) else {'전남', '전남광주'})
    return [a for a in alarms if a['s'] in names]


# ---------- 지수 · 중기 · 지진 ----------
def area_no(region):
    """생활기상지수 areaNo(시도) = 행정구역 번호 앞 두 자리."""
    return region['id'][:2] + '0' * 8


def series(item):
    """{date, h0, h3 …} → {'at': 발표, 'v': [[시간, 값], …]} (hN = 발표 + N시간)."""
    d = item.get('date', '')
    if len(d) < 10:
        return None
    v = [[int(k[1:]), num(x)] for k, x in item.items() if re.match(r'^h\d+$', k) and num(x) is not None]
    return {'at': stamp(d + '00'), 'v': sorted(v)} if v else None


CITIES = [  # 중기 기온 도시(12-12 getMidTa 응답 확인) — 이름, 위도, 경도, 기온 regId, 육상 regId
    ('서울', 37.5665, 126.9780, '11B10101', '11B00000'), ('인천', 37.4563, 126.7052, '11B20201', '11B00000'),
    ('수원', 37.2636, 127.0286, '11B20601', '11B00000'), ('파주', 37.7599, 126.7802, '11B20305', '11B00000'),
    ('춘천', 37.8813, 127.7298, '11D10301', '11D10000'), ('원주', 37.3422, 127.9202, '11D10401', '11D10000'),
    ('강릉', 37.7519, 128.8761, '11D20501', '11D20000'), ('속초', 38.2070, 128.5918, '11D20401', '11D20000'),
    ('동해', 37.5247, 129.1143, '11D20601', '11D20000'), ('청주', 36.6424, 127.4890, '11C10301', '11C10000'),
    ('충주', 36.9910, 127.9259, '11C10101', '11C10000'), ('대전', 36.3504, 127.3845, '11C20401', '11C20000'),
    ('세종', 36.4801, 127.2890, '11C20404', '11C20000'), ('홍성', 36.6010, 126.6608, '11C20104', '11C20000'),
    ('서산', 36.7848, 126.4503, '11C20101', '11C20000'), ('천안', 36.8151, 127.1139, '11C20301', '11C20000'),
    ('전주', 35.8242, 127.1480, '11F10201', '11F10000'), ('남원', 35.4164, 127.3904, '11F10401', '11F10000'),
    ('광주', 35.1595, 126.8526, '11F20501', '11F20000'), ('목포', 34.8118, 126.3922, '21F20801', '11F20000'),
    ('여수', 34.7604, 127.6622, '11F20401', '11F20000'), ('대구', 35.8714, 128.6014, '11H10701', '11H10000'),
    ('안동', 36.5684, 128.7294, '11H10501', '11H10000'), ('포항', 36.0190, 129.3435, '11H10201', '11H10000'),
    ('부산', 35.1796, 129.0756, '11H20201', '11H20000'), ('울산', 35.5384, 129.3114, '11H20101', '11H20000'),
    ('창원', 35.2283, 128.6811, '11H20301', '11H20000'), ('제주', 33.4996, 126.5312, '11G00201', '11G00000'),
    ('서귀포', 33.2541, 126.5600, '11G00401', '11G00000'),
]
LANDS = sorted({c[4] for c in CITIES})
# 도시가 가까워도 육상 예보 권역은 시도를 따른다(가까운 도시의 권역이 다른 시도인 시군구를 바로잡는다).
SIDO_LANDS = {'서울': '11B00000', '인천': '11B00000', '경기': '11B00000', '충북': '11C10000', '대전': '11C20000', '세종': '11C20000',
              '충남': '11C20000', '전북': '11F10000', '전남광주': '11F20000', '대구': '11H10000', '경북': '11H10000', '부산': '11H20000',
              '울산': '11H20000', '경남': '11H20000', '제주': '11G00000'}


def mid_ids(region):
    """(기온 regId, 육상 regId)."""
    s = SIDO[region['sido']]
    land = SIDO_LANDS.get(s) or ('11D20000' if stem(region['name']) in GW_EAST else '11D10000')
    pool = [c for c in CITIES if c[4] == land]
    c = min(pool, key=lambda c: haversine(region['lat'], region['lon'], c[1], c[2]))
    return c[3], land


def uv_top(old, new, now):
    """오늘의 최고 자외선 — 저녁 발표에는 낮 값이 없어 앞 발표의 것을 이어 둔다. top = [날짜, 값]."""
    day = now.strftime('%Y-%m-%d')

    def on(s):
        if not s:
            return []
        t0 = datetime.fromisoformat(s['at'])
        kept = [s['top'][1]] if (s.get('top') or [''])[0] == day else []
        return kept + [v for h, v in s['v'] if (t0 + timedelta(hours=h)).strftime('%Y-%m-%d') == day]
    vals = on(old) + on(new)
    return {**new, 'top': [day, max(vals)]} if vals else new


def mid_days(issues, region):
    """{발표: {'land': {…}, 'ta': {…}}} → 날짜별 하루(새 발표가 이기고, 빈 날은 앞 발표로)."""
    ta_id, land_id = mid_ids(region)
    out = {}
    for tm in sorted(issues, reverse=True):
        t0 = datetime.fromisoformat(tm)
        land, ta = issues[tm]['land'].get(land_id) or {}, issues[tm]['ta'].get(ta_id) or {}
        for n in range(3, 11):
            wa, wp = land.get(f'wf{n}Am') or land.get(f'wf{n}'), land.get(f'wf{n}Pm') or land.get(f'wf{n}')
            pa, pp = num(land.get(f'rnSt{n}Am') or land.get(f'rnSt{n}')), num(land.get(f'rnSt{n}Pm') or land.get(f'rnSt{n}'))
            lo, hi = num(ta.get(f'taMin{n}')), num(ta.get(f'taMax{n}'))
            if not wa and pa is None and hi is None:
                continue
            day = (t0 + timedelta(days=n)).strftime('%Y-%m-%d')
            out.setdefault(day, {'d': day, 'wa': wa or '', 'wp': wp or '', 'pa': pa, 'pp': pp, 'lo': lo, 'hi': hi, 'iss': tm})
    return [out[k] for k in sorted(out)]


def quakes(rows, now):
    """같은 지진은 마지막 통보만, 이틀 안 것만."""
    last = {}
    for r in rows:
        k = r.get('tmEqk', '')
        if k not in last or (num(r.get('tmSeq')) or 0) >= (num(last[k].get('tmSeq')) or 0):
            last[k] = r
    out = []
    for r in last.values():
        t, la, lo = stamp(r.get('tmEqk')), num(r.get('lat')), num(r.get('lon'))
        if not t or la is None or lo is None or now - datetime.fromisoformat(t) > timedelta(hours=48):
            continue
        roman = [ord(c) - 0x215F for c in r.get('inT', '') if 0x2160 <= ord(c) <= 0x216B]
        out.append({'at': t, 'la': la, 'lo': lo, 'm': num(r.get('mt')), 'loc': r.get('loc', ''), 'i': max(roman, default=0), 'rem': r.get('rem', '')})
    return sorted(out, key=lambda q: q['at'], reverse=True)


