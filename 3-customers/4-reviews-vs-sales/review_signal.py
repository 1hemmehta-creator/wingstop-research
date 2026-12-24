"""Does the number of reviews track Wingstop's reported same-store sales?

  python review_signal.py doordash
  python review_signal.py google
  python review_signal.py average      after the other two

The raw count is no use, because DoorDash and Google themselves changed. So Wingstop is measured against the competitors in the same states.

1. Google only: take out every store that ran a review promotion, for Wingstop and the competitors alike, and take out Chick-fil-A.
2. Same stores only: open at least 13 months before the start of the same quarter a year earlier.
   On Google a store must also have been rated before that quarter, because a new listing collects years of ratings late.
3. Growth in Wingstop's reviews on that quarter a year earlier, over the states where both sides have at least 20 reviews to compare with.
4. The competitors' growth in the same states, each state weighted by Wingstop's own reviews there a year earlier.
5. Signal = (1 + Wingstop growth) / (1 + competitor growth) - 1, set next to the reported number.

Output: data/reviews/signal_doordash.csv, signal_google.csv and signal_average.csv
"""
import os, sys
import numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'shared'))
import common

CFG = common.load_config()
DATA = CFG['paths']['data_dir']
BREAK = ['2023Q3', '2023Q4']      # a year earlier, DoorDash had only just started to push written reviews


def load(platform):
    """One row per review: store, brand, quarter, five stars or not. Also the date of each store's first review."""
    files = ['signed_in/doordash_reviews.jsonl'] if platform == 'doordash' else ['reviews/google.jsonl', 'reviews/google_comps.jsonl']
    store, brand, month, five, first = [], [], [], [], {}
    for f in files:
        for r in common.read_jsonl(os.path.join(DATA, f)):
            s, day = sys.intern(r['store']), r['date'][:10]
            store.append(s), brand.append(sys.intern(r['brand'])), month.append(sys.intern(day[:7])), five.append(r['stars'] == 5)
            if day < first.get(s, '9999'):
                first[s] = day
    d = pd.DataFrame({'store': store, 'brand': brand, 'month': month, 'five': five})
    d['quarter'] = d.month.map({m: pd.Period(m, 'M').asfreq('Q') for m in set(month)})
    return d, first


def store_list(platform, first):
    """State and opening date of each store. stores_doordash.csv and stores_google.csv hold the ones I used.
    A store that is not in them comes from the store trackers, and one with no opening date gets the date of its first review."""
    known = {s['key']: (s['state'], s['open_date']) for s in common.wingstops() + common.competitors()}
    used = pd.read_csv(os.path.join(HERE, f'stores_{platform}.csv'), dtype=str, keep_default_na=False)
    known.update({s: (state, opened) for s, state, opened in zip(used.store, used.state, used.opened)})
    return pd.DataFrame({s: (known.get(s, ('', ''))[0], pd.Timestamp(known.get(s, ('', ''))[1] or day)) for s, day in first.items()},
                        index=['state', 'opened']).T


def promotion_stores(d, points=25):
    """Stores where the share of five-star ratings rose by 25 points or more over the store's own 2023 share, in any quarter from 2024 on.
    I read that as a promotion for ratings, so the count says nothing about demand. Both periods need 20 ratings."""
    d = d[d.quarter >= pd.Period('2023Q1', 'Q')]
    base = d[d.quarter.dt.year == 2023].groupby('store').five.agg(['mean', 'size'])
    base = base[base['size'] >= 20]['mean']
    later = d[d.quarter.dt.year >= 2024].groupby(['store', 'quarter']).five.agg(['mean', 'size']).reset_index()
    later = later[later['size'] >= 20]
    return set(later[later['mean'] - later.store.map(base) >= points / 100].store)


def prepare(d):
    """Reviews per store and quarter, and each store's first quarter."""
    return d.groupby(['store', 'quarter']).size().unstack(fill_value=0), d.groupby('store').quarter.min()


def same_stores(counts, first, stores, q, rated_before):
    """Reviews by state in quarter q and a year earlier, for stores open in both."""
    p = q - 4
    n = counts.reindex(columns=[p, q], fill_value=0).join(stores)
    keep = pd.to_datetime(n.opened) <= p.start_time - pd.DateOffset(months=13)
    if rated_before:
        keep &= first < p
    n = n[keep & (n.state != '')]
    return n.groupby('state')[[p, q]].sum()


def signal(d, stores, reported, rated_before):
    wing, comp = prepare(d[d.brand == 'Wingstop']), prepare(d[d.brand != 'Wingstop'])
    rows = []
    for name, sales in reported.items():
        q = pd.Period(name, 'Q')
        p = q - 4
        a, b = same_stores(*wing, stores, q, rated_before), same_stores(*comp, stores, q, rated_before)
        a, b = a.align(b, join='inner', axis=0)
        k = (a[p] >= 20) & (b[p] >= 20)
        a, b = a[k], b[k]
        if len(a) < 3:
            continue
        ours = a[q].sum() / a[p].sum() - 1
        theirs = (a[p] / a[p].sum() * (b[q] / b[p] - 1)).sum()
        rows.append(dict(quarter=name, states=len(a), wingstop_growth=ours * 100, competitor_growth=theirs * 100,
                         signal=((1 + ours) / (1 + theirs) - 1) * 100, reported_same_store_sales=sales))
    return pd.DataFrame(rows)


def main(platform):
    folder = common.out_dir(CFG, 'reviews')
    if platform == 'average':
        a, b = [pd.read_csv(os.path.join(folder, f'signal_{x}.csv')) for x in ('doordash', 'google')]
        out = a.merge(b[['quarter', 'signal']], on='quarter', suffixes=('_doordash', '_google'))
        out['signal'] = (out.signal_doordash + out.signal_google) / 2
        out = out[['quarter', 'signal_doordash', 'signal_google', 'signal', 'reported_same_store_sales']]
    else:
        d, first = load(platform)
        if platform == 'google':
            d = d[d.brand != 'Chick-fil-A']
            out_stores = promotion_stores(d)
            wing = sum('|' not in s for s in out_stores)
            print(f'stores that ran review promotions, taken out: {wing} Wingstops and {len(out_stores) - wing} competitors')
            d = d[~d.store.isin(out_stores)]
        reported = pd.read_csv(os.path.join(HERE, 'reported_same_store_sales.csv'), index_col='quarter').iloc[:, 0]
        out = signal(d, store_list(platform, first), reported, platform == 'google')
    out.round(3).to_csv(os.path.join(folder, f'signal_{platform}.csv'), index=False)
    print(out.round(1).to_string(index=False))
    for label, t in (('all quarters', out), ('without Q3 and Q4 2023', out[~out.quarter.isin(BREAK)])):
        print(f'correlation with reported same-store sales, {label}: {np.corrcoef(t.signal, t.reported_same_store_sales)[0, 1]:.2f} over {len(t)}')


if __name__ == '__main__':
    main(sys.argv[1]) if len(sys.argv) > 1 else print(__doc__)
