"""Every Google rating of every Wingstop since January 2020, with the exact time it was left. No sign-in needed.

  python google_reviews.py            Wingstop
  python google_reviews.py --comps    the competitor stores

1. Search Google Maps for the store's name and address, and keep the listing only if its name matches and it is close enough to the store.
2. Ask for that listing's ratings, newest first, 60 at a time, until 2020. This is the call behind the "Google reviews" window on a normal
   Google search page. It returns ratings without any text too, which matters because most people only leave stars.

Output: data/reviews/google.jsonl or google_comps.jsonl, one line per rating. A stopped run carries on where it stopped.
"""
import datetime as dt, html, json, os, re, sys, urllib.parse
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'shared'))
import common

CFG = common.load_config()
NET = common.Net(CFG, 'google')
SINCE = str(CFG['window']['floor_date'])
HEAD = {'referer': 'https://www.google.com/', 'accept-language': 'en-US,en;q=0.9'}


def letters(s):
    return re.sub(r'[^a-z]', '', s.lower())


# ------------------------------------------------------------------ step 1: the store's Google listing
def read_places(text):
    """[(listing id, lat, lon, name)] from a Google Maps search answer."""
    out = []
    for x in json.loads(text[text.index('\n') + 1:])[0][1] or []:
        e = x[14] if isinstance(x, list) and len(x) > 14 and isinstance(x[14], list) else None
        if e and len(e) > 11 and isinstance(e[10], str) and isinstance(e[9], list):
            out.append((e[10], e[9][2], e[9][3], e[11] or ''))
    return out


def find_listing(s, taken, max_km):
    """The closest listing with the right name. One listing can belong to one store only."""
    for q in (f"{s['brand']} {s['address']} {s['city']} {s['state']} {s['zip']}", f"{s['brand']} {s['city']} {s['state']} {s['zip']}"):
        x = NET.req('GET', 'https://www.google.com/search?tbm=map&hl=en&gl=us&q=' + urllib.parse.quote(q.replace('#', ' ')), headers=HEAD)
        near = sorted((common.km(s['lat'], s['lon'], a, o), i) for i, a, o, name in read_places(x.text)
                      if i not in taken and a is not None and letters(s['brand'])[:8] in letters(name))
        if near and near[0][0] <= max_km:
            return near[0][1]
    return None


# ------------------------------------------------------------------ step 2: its ratings
def ratings_url(listing, next_page=None):
    p = ('[null,[null,null,null,null,null,null,null,null,null,[null,2,null,null,null,null,null,null,null,60,null,["%s"],'
         'null,null,null,null,[1,1,null,[[3],[4],[5],[6],[7]]],null,null,%s,null,null,null,0]]]') % (listing, json.dumps(next_page))
    return ('https://www.google.com/httpservice/web/PrivateLocalSearchUiDataService/GetLocalBoqProxy?gl=us&hl=en&reqpld='
            + urllib.parse.quote(p, safe='[],:') + '&msc=gwsrpc&opi=89978449')


def read_ratings(text):
    """([{id, date, stars, text}], next page or None)"""
    text = text.lstrip('\ufeff \r\n\t')
    if not text.startswith(")]}'"):
        raise ValueError('Google answered with something that is not a list of ratings')
    j = json.loads(text[text.index('\n') + 1:])
    block = j[1][10] if len(j) > 1 and j[1] and len(j[1]) > 10 else None
    if block is None:
        return [], None
    rows = []
    for r in block[2] or []:
        when = dt.datetime.fromtimestamp(int(r[2][2]) / 1000, dt.timezone.utc)
        words = re.sub(r'<br\s*/?>', '\n', (r[27] if len(r) > 27 else '') or '')
        rows.append({'id': r[5], 'date': when.strftime('%Y-%m-%dT%H:%M:%SZ'), 'stars': r[1], 'text': html.unescape(words).strip()})
    return rows, block[6] if len(block) > 6 else None


def main():
    comps = '--comps' in sys.argv
    stores = common.competitors() if comps else common.wingstops()
    out = common.out_dir(CFG, 'reviews')
    file = common.Checkpoint(os.path.join(out, 'google_comps.jsonl' if comps else 'google.jsonl'), 'id')
    listings = common.Checkpoint(os.path.join(out, 'google_listings.jsonl'), 'store')
    taken = {r['listing'] for r in common.read_jsonl(listings.path)}
    for n, s in enumerate(stores):
        if s['key'] in file.done:
            continue
        listing = find_listing(s, taken, 0.3 if comps else 1.5)
        if listing:
            taken.add(listing)
            listings.add([{'store': s['key'], 'listing': listing}])
            page, empty = None, True
            while empty or page:
                rows, page = read_ratings(NET.req('GET', ratings_url(listing, page), headers=HEAD).text)
                file.add(dict(r, store=s['key'], brand=s['brand']) for r in rows if r['date'] >= SINCE)
                empty = False
                if not rows or rows[-1]['date'] < SINCE:
                    break
        else:
            print('no Google listing found for', s['key'], s['address'], s['city'], s['state'])
        file.mark(s['key'])
        common.status(CFG, 'google_reviews', 'stores', n + 1, len(stores), NET.t0, f'{len(file.seen):,} ratings')


if __name__ == '__main__':
    main()
