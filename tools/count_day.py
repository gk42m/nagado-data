#!/usr/bin/env python3
"""하루(48번)를 가짜 서버로 돌려 서비스마다 부르는 수를 센다 — 네트워크 없음. python3 tools/count_day.py [시작날짜 2026-12-24]

가짜 서버는 늘 답한다. 중기예보 06시 발표만 실측(12-11 · 12-12)처럼 NO_DATA.
"""
import json
import os
import sys
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import make  # noqa: E402
from nagado_data import api, plan  # noqa: E402


def run(day):
    regions = json.load(open(os.path.join(make.HERE, 'regions.json'), encoding='utf-8'))
    grids = sorted({(r['nx'], r['ny']) for r in regions})
    clock = [day]

    def server(url):
        u = urlparse(url)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        op = u.path.split('/')[-1]
        now, item = clock[0], [{'a': '1'}]
        if op in ('getVilageFcst', 'getUltraSrtFcst'):
            item = [{'category': 'TMP', 'fcstDate': plan.ymd(now), 'fcstTime': '1200', 'fcstValue': '5'}]
        elif op == 'getUltraSrtNcst':
            item = [{'category': 'T1H', 'obsrValue': '5'}]
        elif op == 'getMsrstnList':
            item = [{'stationName': '중구', 'addr': '서울 중구', 'dmX': '37.5', 'dmY': '127'}]
        elif op == 'getCtprvnRltmMesureDnsty':
            item = [{'stationName': '중구', 'sidoName': '서울', 'pm10Value': '1', 'pm25Value': '1'}]
        elif 'IdxV' in op or 'ndxV' in op:
            item = [{'date': q['time'], 'h0': '1'}]
        elif op in ('getMidLandFcst', 'getMidTa') and q['tmFc'].endswith('0600'):
            item = []
        return json.dumps({'response': {'header': {'resultCode': '00'}, 'body': {'items': {'item': item}}}}).encode()

    st = {'v': 1, 'day': '', 'calls': {}, 'grids': {}, 'nat': {}}
    out, peak = {}, 0
    t = day - timedelta(days=1) + timedelta(minutes=23)
    while t < day + timedelta(days=1):
        clock[0] = t
        a = api.Api('k', {}, '', tps=1e9, opener=server)
        m = make.Maker(a, st, t)
        m.sidos = {r['id'][:2] for r in regions}
        m.run_national()
        m.run_grids(m.grid_jobs(grids))
        if t >= day:
            peak = max(peak, sum(a.run.values()))
            for k, v in a.run.items():
                out[k] = out.get(k, 0) + v
        t += timedelta(minutes=30)
    return out, peak


if __name__ == '__main__':
    d = datetime.fromisoformat(sys.argv[1] if len(sys.argv) > 1 else '2026-12-24')
    got, peak = run(d)
    for k, v in sorted(got.items(), key=lambda x: -x[1]):
        print(f'{k:28} {v:6} / {api.LIMITS[k]:6}  {v / api.LIMITS[k]:.0%}')
    print('한 번에 가장 많이', peak)
