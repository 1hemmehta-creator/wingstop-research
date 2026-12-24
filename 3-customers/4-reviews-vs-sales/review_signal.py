"""Does the number of reviews track Wingstop's reported same-store sales?

  python review_signal.py doordash
  python review_signal.py google

The raw count is no use, because DoorDash and Google themselves grew. So Wingstop is measured against the competitors in the same states.

1. Same stores only: open at least 13 months before the start of the same quarter a year earlier.
   On Google a store must also have been reviewed before that quarter, because a new listing collects years of ratings late.
2. Growth in Wingstop's reviews on that quarter a year earlier, over the states where both sides have at least 20 reviews to compare with.
3. The competitors' growth in the same states, each state weighted by Wingstop's own reviews there a year earlier.
4. Signal = (1 + Wingstop growth) / (1 + competitor growth) - 1, set next to the reported number.

Output: data/reviews/signal_doordash.csv or signal_google.csv
"""
import os, sys
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'shared'))
import common

CFG = common.load_config()
DATA = CFG['paths']['data_dir']


def load(platform):
    """One row per review: store, brand, quarter."""
    files = ['signed_in/doordash_reviews.jsonl'] if platform == 'doordash' else ['reviews/google.jsonl', 'reviews/google_comps.jsonl']
    store, brand, month = [], [], []
    for f in files:
        for r in common.read_jsonl(os.path.join(DATA, f)):
            store.append(sys.intern(r['store'])), brand.append(sys.intern(r['brand'])), month.append(sys.intern(r['date'][:7]))
    d = pd.DataFrame({'store': store, 'brand': brand, 'month': month})
    d['quarter'] = d.month.map({m: pd.Period(m, 'M').asfreq('Q') for m in set(month)})
    return d


def same_stores(d, stores, q, rated_before):
    """Reviews by state in quarter q and a year earlier, for stores open in both.
    A store with no known opening date counts only if it already had a review more than five quarters before."""
    p = q - 4
    n = d[d.quarter.isin([p, q])].groupby(['store', 'quarter']).size().unstack(fill_value=0).reindex(columns=[p, q], fill_value=0)
    n['opened'] = pd.to_datetime(n.index.map(lambda s: stores[s]['open_date'] or None if s in stores else None), errors='coerce')
    n['state'] = n.index.map(lambda s: stores[s]['state'] if s in stores else None)
    n['first'] = d.groupby('store').quarter.min().reindex(n.index)
    old = n.opened <= p.start_time - pd.DateOffset(months=13)
    unknown = n.opened.isna() & (n['first'] <= p - 5)
    n = n[(old | unknown) & ((not rated_before) | (n['first'] < p))]
    return n.dropna(subset=['state']).groupby('state')[[p, q]].sum()


def signal(d, stores, reported, rated_before):
    wing, comp = d[d.brand == 'Wingstop'], d[d.brand != 'Wingstop']
    rows = []
    for name, sales in reported.items():
        q = pd.Period(name, 'Q')
        p = q - 4
        a, b = same_stores(wing, stores, q, rated_before), same_stores(comp, stores, q, rated_before)
        a, b = a.align(b, join='inner', axis=0)
        k = (a[p] >= 20) & (b[p] >= 20)
        a, b = a[k], b[k]
        if len(a) < 5:
            continue
        ours = a[q].sum() / a[p].sum() - 1
        theirs = (a[p] / a[p].sum() * (b[q] / b[p] - 1)).sum()
        rows.append(dict(quarter=name, states=len(a), wingstop_growth=ours * 100, competitor_growth=theirs * 100,
                         signal=((1 + ours) / (1 + theirs) - 1) * 100, reported_same_store_sales=sales))
    return pd.DataFrame(rows)


def main(platform):
    stores = {s['key']: s for s in common.wingstops() + common.competitors()}
    reported = pd.read_csv(os.path.join(HERE, 'reported_same_store_sales.csv'), index_col='quarter').iloc[:, 0]
    out = signal(load(platform), stores, reported, platform == 'google')
    out.round(1).to_csv(os.path.join(common.out_dir(CFG, 'reviews'), f'signal_{platform}.csv'), index=False)
    print(out.round(1).to_string(index=False))
    print(f'correlation with reported same-store sales: {np.corrcoef(out.signal, out.reported_same_store_sales)[0, 1]:.2f} over {len(out)} quarters')


if __name__ == '__main__':
    main(sys.argv[1]) if len(sys.argv) > 1 else print(__doc__)
