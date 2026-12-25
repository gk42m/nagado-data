#!/usr/bin/env python3
"""전국 자료를 받아 시군구마다 작은 JSON 으로 — 표준 라이브러리만.

  DATA_GO_KR_KEY=… python3 make.py --state state.json.gz --out site
  옵션: --only 11110,51110 (몇 지역만, 실측용) · --offline (받지 않고 상태로 다시 쓰기) · --light (시군구 격자는 묻지 않기) · --all (때와 상관없이 격자 셋 다)

상태(state.json.gz)에 지난 값과 받은 시각이 남는다. 일부가 실패하면 그 자료만 지난 값으로 두고 나머지는 나간다.
키는 환경 변수로만 받고, 글 · 상태 · 결과 어디에도 쓰지 않는다(끝에 결과 파일에 키가 없는지 스스로 검사하고, 있으면 지우고 실패한다).
"""
import argparse
import gzip
import json
import os
import shutil
import sys
import time
import urllib.parse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from nagado_data import build, parse as P, plan
from nagado_data.api import Api, ApiError, KeepAlive

HERE = os.path.dirname(os.path.abspath(__file__))
V = '/1360000/VilageFcstInfoService_2.0/'
KMA = {'pageNo': '1', 'dataType': 'JSON'}
AIR = {'pageNo': '1', 'returnType': 'json'}


def kst_now():
    return datetime.now(timezone(timedelta(hours=9))).replace(tzinfo=None)


def iso(t):
    return t.isoformat(timespec='minutes')


def load_state(path):
    empty = {'v': 1, 'day': '', 'calls': {}, 'grids': {}, 'nat': {}}
    try:
        with gzip.open(path, 'rt', encoding='utf-8') as f:
            s = json.load(f)
        return s if s.get('v') == 1 else empty
    except FileNotFoundError:
        return empty
    except (OSError, ValueError, EOFError):
        print('상태 파일을 못 읽어 새로 시작', file=sys.stderr)
        return empty


def save_state(path, st):
    tmp = path + '.tmp'
    with open(tmp, 'wb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', compresslevel=6, mtime=0) as f:
        f.write(build.dumps(st).encode('utf-8'))
    os.replace(tmp, path)


class Maker:
    def __init__(self, api, st, now):
        self.api, self.st, self.now = api, st, now
        self.log = Counter()
        self.errors = {}

    def _fail(self, what, e):
        self.log[what + ' 실패'] += 1
        self.errors.setdefault(what, str(e))

    # ---- 시군구 격자(기상청 단기예보) ----
    def grid_jobs(self, grids, force=False):
        out = []
        for g in grids:
            s = self.st['grids'].setdefault(f'{g[0]},{g[1]}', {})
            for kind, due, base in (('vilage', plan.due_vilage, plan.vilage_base), ('ultra', plan.due_ultra, plan.ultra_base),
                                    ('ncst', plan.due_ncst, plan.ncst_base)):
                b = base(self.now) if force else due(self.now, s.get(kind))
                if b:
                    out.append((kind, g, b))
        # 예보가 먼저 — 하루 몫이 모자라면 실황이 빠지게. 끊겨서 다시 묻는 몫(1할)까지 남은 예보용으로 떼어 둔다.
        ncst = sum(j[0] == 'ncst' for j in out)
        if ncst and not force:
            keep = (len(out) - ncst + plan.forecasts_ahead(self.now) * len(grids)) * 1.1
            if self.api.left('VilageFcstInfoService_2.0') < keep + ncst:
                out = [j for j in out if j[0] != 'ncst']
                self.log['ncst 건너뜀'] += ncst
        return sorted(out, key=lambda j: ('vilage', 'ultra', 'ncst').index(j[0]))

    def _ask_grid(self, job):
        kind, g, base = job
        op, rows, step = {'vilage': ('getVilageFcst', 1500, 3), 'ultra': ('getUltraSrtFcst', 100, 1), 'ncst': ('getUltraSrtNcst', 20, 1)}[kind]
        for b in (base, base - timedelta(hours=step)):  # 발표 전(NO_DATA)이면 한 발표 앞으로
            if kind != 'ncst' and (self.st['grids'][f'{g[0]},{g[1]}'].get(kind) or '') >= iso(b):
                return None  # 앞 발표는 이미 있다
            r = self.api.items(V + op, {**KMA, 'numOfRows': str(rows), 'base_date': plan.ymd(b), 'base_time': b.strftime('%H%M'), 'nx': g[0], 'ny': g[1]})
            if r:
                return b, r
        return None

    def run_grids(self, jobs):
        def one(job):
            try:
                return job, self._ask_grid(job), None
            except ApiError as e:
                return job, None, e

        keep = self.now.strftime('%Y%m%d') + '00'
        with ThreadPoolExecutor(max_workers=12) as ex:
            for (kind, g, _), res, err in ex.map(one, jobs):
                s = self.st['grids'][f'{g[0]},{g[1]}']
                if err or not res:
                    self._fail(kind, err or '아직 발표 전')
                    continue
                b, rows = res
                if kind == 'ncst':
                    n = P.ncst(rows)
                    if not n:
                        self._fail(kind, '기온 없음')
                        continue
                    if (s.get('ncst') or '') <= iso(b):
                        if s.get('ncst') and s.get('now'):
                            s['past'] = P.keep_past(s.get('past'), s['ncst'], s['now']['t'])  # past 를 두기 전의 상태에서 이어질 때
                        s['now'], s['ncst'], s['ncst_got'] = n, iso(b), iso(self.now)
                        s['past'] = P.keep_past(s.get('past'), iso(b), n['t'])
                else:
                    h = P.forecast(rows)
                    if not h:
                        self._fail(kind, '빈 예보')
                        continue
                    s['hours'] = P.merge_hours(s.get('hours', {}), h, keep)
                    s[kind], s[kind + '_got'] = iso(b), iso(self.now)
                self.log[kind] += 1

    # ---- 전국 한 번에 ----
    def nat(self, name, minutes, ask):
        """name 자료가 minutes 보다 오래됐으면 새로. ask() 가 None 이면 바뀐 것 없음."""
        cur = self.st['nat'].get(name)
        if cur and not plan.older(self.now, cur.get('got'), minutes):
            return
        try:
            v = ask()
            if v is None:
                return
            self.st['nat'][name] = {'got': iso(self.now), 'v': v}
            self.log[name] += 1
        except ApiError as e:
            self._fail(name, e)

    def run_national(self):
        a, now = self.api, self.now
        air = '/B552584/ArpltnInforInqireSvc/'

        def need(rows, what):
            if not rows:
                raise ApiError(what + ' 빈 응답')
            return rows

        self.nat('warn', 20, lambda: need(a.items('/1360000/WthrWrnInfoService/getPwnStatus', {**KMA, 'numOfRows': '10'}), '특보')[0])
        self.nat('eqk', 20, lambda: P.quakes(a.items('/1360000/EqkInfoService/getEqkMsg', {
            **KMA, 'numOfRows': '50', 'fromTmFc': plan.ymd(now - timedelta(days=3)), 'toTmFc': plan.ymd(now)}), now))
        self.nat('stations', 7 * 24 * 60, lambda: need(P.stations(a.items('/B552584/MsrstnInfoInqireSvc/getMsrstnList', {**AIR, 'numOfRows': '1000'})), '측정소'))  # 가끔 20초 넘게 안 온다(12-24 세 번 중 두 번) — 실패하면 지난 표를 쓴다
        self.nat('air', 25, lambda: need(P.air_rows(a.items(air + 'getCtprvnRltmMesureDnsty', {**AIR, 'sidoName': '전국', 'numOfRows': '2000', 'ver': '1.0'})), '실시간'))
        self.nat('alarm', 25, lambda: a.items('/B552584/UlfptcaAlarmInqireSvc/getUlfptcaAlarmInfo', {**AIR, 'year': str(now.year), 'numOfRows': '100'}))

        def dust():
            for back in (0, 1):
                r = a.items(air + 'getMinuDustFrcstDspth', {**AIR, 'searchDate': (now - timedelta(days=back)).strftime('%Y-%m-%d'), 'numOfRows': '100'})
                if r:
                    return {d: v for d, v in P.dust_forecast(r).items() if d >= now.strftime('%Y-%m-%d')}
            raise ApiError('빈 응답')
        self.nat('dust', 115, dust)
        self.run_index()
        self.run_mid()

    def run_index(self):
        """자외선(시도 16곳, 3시간마다 · 낮에만) · 꽃가루(철에만, 하루 두 번)."""
        now, nat = self.now, self.st['nat']
        ids = sorted({r + '0' * 8 for r in self.sidos})

        def many(path, time_, keep):
            out, err = {}, None
            for no in ids:
                try:
                    r = self.api.items(path, {**KMA, 'numOfRows': '10', 'areaNo': no, 'time': time_.strftime('%Y%m%d%H')})
                    if r and keep(r[0]):
                        out[no] = keep(r[0])
                except ApiError as e:
                    err = e
                    if len(out) == 0 and no == ids[1]:
                        break  # 앞 둘이 다 안 되면 오늘은 안 되는 것
            if not out:
                raise err or ApiError('빈 응답')
            return out

        cur = nat.get('uv')
        b = plan.uv_base(now)
        if 5 <= now.hour <= 18 or not cur:
            have = min((v['at'] for v in cur['v'].values()), default='') if cur else ''
            if have < iso(b):
                def uv():
                    old = cur['v'] if cur else {}
                    new = many('/1360000/LivingWthrIdxServiceV5/getUVIdxV5', b, P.series)
                    return {**old, **{no: P.uv_top(old.get(no), v, now) for no, v in new.items()}}
                self.nat('uv', 50, uv)
        kinds = plan.pollen_kinds(now)
        if not kinds:
            nat.pop('pollen', None)
            return

        def pollen():
            base = now.replace(hour=18 if now.hour >= 18 else 6, minute=0) - (timedelta(hours=12) if now.hour < 6 else timedelta())
            out = {}
            for op, name in kinds:
                out[name] = many('/1360000/HealthWthrIdxServiceV3/' + op, base,
                                 lambda r: {'t': P.num(r.get('today')), 'm': P.num(r.get('tomorrow')), 's': P.series(r)})
            return out
        self.nat('pollen', 11 * 60, pollen)

    def run_mid(self):
        """중기예보 06 · 18시 — 아직 없는 발표만. 첫 권역이 NO_DATA 면 그 발표는 그만 묻는다(12-11 · 12-12 실측: 06시는 늘 없었다)."""
        cur = self.st['nat'].get('mid') or {'got': None, 'v': {}}
        issues = dict(cur['v'])
        base = '/1360000/MidFcstInfoService/'
        for t in plan.mid_issues(self.now)[:3]:
            k = iso(t)
            if k in issues or (issues and self.now - t > timedelta(hours=7)):
                continue
            q = {**KMA, 'numOfRows': '10', 'tmFc': t.strftime('%Y%m%d%H%M')}
            try:
                land = {}
                for reg in P.LANDS:
                    r = self.api.items(base + 'getMidLandFcst', {**q, 'regId': reg})
                    if not r:
                        break
                    land[reg] = r[0]
                if len(land) < len(P.LANDS):
                    self._fail('mid', f'{k} 아직 없음')
                    continue
                ta = {}
                for c in P.CITIES:
                    r = self.api.items(base + 'getMidTa', {**q, 'regId': c[3]})
                    if r:
                        ta[c[3]] = r[0]
                issues[k] = {'land': land, 'ta': ta}
                cur['got'] = iso(self.now)
                self.log['mid'] += 1
                if len(issues) >= 2:
                    break
            except ApiError as e:
                self._fail('mid', e)
                break
        if issues:
            self.st['nat']['mid'] = {'got': cur['got'], 'v': {k: issues[k] for k in sorted(issues)[-2:]}}


def key_leaked(folder, extra, key):
    """결과 파일 · 상태에 키(원래 글 · 주소 부호화 글)가 들어갔나."""
    if not key:
        return False
    needles = {key.encode(), urllib.parse.quote(key, safe='').encode(), urllib.parse.quote_plus(key).encode()}
    files = [os.path.join(d, f) for d, _, fs in os.walk(folder) for f in fs] + [p for p in extra if os.path.exists(p)]
    for p in files:
        with open(p, 'rb') as f:
            b = f.read()
        if p.endswith('.gz'):
            b = gzip.decompress(b)
        if any(n in b for n in needles):
            return True
    return False


def reachable(api, tries=2):
    """이 컴퓨터에서 apis.data.go.kr 에 닿나 — GitHub 러너마다 다르다(12-25 00:52 은 전부 시간 초과, 00:57 은 34초에 다 받음)."""
    fetch = KeepAlive(8)
    for _ in range(tries):
        if api.touch(V.replace('VilageFcstInfoService_2.0', 'WthrWrnInfoService') + 'getPwnStatus', {**KMA, 'numOfRows': '1'}, fetch):
            return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--state', default=os.path.join(HERE, 'state.json.gz'))
    ap.add_argument('--out', default=os.path.join(HERE, 'site'))
    ap.add_argument('--only', default='')
    ap.add_argument('--offline', action='store_true')
    ap.add_argument('--light', action='store_true')
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--probe', action='store_true', help='먼저 닿는지 보고 안 닿으면 75 로 끝낸다(워크플로가 다른 러너로 다시)')
    a = ap.parse_args()
    key = urllib.parse.unquote(os.environ.get('DATA_GO_KR_KEY', '').strip())
    if not key and not a.offline:
        sys.exit('DATA_GO_KR_KEY 가 없음')
    regions = json.load(open(os.path.join(HERE, 'regions.json'), encoding='utf-8'))
    if a.only:
        want = set(a.only.split(','))
        regions = [r for r in regions if r['id'] in want]
    now, t0 = kst_now(), time.monotonic()
    st = load_state(a.state)
    if st['day'] != plan.ymd(now):
        st['day'], st['calls'] = plan.ymd(now), {}
    api = Api(key, st['calls'], st['day'])
    if a.probe and not a.offline and not reachable(api):
        print('이 컴퓨터에서는 apis.data.go.kr 에 닿지 않음', file=sys.stderr)
        sys.exit(75)
    m = Maker(api, st, now)
    m.sidos = {r['id'][:2] for r in regions}
    if not a.offline:
        m.run_national()
        if not a.light:
            m.run_grids(m.grid_jobs(sorted({(r['nx'], r['ny']) for r in regions}), force=a.all))
    fetch_s = round(time.monotonic() - t0, 1)
    stats = {'sec': fetch_s, 'calls': api.run, 'retries': api.retries, 'ok': {k: v for k, v in m.log.items() if '실패' not in k}, 'fail': {k: v for k, v in m.log.items() if '실패' in k}}
    if not any(g.get('hours') for g in st['grids'].values()):
        save_state(a.state, st)
        sys.exit(f'예보를 하나도 못 받음 — 내보내지 않는다: {m.errors}')
    if os.path.isdir(a.out):
        shutil.rmtree(a.out)
    total = build.write_site(a.out, regions, st, now, stats)
    save_state(a.state, st)
    shutil.copy(a.state, os.path.join(a.out, 'state.json.gz'))
    if key_leaked(a.out, [a.state], key):
        shutil.rmtree(a.out)
        os.remove(a.state)
        sys.exit('결과에 키가 들어 있어 지웠음')
    print(json.dumps({'now': iso(now), **stats, 'errors': m.errors, 'files': len(regions), 'KB': round(total / 1024, 1),
                      'state_KB': round(os.path.getsize(a.state) / 1024, 1), 'calls_today': st['calls']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
