"""The 10-minute drive area around every Wingstop, the people in it, and which other stores are in it.

  python catchments.py areas      ask Mapbox for the 10-minute drive area of every Wingstop that has none yet
  python catchments.py people     residents, workers and drivers for every store
  python catchments.py overlap    other Wingstops and competitors inside each area, at the end of each year and at opening

'areas' needs a free Mapbox token in the environment variable MAPBOX_TOKEN. One store is one call, and an area is only ever asked for once.
Output: data/catchments/isochrones_10min.jsonl, people.csv, overlap.csv
"""
import datetime as dt, glob, json, os, sys
import numpy as np, pandas as pd, shapely
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'shared'))
import common, people
from people import CFG, IN

OUT = common.out_dir(CFG, 'catchments')
AREAS = os.path.join(OUT, 'isochrones_10min.jsonl')


# ------------------------------------------------------------------ step 1: where can you drive in 10 minutes?
def fetch_areas(points):
    """points: [(key, lat, lon)]. A failed call stops the run. It is never saved as an empty area."""
    file = common.Checkpoint(AREAS, 'key')
    todo = [p for p in points if p[0] not in file.seen]
    print(f'{len(todo)} drive areas missing out of {len(points)}')
    if not todo:
        return
    common.confirm_calls('Mapbox', len(todo))
    net = common.Net(CFG, 'mapbox', impersonate=None)
    for key, lat, lon in todo:
        j = net.req('GET', f'https://api.mapbox.com/isochrone/v1/mapbox/driving/{lon:.6f},{lat:.6f}',
                    params={'contours_minutes': CFG['catchment']['minutes'], 'polygons': 'true', 'access_token': os.environ['MAPBOX_TOKEN']}).json()
        if not j.get('features'):
            raise RuntimeError(f'Mapbox answered without an area for {key}')
        file.add([{'key': key, 'lat': lat, 'lon': lon, 'g': j['features'][0]['geometry']}])


def load_areas(keys):
    saved = {str(j['key']): j['g'] for j in common.read_jsonl(AREAS)}
    missing = [k for k in keys if k not in saved]
    if missing:
        raise SystemExit(f'{len(missing)} stores have no drive area yet, for example {missing[:3]}. Run: python catchments.py areas')
    return np.array([shapely.from_geojson(json.dumps(saved[k])) for k in keys], dtype=object)


# ------------------------------------------------------------------ step 2: who is inside?
def jobs_by_block(states):
    """Jobs in each work block, and home-to-work pairs, newest year each state has published."""
    for st in states:
        f = sorted(glob.glob(os.path.join(IN, 'lodes_wac', f'{st}_wac_S000_JT00_*.csv.gz')))[-1]
        yield pd.read_csv(f, usecols=['w_geocode', 'C000'])


def count_people(S, areas, states=None):
    """Residents: 2020 Census count of every block in the area.
    Workers: jobs in the area, less the jobs held by people who live in the same area, because they are already residents.
    Drivers: cars a day on the busiest road in front x people per car, less trips made close to home or work."""
    b = pd.read_parquet(os.path.join(IN, 'blocks_2020.parquet'))
    geo, pop = pd.to_numeric(b.GEOID20).to_numpy(np.int64), b['pop'].to_numpy(float)
    states = states or sorted({os.path.basename(f)[:2] for f in glob.glob(os.path.join(IN, 'lodes_wac', '*.csv.gz'))})
    J = pd.concat(jobs_by_block(states)).groupby('w_geocode').C000.sum()
    jobs = J.reindex(geo).fillna(0).to_numpy()
    find = people.Inside(b.lat.to_numpy(), b.lon.to_numpy())
    inside = [find(a) for a in areas]
    residents, workers = np.array([pop[i].sum() for i in inside]), np.array([jobs[i].sum() for i in inside])
    # jobs held by residents of the same area: every home-to-work pair is checked against every area that holds both ends
    rows, store = np.concatenate(inside), np.repeat(np.arange(len(areas)), [len(i) for i in inside])
    pair = np.sort(rows * len(areas) + store)
    order = np.lexsort((store, rows))
    rows, store = rows[order], store[order]
    first, last = np.searchsorted(rows, np.arange(len(geo))), np.searchsorted(rows, np.arange(len(geo)), side='right')
    by_code = np.argsort(geo, kind='stable')
    for st in states:
        for w, h, n in people._pairs(st, geo, by_code):
            k = (last[w] > first[w]) & (last[h] > first[h])
            w, h, n = w[k], h[k], n[k]
            c = last[w] - first[w]
            r = np.repeat(np.arange(len(w)), c)
            s = store[np.repeat(first[w] - np.r_[0, np.cumsum(c)[:-1]], c) + np.arange(len(r))] if len(w) else np.array([], int)
            q = h[r] * len(areas) + s
            both = pair[np.minimum(np.searchsorted(pair, q), len(pair) - 1)] == q
            workers -= np.bincount(s[both], weights=n[r][both], minlength=len(areas))
    out = S[['key', 'city', 'state', 'open_date']].copy()
    out['residents'], out['workers'] = residents.round().astype(int), workers.round().astype(int)
    return out


def add_drivers(out, S, roads):
    out['cars_a_day'] = roads.in_front(S.lat.values, S.lon.values).cars.values
    out['drivers'] = people.passing_by(out.cars_a_day.values).round().astype(int)
    out['total'] = out.residents + out.workers + out.drivers
    return out


# ------------------------------------------------------------------ step 3: which other stores are inside?
def overlap(S, areas, C, dates):
    """Whole stores inside each area. A competitor without an opening date is counted as open throughout, and the script says how many."""
    tree, n = shapely.STRtree(areas), len(S)
    own, own_in = tree.query(shapely.points(S.lon.values, S.lat.values), predicate='within')
    own, own_in = own[own != own_in], own_in[own != own_in]
    comp, comp_in = tree.query(shapely.points(C.lon.values, C.lat.values), predicate='within')
    opened = pd.to_datetime(S.open_date, errors='coerce').fillna(pd.Timestamp.today()).values
    comp_opened = pd.to_datetime(C.open_date, errors='coerce').fillna(pd.Timestamp('1900-01-01')).values
    out = S[['key', 'city', 'state', 'open_date']].copy()
    for d in dates:
        day = np.datetime64(d)
        for name, who, where, when in (('wingstops', own, own_in, opened), ('competitors', comp, comp_in, comp_opened)):
            out[f'{name}_{d}'] = np.where(opened <= day, np.bincount(where[when[who] <= day], minlength=n), None)
    out['wingstops_at_opening'] = np.bincount(own_in[opened[own] < opened[own_in]], minlength=n)
    out['competitors_at_opening'] = np.bincount(comp_in[comp_opened[comp] < opened[comp_in]], minlength=n)
    print(f'{int((C.open_date == "").sum())} of {len(C)} competitor stores have no opening date and count as open throughout')
    return out


def main(step):
    S = pd.DataFrame(common.wingstops())
    if step == 'areas':
        return fetch_areas(list(zip(S.key, S.lat, S.lon)))
    areas = load_areas(S.key)
    if step == 'people':
        out = add_drivers(count_people(S, areas), S, people.Roads())
    else:
        days = [f'{y}-12-31' for y in range(2020, dt.date.today().year)] + [common.TODAY]
        out = overlap(S, areas, pd.DataFrame(common.competitors()), days)
    out.to_csv(os.path.join(OUT, step + '.csv'), index=False)
    print(out.describe().round().to_string())


if __name__ == '__main__':
    step = next((a for a in sys.argv[1:] if a in ('areas', 'people', 'overlap')), None)
    main(step) if step else print(__doc__)
