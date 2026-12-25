"""python3 -m unittest discover -s tests — 네트워크 없음. 글은 12-10~12-24 실측 모양."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import make  # noqa: E402
from nagado_data import api, build, parse as P, plan  # noqa: E402

REGIONS = json.load(open(os.path.join(ROOT, 'regions.json'), encoding='utf-8'))
BY = {(P.SIDO[r['sido']], r['name']): r for r in REGIONS}


def R(sido, name):
    return BY[(sido, name)]


T6 = ('o 강풍주의보 : 울릉도.독도\r\no 풍랑주의보 : 동해전해상, 서해남부북쪽안쪽먼바다\r\n'
      'o 대설주의보 : 강원도(고성산지, 홍천산지, 인제산지)\r\no 한파경보 : 서울, 경기도(가평, 양평)\r\n'
      'o 호우주의보 : 전남광주통합시(목포, 신안(흑산면 제외), 광양)')
T7 = ('(1) 풍랑 예비특보\r\no 12월 10일 밤(18시~24시) : 서해남부남쪽바깥먼바다\r\n(2) 강풍 예비특보\r\n'
      'o 12월 11일 새벽(00시~06시) : 강원도(태백, 강릉산지)')


def warn(r):
    w = P.warn_for({'t6': T6, 't7': T7, 'tmFc': '202612101810'}, r)
    return [(x['n'], x['m']) for x in w['on']], [(x['k'], x['m']) for x in w['pre']], w['at']


class Warn(unittest.TestCase):
    def test_regions(self):
        self.assertEqual(warn(R('서울', '중구')), ([('한파경보', True)], [], '2026-12-10T18:10'))
        self.assertEqual(warn(R('강원', '인제군'))[0], [('대설주의보', True)])
        self.assertEqual(warn(R('강원', '춘천시'))[:2], ([('대설주의보', False)], [('강풍', False)]))
        self.assertEqual(warn(R('전남광주', '목포시'))[0], [('호우주의보', True)])
        self.assertEqual(warn(R('전남광주', '신안군'))[0], [('호우주의보', True)])
        self.assertEqual(warn(R('전남광주', '서구'))[0], [('호우주의보', False)])
        self.assertEqual(warn(R('경기', '가평군'))[0], [('한파경보', True)])
        self.assertEqual(warn(R('경기', '수원시 팔달구'))[0], [('한파경보', False)])

    def test_islands(self):
        """섬 구역 특보를 시도 전체 특보로 읽지 않는다."""
        self.assertEqual(warn(R('경북', '울릉군'))[0], [('강풍주의보', True)])
        self.assertEqual(warn(R('경북', '안동시'))[0], [('강풍주의보', False)])
        t = '서해5도(백령도.대청도), 충청남도(보령도서), 전북자치도(군산어청도), 제주도(추자도), 전남광주통합시(흑산도.홍도)'
        for r in (R('인천', '남동구'), R('충남', '보령시'), R('전북', '군산시'), R('제주', '제주시'), R('전남광주', '여수시')):
            self.assertFalse(P.match_regions(t, r)[1], r['name'])
        self.assertTrue(P.match_regions(t, R('인천', '옹진군'))[1])
        self.assertTrue(P.match_regions('서해5도(백령도.대청도), 인천', R('인천', '남동구'))[1])

    def test_zones(self):
        self.assertTrue(P.match_regions('서울(서울동남권), 인천', R('서울', '강남구'))[1])
        self.assertFalse(P.match_regions('서울(서울동남권)', R('서울', '마포구'))[1])
        self.assertTrue(P.match_regions('제주도(제주도남부)', R('제주', '서귀포시'))[1])
        self.assertFalse(P.match_regions('제주도(제주도산지)', R('제주', '제주시'))[1])
        self.assertTrue(P.match_regions('부산(부산동부)', R('부산', '해운대구'))[1])
        self.assertIsNone(P.match_regions('서울, 경기도', R('대구', '중구')))


class Air(unittest.TestCase):
    def test_near(self):
        sts = P.stations([{'stationName': '중구', 'addr': '서울 중구 덕수궁길 15', 'dmX': '37.564', 'dmY': '126.975'},
                          {'stationName': '중구', 'addr': '대구광역시 중구', 'dmX': '35.87', 'dmY': '128.6'},
                          {'stationName': '서석동', 'addr': '전남광주통합특별시 동구', 'dmX': '35.149', 'dmY': '126.92'}])
        live = P.air_rows([{'stationName': '중구', 'sidoName': '서울', 'dataTime': '2026-12-24 24:00', 'pm10Value': '1046', 'pm25Value': '-', 'pm10Grade': '4', 'pm25Grade': ''},
                           {'stationName': '중구', 'sidoName': '대구', 'dataTime': '2026-12-24 21:00', 'pm10Value': '5', 'pm25Value': '3', 'pm10Grade': '1', 'pm25Grade': '1'},
                           {'stationName': '서석동', 'sidoName': '전남광주', 'dataTime': '2026-12-24 21:00', 'pm10Value': '-', 'pm25Value': '-'}])
        a = P.air_near(R('서울', '중구'), sts, live)
        self.assertEqual([(x['n'], x['at'], x['p10'], x['p25']) for x in a], [('중구', '2026-12-25T00:00', 1046, None)])
        self.assertEqual(P.air_near(R('대구', '중구'), sts, live)[0]['p10'], 5)
        self.assertEqual(P.air_near(R('전남광주', '동구'), sts, live), [])  # 점검 중

    def test_forecast(self):
        rows = [{'dataTime': '2026-12-11 05시 발표', 'informCode': 'PM25', 'informData': '2026-12-12', 'informGrade': '서울 : 나쁨,경기북부 : 보통'},
                {'dataTime': '2026-12-11 23시 발표', 'informCode': 'PM25', 'informData': '2026-12-12', 'informGrade': '서울 : 보통,경기북부 : 보통'},
                {'dataTime': '2026-12-11 23시 발표', 'informCode': 'PM10', 'informData': '2026-12-12', 'informGrade': '서울 : 좋음,경기북부 : 보통'}]
        self.assertEqual(P.dust_days(P.dust_forecast(rows), R('서울', '중구')),
                         [{'d': '2026-12-12', 'z': '서울', 'p10': 1, 'p25': 2, 'iss': '2026-12-11 23시 발표'}])

    def test_zone(self):
        for (s, n), z in {('경기', '고양시 일산동구'): '경기북부', ('경기', '성남시 분당구'): '경기남부', ('강원', '강릉시'): '영동',
                          ('강원', '춘천시'): '영서', ('전남광주', '서구'): '광주', ('전남광주', '목포시'): '전남', ('경남', '고성군'): '경남'}.items():
            self.assertEqual(P.forecast_zone(R(s, n)), z)
        zones = {P.forecast_zone(r) for r in REGIONS}
        self.assertEqual(len(zones), 19)

    def test_alarm(self):
        now = datetime(2026, 11, 28, 5)
        rows = [{'districtName': '충북', 'moveName': '북부권역', 'issueGbn': '주의보', 'itemCode': 'PM25', 'issueDate': '2026-11-28', 'issueTime': '02:00', 'clearDate': '', 'issueVal': '75'},
                {'districtName': '충북', 'moveName': '남부권역', 'issueGbn': '주의보', 'itemCode': 'PM25', 'issueDate': '2026-11-28', 'issueTime': '01:00', 'clearDate': '2026-11-28', 'issueVal': '80'}]
        a = P.alarms_for(P.alarms_on(rows, now), R('충북', '충주시'))
        self.assertEqual([(x['z'], x['v']) for x in a], [('북부권역', 75)])
        self.assertEqual(P.alarms_for(P.alarms_on(rows, now), R('서울', '중구')), [])


class Etc(unittest.TestCase):
    def test_items(self):
        self.assertEqual(api.parse_items('{"response":{"header":{"resultCode":"00"},"body":{"items":{"item":[{"category":"T1H","nx":60}]}}}}'), [{'category': 'T1H', 'nx': '60'}])
        self.assertEqual(api.parse_items('{"response":{"body":{"items":[{"a":null}]},"header":{"resultCode":"00"}}}'), [{'a': ''}])
        self.assertEqual(api.parse_items('{"response":{"header":{"resultCode":"03","resultMsg":"NO_DATA"}}}'), [])
        with self.assertRaises(api.ApiError):
            api.parse_items('<OpenAPI_ServiceResponse><cmmMsgHeader><returnAuthMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR</returnAuthMsg></cmmMsgHeader></OpenAPI_ServiceResponse>')

    def test_plan(self):
        d = datetime
        self.assertEqual(plan.due_ncst(d(2026, 12, 24, 9, 23), '2026-12-24T08:00'), d(2026, 12, 24, 9))
        self.assertIsNone(plan.due_ncst(d(2026, 12, 24, 9, 53), '2026-12-24T09:00'))
        self.assertIsNone(plan.due_ncst(d(2026, 12, 24, 2, 23), '2026-12-24T00:00'))  # 밤엔 덜
        self.assertEqual(plan.due_ultra(d(2026, 12, 24, 9, 23), '2026-12-24T06:30'), d(2026, 12, 24, 8, 30))
        self.assertIsNone(plan.due_ultra(d(2026, 12, 24, 9, 53), '2026-12-24T08:30'))  # 같은 시간에 두 번 묻지 않는다
        self.assertEqual(plan.due_vilage(d(2026, 12, 24, 1, 0), '2026-12-23T20:00'), d(2026, 12, 23, 23))
        self.assertEqual(plan.vilage_base(d(2026, 12, 24, 2, 5)), d(2026, 12, 23, 23))
        self.assertEqual(plan.mid_issues(d(2026, 12, 12, 13))[0], d(2026, 12, 12, 6))
        self.assertEqual(plan.pollen_kinds(d(2026, 12, 12)), [])

    def test_day_budget(self):
        """하루 48번(매시 23 · 53분) 돌 때 격자 224곳의 호출 수가 한도의 85% 안."""
        have, n = {'ncst': None, 'ultra': None, 'vilage': None}, 0
        for m in range(-24 * 60, 24 * 60, 30):  # 하루는 예열
            now = datetime(2026, 12, 24, 0, 23) + timedelta(minutes=m)
            for k, f in (('ncst', plan.due_ncst), ('ultra', plan.due_ultra), ('vilage', plan.due_vilage)):
                b = f(now, have[k])
                if b:
                    have[k] = b.isoformat(timespec='minutes')
                    n += m >= 0
        self.assertEqual(n, 20 + 8 + 8)
        self.assertLess(n * len({(r['nx'], r['ny']) for r in REGIONS}), 8500)

    def test_hours(self):
        f = lambda d, t, c, v: {'fcstDate': d, 'fcstTime': t, 'category': c, 'fcstValue': v}
        h = P.forecast([f('20261224', '0900', 'TMP', '3'), f('20261224', '0900', 'POP', '30'), f('20261224', '1000', 'TMP', '-999'), f('20261224', '1200', 'TMP', '5')])
        m = P.merge_hours({'2026122323': {'t': 1}, '2026122408': {'t': 2}, '2026122409': {'t': 9, 's': 1}}, h, '2026122400')
        self.assertEqual(m['2026122409'], {'t': 3, 's': 1, 'p': 30})
        p = P.pack_hours(m)
        self.assertEqual((p['from'], p['i'], p['t']), ('2026-12-24T08:00', [0, 1, 4], [2, 3, 5]))

    def test_mid(self):
        land = {'rnSt5Am': '10', 'rnSt5Pm': '60', 'wf5Am': '흐림', 'wf5Pm': '흐리고 비/눈', 'rnSt8': '30', 'wf8': '흐림'}
        d = P.mid_days({'2026-12-11T18:00': {'land': {'11B00000': land}, 'ta': {'11B10101': {'taMin5': '2', 'taMax5': '8'}}}}, R('서울', '중구'))
        self.assertEqual((d[0]['d'], d[0]['pp'], d[0]['hi'], d[1]['d'], d[1]['pa']), ('2026-12-16', 60, 8, '2026-12-19', 30))
        self.assertEqual(P.mid_ids(R('강원', '강릉시'))[1], '11D20000')
        self.assertEqual(P.mid_ids(R('충북', '영동군'))[1], '11C10000')  # 가까운 도시는 대전이지만 충북 권역
        self.assertEqual(P.mid_ids(R('제주', '서귀포시'))[0], '11G00401')

    def test_quakes(self):
        now = datetime(2026, 12, 11, 12)
        rows = [{'lat': '35.76', 'lon': '129.19', 'loc': '경북 경주시', 'mt': '3.0', 'inT': '최대진도 Ⅲ(경북),Ⅱ(울산)', 'tmEqk': '20261211031000', 'tmSeq': '1441'},
                {'lat': '35.76', 'lon': '129.19', 'loc': '경북 경주시', 'mt': '3.1', 'inT': '최대진도 Ⅳ(경북)', 'tmEqk': '20261211031000', 'tmSeq': '1442'},
                {'lat': '33.5', 'lon': '125.9', 'loc': '먼 옛날', 'mt': '2.1', 'inT': '', 'tmEqk': '20261208205826', 'tmSeq': '1'}]
        q = P.quakes(rows, now)
        self.assertEqual([(x['m'], x['i']) for x in q], [(3.1, 4)])

    def test_uv(self):
        s = P.series({'code': 'A07_2', 'date': '2026121206', 'h0': '0', 'h3': '2', 'h66': ''})
        self.assertEqual(s, {'at': '2026-12-12T06:00', 'v': [[0, 0], [3, 2]]})
        self.assertEqual(P.area_no(R('강원', '춘천시')), '5100000000')


class Run(unittest.TestCase):
    """가짜 서버로 한 바퀴 — 일부 실패해도 나머지와 지난 값이 나가고, 키는 어디에도 남지 않는다."""

    def fake(self, broken=()):
        def get(url):
            if any(b in url for b in broken):
                raise TimeoutError(url)  # 주소(키 포함)가 든 오류라도 밖으로 새지 않아야 한다
            item = []
            if 'getVilageFcst' in url:
                item = [{'category': c, 'fcstDate': '20261224', 'fcstTime': f'{h:02d}00', 'fcstValue': v} for h in range(24) for c, v in (('TMP', '5'), ('POP', '0'))]
            elif 'getUltraSrtNcst' in url:
                item = [{'category': 'T1H', 'obsrValue': '7.1'}]
            elif 'getPwnStatus' in url:
                item = [{'t6': T6, 't7': '', 'tmFc': '202612240600'}]
            return json.dumps({'response': {'header': {'resultCode': '00'}, 'body': {'items': {'item': item}}}}).encode()
        return get

    def run_once(self, st, now, broken=()):
        a = api.Api('SECRET/KEY+1==', st['calls'], '', tps=10000, opener=self.fake(broken))
        m = make.Maker(a, st, now)
        m.sidos = {'11'}
        m.run_national()
        m.run_grids(m.grid_jobs([(60, 127)]))
        return m

    def test_keeps_last(self):
        sleep, make_time = api.time.sleep, api.time
        make_time.sleep = lambda s: None
        try:
            st = {'v': 1, 'day': '', 'calls': {}, 'grids': {}, 'nat': {}}
            self.run_once(st, datetime(2026, 12, 24, 9, 23))
            m = self.run_once(st, datetime(2026, 12, 24, 10, 23), broken=('getUltraSrtNcst', 'getPwnStatus'))
        finally:
            make_time.sleep = sleep
        j = build.region_json(R('서울', '중구'), st, datetime(2026, 12, 24, 10, 23))
        self.assertEqual((j['now']['t'], j['now']['at'], j['got']['now']), (7.1, '2026-12-24T09:00', '2026-12-24T09:23'))
        self.assertEqual(j['got']['warn'], '2026-12-24T09:23')
        self.assertEqual(j['warn']['on'][0]['n'], '한파경보')
        self.assertIn('ncst 실패', m.log)
        self.assertNotIn('SECRET', json.dumps([st, m.errors, m.log]))

    def test_reachable(self):
        a = api.Api('K', {}, '', tps=10000, opener=self.fake())
        real = make.KeepAlive
        try:
            def broken(_):
                def f(url):
                    raise TimeoutError(url)
                return f
            make.KeepAlive = broken
            self.assertFalse(make.reachable(a))
            make.KeepAlive = lambda _: self.fake()
            self.assertTrue(make.reachable(a))
        finally:
            make.KeepAlive = real
        self.assertEqual(a.calls['WthrWrnInfoService'], 3)

    def test_forecast_first(self):
        """하루 몫이 빠듯하면 실황이 먼저 빠지고 남은 예보 몫은 남는다."""
        now = datetime(2026, 12, 24, 14, 23)
        grids = [(i, 100) for i in range(224)]
        for used, want in ((5000, True), (8000, False)):
            st = {'v': 1, 'day': '', 'calls': {'VilageFcstInfoService_2.0': used}, 'grids': {}, 'nat': {}}
            m = make.Maker(api.Api('K', st['calls'], '', opener=self.fake()), st, now)
            kinds = {j[0] for j in m.grid_jobs(grids)}
            self.assertEqual('ncst' in kinds, want)
            self.assertIn('vilage', kinds)

    def test_leak_check(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'a.json'), 'w') as f:
                f.write('{"x":"SECRET%2FKEY%2B1%3D%3D"}')
            self.assertTrue(make.key_leaked(d, [], 'SECRET/KEY+1=='))
            self.assertFalse(make.key_leaked(d, [], 'OTHER'))


class PastTest(unittest.TestCase):
    def test_keeps_a_day_and_marks_gaps(self):
        p = None
        for h in range(40):
            if h == 30:
                continue
            at = (datetime(2026, 12, 24) + timedelta(hours=h)).isoformat(timespec='minutes')
            p = P.keep_past(p, at, float(h))
        k = P.pack_past(p)
        self.assertEqual(k['from'], '2026-12-24T12:00')  # 마지막(39시간째)에서 27시간 앞
        self.assertEqual((k['t'][0], k['t'][18], k['t'][-1], len(k['t'])), (12.0, None, 39.0, 28))
        self.assertIsNone(P.pack_past({}))

    def test_ozone_only_when_there(self):
        r = {'stationName': '관악구', 'sidoName': '서울', 'dataTime': '2026-12-25 23:00', 'pm10Value': '38', 'pm25Value': '18', 'pm10Grade': '2', 'pm25Grade': '2', 'o3Value': '0.035', 'o3Grade': '2'}
        sts = [['관악구', '서울', 37.48, 126.95]]
        reg = {'lat': 37.5, 'lon': 126.95}
        a = P.air_near(reg, sts, P.air_rows([r]))[0]
        self.assertEqual((a['o3'], a['go3'], a['p25']), (0.035, 2, 18))
        self.assertNotIn('o3', P.air_near(reg, sts, P.air_rows([{**r, 'o3Value': '-'}]))[0])
        self.assertNotIn('o3', P.air_near(reg, sts, {'관악구|서울': ['2026-12-25T23:00', 38, 18, 2, 2]})[0])

    def test_uv_top_survives_the_evening(self):
        morning = P.uv_top(None, {'at': '2026-12-25T06:00', 'v': [[0, 0], [6, 2], [24, 5]]}, datetime(2026, 12, 25, 6, 20))
        evening = P.uv_top(morning, {'at': '2026-12-25T18:00', 'v': [[0, 0], [18, 3]]}, datetime(2026, 12, 25, 18, 20))
        self.assertEqual((morning['top'], evening['top']), (['2026-12-25', 2], ['2026-12-25', 2]))
        self.assertEqual(P.uv_top(evening, {'at': '2026-12-26T06:00', 'v': [[6, 3]]}, datetime(2026, 12, 26, 6, 20))['top'], ['2026-12-26', 3])


if __name__ == '__main__':
    unittest.main()
