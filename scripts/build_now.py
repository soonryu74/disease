#!/usr/bin/env python3
"""지자체 담당자용 휴대폰 현황판 자료 — portal/now/data.json

한 화면에 다섯 칸을 보여 준다.
  ① 발령 중인 주의보·경보      19_지자체_현황판/data/발령현황.json (사람이 확인해 적는 원장)
  ② 인플루엔자 의사환자분율     경기도 감염병관리지원단 대시보드가 내보내는 질병관리청 표본감시 값(전국·경기)
  ③ 바이러스 검출률·아형        WHO FluNet 한국 주간 자료(질병관리청 병원체 표본감시가 보고한 값)
  ④ 전수신고 감염병(시·도)      공공데이터포털 「질병관리청_전수신고 감염병 발생현황」 — 인증키가 있어야 한다
  ⑤ 이번 주 새 소식            portal/daily/data/items.json (상황판이 매일 모으는 것)

지키는 것
  · 공식 값과 공식 기준(유행기준 등)만 보여 준다. 여러 지표를 섞은 위험점수는 만들지 않는다.
  · 한 출처가 실패해도 화면을 비우지 않는다. 지난번 값을 그대로 두고 '오래된 값'이라고 표시한다.
  · 값마다 기준 주차와 출처를 함께 싣는다.
  · 개인정보는 다루지 않는다.
"""
import datetime as dt
import json
import os
import ssl
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'portal', 'now', 'data.json')
ALERTS = os.path.join(ROOT, '19_지자체_현황판', 'data', '발령현황.json')
ITEMS = os.path.join(ROOT, 'portal', 'daily', 'data', 'items.json')
KST = dt.timezone(dt.timedelta(hours=9))
UA = 'Mozilla/5.0 (compatible; disease-archive/1.0; +https://soonryu74.github.io/disease/)'

GG = 'https://www.gidcc.or.kr/public/dashboard/sentinel/influenza/data'
GG_PAGE = 'https://www.gidcc.or.kr/public/dashboard/sentinel/influenza'
FLUNET = 'https://xmart-api-public.who.int/FLUMART/VIW_FNT'
EID_API = 'https://apis.data.go.kr/1790387/EIDAPIService01'
EID_PAGE = 'https://www.data.go.kr/data/15139178/openapi.do'
FLU_THRESHOLD = 12.9          # 2026-2027 절기 유행주의보 발령 기준(외래환자 1,000명당) — 관리지침

SIDO = ['서울', '부산', '대구', '인천', '광주', '대전', '울산', '세종', '경기',
        '강원', '충북', '충남', '전북', '전남', '경북', '경남', '제주']


def get(url, tries=5):
    """국내 공공기관 서버는 해외 망에서 연결을 자주 끊는다. 물러서며 몇 번 더 시도한다.
    인증서 검증은 끄지 않는다."""
    ctx = ssl.create_default_context()
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'})
            with urllib.request.urlopen(req, timeout=60, context=ctx) as r:
                return r.read()
        except Exception as e:      # noqa: BLE001 — 어떤 실패든 다시 시도하고, 끝내 실패하면 알린다
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f'{url} — {last}')


def kdca_week(year, week):
    """질병관리청 표본감시 주차의 시작일(일요일)과 끝날(토요일).
    1주는 1월 1일이 들어 있는 일~토 주다. (2026년 47주 = 11.15.~11.21. — 보도자료와 대조함)"""
    jan1 = dt.date(year, 1, 1)
    start1 = jan1 - dt.timedelta(days=(jan1.weekday() + 1) % 7)
    s = start1 + dt.timedelta(days=7 * (week - 1))
    return s, s + dt.timedelta(days=6)


def season_of(today):
    y = today.year if today.month >= 9 else today.year - 1
    return f'{y}-{y + 1}'


def gg(mode, season):
    q = urllib.parse.urlencode({'mode': mode, 'seasonCode': season})
    return json.loads(get(f'{GG}?{q}'))


def week_rows(rows, key='iliAll'):
    out = []
    for r in rows or []:
        if r.get(key) is None:
            continue
        s, e = kdca_week(r['yyyy'], r['weekNo'])
        out.append({'y': r['yyyy'], 'w': r['weekNo'], 'v': r[key], 'from': s.isoformat(), 'to': e.isoformat()})
    return out


def build_ili(today):
    cur = season_of(today)
    y0 = int(cur[:4])
    nat = gg('national', cur)
    seasons = {cur: {'전국': week_rows(nat.get('nationalNat')), '경기': week_rows(nat.get('nationalGg'))}}
    past = {}
    for k in range(1, 5):
        sc = f'{y0 - k}-{y0 - k + 1}'
        try:
            past[sc] = week_rows(gg('national', sc).get('nationalNat'))
        except Exception as e:      # noqa: BLE001
            print('  지난 절기 실패', sc, e)
    age = gg('byAge', cur).get('byAge') or []
    age_keys = [('ili0', '0세'), ('ili16', '1~6세'), ('ili712', '7~12세'), ('ili1318', '13~18세'),
                ('ili1949', '19~49세'), ('ili5064', '50~64세'), ('ili65', '65세 이상')]
    gg_age = [{'y': r['yyyy'], 'w': r['weekNo'], **{lab: r.get(k) for k, lab in age_keys}} for r in age]
    return {
        'season': cur,
        'threshold': FLU_THRESHOLD,
        'threshold_note': '2026-2027 절기 유행주의보 발령 기준. 발령은 이 값 초과와 바이러스 검출률 5% 이상을 함께 본다.',
        'series': seasons[cur],
        'past_national': past,
        'age_gyeonggi': gg_age,
        'sido_available': ['전국', '경기'],
        'caution': ('2026-2027 절기부터 의원급 표본감시기관이 약 300곳에서 800곳으로 늘었다. '
                    '지난 절기와 수치를 그대로 비교하지 말고 흐름으로 볼 것.'),
        'source': {'name': '질병관리청 의원급 인플루엔자 표본감시 — 경기도 감염병관리지원단 대시보드 경유',
                   'url': GG_PAGE},
    }


def build_virus(today):
    y0 = int(season_of(today)[:4])
    q = {'$filter': f"COUNTRY_CODE eq 'KOR' and ISO_YEAR ge {y0 - 3}",
         '$select': 'ISO_YEAR,ISO_WEEK,SPEC_PROCESSED_NB,INF_A,INF_B,AH3,AH1N12009',
         '$orderby': 'ISO_YEAR,ISO_WEEK', '$top': '1000'}
    v = json.loads(get(FLUNET + '?' + urllib.parse.urlencode(q))).get('value', [])
    rows = []
    for r in v:
        spec = r.get('SPEC_PROCESSED_NB') or 0
        a, b = r.get('INF_A') or 0, r.get('INF_B') or 0
        rows.append({'y': r['ISO_YEAR'], 'w': r['ISO_WEEK'], 'spec': spec, 'a': a, 'b': b,
                     'h1': r.get('AH1N12009') or 0, 'h3': r.get('AH3') or 0,
                     'pos': round(100 * (a + b) / spec, 1) if spec else None})
    cur = [r for r in rows if (r['y'] == y0 and r['w'] >= 36) or (r['y'] == y0 + 1 and r['w'] <= 35)]
    tot = {k: sum(r[k] for r in cur) for k in ('a', 'b', 'h1', 'h3', 'spec')}
    return {
        'weeks': rows,
        'season_total': tot,
        'source': {'name': 'WHO FluNet — 대한민국 주간 보고(질병관리청 병원체 표본감시)',
                   'url': 'https://www.who.int/tools/flunet'},
        'note': 'FluNet 주차는 ISO 주(월~일)라 질병관리청 주차(일~토)와 하루 어긋난다. 같은 번호의 주로 맞대 본다.',
    }


def build_news(today):
    items = json.load(open(ITEMS, encoding='utf-8'))
    since = (today - dt.timedelta(days=7)).isoformat()
    fresh = [i for i in items if (i.get('first_seen') or '') >= since]
    fresh.sort(key=lambda i: i.get('date') or '', reverse=True)
    return {'count': len(fresh), 'since': since,
            'items': [{k: i.get(k) for k in ('source', 'title', 'link', 'date')} for i in fresh[:12]],
            'source': {'name': '감염병 상황판(WHO·CDC·질병관리청 게시판 매일 수집)', 'url': '../daily/'}}


def build_notifiable():
    key = os.environ.get('DATA_GO_KR_KEY', '').strip()
    if not key:
        return {'status': 'pending',
                'message': '공공데이터포털 인증키를 연결하면 시·도별 전수신고 감염병 이번 주 신고 수가 여기에 나옵니다.',
                'source': {'name': '질병관리청_전수신고 감염병 발생현황(공공데이터포털)', 'url': EID_PAGE}}
    # 인증키가 연결되면 활용신청 화면의 요청 변수(오퍼레이션 이름·기간·지역 코드)에 맞춰 여기를 채운다.
    # 키 값은 화면·로그·자료 파일 어디에도 남기지 않는다.
    return {'status': 'pending',
            'message': '인증키는 연결됐다. 요청 변수 확인 후 연결 예정.',
            'source': {'name': '질병관리청_전수신고 감염병 발생현황(공공데이터포털)', 'url': EID_PAGE}}


def main():
    now = dt.datetime.now(KST)
    today = now.date()
    prev = {}
    if os.path.exists(OUT):
        try:
            prev = json.load(open(OUT, encoding='utf-8'))
        except Exception:           # noqa: BLE001
            prev = {}
    data = {'schema': 'now/1', 'generated': now.strftime('%Y-%m-%d %H:%M KST'),
            'sido': SIDO, 'sections': {}}
    jobs = [('ili', lambda: build_ili(today)), ('virus', lambda: build_virus(today)),
            ('news', lambda: build_news(today)), ('notifiable', build_notifiable)]
    for name, fn in jobs:
        try:
            sec = fn()
            sec['ok'], sec['fetched'] = True, data['generated']
            print(f'  {name}: 수집 성공')
        except Exception as e:      # noqa: BLE001
            sec = (prev.get('sections') or {}).get(name)
            if sec:
                sec['ok'], sec['error'] = False, str(e)[:200]
                print(f'  {name}: 실패 — 지난 값 유지 ({sec.get("fetched")}) · {e}')
            else:
                sec = {'ok': False, 'error': str(e)[:200]}
                print(f'  {name}: 실패 — 지난 값도 없음 · {e}')
        data['sections'][name] = sec
    al = json.load(open(ALERTS, encoding='utf-8'))
    data['sections']['alerts'] = {'ok': True, 'items': [a for a in al['항목'] if a.get('상태') == '발령 중'],
                                  'all': al['항목'], 'note': al['주']}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(data, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print(f'→ {os.path.relpath(OUT, ROOT)} ({os.path.getsize(OUT):,}B)')
    return 0 if any(s.get('ok') for s in data['sections'].values()) else 1


if __name__ == '__main__':
    sys.exit(main())
