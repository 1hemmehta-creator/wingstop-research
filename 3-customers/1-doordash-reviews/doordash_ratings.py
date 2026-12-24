"""Find every Wingstop on DoorDash and save its number of ratings each day. No sign-in needed.

  python doordash_ratings.py            Wingstop
  python doordash_ratings.py --comps    the competitor stores

1. DoorDash publishes a list of its city pages for each restaurant chain. Each city page lists every store of that chain in the city with
   its DoorDash number.
2. A number is kept only if DoorDash's own map point is within 0.5 km of the store, or the street number and city are the same.
3. For each store, the call that fills the store page returns the number of ratings, the number of written reviews, the average, and
   how many people gave one, two, three, four and five stars.

Output: data/doordash/store_ids.csv and data/doordash/ratings_YYYY-MM-DD.csv
"""
import csv, json, os, re, sys, urllib.parse
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'shared'))
import common
from common import km

CFG = common.load_config()
OUT = common.out_dir(CFG, 'doordash')
IDS = os.path.join(OUT, 'store_ids.csv')
NAMES = CFG['doordash_names']                                # how each chain's page address starts on DoorDash, for example popeyes
NET = common.Net(CFG, 'doordash')
QUERY = open(os.path.join(HERE, 'storepage_feed.graphql'), encoding='utf-8').read()


def street_number(address):
    m = re.match(r'\s*(\d+)', address or '')
    return m.group(1) if m else None


def same_store(s, lat, lon, address):
    n = street_number(s['address'])
    near = lat is not None and km(s['lat'], s['lon'], lat, lon) <= 0.5
    same = n and re.search(rf'(^|\D){n}(\D|$)', address or '') and s['city'].lower() in (address or '').lower()
    return bool(near or same)


# ------------------------------------------------------------------ the store page call
def store_page(store_id):
    head = {'content-type': 'application/json', 'origin': 'https://www.doordash.com', 'referer': f'https://www.doordash.com/store/{store_id}/',
            'apollographql-client-name': '@doordash/app-consumer-production-ssr-client', 'x-channel-id': 'marketplace', 'x-experience-id': 'doordash'}
    body = {'operationName': 'storepageFeed', 'query': QUERY,
            'variables': {'storeId': str(store_id), 'menuId': None, 'isMerchantPreview': False, 'fulfillmentType': 'Delivery', 'cursor': None,
                          'scheduledTime': None, 'entryPoint': 'External'}}
    x = NET.req('POST', 'https://www.doordash.com/graphql/storepageFeed?operation=storepageFeed', json=body, headers=head)
    return read_page((x.json().get('data') or {}).get('storepageFeed') or {})


def read_page(feed):
    top = feed.get('storeHeader') or {}
    a = top.get('address') or {}
    c = (feed.get('reviewPreview') or {}).get('consumerReviewData') or {}
    star = {x.get('starsRating'): x.get('ratingCount') for x in c.get('starsRatingCount') or []}
    return dict(name=top.get('name'), address=a.get('displayAddress'), lat=float(a['lat']) if a.get('lat') else None, lon=float(a['lng']) if a.get('lng') else None,
                ratings=c.get('numRatings'), written_reviews=c.get('numReviews'), average=c.get('avgRating'),
                **{f'stars_{i}': star.get(f'{w}_STARS_RATING') for i, w in enumerate(('ONE', 'TWO', 'THREE', 'FOUR', 'FIVE'), 1)})


# ------------------------------------------------------------------ store ids
def slug(city, state):
    return re.sub(r'[^a-z0-9]+', '-', city.lower().replace("'", '')).strip('-') + '-' + state.lower()


def city_pages(brands):
    """{city: [(chain page name, address)]} from DoorDash's own sitemap."""
    pages = {}
    pat = re.compile(r'<loc>(https://www\.doordash\.com/city/([^/]+)/b/((?:' + '|'.join(sorted({NAMES[b] for b in brands})) + r')[a-z0-9-]*)/)</loc>')
    index = NET.req('GET', 'https://www.doordash.com/sitemap-city_business-doordash-index.xml').text
    for u in re.findall(r'<loc>(.*?)</loc>', index):
        for page, city, name in pat.findall(NET.req('GET', u, timeout=120).text):
            pages.setdefault(re.sub(r'[^a-z0-9]+', '-', urllib.parse.unquote(city).lower().replace("'", '')).strip('-'), []).append((name, page))
    return pages


def read_city(html):
    """[(DoorDash id, street)] for every store on a city page."""
    out = []
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        if '"ItemList"' in block:
            j = json.loads(block)
            for g in j.get('@graph') or [j]:
                for it in g.get('itemListElement') or []:
                    item = it.get('item') or {}
                    m = re.search(r'-(\d+)/?$', item.get('url') or '')
                    if m:
                        out.append((m.group(1), (item.get('address') or {}).get('streetAddress') or ''))
    return out


def find_ids(todo):
    pages, left, new = city_pages({s['brand'] for s in todo}), {s['key']: s for s in todo}, []
    for city in sorted({slug(s['city'], s['state']) for s in todo}):
        for name, page in pages.get(city, []):
            for dd_id, street in read_city(NET.req('GET', page, gap=6).text):
                for s in [s for s in left.values() if name.startswith(NAMES[s['brand']]) and street_number(s['address']) == street_number(street)]:
                    p = store_page(dd_id)
                    if same_store(s, p['lat'], p['lon'], p['address']):
                        new.append(dict(store=s['key'], doordash_id=dd_id))
                        del left[s['key']]
                        break
    print(f'{len(new)} new ids, {len(left)} stores not found on DoorDash')
    return new


def main():
    S = common.competitors() if '--comps' in sys.argv else common.wingstops()
    ids = {r['store']: r['doordash_id'] for r in common.read_csv(IDS)} if os.path.exists(IDS) else {}
    missing = [s for s in S if s['key'] not in ids]
    if missing:
        ids.update({r['store']: r['doordash_id'] for r in find_ids(missing)})
        common.write_csv(IDS, ['store', 'doordash_id'], [dict(store=k, doordash_id=v) for k, v in ids.items()])
    f = os.path.join(OUT, f'ratings_{common.TODAY}.csv')
    done = {r['store'] for r in common.read_csv(f)} if os.path.exists(f) else set()
    cols = ['date', 'store', 'doordash_id', 'ratings', 'written_reviews', 'average', 'stars_1', 'stars_2', 'stars_3', 'stars_4', 'stars_5']
    with open(f, 'a', encoding='utf-8', newline='') as h:
        w = csv.DictWriter(h, cols, extrasaction='ignore')
        if not done:
            w.writeheader()
        for s in S:
            if s['key'] in ids and s['key'] not in done:
                w.writerow(dict(store_page(ids[s['key']]), date=common.TODAY, store=s['key'], doordash_id=ids[s['key']]))
                h.flush()


if __name__ == '__main__':
    main()
