"""Strict catchment: how many customers each Wingstop had to itself on the day it opened.

For every store, inside its own 10-minute drive area:
  residents   people in $25,000 to $200,000 households whose block no earlier Wingstop could already reach
  workers     jobs in blocks no earlier Wingstop could reach, held by people who live outside every Wingstop's area
  drivers     cars on the busiest road in front, shared with every earlier Wingstop on the same road

Input:  stores_used.csv (the dated store list), data/catchments/isochrones_10min.jsonl (from ../3-catchments), data/inputs
Output: data/catchments/strict_catchment.csv
"""
import json, os, sys
import numpy as np, pandas as pd, shapely
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'shared'))
import common, people
from people import CFG, SHARE


def load():
    S = pd.read_csv(os.path.join(HERE, 'stores_used.csv'), dtype={'store_number': str})
    area = {str(j['key']): j['g'] for j in common.read_jsonl(os.path.join(common.out_dir(CFG, 'catchments'), 'isochrones_10min.jsonl'))}
    missing = [s for s in S.store_number if s not in area]
    if missing:
        raise SystemExit(f'{len(missing)} stores have no 10-minute area yet, for example {missing[:3]}. Run ../3-catchments/catchments.py iso first.')
    S['opened'] = pd.to_datetime(S.open_date, errors='coerce').fillna(pd.Timestamp('1990-01-01'))
    return S, np.array([shapely.from_geojson(json.dumps(area[s])) for s in S.store_number], dtype=object)


def not_yet_reached(block, store, opened):
    """For each (block, store) pair: was this store the first one to reach the block? Stores that opened on the same day both lose it."""
    o = np.lexsort((opened[store], block))
    b, t = block[o], opened[store][o]
    new = np.r_[True, b[1:] != b[:-1]]
    group = np.cumsum(new) - 1
    first = t[new]
    second = np.full(len(first), np.iinfo(np.int64).max)
    k = np.r_[False, ~new[1:]] & np.r_[False, new[:-1]]
    second[group[k]] = t[k]
    alone = np.empty(len(o), bool)
    alone[o] = (t == first[group]) & (second[group] > t)
    return alone


def strict(S, areas, B, roads, states=None):
    n, opened = len(S), S.opened.values.astype('datetime64[D]').astype(np.int64)
    tree = shapely.STRtree(areas)
    # which stores can reach which blocks
    block, store = tree.query(shapely.points(B['lon'], B['lat']), predicate='within')
    covered = np.zeros(len(B['lat']), bool)
    covered[block] = True
    mine = not_yet_reached(block, store, opened)
    residents = np.bincount(store[mine], weights=B['customers'][block[mine]], minlength=n)
    from_outside, _ = people.jobs(B, covered, states)
    workers = SHARE * np.bincount(store[mine], weights=from_outside[block[mine]], minlength=n)
    # drivers: none if the road in front was already inside an earlier store's area, else shared along the road
    r = roads.in_front(S.lat.values, S.lon.values)
    has = np.flatnonzero(r.road.values >= 0)
    i, g = tree.query(shapely.points(r.x.values[has], r.y.values[has]), predicate='within')
    taken = np.zeros(n, bool)
    taken[has[i][(g != has[i]) & (opened[g] < opened[has[i]])]] = True
    stores_passed = np.ones(n)
    for _, k in r[r.road >= 0].groupby('road').groups.items():
        k = np.asarray(k)
        if len(k) > 1:
            also = people.still_driving(r.along.values[k][:, None] - r.along.values[k][None, :])
            np.fill_diagonal(also, 0)
            stores_passed[k] = 1 + (also * (opened[k][None, :] < opened[k][:, None])).sum(1)
    drivers = np.where(taken, 0, SHARE * people.passing_by(r.cars.values) / stores_passed)
    out = S[['store_number', 'city', 'state', 'open_date']].copy()
    out['residents'], out['workers'], out['drivers'] = residents.round(), workers.round(), drivers.round()
    out['strict_catchment'] = (residents + workers + drivers).round()
    return out.astype({c: int for c in ('residents', 'workers', 'drivers', 'strict_catchment')})


if __name__ == '__main__':
    S, areas = load()
    out = strict(S, areas, people.blocks(), people.Roads())
    out.to_csv(os.path.join(common.out_dir(CFG, 'catchments'), 'strict_catchment.csv'), index=False)
    year = pd.to_datetime(out.open_date, errors='coerce').dt.year
    print('Median strict catchment by opening year')
    print(out[year >= 2021].groupby(year).strict_catchment.agg(['median', 'count']).round().astype(int).to_string())
