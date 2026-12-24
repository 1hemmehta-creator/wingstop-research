"""Every Reddit post and comment that names Wingstop since January 2020, from Arctic Shift, a free public archive of Reddit.

  python reddit_pull.py

1. Every post and comment in the Wingstop subreddits, one week at a time.
2. In the other subreddits listed in shared/settings.yaml, every post and comment that names Wingstop, one month at a time.
3. The whole comment thread under every post that names Wingstop.
The list of subreddits is the same for every year, so one year can be compared with the next.

Output: data/reddit/posts.jsonl and data/reddit/comments.jsonl
"""
import datetime as dt, os, re, time
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'shared'))
import common
from common import Checkpoint

CFG = common.load_config()
AS = 'https://arctic-shift.photon-reddit.com/api'
R = CFG['reddit']
RX = re.compile(R['name_regex'], re.I)
UTC = dt.timezone.utc
FLOOR = dt.date.fromisoformat(str(CFG['window']['floor_date']))
OUT = common.out_dir(CFG, 'reddit')
COM, POST = Checkpoint(os.path.join(OUT, 'comments.jsonl'), 'id'), Checkpoint(os.path.join(OUT, 'posts.jsonl'), 'id')
NET = common.Net(CFG, 'reddit', impersonate=None)


def ts(x):
    try:
        return int(float(x))
    except Exception:
        return 0


def months():
    out, d = [], FLOOR
    today = dt.datetime.now(UTC).date()
    while d <= today:
        n = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        a = int(dt.datetime(d.year, d.month, 1, tzinfo=UTC).timestamp())
        b = min(int(dt.datetime(n.year, n.month, 1, tzinfo=UTC).timestamp()), int(time.time()))
        out.append((f"{d:%Y-%m}", a, b))
        d = n
    return out


def flatten(children, depth, out, more):
    for c in children or []:
        if c.get("kind") == "more":
            more.extend((c.get("data") or {}).get("children") or [])
            continue
        d = c.get("data") or {}
        if "id" not in d:
            continue
        out[d["id"]] = (d, depth)
        rep = d.get("replies")
        if isinstance(rep, dict):
            flatten((rep.get("data") or {}).get("children"), depth + 1, out, more)


def ask(path, p):
    """-> (kind, rows). A 422 means the window is too heavy: the caller splits it. 403 or 429 raises Blocked."""
    x = NET.req('GET', AS + path, ok=(200, 400, 404, 422), params=p, timeout=120)
    if x.status_code == 422:
        return 'heavy', []
    return ('ok', x.json().get('data') or []) if x.status_code == 200 else ('bad', [])


def com_row(c, route, title=None):
    return {'id': 't1_' + c['id'], 'route': route, 'sub': c.get('subreddit'), 'author': c.get('author'), 'created_utc': ts(c.get('created_utc')),
            'link_id': c.get('link_id'), 'parent_id': c.get('parent_id'), 'score': c.get('score'), 'thread_title': title, 'body': c.get('body') or ''}


def post_row(p, route):
    return {'id': 't3_' + p['id'], 'route': route, 'sub': p.get('subreddit'), 'author': p.get('author'), 'created_utc': ts(p.get('created_utc')),
            'num_comments': p.get('num_comments'), 'score': p.get('score'), 'title': p.get('title') or '', 'selftext': p.get('selftext') or ''}


def pages(path, p, a, b, keep):
    """Walk one window oldest first, 100 a page. Returns rows written, or None when the window was refused."""
    after, n, seen = a, 0, set()
    while True:
        kind, data = ask(path, dict(p, after=after, before=b, limit=100, sort='asc'))
        if kind != 'ok':
            return None
        fresh = [z for z in data if z.get('id') not in seen]
        seen.update(z['id'] for z in fresh)
        n += keep(fresh)
        if len(data) < 100 or not fresh:
            return n
        after = max(ts(z.get('created_utc')) for z in data) - 1


def windows(path, p, keep, label, whole_month):
    """Month by month. A refused month is tried once as weeks; a refused week is logged and left blank, never counted as zero."""
    for m, a, b in months():
        key = f'{label}|{m}'
        if key in COM.done:
            continue
        if not whole_month or pages(path, p, a, b, keep) is None:
            w = a
            while w < b:
                if pages(path, p, w, min(w + 7 * 86400, b), keep) is None:
                    print('NOT FILLED', label, m, 'week from', dt.datetime.fromtimestamp(w, UTC).date())
                w += 7 * 86400
        COM.mark(key)


def tree(tid, title):
    kind, data = ask('/comments/tree', {'link_id': tid, 'limit': 9999})
    if kind != 'ok':
        return
    got, more = {}, []
    flatten(data, 0, got, more)
    COM.add(com_row(c, 'tree', title) for c, _ in got.values())
    if more:            # the tree was cut: top up from the flat search
        pages('/comments/search', {'link_id': tid}, int(dt.datetime(2005, 1, 1, tzinfo=UTC).timestamp()), int(time.time()),
              lambda z: COM.add(com_row(c, 'tree top-up', title) for c in z))


def main():
    word, t0 = R['search_word'], time.time()
    subs = [(s, True) for s in R['own_subs']] + [(s, False) for s in R['other_subs'].split()]
    for n, (sub, own) in enumerate(subs):
        common.status(CFG, 'reddit', 'r/' + sub, n, len(subs), t0, f'{NET.calls} calls, {len(COM.seen)} comments, {len(POST.seen)} posts')
        windows('/posts/search', dict({'subreddit': sub}, **({} if own else {'query': word})), lambda z: POST.add(post_row(p, 'sub') for p in z), f'p|{sub}', True)
        windows('/comments/search', dict({'subreddit': sub}, **({} if own else {'body': word})), lambda z: COM.add(com_row(c, 'sub') for c in z), f'c|{sub}', not own)
    threads = [p for p in common.read_jsonl(POST.path) if p['num_comments'] and RX.search(p['title'] + ' ' + p['selftext'])]
    for n, p in enumerate(threads):
        if 'tree|' + p['id'] not in COM.done:
            tree(p['id'][3:], p['title'])
            COM.mark('tree|' + p['id'])
        if n % 25 == 0:
            common.status(CFG, 'reddit', 'threads', n, len(threads), t0)
    by = {}
    for c in common.read_jsonl(COM.path):
        y = dt.datetime.fromtimestamp(c['created_utc'], UTC).year
        by[y] = by.get(y, 0) + 1
    print('comments by year', dict(sorted(by.items())))


if __name__ == '__main__':
    main()
