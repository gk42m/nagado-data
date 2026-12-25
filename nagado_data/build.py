"""상태 → 정적 파일(site/)."""
import json
import os
from datetime import datetime

from . import parse as P

VERSION = 1
SOURCES = [
    ('기상청 단기예보 조회서비스', '공공누리 제1유형(출처표시)', 'https://www.data.go.kr/data/15084084/openapi.do'),
    ('기상청 기상특보 조회서비스', '공공누리 제1유형(출처표시)', 'https://www.data.go.kr/data/15000415/openapi.do'),
    ('기상청 중기예보 조회서비스', '공공누리 제1유형(출처표시)', 'https://www.data.go.kr/data/15059468/openapi.do'),
    ('기상청 생활기상지수 조회서비스', '이용허락범위 제한 없음', 'https://www.data.go.kr/data/15085288/openapi.do'),
    ('기상청 꽃가루농도위험지수 조회서비스', '공공누리 제1유형(출처표시)', 'https://www.data.go.kr/data/15085289/openapi.do'),
    ('기상청 지진정보 조회서비스', '이용허락범위 제한 없음', 'https://www.data.go.kr/data/15000420/openapi.do'),
    ('한국환경공단 에어코리아 대기오염정보', '공공누리 제3유형(출처표시 · 변경금지)', 'https://www.data.go.kr/data/15073861/openapi.do'),
    ('한국환경공단 에어코리아 측정소정보', '공공누리 제3유형(출처표시 · 변경금지)', 'https://www.data.go.kr/data/15073877/openapi.do'),
    ('한국환경공단 에어코리아 미세먼지 경보 발령 현황', '공공누리 제3유형(출처표시 · 변경금지)', 'https://www.data.go.kr/data/15073885/openapi.do'),
]


def dumps(o):
    return json.dumps(o, ensure_ascii=False, separators=(',', ':'))


def region_json(region, st, now, live=None, fc=None, alarms=None):
    """시군구 하나. got = 자료마다 마지막으로 받은 시각(실패하면 지난 값이 남고 시각도 그대로라 앱이 오래됨을 안다)."""
    g = st['grids'].get(f'{region["nx"]},{region["ny"]}', {})
    nat = st['nat']

    def got(k):
        return (nat.get(k) or {}).get('got')

    uv = (nat.get('uv') or {}).get('v', {}).get(P.area_no(region))
    pol = (nat.get('pollen') or {}).get('v', {})
    warn = nat.get('warn')
    out = {
        'v': VERSION, 'id': region['id'], 'sido': region['sido'], 'name': region['name'], 'made': now.isoformat(timespec='minutes'),
        'got': {k: v for k, v in {
            'now': g.get('ncst_got'), 'hours': max(filter(None, [g.get('ultra_got'), g.get('vilage_got')]), default=None),
            'air': got('air'), 'dust': got('dust'), 'warn': got('warn'), 'alarm': got('alarm'), 'uv': got('uv'), 'mid': got('mid'), 'eqk': got('eqk'),
        }.items() if v},
        'now': {'at': g['ncst'], **g['now']} if g.get('now') else None,
        'iss': g.get('vilage'),
        'hours': P.pack_hours(g.get('hours', {})),
        'past': P.pack_past(g.get('past')),
        'air': P.air_near(region, (nat.get('stations') or {}).get('v', []), live or {}),
        'dust': P.dust_days(fc or {}, region),
        'warn': P.warn_for(warn['v'], region) if warn else None,
        'alarm': P.alarms_for(alarms or [], region),
        'uv': uv,
        'pollen': [{'k': k, **v[P.area_no(region)]} for k, v in pol.items() if P.area_no(region) in v],
        'mid': [d for d in P.mid_days((nat.get('mid') or {}).get('v', {}), region) if d['d'] >= now.strftime('%Y-%m-%d')],
        'eqk': [q for q in (nat.get('eqk') or {}).get('v', []) if P.haversine(region['lat'], region['lon'], q['la'], q['lo']) < 200000],
    }
    return out


def write_site(out_dir, regions, st, now, stats):
    rdir = os.path.join(out_dir, 'r')
    os.makedirs(rdir, exist_ok=True)
    nat = st['nat']
    live = (nat.get('air') or {}).get('v', {})
    fc = (nat.get('dust') or {}).get('v', {})
    alarms = P.alarms_on((nat.get('alarm') or {}).get('v', []), now)
    total = 0
    for r in regions:
        b = dumps(region_json(r, st, now, live, fc, alarms)).encode('utf-8')
        total += len(b)
        with open(os.path.join(rdir, r['id'] + '.json'), 'wb') as f:
            f.write(b)
    got = [g.get('ncst_got') for g in st['grids'].values() if g.get('ncst_got')]
    index = {
        'v': VERSION, 'made': now.isoformat(timespec='minutes'), 'regions': len(regions),
        'oldest_now': min(got, default=None), 'got': {k: v.get('got') for k, v in nat.items()},
        'calls_today': st['calls'], 'run': stats,
        'sources': [{'name': n, 'license': li, 'url': u} for n, li, u in SOURCES],
    }
    with open(os.path.join(out_dir, 'index.json'), 'w', encoding='utf-8') as f:
        f.write(dumps(index))
    with open(os.path.join(out_dir, 'index.html'), 'w', encoding='utf-8') as f:
        f.write(html(now))
    return total


def html(now: datetime):
    li = ''.join(f'<li><a href="{u}">{n}</a> ({lic})</li>' for n, lic, u in SOURCES)
    return ('<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>산책 날씨 자료</title><style>body{font:16px/1.7 -apple-system,"Apple SD Gothic Neo","Noto Sans KR",sans-serif;max-width:680px;'
            'margin:0 auto;padding:32px 16px;color:#1b2b41}a{color:#1f6fd0}</style>'
            '<h1>산책 날씨 자료</h1><p>산책 날씨 앱이 읽는 시군구별 날씨와 대기질 자료입니다. 아래 공공데이터의 값을 고치지 않고 시군구별로 나누어 담았습니다.'
            f' 마지막으로 만든 때: {now:%Y-%m-%d %H:%M}(한국 시각)</p><h2>출처</h2><ul>{li}</ul>'
            '<p>이 페이지와 앱은 개인이 만들었으며 기상청, 한국환경공단을 비롯한 정부 기관과 관계가 없습니다. '
            '실시간 측정값은 확정 전 자료입니다. 공식 정보는 <a href="https://www.weather.go.kr">기상청 날씨누리</a>와 '
            '<a href="https://www.airkorea.or.kr">에어코리아</a>에서 확인하세요.</p></html>\n')
