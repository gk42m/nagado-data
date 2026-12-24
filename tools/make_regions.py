#!/usr/bin/env python3
"""기상청 단기예보 활용가이드 묶음(격자_위경도 엑셀) → regions.json(자료 만들기) + 앱 assets/regions.tsv.gz(찾기 · 가장 가까운 곳).

  1. https://www.data.go.kr/data/15084084/openapi.do 「참고문서」 zip 을 받는다(12-24 받은 것: …격자_위경도(2610).xlsx, 시군구 256 · 읍면동 3,565).
  2. python3 -I tools/make_regions.py <zip> [<앱 저장소>/assets/regions.tsv.gz]
표준 라이브러리만 쓴다(openpyxl 없음).
"""
import gzip
import io
import json
import os
import re
import sys
import zipfile
from xml.etree import ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'


def read_rows(path):
    z = zipfile.ZipFile(path)
    name = next(i for i in z.infolist() if i.filename.endswith('.xlsx'))
    x = zipfile.ZipFile(io.BytesIO(z.read(name)))
    shared = [''.join(t.text or '' for t in si.iter(NS + 't')) for si in ET.fromstring(x.read('xl/sharedStrings.xml'))]
    for r in ET.fromstring(x.read('xl/worksheets/sheet1.xml')).iter(NS + 'row'):
        out = {}
        for c in r.iter(NS + 'c'):
            v = c.find(NS + 'v')
            if v is not None:
                out[re.match('[A-Z]+', c.get('r')).group()] = shared[int(v.text)] if c.get('t') == 's' else v.text
        yield out


def pretty(sgg):
    """「수원시장안구」 → 「수원시 장안구」, 「세종특별자치시」 → 「세종시」."""
    if sgg == '세종특별자치시':
        return '세종시'
    return re.sub(r'^(.+시)(.+구)$', r'\1 \2', sgg)


def main():
    rows = [r for r in list(read_rows(sys.argv[1]))[1:] if r.get('D')]
    regions, dongs = [], []
    for r in rows:
        rid, lat, lon = r['B'][:5], round(float(r['O']), 4), round(float(r['N']), 4)
        if not (32.5 < lat < 39 and 124 < lon < 132.5):
            raise SystemExit(f'좌표가 이상함: {r["B"]}')
        if r.get('E'):
            dongs.append((rid, r['E'].strip(), lat, lon))
        else:
            regions.append({'id': rid, 'sido': r['C'], 'name': pretty(r['D']), 'lat': lat, 'lon': lon,
                            'nx': int(r['F']), 'ny': int(r['G'])})
    regions.sort(key=lambda r: r['id'])
    ids = {r['id'] for r in regions}
    assert len(ids) == len(regions), '시군구 번호가 겹침'
    assert all(d[0] in ids for d in dongs), '시군구가 없는 읍면동'
    with open(os.path.join(ROOT, 'regions.json'), 'w', encoding='utf-8') as f:
        f.write('[\n' + ',\n'.join(json.dumps(r, ensure_ascii=False) for r in regions) + '\n]\n')
    print(f'시군구 {len(regions)} · 읍면동 {len(dongs)} · 격자 {len({(r["nx"], r["ny"]) for r in regions})}')
    if len(sys.argv) > 2:
        lines = ['# 기상청 단기예보 격자 · 위경도 표(공공누리 제1유형) — R 번호 시도 시군구 위도 경도 / D 시군구번호 읍면동 위도 경도']
        lines += ['\t'.join(['R', r['id'], r['sido'], r['name'], str(r['lat']), str(r['lon'])]) for r in regions]
        lines += ['\t'.join(['D', d[0], d[1], str(d[2]), str(d[3])]) for d in sorted(dongs)]
        with open(sys.argv[2], 'wb') as raw, gzip.GzipFile(fileobj=raw, mode='wb', compresslevel=9, mtime=0) as f:
            f.write(('\n'.join(lines) + '\n').encode('utf-8'))
        print(f'{sys.argv[2]} {os.path.getsize(sys.argv[2]) // 1024}KB')


if __name__ == '__main__':
    main()
