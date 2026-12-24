"""Takes out white space areas where a Wingstop cannot or would not open, and groups the rest by size.

  python site_tests.py

An area is taken out if any of these is true:
  banned     the town limits chain restaurants (formula_business_towns.csv) and has no Wingstop, or it is one of San Francisco's
             neighbourhood shopping streets, which have the same kind of rule
  affluent   the share of households above $200,000 is higher than in 95% of the areas Wingstop has chosen so far
  avoided    a town of 50,000 or more, in a metro where Wingstop is already present, where it has no store
  no_site    fewer than four shopping or commercial plots of 2,000 square metres that no existing store's area already covers, and no
             competitor in the area. If a competitor trades there, a store can open there

Input:  data/whitespace/areas.csv from white_space.py
Output: data/whitespace/pipeline.csv, with one yes or no column for each test
"""
import csv, json, os, sys
import numpy as np, pandas as pd, shapely
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'shared'))
sys.path.insert(0, os.path.join(HERE, '..', '3-catchments'))
import common, people, catchments
from people import CFG, IN

OUT = common.out_dir(CFG, 'whitespace')


def share_above_200k(areas, find, block_group, pop):
    """Households above $200,000 as a share of all, by block group, each counted by the part of its people living inside the area."""
    acs = pd.read_csv(os.path.join(IN, 'acsdt5y2024-b19001.dat'), sep='|', usecols=['GEO_ID', 'B19001_E001', 'B19001_E017'], dtype=str)
    acs = acs[acs.GEO_ID.str.startswith('1500000US')]
    every, rich = (pd.to_numeric(acs[c], errors='coerce').fillna(0).to_numpy() for c in ('B19001_E001', 'B19001_E017'))
    at = pd.Series(np.arange(len(acs)), index=acs.GEO_ID.str[-12:].values).reindex(block_group).fillna(-1).astype(int).to_numpy()
    total = np.bincount(at[at >= 0], weights=pop[at >= 0], minlength=len(acs))
    out = []
    for a in areas:
        i = find(a)
        i = i[(at[i] >= 0) & (pop[i] > 0)]
        g, n = np.unique(at[i], return_inverse=True)
        part = np.bincount(n, weights=pop[i], minlength=len(g)) / total[g]
        out.append((part * rich[g]).sum() / max((part * every[g]).sum(), 1e-9) if len(g) else np.nan)
    return np.array(out)


def towns(W, find, pop, county, stores):
    """The town each area sits in: its population, metro area, and how many Wingstops it has. -1 is an area outside any town."""
    import shapefile
    r = shapefile.Reader(os.path.join(IN, 'cb_2024_us_place_500k.zip'))
    shapes = [shapely.geometry.shape(s.__geo_interface__) for s in r.shapes()]
    t = pd.DataFrame([(x['NAME'], x['STUSPS']) for x in r.records()], columns=['name', 'state'])
    town, metro = np.full(len(W), -1), pd.read_csv(os.path.join(IN, 'metro_areas.csv'), dtype=str).set_index('county').metro
    i, p = shapely.STRtree(shapes).query(shapely.points(W.lon.values, W.lat.values), predicate='within')
    town[i] = p
    t = t.loc[np.unique(p)].copy()
    for p in t.index:
        i = find(shapes[p])
        c, n = np.unique(county[i], return_inverse=True)
        by_county = np.bincount(n, weights=pop[i])
        t.loc[p, 'pop'] = by_county.sum()
        t.loc[p, 'metro'] = metro.get(c[by_county.argmax()]) if len(c) else None
        t.loc[p, 'wingstops'] = shapely.contains_xy(shapes[p], stores[:, 1], stores[:, 0]).sum()
    return town, t, metro


def main():
    from scipy.spatial import cKDTree
    S = pd.DataFrame(common.wingstops())
    stores, W = catchments.load_areas(S.key), pd.read_csv(os.path.join(OUT, 'areas.csv'), dtype={'id': str})
    saved = {j['key']: j['g'] for j in common.read_jsonl(os.path.join(OUT, 'drive_areas.jsonl'))}
    areas = np.array([shapely.from_geojson(json.dumps(saved[i])) for i in W.id], dtype=object)
    b = pd.read_parquet(os.path.join(IN, 'blocks_2020.parquet'))
    lat, lon, pop, county = b.lat.to_numpy(), b.lon.to_numpy(), b['pop'].to_numpy(float), b.GEOID20.str[:5].to_numpy()
    find = people.Inside(lat, lon)
    points = S[['lat', 'lon']].values.astype(float)
    town, T, metro = towns(W, find, pop, county, points)
    W['town'] = [f'{T.name[p]}, {T.state[p]}' if p >= 0 else '' for p in town]

    rules = {(r['town'].lower(), r['state']) for r in csv.DictReader(open(os.path.join(HERE, 'formula_business_towns.csv'), encoding='utf-8'))}
    limited = {i for i in T.index if (T['name'][i].lower(), T.state[i]) in rules and T.wingstops[i] == 0}
    zones = [shapely.geometry.shape(f['geometry']) for f in json.load(open(os.path.join(HERE, 'sf_shopping_streets.geojson'), encoding='utf-8'))['features']]
    streets = shapely.union_all(zones)
    W['banned'] = [p in limited for p in town] | (shapely.contains_xy(streets, W.lon.values, W.lat.values) & (not shapely.contains_xy(streets, points[:, 1], points[:, 0]).any()))

    group = b.GEOID20.str[:12].to_numpy()
    W['share_above_200k'] = share_above_200k(areas, find, group, pop)
    W['affluent'] = W.share_above_200k > np.nanpercentile(share_above_200k(stores, find, group, pop), 95)

    near = cKDTree(np.c_[lat, lon]).query(points)[1]
    here = set(pd.Series(county[near]).map(metro).dropna())
    skipped = set(T.index[(T['pop'] >= 50000) & (T.wingstops == 0) & T.metro.isin(here)])
    W['avoided'] = [p in skipped for p in town]

    plots = pd.read_parquet(os.path.join(IN, 'retail_parcels.parquet'))
    plots = plots[plots.m2 >= 2000]
    inside, free = people.Inside(plots.lat.to_numpy(), plots.lon.to_numpy()), np.ones(len(plots), bool)
    for a in stores:
        free[inside(a)] = False
    W['plots'] = [int(free[inside(a)].sum()) for a in areas]
    C = pd.DataFrame(common.competitors())
    W['competitors'] = np.bincount(shapely.STRtree(areas).query(shapely.points(C.lon.values, C.lat.values), predicate='within')[1], minlength=len(W))
    W['no_site'] = (W.plots < 4) & (W.competitors == 0)

    tests = ['banned', 'affluent', 'avoided', 'no_site']
    W['kept'] = ~W[tests].any(axis=1)
    W['size'] = pd.cut(W.total, [20000, 50000, 120000, 150000, np.inf], right=False, labels=['20k to 50k', '50k to 120k', '120k to 150k', '150k and over'])
    W.to_csv(os.path.join(OUT, 'pipeline.csv'), index=False)
    print(W.groupby('size', observed=False)[tests + ['kept']].sum().to_string())
    print(f'{int(W.kept.sum()):,} of {len(W):,} areas kept')


if __name__ == '__main__':
    main()
