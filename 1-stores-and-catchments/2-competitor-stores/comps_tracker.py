"""Every US store of the 11 chicken and wing chains Wingstop competes with, once a day.

  python comps_tracker.py                       every chain
  python comps_tracker.py --only KFC,Popeyes    just these

Each chain's own store locator loads its list from a data address behind the page. This script asks that address for the whole
list instead of clicking through the map. One request at a time per website. If a chain fails, or returns less than half of last
time's stores, its last list is kept and marked stale, so a broken page never looks like a wave of closures.

Buffalo Wild Wings hides its unopened stores on the map, but they answer if you ask for the store number directly. So the script
also asks for the unlisted numbers near the top of the range, and marks what it finds as coming soon.

Output: output/comps_YYYY-MM-DD.csv, output/comps_changes.csv (new stores, closures, changed dates), output/run.log
"""
import csv, datetime as dt, glob, html, json, os, re, sys, threading, time, traceback, uuid
from concurrent.futures import ThreadPoolExecutor
from curl_cffi import requests as cr

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'output')
STATE = os.path.join(OUT, 'state')
TODAY = dt.date.today().isoformat()
COLS = ['brand', 'store_id', 'name', 'address', 'city', 'state', 'zip', 'lat', 'lon', 'status', 'open_date',
        'projected_open_date', 'first_seen', 'source', 'fetch_status']
GO, BWW = 'Buffalo Wild Wings GO', 'Buffalo Wild Wings'
BRANDS = ['Chick-fil-A', 'KFC', 'Popeyes', BWW, GO, "Zaxby's", "Dave's Hot Chicken", 'Chicken Salad Chick',
          'Krispy Krunchy Chicken', "Church's Chicken", "It's Just Wings"]
DEFAULT_GAP = 1.1


class Blocked(Exception):
    pass


class Net:
    """Serial requests, one per gap, call and time counters per brand."""
    def __init__(self):
        self.s = cr.Session(impersonate='chrome')
        self.last = 0.0
        self.calls = 0
        self.secs = 0.0
        self.t0 = time.time()
        self.label, self.expected, self.expected_what = '', 0, ''

    def report(self):
        el = time.time() - self.t0
        rate = self.calls / el * 60 if el > 0 else 0
        msg = f'{self.label}: {self.calls} calls in {el:.0f} s, measured {rate:.1f} calls/min'
        if self.expected:
            left = max(self.expected - self.calls, 0)
            msg += f'; about {self.calls} of {self.expected} ({self.expected_what}); ETA {left / rate:.0f} min at the measured rate' if rate else ''
        try:
            progress(msg)
        except Exception:
            pass

    def req(self, method, url, gap=DEFAULT_GAP, ok=(200,), **kw):
        kw.setdefault('timeout', 60)
        for attempt in (1, 2):
            w = self.last + gap - time.time()
            if w > 0:
                time.sleep(w)
            t = time.time()
            try:
                x = self.s.request(method, url, **kw)
                st = x.status_code
            except Exception:
                x, st = None, -1
            finally:
                self.last = time.time()
                self.calls += 1
                self.secs += self.last - t
                if self.calls % 25 == 0:
                    self.report()
            if st in (403, 429) or (x is not None and re.search(r'(?i)captcha|cf-chl|px-captcha', x.text[:3000] if st != 200 else '')):
                raise Blocked(f'HTTP {st} {url}')
            if st in ok:
                return x
            if attempt == 1 and (st == -1 or st >= 500):
                time.sleep(30)
                continue
            raise RuntimeError(f'HTTP {st} {url}')


def row(brand, sid, **k):
    r = {c: '' for c in COLS}
    r.update(brand=brand, store_id=str(sid), fetch_status='live')
    for a, b in k.items():
        r[a] = '' if b is None else str(b).strip()
    return r


def addr_key(address, zp):
    m = re.match(r'\s*(\d+)', address or '')
    return (m.group(1) if m else re.sub(r'[^a-z0-9]', '', (address or '').lower())[:12]) + '|' + re.sub(r'\D', '', zp or '')[:5]


def ymd(v):
    if not v:
        return ''
    if isinstance(v, dict):
        return '%04d-%02d-%02d' % (v.get('year', 0), v.get('month', 1), v.get('day', 1))
    return str(v)[:10]


# ------------------------------------------------------------------ what each chain's list looks like
CFA_ST = {'OPEN': 'Open', 'TEMPORARY_CLOSE': 'Temporarily closed', 'FUTURE': 'Coming soon', 'CLOSED': 'Closed'}


def cfa_rows(profiles):
    out = []
    for p in profiles:
        a = p.get('address') or {}
        if a.get('countryCode') != 'US':
            continue
        co = p.get('yextDisplayCoordinate') or p.get('displayCoordinate') or p.get('geocodedCoordinate') or {}
        st = CFA_ST.get(p.get('c_status'), p.get('c_status') or ('Closed' if p.get('closed') else 'Open'))
        out.append(row('Chick-fil-A', p['meta']['id'], name=p.get('c_locationName') or p.get('geomodifier'),
                       address=' '.join(z for z in [a.get('line1'), a.get('line2')] if z), city=a.get('city'), state=a.get('region'),
                       zip=a.get('postalCode'), lat=co.get('lat'), lon=co.get('long'), status=st,
                       open_date=ymd(p.get('c_openDate') or p.get('c_openMonth')),
                       source='locator.chick-fil-a.com.yext-cdn.com/search (Yext feed)'))
    return out


def kfc_rows(profiles, prev_ids=()):
    groups = {}
    for p in profiles:
        a = p.get('address') or {}
        if (a.get('countryCode') or 'US') != 'US':
            continue
        groups.setdefault(addr_key(a.get('line1'), a.get('postalCode')), []).append(p)
    out = []
    for g in groups.values():   # Yext keeps old duplicate ids at the same address: keep one per address
        g.sort(key=lambda p: (bool(p.get('closed')), p['meta']['id'] not in prev_ids, p['meta']['id']))
        p = g[0]
        a = p.get('address') or {}
        co = p.get('yextDisplayCoordinate') or p.get('displayCoordinate') or p.get('geocodedCoordinate') or {}
        out.append(row('KFC', p['meta']['id'], name=p.get('geomodifier') or p.get('c_geomodifier') or p.get('name'),
                       address=' '.join(z for z in [a.get('line1'), a.get('line2')] if z), city=a.get('city'), state=a.get('region'),
                       zip=a.get('postalCode'), lat=co.get('lat'), lon=co.get('long'), status='Closed' if p.get('closed') else 'Open',
                       open_date=ymd(p.get('c_openDate') or p.get('c_startDate')),
                       source='locations.kfc.com/search (Yext feed; one id per address)'))
    return out


def plk_rows(rests):
    out = []
    for p in rests:
        if 'PARTNER' in (p.get('name') or '').upper() or p.get('status') == 'Closed':
            continue
        a = p.get('physicalAddress') or {}
        if (a.get('country') or 'US').upper() not in ('US', 'USA', 'UNITED STATES'):
            continue
        out.append(row('Popeyes', p.get('number') or p['_id'], name=p.get('name'),
                       address=' '.join(z for z in [a.get('address1'), a.get('address2')] if z), city=a.get('city'),
                       state=a.get('stateProvinceShort') or a.get('stateProvince'), zip=a.get('postalCode'), lat=p.get('latitude'),
                       lon=p.get('longitude'), status=p.get('status'), source='czqk28jt.apicdn.sanity.io prod_plk_us allRestaurants'))
    return out


def yext_search_rows(brand, ents, src):
    out = []
    for d in ents:
        a = d.get('address') or {}
        if (a.get('countryCode') or 'US') != 'US':
            continue
        co = d.get('yextDisplayCoordinate') or d.get('geocodedCoordinate') or {}
        st = d.get('c_locationStatusCode') or ('Closed' if d.get('closed') else 'Open')
        nm = d.get('c_storeName') or d.get('c_locationDisplayName') or d.get('name')
        if brand == "Church's Chicken":
            nm = ', '.join(z for z in [d.get('name'), a.get('city')] if z)
        out.append(row(brand, d.get('id'), name=nm, address=' '.join(z for z in [a.get('line1'), a.get('line2')] if z),
                       city=a.get('city'), state=a.get('region'), zip=a.get('postalCode'), lat=co.get('latitude'),
                       lon=co.get('longitude'), status=st, open_date=d.get('c_openDateActual') or '', source=src))
    return out


CA_PROV = {'AB', 'BC', 'MB', 'NB', 'NL', 'NS', 'ON', 'PE', 'QC', 'SK'}


def rio_dates(rio_json):
    """Dave's Rio SEO payload: records sit comma-separated inside the maplist div. fid = store_no."""
    ml = rio_json['maplist']
    dec, recs, i = json.JSONDecoder(), [], 0
    while True:
        j = ml.find('<div class="tlsmap_list">', i)
        if j < 0:
            break
        k = ml.index('{', j)
        while True:
            obj, end = dec.raw_decode(ml, k)
            recs.append(obj)
            m = re.match(r'\s*,\s*', ml[end:])
            if not m or not ml[end + m.end():].startswith('{'):
                break
            k = end + m.end()
        i = end
    out = {}
    for r in recs:
        d = (r.get('open_date') or '').strip()
        if d:
            m = re.match(r'(\d{1,2})/(\d{1,2})/(\d{2,4})$', d)
            y = (('20' + m.group(3)) if len(m.group(3)) == 2 else m.group(3)) if m else ''
            out[str(r['fid'])] = f'{y}-{int(m.group(1)):02d}-{int(m.group(2)):02d}' if m else d[:10]
    return out


def daves_rows(locs, dates):
    out = []
    for l in locs:
        if (l.get('country') or 'US').upper() != 'US' or (l.get('state') or '').upper() in CA_PROV:
            continue
        sid = str(l.get('store_no') or l.get('id'))
        out.append(row("Dave's Hot Chicken", sid, name=l.get('name'), address=' '.join(z for z in [l.get('address'), l.get('address2')] if z),
                       city=l.get('city'), state=l.get('state'), zip=l.get('zip'), lat=l.get('lat'), lon=l.get('lng'),
                       status='Open' if l.get('available') else 'Unavailable / coming soon', open_date=dates.get(sid, ''),
                       source='daveshotchicken.com/api/v2/locations; open date: maps.restaurants.daveshotchicken.com Rio SEO'))
    return out


def csc_rows(locs):
    out = []
    for l in locs:
        if (l.get('country') or 'US').upper() != 'US':
            continue
        cs = l.get('coming_soon')
        st = 'Coming soon' if cs not in (None, '', False, 'false', 'False') else ('Open' if l.get('available') else 'Unavailable')
        out.append(row('Chicken Salad Chick', l.get('id'), name=l.get('name'), address=l.get('address'), city=l.get('city'),
                       state=l.get('state'), zip=l.get('zip'), lat=l.get('lat'), lon=l.get('lng'), status=st,
                       source='chickensaladchick.com/api/v2/locations'))
    return out


def zax_rows(ents):
    out = []
    for e in ents:
        a = e.get('address') or {}
        if e.get('closed') or (a.get('countryCode') or 'US') != 'US' or not a.get('line1'):
            continue
        co = e.get('yextDisplayCoordinate') or e.get('displayCoordinate') or e.get('geocodedCoordinate') or {}
        od = ymd(e.get('c_openDate'))
        out.append(row("Zaxby's", e['meta']['id'], name=e.get('name') if e.get('name') and e.get('name') != "Zaxby's" else ', '.join(
            z for z in ["Zaxby's", a.get('city')] if z), address=' '.join(z for z in [a.get('line1'), a.get('line2')] if z), city=a.get('city'),
            state=a.get('region'), zip=a.get('postalCode'), lat=co.get('latitude'), lon=co.get('longitude'),
            status='Coming soon' if od and od > TODAY else 'Open', open_date=od,
            source='cdn.yextapis.com (the list behind zaxbys.com/locations)'))
    return out


def bww_row(j, listed):
    ri = j.get('restaurantInfo') or {}
    a = (j.get('contactDetails') or {}).get('address') or {}
    g = j.get('geoDetails') or {}
    fmt = (ri.get('restaurantFormat') or '').upper()
    brand = GO if fmt == 'PICKUP_DELIVERY' or 'GO' in (ri.get('conceptName') or '').upper().replace('BWWGO', 'BWW GO').split() else BWW
    od = ymd(j.get('openDate'))
    if j.get('status') == 'CLOSED':
        st = 'Closed'
    elif not od:
        st = 'Coming soon' + ('' if listed else ' (hidden on locator)')
    else:
        st = 'Open' + ('' if listed else ' (hidden on locator)')
    return row(brand, j['id'], name=j.get('displayName'), address=' '.join(z for z in [a.get('line1'), a.get('line2')] if z),
               city=a.get('cityName'), state=a.get('stateProvinceCode'), zip=a.get('postalCode'), lat=g.get('latitude'), lon=g.get('longitude'),
               status=st, open_date=od, projected_open_date=ymd(ri.get('projectedOpeningDate')),
               source='api-idp.buffalowildwings.com' + ('' if listed else ' (id not on locator list)'))


# ------------------------------------------------------------------ where each list comes from
def yext_feed(net, host):
    ents, off = [], 0
    while True:
        x = net.req('GET', f'https://{host}/search?r=250000&per=50&offset={off}', headers={'Accept': 'application/json'})
        j = x.json()['response']
        E = j.get('entities', [])
        ents += [e['profile'] for e in E]
        off += 50
        if not E or off >= j.get('count', 0):
            return ents


def f_cfa(net, prev, ctx):
    return {'Chick-fil-A': cfa_rows(yext_feed(net, 'locator.chick-fil-a.com.yext-cdn.com'))}


def f_kfc(net, prev, ctx):
    return {'KFC': kfc_rows(yext_feed(net, 'locations.kfc.com'), {r['store_id'] for r in prev.get('KFC', [])})}


PLK_Q = '''query{allRestaurants(limit:-1,where:{environment:"prod"}){_id _createdAt number name status ownership
 franchiseGroupName latitude longitude physicalAddress{address1 address2 city stateProvince stateProvinceShort postalCode country}}}'''


def f_plk(net, prev, ctx):
    x = net.req('POST', 'https://czqk28jt.apicdn.sanity.io/v1/graphql/prod_plk_us/default', json={'query': PLK_Q})
    return {'Popeyes': plk_rows(x.json()['data']['allRestaurants'])}


# the public search key each locator page sends with its own requests
YS = {'kk': ('Krispy Krunchy Chicken', '7281b561545bca387962fa9aaa961a00', 'kkc-locator', 'locations'),
      'churchs': ("Church's Chicken", '8f865413acae8713fed3d270851eb9cb', 'react-locator', 'location')}


def yext_search(net, key):
    brand, k, ek, vk = YS[key]
    ents, off = [], 0
    while True:
        u = (f'https://cdn.yextapis.com/v2/accounts/me/search/vertical/query?api_key={k}&v=20220511&version=PRODUCTION'
             f'&locale=en&experienceKey={ek}&verticalKey={vk}&input=&limit=50&offset={off}&retrieveFacets=false&skipSpellCheck=true')
        r = net.req('GET', u).json()['response']
        R = r.get('results', [])
        ents += [z['data'] for z in R]
        off += 50
        if not R or off >= (r.get('resultsCount') or 0):
            return {brand: yext_search_rows(brand, ents, f'cdn.yextapis.com search ({ek}, the locator\'s own Yext search)')}


def f_kk(net, prev, ctx):
    return yext_search(net, 'kk')


def f_churchs(net, prev, ctx):
    return yext_search(net, 'churchs')


def f_daves(net, prev, ctx):
    locs = net.req('GET', 'https://daveshotchicken.com/api/v2/locations').json()['locations']
    rio = net.req('GET', 'https://maps.restaurants.daveshotchicken.com/api/getAsyncLocations?template=search&level=search'
                  '&lat=39.5&lng=-98.35&radius=5000&limit=2000').json()
    return {"Dave's Hot Chicken": daves_rows(locs, rio_dates(rio))}


def f_csc(net, prev, ctx):
    return {'Chicken Salad Chick': csc_rows(net.req('GET', 'https://www.chickensaladchick.com/api/v2/locations').json()['locations'])}


def f_zax(net, prev, ctx):
    page = net.req('GET', 'https://www.zaxbys.com/locations').text       # the public key the page itself uses is written in the page
    key = re.search(r'YEXT_PUBLIC_NEARBY_SECTION_API_KEY\\?"\s*:\s*\\?"([a-f0-9]{32})', page).group(1)
    ents, tok = [], ''
    while True:
        u = f'https://cdn.yextapis.com/v2/accounts/me/entities?api_key={key}&v=20250101&entityTypes=restaurant&limit=50' + (f'&pageToken={tok}' if tok else '')
        r = net.req('GET', u).json()['response']
        ents += r.get('entities', [])
        tok = r.get('pageToken')
        if not tok:
            return {"Zaxby's": zax_rows(ents)}


# ---- BWW + BWW GO
BWW_API = 'https://api-idp.buffalowildwings.com/bww/digital-exp-api'
BWW_GAP = 1.2
WINDOW, FRONTIER_MISSES = 150, 15


def f_bww(net, prev, ctx):
    H = {'Origin': 'https://www.buffalowildwings.com', 'Referer': 'https://www.buffalowildwings.com/', 'x-channel': 'WEBOA',
         'X-Session-Id': str(uuid.uuid4()), 'X-Device-Id': str(uuid.uuid4()), 'Accept': 'application/json'}
    st_path = os.path.join(STATE, 'bww_ids.json')
    state = json.load(open(st_path, encoding='utf-8')) if os.path.exists(st_path) else {'ids': {}}
    ids_state = state['ids']   # id -> {'http': 200/404, 'status': ..., 'date': ...} for ids NOT on the locator list
    x = net.req('GET', BWW_API + '/v1/locations/regions?countryCode=US', headers=H, gap=BWW_GAP)
    listed = set()
    for c in x.json()['locations']:
        for rg in c['regions']:
            for ci in rg['cities']:
                for l in ci['locations']:
                    listed.add(str(l['id']))
    if len(listed) < 500:
        raise RuntimeError(f'regions list returned {len(listed)} ids')
    pr = {r['store_id']: r for b in (BWW, GO) for r in prev.get(b, [])}
    todo = set(listed - set(pr))                                                     # new on the list
    todo |= {i for i, r in pr.items() if r['status'].startswith('Coming soon')}      # pipeline: re-read daily
    todo |= {i for i in pr if i not in listed}                                       # left the list: closed or hidden?
    todo |= {i for i, s in ids_state.items() if s.get('pipeline')}                   # pipeline found by a sweep
    known = {int(i) for i in set(pr) | listed | set(ids_state) if i.isdigit()}
    top = max(known)
    window = {str(i) for i in range(top - WINDOW, top + 1)} - listed - set(pr)
    window = {i for i in window if ids_state.get(i, {}).get('status') != 'CLOSED'}   # unlisted ids near the top of the range
    todo |= window
    det = {}

    def detail(i):
        y = net.req('GET', f'{BWW_API}/v1/locations/{i}', headers=H, gap=BWW_GAP, ok=(200, 404))
        if y.status_code == 404:
            ids_state[i] = {'http': 404, 'date': TODAY}
            return None
        j = y.json()
        if i not in listed:
            ri = j.get('restaurantInfo') or {}
            ids_state[i] = {'http': 200, 'status': j.get('status'), 'date': TODAY,
                            'pipeline': j.get('status') != 'CLOSED' and not j.get('openDate'),
                            'projected': ymd(ri.get('projectedOpeningDate'))}
        else:
            ids_state.pop(i, None)
        return j

    for i in sorted(todo, key=lambda z: int(z) if z.isdigit() else 0):
        j = detail(i)
        if j is not None:
            det[i] = j
    # frontier: ids above the top until FRONTIER_MISSES 404s in a row
    i, miss = top + 1, 0
    while miss < FRONTIER_MISSES:
        j = detail(str(i))
        if j is None:
            miss += 1
        else:
            det[str(i)] = j
            miss = 0
        i += 1
    rows, ctx['bww_detail_calls'] = [], len(todo) + (i - top - 1)
    for sid in listed:
        if sid in det:
            rows.append(bww_row(det[sid], True))
        else:
            r = dict(pr[sid])
            r['fetch_status'] = 'live (on locator list; detail fields from first read)'
            r['status'] = r['status'].replace(' (hidden on locator)', '')
            rows.append(r)
    for sid, j in det.items():
        if sid in listed or j.get('status') == 'CLOSED':
            continue
        od = ymd(j.get('openDate'))
        if od and od < (dt.date.today() - dt.timedelta(days=60)).isoformat():
            continue                        # long-open store hidden from the list: not counted (logged as removed if it was listed)
        rows.append(bww_row(j, False))      # hidden on the locator but live in the API: pipeline (no open date yet) or just opened
    os.makedirs(STATE, exist_ok=True)
    json.dump(state, open(st_path + '.tmp', 'w', encoding='utf-8'))
    os.replace(st_path + '.tmp', st_path)
    out = {BWW: [r for r in rows if r['brand'] == BWW], GO: [r for r in rows if r['brand'] == GO]}
    ctx['bww_closed_confirmed'] = sorted(i for i, j in det.items() if j.get('status') == 'CLOSED' and i in pr)
    return out


# ---- It's Just Wings: brand locator (locations.itsjustwings.com), counts first, pages only where counts changed
IJW = 'https://locations.itsjustwings.com'
IJW_GAP = 1.5


def ijw_city(net, path):
    t = net.req('GET', IJW + path, gap=IJW_GAP).text
    st = path.strip('/').split('/')[0].upper()
    out = []
    for m in re.finditer(r'<a href="(/[a-z]{2}/[^"/]+/[^"]+)" class="name">(.*?)</a>(.*?)</div>', t, re.S):
        spans = [html.unescape(re.sub(r'<[^>]+>', '', s)).strip() for s in re.findall(r'<span[^>]*>(.*?)</span>', m.group(3), re.S)]
        street = spans[0] if spans else ''
        cz = spans[1] if len(spans) > 1 else ''
        cm = re.match(r'(.*?),\s*([A-Z]{2})\s+(\d{5})', cz)
        out.append(row("It's Just Wings", m.group(1).strip('/'), name=html.unescape(m.group(2)), address=street,
                       city=cm.group(1) if cm else cz, state=cm.group(2) if cm else st, zip=cm.group(3) if cm else '',
                       status='Listed', source='locations.itsjustwings.com (brand locator city page)'))
    return out


def ijw_geo(net, r):
    t = net.req('GET', IJW + '/' + r['store_id'], gap=IJW_GAP).text
    la = re.search(r'"latitude"\s*:\s*"?(-?[\d.]+)', t)
    lo = re.search(r'"longitude"\s*:\s*"?(-?[\d.]+)', t)
    r['lat'], r['lon'] = (la.group(1) if la else ''), (lo.group(1) if lo else '')


def counts_from(t, pat):
    return {m.group(1): int(m.group(2)) for m in re.finditer(pat, t)}


def f_ijw(net, prev, ctx):
    old = prev.get("It's Just Wings", [])
    geo_old = {addr_key(r['address'], r['zip']): (r['lat'], r['lon']) for r in old if r['lat']}
    home = net.req('GET', IJW + '/', gap=IJW_GAP).text
    total = re.search(r'We have (\d+) It', home)
    sc = counts_from(home, r'href="/([a-z]{2})">[^<(]+\((\d+)\)</a>')
    if not sc:
        raise RuntimeError('IJW home page: no state counts parsed')
    if not old:       # first run: read every city page once. After that, only pages whose store count changed
        sm = net.req('GET', IJW + '/sitemap.xml', gap=IJW_GAP).text
        cities = sorted({u.replace(IJW, '') for u in re.findall(r'<loc>([^<]+)</loc>', sm) if u.replace(IJW, '').strip('/').count('/') == 1})
        net.expected, net.expected_what = net.calls + len(cities), 'city pages; store pages for coordinates follow'
        rows = []
        for c in cities:
            rows += ijw_city(net, c)
    else:
        byst = {}
        for r in old:
            byst.setdefault(r['store_id'].split('/')[0], []).append(r)
        rows = []
        for stc in sorted(set(sc) | set(byst)):
            have = byst.get(stc, [])
            if sc.get(stc, 0) == len(have):
                rows += [dict(r, fetch_status='live (state count unchanged on locator)') for r in have]
                continue
            if stc not in sc:
                continue          # state gone from the locator: its stores drop out (logged as removed)
            stp = net.req('GET', f'{IJW}/{stc}', gap=IJW_GAP).text
            cc = counts_from(stp, r'href="(/' + stc + r'/[^"/]+)">[^<(]+\((\d+)\)</a>')
            bycity = {}
            for r in have:
                bycity.setdefault('/' + '/'.join(r['store_id'].split('/')[:2]), []).append(r)
            for cpath in sorted(set(cc) | set(bycity)):
                h = bycity.get(cpath, [])
                if cpath not in cc:
                    continue
                if cc[cpath] == len(h):
                    rows += [dict(r, fetch_status='live (city count unchanged on locator)') for r in h]
                else:
                    rows += ijw_city(net, cpath)
    # coordinates: carry from the last snapshot (same address), else one read of the store page (new stores only)
    oldgeo = {r['store_id']: (r['lat'], r['lon']) for r in old if r['lat']}
    miss = sum(1 for r in rows if not r['lat'] and not (oldgeo.get(r['store_id']) or geo_old.get(addr_key(r['address'], r['zip']))))
    net.expected, net.expected_what = net.calls + miss, f'all calls; {miss} store pages for coordinates'
    for r in rows:
        if r['lat']:
            continue
        g = oldgeo.get(r['store_id']) or geo_old.get(addr_key(r['address'], r['zip']))
        if g:
            r['lat'], r['lon'] = g
        else:
            ijw_geo(net, r)
    ctx['ijw_locator_total'] = int(total.group(1)) if total else ''
    return {"It's Just Wings": rows}


FETCHERS = [('Chick-fil-A', f_cfa, ['Chick-fil-A']), ('KFC', f_kfc, ['KFC']), ('Popeyes', f_plk, ['Popeyes']),
            ('BWW', f_bww, [BWW, GO]), ("Zaxby's", f_zax, ["Zaxby's"]), ("Dave's", f_daves, ["Dave's Hot Chicken"]),
            ('CSC', f_csc, ['Chicken Salad Chick']), ('Krispy Krunchy', f_kk, ['Krispy Krunchy Chicken']),
            ("Church's", f_churchs, ["Church's Chicken"]), ('IJW', f_ijw, ["It's Just Wings"])]


# ------------------------------------------------------------------ snapshots / diff
def snap(d):
    return os.path.join(OUT, f'comps_{d}.csv')


def load(p):
    with open(p, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def prev_by_brand():
    """For each brand, its rows in the newest earlier snapshot that holds that brand (a run cut short leaves a partial file)."""
    fs = sorted((f for f in glob.glob(os.path.join(OUT, 'comps_????-??-??.csv')) if os.path.basename(f)[6:16] < TODAY), reverse=True)
    prev, pdates = {}, {}
    for f in fs:
        if all(b in prev for b in BRANDS):
            break
        d = os.path.basename(f)[6:16]
        rows = {}
        for r in load(f):
            rows.setdefault(r['brand'], []).append(r)
        for br, rs in rows.items():
            if br not in prev:
                prev[br], pdates[br] = rs, d
    return prev, pdates


def diff(brand, old, new, pdate):
    """Pair by store id, then by house number + ZIP. Returns change rows; sets first_seen on new rows."""
    ch = []
    po = {r['store_id']: r for r in old}
    pn = {r['store_id']: r for r in new}
    pairs = [(po[k], pn[k]) for k in pn if k in po]
    uo = [r for k, r in po.items() if k not in pn]
    un = [r for k, r in pn.items() if k not in po]
    ao = {}
    for r in uo:
        ao.setdefault(addr_key(r['address'], r['zip']), []).append(r)
    for r in list(un):
        L = ao.get(addr_key(r['address'], r['zip']))
        if L:
            o = L.pop(0)
            pairs.append((o, r))
            uo.remove(o)
            un.remove(r)
    base = lambda r: dict(run_date=TODAY, prev_snapshot=pdate, brand=brand, store_id=r['store_id'], name=r['name'],
                          address=r['address'], city=r['city'], state=r['state'], zip=r['zip'])
    for r in un:
        r['first_seen'] = TODAY
        nv = r['status'] + (f" (open date {r['open_date']})" if r['open_date'] else '') + \
             (f" (projected open {r['projected_open_date']})" if r['projected_open_date'] and not r['open_date'] else '')
        ch.append(dict(base(r), change='new store', old='', new=nv))
    for r in uo:
        ch.append(dict(base(r), change='closed or removed', old=r['status'], new=''))
    for o, n in pairs:
        n['first_seen'] = o.get('first_seen') or pdate
        if not n['fetch_status'].startswith('live'):
            continue
        if o['status'] and n['status'] and o['status'] != n['status']:
            ch.append(dict(base(n), change='status change', old=o['status'], new=n['status']))
        if o['open_date'] != n['open_date'] and n['open_date']:
            ch.append(dict(base(n), change='open-date change', old=o['open_date'], new=n['open_date']))
        if o.get('projected_open_date', '') != n.get('projected_open_date', '') and n.get('projected_open_date') and not n['open_date']:
            ch.append(dict(base(n), change='projected-open-date change', old=o.get('projected_open_date', ''), new=n['projected_open_date']))
    return ch


CCOLS = ['run_date', 'prev_snapshot', 'brand', 'change', 'store_id', 'name', 'address', 'city', 'state', 'zip', 'old', 'new']


def write_csv(path, cols, rows):
    with open(path + '.tmp', 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)
    os.replace(path + '.tmp', path)


def progress(msg):
    with open(os.path.join(OUT, 'progress.txt'), 'w', encoding='utf-8') as f:
        f.write(dt.datetime.now().strftime('%H:%M:%S ') + msg + '\n')


def main(only=None):
    os.makedirs(OUT, exist_ok=True)
    prev, pdates = prev_by_brand()
    same_day = {}
    if only and os.path.exists(snap(TODAY)):
        for r in load(snap(TODAY)):
            same_day.setdefault(r['brand'], []).append(r)
    run_brands = [b for k, fn, bs in FETCHERS if not only or k in only for b in bs]
    done = {b: rs for b, rs in same_day.items() if b not in run_brands}   # brands written to today's snapshot so far
    cp = os.path.join(OUT, 'comps_changes.csv')
    changes = [r for r in load(cp) if not (r['run_date'] == TODAY and r['brand'] in run_brands)] if os.path.exists(cp) else []
    errs, stats, ctx, failed, ch_all = [], {}, {}, set(), []
    t_run = time.time()
    lock = threading.Lock()

    def one(n_f, key, fn, brands):
        nonlocal changes, ch_all
        net = Net()
        net.label = f'{key} (fetcher {n_f + 1} of {len(FETCHERS)})'
        t0 = time.time()
        progress(f'{net.label}: started')
        try:
            got = fn(net, prev, ctx)
            for b in brands:
                n_old = len(prev.get(b, []))
                if n_old >= 20 and len(got.get(b, [])) < 0.5 * n_old:
                    raise RuntimeError(f'{b}: parsed {len(got.get(b, []))} stores vs {n_old} last time (layout change?)')
        except Exception as e:
            errs.append(f'{key}: {type(e).__name__}: {str(e)[:200]}')
            failed.update(brands)
            got = {b: [dict(r, fetch_status=f'stale: carried from {pdates.get(b)} (fetch failed {TODAY})') for r in prev.get(b, [])] for b in brands}
        stats[key] = (net.calls, round(time.time() - t0))
        with lock:
            # write this brand now: snapshot (brands finished so far) and its change rows
            for b in brands:
                rows = got.get(b, [])
                if b in failed or b not in pdates:
                    for r in rows:
                        r['first_seen'] = r.get('first_seen') or TODAY
                    ch = []
                else:
                    ch = diff(b, prev.get(b, []), rows, pdates[b])
                ch_all += ch
                changes += ch
                done[b] = sorted(rows, key=lambda r: (r['state'], r['city'], r['store_id']))
            write_csv(snap(TODAY), COLS, [r for b in BRANDS for r in done.get(b, [])])
            write_csv(cp, CCOLS, changes)
            progress(f'{net.label}: done, {net.calls} calls in {stats[key][1]} s; written to comps_{TODAY}.csv')

    # different hosts run side by side, one request at a time per host; the three cdn.yextapis.com brands share one thread
    todo = [(n, k, f, b) for n, (k, f, b) in enumerate(FETCHERS) if not only or k in only]
    yx = [t for t in todo if t[1] in ("Zaxby's", 'Krispy Krunchy', "Church's")]
    groups = [[t] for t in todo if t not in yx] + ([yx] if yx else [])
    with ThreadPoolExecutor(len(groups)) as ex:
        list(ex.map(lambda g: [one(*t) for t in g], groups))

    parts = []
    for b in BRANDS:
        rows = done.get(b, [])
        sc = {}
        for r in rows:
            s = r['status'] or 'n/a'
            sc[s] = sc.get(s, 0) + 1
        cc = {}
        for c in ch_all:
            if c['brand'] == b:
                cc[c['change']] = cc.get(c['change'], 0) + 1
        parts.append(f"{b} {len(rows)} [" + ', '.join(f'{k} {v}' for k, v in sorted(sc.items(), key=lambda z: -z[1])) + '] chg: ' +
                     (', '.join(f'{k} {v}' for k, v in sorted(cc.items())) or 'none') + (' STALE' if b in failed else ''))
    pd = sorted(set(pdates.values()))
    line = (f"{TODAY} | vs {','.join(pd) or 'none'}{' | re-run ' + ','.join(only) if only else ''} | " + ' | '.join(parts) +
            ' | calls/secs: ' + ', '.join(f'{k} {c}/{s}s' for k, (c, s) in stats.items()) + f' | total {round(time.time() - t_run)} s' +
            (f" | IJW locator header {ctx['ijw_locator_total']}" if ctx.get('ijw_locator_total') else '') +
            ' | failed: ' + ('; '.join(errs) + ' (rows carried, marked stale)' if errs else 'none'))
    with open(os.path.join(OUT, 'run.log'), 'a', encoding='utf-8') as f:
        f.write(line + '\n')
    progress('run finished')
    print(line)


if __name__ == '__main__':
    only = sys.argv[2].split(',') if len(sys.argv) > 2 and sys.argv[1] == '--only' else None
    try:
        main(only)
    except Exception:
        os.makedirs(OUT, exist_ok=True)
        with open(os.path.join(OUT, 'run.log'), 'a', encoding='utf-8') as f:
            f.write(f"{TODAY} | RUN FAILED: {traceback.format_exc().strip().splitlines()[-1]}\n")
        raise
