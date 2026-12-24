"""apis.data.go.kr 요청 — 하루 한도 세기 · 속도 제한 · 한 번 더 · 한 서비스가 계속 실패하면 그만둔다.

키는 환경 변수 DATA_GO_KR_KEY 로만 받는다. 오류 글에 주소(키가 들어 있다)를 절대 넣지 않는다.
"""
import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.parse

# 하루 한도(12-24 data.go.kr 각 서비스 쪽 「신청 가능 트래픽 · 개발계정」). 이 비율까지만 쓴다 — 같은 키를 쓰는 다른 곳과 다시 돌리기 몫.
LIMITS = {
    'VilageFcstInfoService_2.0': 10000, 'WthrWrnInfoService': 10000, 'MidFcstInfoService': 10000, 'EqkInfoService': 10000,
    'LivingWthrIdxServiceV5': 10000, 'HealthWthrIdxServiceV3': 10000,
    'ArpltnInforInqireSvc': 500, 'MsrstnInfoInqireSvc': 500, 'UlfptcaAlarmInqireSvc': 500,
}
USE = 0.95


class ApiError(Exception):
    """받지 못함(글에 주소 · 키 없음)."""


class OverBudget(ApiError):
    pass


def service_of(path):
    return path.strip('/').split('/')[1]


def parse_items(body):
    """기상청 response.body.items.item[] · 에어코리아 response.body.items[]. 03 NO_DATA(발표 전)는 빈 목록."""
    t = body.lstrip()
    if t.startswith('<'):
        m = re.search(r'<(?:returnAuthMsg|resultMsg|errMsg)>([^<]*)<', t)
        raise ApiError(m.group(1)[:80] if m else 'XML 오류')
    try:
        j = json.loads(t)
    except ValueError:
        raise ApiError('알 수 없는 응답') from None
    r = j.get('response', j) if isinstance(j, dict) else {}
    head = r.get('header') or {}
    code = str(head.get('resultCode', '00'))
    if code == '03':
        return []
    if code not in ('00', '0'):
        raise ApiError(str(head.get('resultMsg', code))[:80])
    items = (r.get('body') or {}).get('items')
    if isinstance(items, dict):
        items = items.get('item')
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list):
        return []
    return [{k: '' if v is None else str(v).strip() for k, v in i.items()} for i in items if isinstance(i, dict)]


class KeepAlive:
    """연결을 실마다 하나씩 살려 두고 다시 쓴다 — 해외(GitHub 서버)에서 요청마다 새로 맺으면 자주 끊긴다(12-24 첫 실행: 224건에 76번 다시 물음)."""

    def __init__(self, timeout=20):
        self._timeout = timeout
        self._local = threading.local()

    def __call__(self, url):
        u = urllib.parse.urlsplit(url)
        c = getattr(self._local, 'c', None)
        if c is None:
            c = self._local.c = http.client.HTTPSConnection(u.hostname, timeout=self._timeout)
        try:
            c.request('GET', u.path + '?' + u.query, headers={'Connection': 'keep-alive', 'Accept': '*/*'})
            r = c.getresponse()
            body = r.read()
        except Exception:
            c.close()
            self._local.c = None
            raise
        if r.status != 200:
            raise urllib.error.HTTPError(u.path, r.status, r.reason, r.headers, None)
        return body


class Api:
    def __init__(self, key, calls, day, tps=20, timeout=20, opener=None):
        """calls = {서비스: 오늘 부른 수}(상태에 남는다), day = 한국 날짜."""
        self._key = key
        self.calls = calls
        self.day = day
        self.run = {}  # 이번 실행에서 부른 수
        self.fails = {}
        self.retries = 0  # 끊겨서 다시 물은 수
        self._gap = 1.0 / tps
        self._next = 0.0
        self._timeout = timeout
        self._lock = threading.Lock()
        self._open = opener or KeepAlive(timeout)

    def _admit(self, svc):
        with self._lock:
            if self.fails.get(svc, 0) >= 12:
                raise ApiError('계속 실패해서 이번엔 그만둠')
            if self.calls.get(svc, 0) >= LIMITS.get(svc, 1000) * USE:
                raise OverBudget('하루 몫을 다 씀')
            self.calls[svc] = self.calls.get(svc, 0) + 1
            self.run[svc] = self.run.get(svc, 0) + 1
            now = time.monotonic()
            at = max(now, self._next)
            self._next = at + self._gap
        if at > now:
            time.sleep(at - now)

    def left(self, svc):
        """오늘 더 불러도 되는 수."""
        return int(LIMITS.get(svc, 1000) * USE) - self.calls.get(svc, 0)

    def touch(self, path, q, fetch):
        """한 번 물어 답이 오기만 하면 참(내용은 안 본다)."""
        self._admit(service_of(path))
        try:
            fetch('https://apis.data.go.kr' + path + '?' + urllib.parse.urlencode({**q, 'serviceKey': self._key}))
            return True
        except urllib.error.HTTPError:
            return True
        except Exception:
            return False

    def items(self, path, q):
        svc = service_of(path)
        url = 'https://apis.data.go.kr' + path + '?' + urllib.parse.urlencode({**q, 'serviceKey': self._key})
        err = None
        for attempt in range(2):
            self._admit(svc)
            self.retries += attempt
            try:
                rows = parse_items(self._open(url).decode('utf-8'))
                self.fails[svc] = 0
                return rows
            except ApiError as e:
                err = str(e)
                if 'LIMITED' in err or 'REGISTERED' in err or 'DENIED' in err:
                    self.fails[svc] = 99  # 한도 · 키 문제 — 더 물어도 소용없다
                break
            except urllib.error.HTTPError as e:
                err = f'HTTP {e.code}'
                if e.code in (401, 403, 429):
                    self.fails[svc] = 99
                    break
            except Exception as e:  # 시간 초과 · 연결 끊김
                err = type(e).__name__
            time.sleep(1.0 + attempt)
        with self._lock:
            self.fails[svc] = self.fails.get(svc, 0) + 1
        raise ApiError(err.replace(self._key, '…') if self._key else err)
