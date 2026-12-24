"""Wingstop store tracker: every store in the US and abroad, once a day.

Each run asks Wingstop's own websites for their store lists and saves three things in output/:
  stores_YYYY-MM-DD.csv   every store that day, with its address, coordinates, status and open date
  changes.csv             what changed since the last run: new, closed, new status, new open date
  run.log                 one line per run with the counts by country

The script asks one question at a time and waits 2 seconds between them.
If a site does not answer, it tries once more after 30 seconds. If it still fails, that country keeps
yesterday's stores, marked "carried", so a failed site never looks like stores closing.
"""
import csv, datetime as dt, difflib, glob, html, math, os, re, time, traceback, unicodedata, uuid
from curl_cffi import requests as cr

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'output')
GAP = 2.0            # seconds between any two requests
RETRY_WAIT = 30      # seconds before the single retry of a failed source
TODAY = dt.date.today().isoformat()
COLS = ['country', 'store_number', 'id', 'name', 'address', 'city', 'region', 'postal_code', 'lat', 'lon',
        'status', 'open_date', 'ownership', 'source', 'source_key', 'fetch_status']
INTL_OWN = 'Franchised (10-K: all international restaurants are franchised)'

S = cr.Session(impersonate='chrome')
_last = [0.0]


def req(method, url, **k):
    w = GAP - (time.time() - _last[0])
    if w > 0:
        time.sleep(w)
    try:
        x = S.request(method, url, timeout=60, **k)
    finally:
        _last[0] = time.time()
    if x.status_code != 200:
        raise RuntimeError(f'HTTP {x.status_code} {url}')
    return x


def ms_date(v):
    if v in (None, '', 0):
        return ''
    try:
        return dt.datetime.fromtimestamp(int(v) / 1000, dt.timezone.utc).strftime('%Y-%m-%d')
    except Exception:
        return str(v)[:10]


def row(**k):
    r = {c: '' for c in COLS}
    r.update(fetch_status='live')
    r.update({a: ('' if b is None else str(b)) for a, b in k.items()})
    return r


def norm_tokens(s):
    s = unicodedata.normalize('NFKD', str(s)).encode('ascii', 'ignore').decode().lower()
    s = s.replace('wingstop', ' ').replace('winstop', ' ')
    stop = {'wing', 'stop', 'mall', 'the', 'dubai', 'abu', 'dhabi', 'sharjah', 'center', 'centre', 'street', 'st', 'road',
            'plaza', 'city', 'ksa', 'uae', 'al', 'and', 'of', 'souk', 'souq', 'ain', 'auh', 'rak', 'ajman', 'abudhabi'}
    return frozenset(w for w in re.findall(r'[a-z0-9]+', s) if w not in stop and len(w) > 1)


def name_key(s):
    return 'name:' + ' '.join(sorted(norm_tokens(s)))


def hv(a, b, c, d):
    a, b, c, d = map(math.radians, map(float, (a, b, c, d)))
    return 6371000 * 2 * math.asin(math.sqrt(math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2))


def _squash(s):
    s = unicodedata.normalize('NFKD', str(s)).encode('ascii', 'ignore').decode().lower().replace('wingstop', '')
    return re.sub(r'[^a-z0-9]', '', s)


def name_score(a, b):
    """0 = no match. Shared tokens, near-identical tokens (Burjman/Burjuman), squashed containment
    (Town Square/Townsquare) or an acronym (DIP = Dubai Investment Park)."""
    ta, tb = norm_tokens(a), norm_tokens(b)
    sc = len(ta & tb)
    sc += 0.9 * sum(1 for x in ta - tb for y in tb - ta if len(x) >= 4 and len(y) >= 4 and difflib.SequenceMatcher(None, x, y).ratio() >= 0.8)
    sa, sb = _squash(a), _squash(b)
    if min(len(sa), len(sb)) >= 5 and (sa in sb or sb in sa):
        sc += 0.8
    for x, y in ((a, b), (b, a)):
        words = re.findall(r'[A-Za-z]+', str(y).replace('Wingstop', ''))
        ini = ''.join(w[0] for w in words).lower()
        if any(len(t) >= 3 and t == ini for t in norm_tokens(x)):
            sc += 0.8
    return sc


# ---------------------------------------------------------------- one function per website
# United States: one call lists every store id by state and city, a second call returns the details, 100 stores at a time
def src_us(prev):
    st = req('GET', 'https://ecomm.wingstop.com/api/locations/states').json()
    ids = [i for s in st['data'] for c in s['cities'] for i in c['ids']]
    ids = list(dict.fromkeys(ids))
    locs = []
    for k in range(0, len(ids), 100):
        x = req('POST', 'https://ecomm.wingstop.com/location-worker?type=ids', json={'locationIds': ids[k:k + 100]})
        locs += x.json()['data']['locations']
    if len(locs) < 0.9 * len(ids):
        raise RuntimeError(f'location-worker returned {len(locs)} of {len(ids)} ids')
    own = {r['store_number']: r['ownership'] for r in prev if r['country'] == 'United States' and r['ownership']}
    t = lambda v: str(v).lower() == 'true'
    out = []
    for l in locs:
        status = 'Coming soon' if t(l.get('comingSoonStatus')) else ('Newly opened' if t(l.get('newlyOpenedStatus')) else (l.get('locationStatus') or ''))
        n = str(l.get('number') or '')
        if n in own:
            o = own[n]
        elif 'oraclecloud.com/hcmUI/CandidateExperience/en/sites/Wingstop-Restaurant' in (l.get('careerUrl') or ''):
            o = 'Company-owned (new store; corporate careers link)'
        else:
            o = 'Franchised (new store; no corporate careers link)'
        addr = ' '.join(x for x in [l.get('streetAddress') or l.get('streetAddress1') or '', l.get('secondaryAddress') or ''] if x).strip()
        out.append(row(country='United States', store_number=n, id=l['id'], name=l.get('name'), address=addr,
                       city=l.get('locality') or l.get('city'), region=l.get('region') or l.get('state'), postal_code=l.get('postalCode'),
                       lat=l.get('latitude'), lon=l.get('longitude'), status=status, open_date=str(l.get('openDate') or '')[:10],
                       ownership=o, source='ecomm.wingstop.com /api/locations/states + POST /location-worker?type=ids', source_key='us'))
    return out


TEST = re.compile(r'\b(lab|test|demo|vendor|dispatch)\b', re.I)
NOMNOM = [  # key, country, website, drop rows that have no store number
    # these ten countries run on the same ordering system, so one function reads all of them
    ('uk', 'United Kingdom', 'www.wingstop.co.uk', True), ('ie', 'Ireland', 'www.wingstop.ie', True),
    ('sg', 'Singapore', 'www.wingstop.com.sg', True), ('kr', 'South Korea', 'www.wingstop.co.kr', True),
    ('th', 'Thailand', 'www.wingstop.co.th', True), ('es', 'Spain', 'www.wingstop.es', True),
    ('au', 'Australia', 'www.wingstop.au', True), ('fr', 'France', 'www.wingstopfrance.com', False),
    ('nl', 'Netherlands', 'www.wingstop.co.nl', False), ('it', 'Italy', 'www.wingstop.co.it', False)]
OLO = [('ca', 'Canada', 'api.wingstop.ca'), ('pr', 'Puerto Rico', 'api.wingstoppr.com')]


def nomnom_rows(js, key, ctry, ep, filt):
    out = []
    for z in js['restaurants']:
        if TEST.search(z.get('name') or ''):
            continue
        if filt and str(z.get('extref') or '').strip() in ('', '0000'):
            continue
        if key == 'ca' and z.get('country') != 'CA':
            continue
        c = 'United Kingdom' if z.get('country') in ('UK', 'GB') else ctry
        n = z.get('nomnom') or {}
        out.append(row(country=c, store_number=z.get('extref'), id=z['id'], name=z.get('name'), address=z.get('streetaddress'),
                       city=z.get('city'), region=z.get('state'), postal_code=z.get('zip'), lat=z.get('latitude'), lon=z.get('longitude'),
                       status='Available' if z.get('isavailable') else 'Not available online',
                       open_date=ms_date(n.get('projected_open_date')), ownership=INTL_OWN, source='GET ' + ep, source_key=key))
    return out


def make_nomnom(key, ctry, host, filt):
    def f(prev):
        ep = f'https://{host}/api/stores/?nomnom=calendar-load'
        return nomnom_rows(req('GET', ep).json(), key, ctry, ep, filt)
    return f


def make_olo(key, ctry, host):
    def f(prev):
        ep = f'https://{host}/restaurants/?nomnom=calendars,restaurant-load'
        return nomnom_rows(req('GET', ep).json(), key, ctry, ep, True)
    return f


def src_id(prev):
    ep = 'https://www.wingstop.id/api/branch/list'
    out = []
    for b in req('GET', ep).json()['result']['branches']:
        if str(b.get('branchCode')) == '39999':
            continue
        out.append(row(country='Indonesia', store_number=b['branchCode'], id=b['branchCode'], name=b.get('branchName'), address=b.get('address'),
                       lat=b.get('latitude'), lon=b.get('longitude'), status='Listed', ownership=INTL_OWN, source='GET ' + ep, source_key='id'))
    return out


# Mexico's ordering site sends a public token with every call. The README shows where to read it.
MX_TOKEN = os.environ.get('WINGSTOP_MX_TOKEN', '')
MX_SAME = {'WINGSTOP AGUASCALIENTES', 'WINGSTOP LAS PALMAS', 'WINGSTOP SALTILLO PERIFÉRICO', 'WINGSTOP SAN LUIS POTOSÍ'}


def _mxn(s):
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode().upper()
    s = re.sub(r'[^A-Z0-9 ]', ' ', s.replace('WINGSTOP', '').replace('WINSTOP', ''))
    return ' '.join(w for w in s.split() if w not in ('CDMX', 'MTY', 'SLP', 'GDL'))


def src_mx(prev):
    ep = 'https://cms.wingstopmexico.com/rest/V1/store/storeGroups'
    g = req('GET', ep, headers={'Authorization': 'Bearer ' + MX_TOKEN, 'Accept': 'application/json'}).json()
    out, cms = [], []
    for it in g:
        nm = (it.get('name') or '').strip()
        if str(it.get('id')) == '0' or nm.lower() == 'default' or 'laboratorio' in nm.lower() or str(it.get('status')) != '1':
            continue   # switched-off records and placeholders are not live stores
        d = it.get('direccion') or ''
        pc = re.search(r'C\.?P\.?\s*(\d{5})', d)
        out.append(row(country='Mexico', store_number=it.get('code'), id=it.get('id'), name=nm, address=d, city=it.get('municipio'),
                       region=it.get('estado'), postal_code=pc.group(1) if pc else '', lat=it.get('latitud'), lon=it.get('longitud'),
                       status=it.get('status'), ownership=INTL_OWN, source='GET ' + ep + ' (ordering CMS)', source_key='mx'))
        try:
            cms.append((_mxn(nm), float(it.get('latitud') or 0), float(it.get('longitud') or 0)))
        except ValueError:
            cms.append((_mxn(nm), 0.0, 0.0))
    # the partner's store page lists a few stores that the ordering system does not, so add those
    ep2 = 'https://wingstopmexico.com/wp-admin/admin-ajax.php?action=asl_load_stores&load_all=1'
    for a in req('GET', ep2).json():
        n = _mxn(a.get('title'))
        try:
            la, lo = float(a['lat']), float(a['lng'])
        except (TypeError, ValueError, KeyError):
            la = lo = None
        hit = any(c[0] == n or (la is not None and hv(la, lo, c[1], c[2]) < 300) for c in cms)
        if not hit and n:
            hit = any(c[1] and set(n.split()) == set(c[0].split()) and la is not None and hv(la, lo, c[1], c[2]) < 3000 for c in cms)
        if hit or (a.get('title') or '').strip() in MX_SAME:
            continue
        out.append(row(country='Mexico', id='asl-' + str(a['id']), name=(a.get('title') or '').strip(), address=a.get('street'), city=a.get('city'),
                       region=a.get('state'), postal_code=a.get('postal_code'), lat=a.get('lat'), lon=a.get('lng'), status='Listed',
                       ownership=INTL_OWN, source='GET ' + ep2 + ' (partner locator; not on ordering CMS)', source_key='mx'))
    return out


def src_qa(prev):
    ep = 'https://www.wingstop.qa/locations'
    q = req('GET', ep).text.replace('\\"', '"')
    out = []
    pat = r'\{"id":(\d+),"documentId":"[^"]+","name":"([^"]+)","slug":"[^"]*","market":"qa","address":"([^"]*)","city":"([^"]*)","phone":[^,]*,"latitude":([\d\.\-]+),"longitude":([\d\.\-]+),"storeStatus":"([^"]*)","openingDate":"?([^",]*)"?'
    for m in re.finditer(pat, q):
        i, nm, ad, ci, la, lo, st, od = m.groups()
        out.append(row(country='Qatar', id=i, name=nm, address=ad.replace('\\n', ', ').replace('\n', ', '), city=ci, lat=la, lon=lo, status=st,
                       open_date='' if od == 'null' else od[:10], ownership=INTL_OWN, source='GET ' + ep + ' (Next.js payload)', source_key='qa'))
    if not out:
        raise RuntimeError('wingstop.qa: page parsed to zero stores (layout change?)')
    return out


AE_CITIES = {'Dubai', 'Sharjah', 'Abu Dhabi', 'Ajman', 'Al Ain', 'Ras Al Khaimah', 'Fujairah', 'Umm Al Quwain', 'RAK'}


def src_ae(prev):
    # 1) ordering platform (guest session, the same one the site sets for any visitor)
    tok = req('POST', 'https://order.wingstop.ae/backend/api/guestLogin', json={'deviceToken': uuid.uuid4().hex}).json()['data']['auth_token']
    br = req('GET', 'https://order.wingstop.ae/backend/api/getBranches', headers={'Authorization': 'Bearer ' + tok}).json()['data']['branches']
    out = []
    for b in br:
        out.append(row(country='United Arab Emirates', id=b['_id'], name=b.get('name'), address=b.get('location'), lat=b.get('lat'), lon=b.get('lng'),
                       status='Listed' if b.get('status') else 'Disabled on ordering platform', ownership=INTL_OWN,
                       source='GET https://order.wingstop.ae/backend/api/getBranches', source_key='ae'))
    # 2) brand site store list: add stores not on the ordering platform
    y = req('GET', 'https://wingstop.ae/store-locations/').text
    t = re.sub(r'<script.*?</script>|<style.*?</style>', '', y, flags=re.S)
    t = html.unescape(re.sub(r'<[^>]+>', '|', t))
    parts = [p.strip() for p in t.split('|') if p.strip()]
    i = parts.index('LOCATIONS', parts.index('Home')) if 'Home' in parts and 'LOCATIONS' in parts else 0
    city, site = '', []
    for k in range(i, len(parts)):
        p = parts[k]
        if p in AE_CITIES:
            city = p
            continue
        if re.match(r'(?i)wing\s?stop\b', p) and k + 2 < len(parts) and re.search(r'\d\s*(AM|PM)|24', parts[k + 1], re.I):
            site.append((p, parts[k + 2], city))
    plat = [r['name'] for r in out]
    for nm, street, c in site:
        if any(name_score(nm, p) > 0 for p in plat):
            continue
        out.append(row(country='United Arab Emirates', id=name_key(nm), name=nm, address=street, city=c, region=c, status='Listed',
                       ownership=INTL_OWN, source='GET https://wingstop.ae/store-locations/ (brand site; not on ordering platform)', source_key='ae'))
    return out


AP_C = {'KSA': 'Saudi Arabia', 'SAUDI ARABIA': 'Saudi Arabia', 'KUWAIT': 'Kuwait', 'BAHRAIN': 'Bahrain'}


def src_apparel(prev):
    ep = 'https://www.apparelgroup.com/en/wingstop/'
    y = req('GET', ep).text
    tb = y[y.find('id="store_search"'):]
    tb = tb[:tb.find('</table>')]
    out, ctry = [], None
    for m in re.finditer(r"<tr[^>]*class=['\"](country-row|stores-row)['\"][^>]*>(.*?)</tr>", tb, re.S):
        cells = [html.unescape(re.sub(r'<[^>]+>', '', c)).strip() for c in re.findall(r'<td[^>]*>(.*?)</td>', m.group(2), re.S)]
        if m.group(1) == 'country-row':
            ctry = AP_C.get((cells[0] if cells else '').upper())
            continue
        if not ctry or len(cells) < 2:
            continue
        label, mall = cells[0], cells[1]
        cp = prev_coords(prev, ctry, 'Wingstop ' + mall)
        out.append(row(country=ctry, id=name_key(mall), name='Wingstop ' + mall, address=mall, city=label.split(',')[0].strip().title(), region=label,
                       lat=cp[0], lon=cp[1], status='Listed', ownership=INTL_OWN + '; partner Apparel Group',
                       source='GET ' + ep + ' (franchisee store list)' + (' ; coords carried from earlier geocode' if cp[0] else ''), source_key='apparel'))
    if not out:
        raise RuntimeError('apparelgroup.com: table parsed to zero stores (layout change?)')
    return out


def prev_coords(prev, ctry, nm):
    k = name_key(nm)
    for r in prev:
        if r['country'] == ctry and r['id'] == k and r['lat']:
            return r['lat'], r['lon']
    return '', ''


def src_fr_valette(prev):
    ep = 'https://www.wingstop.fr/nos-restaurants.html'
    if 'Valette' not in req('GET', ep).text:
        return []
    return [row(country='France', id=name_key('Wingstop La Valette-du-Var'), name='Wingstop La Valette-du-Var', address='28 Avenue de Ste Claire',
                city='La Valette-du-Var', region='Var', postal_code='83160', lat='43.1358361', lon='6.0032076', status='Listed', ownership=INTL_OWN,
                source='GET ' + ep + ' (single-store franchisee site; store named on page)', source_key='fr_valette')]


STATIC = [  # three stores with no live list to read, found on 4 Dec 2026 and marked static
    row(country='Panama', id=name_key('Wingstop Spot 74 (San Francisco)'), name='Wingstop Spot 74 (San Francisco)', address='Mall Spot 74, Calle 74 Este, San Francisco',
        city='Ciudad de Panama', region='Panama', lat='8.991655', lon='-79.505614', status='Listed (third-party listings only)', open_date='2018-06-26',
        ownership=INTL_OWN, source='Static, read 4 Dec 2026 (Wingstop press release 26 Jun 2018; PedidosYa/Waze/Foursquare listings)', source_key='static',
        fetch_status='static (no live store list)'),
    row(country='Panama', id=name_key('Wingstop Tumba Muerto'), name='Wingstop Tumba Muerto', address='Via Ricardo J. Alfaro (Tumba Muerto)', city='Ciudad de Panama',
        region='Panama', lat='9.0012788772583', lon='-79.53294372558594', status='Listed (third-party listings only)', ownership=INTL_OWN,
        source='Static, read 4 Dec 2026 (Overture Maps Places 2026-11-18; Foursquare OS Places)', source_key='static', fetch_status='static (no live store list)'),
    row(country='Mexico', id=name_key('Wingstop Pacífico'), name='Wingstop Pacífico', address='Calle Pacifico', city='Tijuana', region='Baja California',
        lat='32.47505187988281', lon='-116.99395751953125', status='Listed', ownership=INTL_OWN,
        source='Static, read 4 Dec 2026 (Overture Maps Places 2026-11-18, Uberall operator listing; not on wingstopmexico.com locator)',
        source_key='static', fetch_status='static (no live store list)'),
]

SOURCES = [('us', src_us)] + [(k, make_nomnom(k, c, h, f)) for k, c, h, f in NOMNOM] + [(k, make_olo(k, c, h)) for k, c, h in OLO] + \
          [('fr_valette', src_fr_valette), ('id', src_id), ('mx', src_mx), ('qa', src_qa), ('ae', src_ae), ('apparel', src_apparel)]


# ---------------------------------------------------------------- snapshots / diff
def snap_path(d):
    return os.path.join(OUT, f'stores_{d}.csv')


def load(p):
    with open(p, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def prev_snapshot():
    fs = sorted(f for f in glob.glob(os.path.join(OUT, 'stores_????-??-??.csv')) if os.path.basename(f)[7:17] < TODAY)
    return (fs[-1], os.path.basename(fs[-1])[7:17]) if fs else (None, None)


def match(prev, cur, failed):
    """Pair rows by country|id, then by name tokens within the country for name-keyed lists."""
    pk = {(r['country'], r['id']): r for r in prev}
    ck = {(r['country'], r['id']): r for r in cur}
    pairs = [(pk[k], ck[k]) for k in ck if k in pk]
    up = [r for k, r in pk.items() if k not in ck]
    uc = [r for k, r in ck.items() if k not in pk]
    LOOSE = {'United Arab Emirates', 'Saudi Arabia', 'Kuwait', 'Bahrain', 'Panama'}
    for c in list(uc):
        tc = norm_tokens(c['name'])
        best, bs = None, 0
        for p in up:
            if p['country'] != c['country']:
                continue
            tp = norm_tokens(p['name'])
            if c['country'] in LOOSE:
                sc = name_score(c['name'], p['name'])
            else:
                sc = 1 if tc and tp and (tc <= tp or tp <= tc or len(tc & tp) / len(tc | tp) >= 0.5) else 0
            if sc > bs:
                best, bs = p, sc
        if best:
            pairs.append((best, c))
            up.remove(best)
            uc.remove(c)
    gone = [p for p in up if p.get('source_key') not in failed]
    return pairs, uc, gone


def main():
    os.makedirs(OUT, exist_ok=True)
    pp, pdate = prev_snapshot()
    prev = load(pp) if pp else []
    cur, failed, errs = [], set(), []
    for key, fn in SOURCES:
        rows = None
        for attempt in (1, 2):
            try:
                rows = fn(prev)
                if not rows:
                    raise RuntimeError('zero stores returned')
                break
            except Exception as e:
                err = f'{key}: {type(e).__name__}: {str(e)[:150]}'
                if attempt == 1:
                    time.sleep(RETRY_WAIT)
                else:
                    errs.append(err)
                    rows = None
        if rows is None:
            failed.add(key)
            carried = [dict(r, fetch_status=f'carried from {pdate} (source failed {TODAY})') for r in prev if r.get('source_key') == key]
            cur += carried
        else:
            cur += rows
    cur += [dict(r) for r in STATIC]
    # 17 stores Wingstop counts but does not show on its website, mostly delivery kitchens. They are in Exhibit F of the 2026 franchise document
    _sp = os.path.join(HERE, 'offlocator_stores.csv')
    if os.path.exists(_sp):
        _live = {r['store_number'].lstrip('0') for r in cur if r['country'] == 'United States'}
        with open(_sp, encoding='utf-8') as _f:
            for r in csv.DictReader(_f):
                if r['store_number'].lstrip('0') in _live:
                    errs.append(f"off-locator store {r['store_number']} {r['city']} now appears on the locator")
                    continue
                cur.append(dict(r))
    # de-duplicate: Northern Ireland stores appear on both the UK and Ireland sites
    seen, uk_names, out = set(), {r['name'].strip() for r in cur if r['source_key'] == 'uk'}, []
    for r in cur:
        if r['source_key'] == 'ie' and r['country'] == 'United Kingdom' and r['name'].strip() in uk_names:
            continue
        k = (r['country'], r['id'])
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
    cur = out
    cur.sort(key=lambda r: (r['country'] != 'United States', r['country'], r['store_number'], r['name']))
    with open(snap_path(TODAY), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        w.writerows(cur)

    # changes
    ch = []
    if prev:
        pairs, new, gone = match(prev, cur, failed)
        base = lambda r: dict(run_date=TODAY, prev_snapshot=pdate, country=r['country'], store_number=r['store_number'], id=r['id'], name=r['name'], source=r['source'])
        for r in new:
            ch.append(dict(base(r), change='new store', field='', old='', new=r['status'] + (f" (open date {r['open_date']})" if r['open_date'] else '')))
        for r in gone:
            ch.append(dict(base(r), change='closed (gone from list)', field='', old=r['status'], new=''))
        for p, c in pairs:
            if c['fetch_status'] != 'live':
                continue
            if p['status'] != c['status']:
                ch.append(dict(base(c), change='status change', field='status', old=p['status'], new=c['status']))
            if p['open_date'] != c['open_date']:
                ch.append(dict(base(c), change='open-date change', field='open_date', old=p['open_date'], new=c['open_date']))
    cp = os.path.join(OUT, 'changes.csv')
    ccols = ['run_date', 'prev_snapshot', 'change', 'country', 'store_number', 'id', 'name', 'field', 'old', 'new', 'source']
    old = [r for r in load(cp) if r['run_date'] != TODAY] if os.path.exists(cp) else []   # a same-day re-run replaces that day's rows
    with open(cp, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=ccols)
        w.writeheader()
        w.writerows(old + ch)

    # run.log
    us = [r for r in cur if r['country'] == 'United States']
    intl = [r for r in cur if r['country'] != 'United States']
    byc = {}
    for r in intl:
        byc[r['country']] = byc.get(r['country'], 0) + 1
    usst = {}
    for r in us:
        usst[r['status']] = usst.get(r['status'], 0) + 1
    fc = {}
    for c in ch:
        fc[c['change']] = fc.get(c['change'], 0) + 1
    line = (f"{TODAY} | domestic {len(us)} ({', '.join(f'{k} {v}' for k, v in sorted(usst.items()))})"
            f" | international {len(intl)} ({', '.join(f'{k} {v}' for k, v in sorted(byc.items()))})"
            f" | changes vs {pdate or 'none'}: " + (', '.join(f'{k} {v}' for k, v in sorted(fc.items())) or 'none') +
            " | failed sources: " + ('; '.join(errs) + ' (stores carried from last snapshot)' if errs else 'none'))
    with open(os.path.join(OUT, 'run.log'), 'a', encoding='utf-8') as f:
        f.write(line + '\n')
    print(line)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        os.makedirs(OUT, exist_ok=True)
        with open(os.path.join(OUT, 'run.log'), 'a', encoding='utf-8') as f:
            f.write(f"{TODAY} | RUN FAILED: {traceback.format_exc().strip().splitlines()[-1]}\n")
        raise
