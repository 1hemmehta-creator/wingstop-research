"""Past delivery prices, from saved copies of Uber Eats store pages, and how much dearer delivery is than ordering from Wingstop.

  python delivery_prices.py fetch stores.csv --calls N      columns: store, url (the store's Uber Eats page)
  python delivery_prices.py markup delivery.csv own.csv     columns: store, item, date, price

Uber Eats writes the whole menu with prices into each store page as plain data, and the Internet Archive has saved many of those pages
since 2021. The archive is a free charity that blocks heavy users, so this makes one request every 30 seconds and stops if refused.
Output: data/prices/delivery_prices.jsonl. Every price comes from a dated page. Nothing is filled in between two dates.
"""
import json, os, re, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'shared'))
import common

CFG = common.load_config()


def items(html):
    """Return (meta, [(section, name, description, price)]) from Uber Eats style JSON-LD hasMenu."""
    meta, out = {}, []
    for m in re.finditer(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S):
        try: j = json.loads(m.group(1))
        except Exception: continue
        for node in (j if isinstance(j, list) else [j]):
            if not isinstance(node, dict): continue
            if node.get('address') and not meta:
                a = node.get('address') or {}
                if isinstance(a, dict):
                    meta = {'name': node.get('name', ''), 'street': a.get('streetAddress', ''), 'city': a.get('addressLocality', ''),
                            'state': a.get('addressRegion', ''), 'zip': str(a.get('postalCode', ''))[:5]}
            menu = node.get('hasMenu') or node.get('menu')
            for mn in (menu if isinstance(menu, list) else [menu] if menu else []):
                if not isinstance(mn, dict): continue
                for sec in (mn.get('hasMenuSection') or []):
                    if not isinstance(sec, dict): continue
                    sn = sec.get('name', '')
                    for it in (sec.get('hasMenuItem') or []):
                        if not isinstance(it, dict) or not it.get('name'): continue
                        off = it.get('offers') or {}
                        off = off[0] if isinstance(off, list) and off else off
                        pr = off.get('price') if isinstance(off, dict) else None
                        val = None
                        if pr not in (None, ''):
                            s = str(pr)
                            try: val = float(s) if '.' in s else float(s) / 100.0
                            except Exception: val = None
                        out.append((sn, it['name'].strip(), (it.get('description') or '').strip(), val))
    return meta, out


def is_menu(rows):
    """A page counts as a menu when it lists at least 8 different items once piece counts are collapsed."""
    return len({re.sub(r'\d+', '', r[1]).strip().lower() for r in rows}) >= 8


def fetch(path):
    """One saved copy per store and quarter: the one nearest to the middle of the quarter, and no more than 45 days from it."""
    file = common.Checkpoint(os.path.join(common.out_dir(CFG, 'prices'), 'delivery_prices.jsonl'))
    net = common.Net(CFG, 'archive', impersonate=None)
    quarters = pd.period_range(CFG['window']['start_quarter'], pd.Timestamp.now(), freq='Q')
    jobs = [(r['store'], r['url'], q) for r in common.read_csv(path) for q in quarters]
    todo = [j for j in jobs if f'{j[0]}|{j[2]}' not in file.done]
    common.confirm_calls('the Internet Archive', 2 * len(todo))
    for n, (store, url, q) in enumerate(todo):
        when, page = common.archive_nearest(net, url, (q.start_time + pd.Timedelta(days=45)).strftime('%Y%m%d'))
        meta, rows = items(page) if page else ({}, [])
        if is_menu(rows):
            file.add(dict(store=store, date=str(when)[:8], section=a, item=b, description=c, price=p, url=url) for a, b, c, p in rows)
        file.mark(f'{store}|{q}')
        common.status(CFG, 'delivery_prices', 'pages', n + 1, len(todo), net.t0)


def markup(app, own, near=45):
    """Delivery price over Wingstop's own price for the same item in the same store. Wingstop's price must be known for that date:
    either it is the same before and after, or it was read within 45 days."""
    for d in (app, own):
        d['date'] = pd.to_datetime(d.date)
        d['key'] = d.store.astype(str) + '|' + d.item
    u = app[app.key.isin(set(own.key)) & (app.price > 0)].sort_values('date')
    o = own[own.price > 0].sort_values('date')
    b = pd.merge_asof(u, o[['key', 'date', 'price']].rename(columns={'price': 'before', 'date': 'db'}), left_on='date', right_on='db', by='key', direction='backward')
    x = pd.merge_asof(b, o[['key', 'date', 'price']].rename(columns={'price': 'after', 'date': 'da'}), left_on='date', right_on='da', by='key', direction='forward')
    gb, ga = (x.date - x.db).dt.days.fillna(9e9), (x.da - x.date).dt.days.fillna(9e9)
    same = (x.before - x.after).abs() < 0.005
    x['own'] = np.where(same, x.before, np.where(np.minimum(gb, ga) <= near, np.where(gb <= ga, x.before, x.after), np.nan))
    x = x.dropna(subset=['own'])
    x['ratio'] = x.price / x.own
    x['half'] = x.date.dt.year.astype(str) + np.where(x.date.dt.month <= 6, 'H1', 'H2')
    st = x.groupby(['half', 'store']).ratio.median().reset_index()
    return st.groupby('half').ratio.agg(stores='size', markup='median').round(3)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a and a[0] == 'fetch':
        fetch(a[1])
    elif a and a[0] == 'markup':
        print(markup(pd.read_csv(a[1]), pd.read_csv(a[2])).to_string())
    else:
        print(__doc__)
