"""The people behind every catchment number: residents, workers and the drivers on the road in front of a store.

Everything here comes from free US government files (see download_inputs.py). Three pieces:

  blocks()       every 2020 Census block: where it is, how many people live there in 2025, and how many of them are in
                 households earning $25,000 to $200,000, which is Wingstop's customer
  jobs()         for each block with jobs, the jobs held by people who live outside every store's area
  Roads          every road segment with 10,000 or more cars a day, joined end to end into continuous roads, so two stores on the
                 same freeway are known to share the same drivers
"""
import glob, json, os
import numpy as np, pandas as pd, shapely
import common

CFG = common.load_config()
K = CFG['catchment']
IN = common.out_dir(CFG, 'inputs')
WORK = common.out_dir(CFG, 'work')
SHARE = K['income_share']           # 73.35% of US households earn $25,000 to $200,000; used where a person's income is unknown
M_PER_MILE = 1609.344


# ------------------------------------------------------------------ residents
def blocks():
    """Census blocks with coordinates, 2025 people, and 2025 people in $25,000 to $200,000 households."""
    f = os.path.join(WORK, 'blocks.npz')
    if os.path.exists(f):
        z = np.load(f)
        return {k: z[k] for k in z.files}
    b = pd.read_parquet(os.path.join(IN, 'blocks_2020.parquet'))
    assert int(b['pop'].sum()) == 331449281, 'the block file does not add to the 2020 Census count'
    acs = pd.read_csv(os.path.join(IN, 'acsdt5y2024-b19001.dat'), sep='|', dtype=str)     # households by income band, by block group
    acs = acs[acs.GEO_ID.str.startswith('1500000US')]
    acs = acs.assign(bg=acs.GEO_ID.str[-12:])
    g = b.GEOID20.astype(str)
    # Connecticut replaced its counties with planning regions after 2020, so its block codes are translated through the tract number
    ct = acs[acs.bg.str[:2] == '09']
    region = dict(zip(ct.bg.str[5:11], ct.bg.str[2:5]))
    is_ct = g.str[:2] == '09'
    bg = g.str[:12].where(~is_ct, '09' + g.str[5:11].map(region).fillna('XXX') + g.str[5:12])
    county = bg.str[:5]
    # move each county from its 2020 count to its 2025 estimate
    pep = pd.read_csv(os.path.join(IN, 'co-est2025-alldata.csv'), encoding='latin-1', dtype={'STATE': str, 'COUNTY': str})
    pep = pep[pep.SUMLEV == 50]
    now = pd.Series(pep.POPESTIMATE2025.values, index=pep.STATE.str.zfill(2) + pep.COUNTY.str.zfill(3))
    then = b['pop'].groupby(county).sum()
    people = b['pop'].values * county.map((now.reindex(then.index) / then).fillna(1.0)).values
    # share of households at $25,000 to $200,000: own block group, else its tract, else its county, else the country
    E = lambda i: acs[f'B19001_E{i:03d}'].astype(float)
    h = pd.DataFrame({'bg': acs.bg, 'all': E(1), 'ok': sum(E(i) for i in range(6, 17))}).set_index('bg')
    share = pd.Series(np.nan, index=b.index)
    for n in (12, 11, 5):
        t = h.groupby(h.index.str[:n]).sum()
        share = share.fillna(bg.str[:n].map((t.ok / t['all']).where(t['all'] > 0)))
    share = share.fillna(h.ok.sum() / h['all'].sum())
    out = dict(geo=pd.to_numeric(b.GEOID20).to_numpy(np.int64), lat=b.lat.to_numpy(), lon=b.lon.to_numpy(), people=people, customers=people * share.values)
    np.savez(f, **out)
    return out


class Inside:
    """Finds the blocks inside a drive area quickly: blocks are first sorted into squares of 0.05 degrees."""
    def __init__(self, lat, lon):
        self.lat, self.lon = lat, lon
        square = np.floor(lat / 0.05).astype(np.int64) * 100000 + np.floor(lon / 0.05).astype(np.int64)
        self.order = np.argsort(square, kind='stable')
        u, first, n = np.unique(square[self.order], return_index=True, return_counts=True)
        self.squares = {a: (b, b + c) for a, b, c in zip(u.tolist(), first.tolist(), n.tolist())}

    def __call__(self, area):
        x0, y0, x1, y1 = np.floor(np.array(area.bounds) / 0.05).astype(int)
        rows = [self.order[slice(*self.squares[i * 100000 + j])] for i in range(y0, y1 + 1) for j in range(x0, x1 + 1) if i * 100000 + j in self.squares]
        if not rows:
            return np.array([], np.int64)
        rows = np.concatenate(rows)
        return rows[shapely.contains_xy(area, self.lon[rows], self.lat[rows])]


# ------------------------------------------------------------------ workers
def _pairs(state, geo, order):
    """Home block to work block job counts for one state's workplaces, newest year it has published."""
    sg = geo[order]

    def find(x):
        p = np.clip(np.searchsorted(sg, x), 0, len(sg) - 1)
        return order[p], sg[p] == x
    for part in ('main', 'aux'):          # main: lives in the same state. aux: lives in another state
        f = sorted(glob.glob(os.path.join(IN, 'lodes_od', f'{state}_od_{part}_JT00_*.csv.gz')))[-1]
        for d in pd.read_csv(f, usecols=['w_geocode', 'h_geocode', 'S000'], dtype='int64', chunksize=3_000_000):
            w, okw = find(d.w_geocode.to_numpy())
            h, okh = find(d.h_geocode.to_numpy())
            ok = okw & okh
            yield w[ok], h[ok], d.S000.to_numpy()[ok].astype(float)


def jobs(B, covered, states=None):
    """covered = is this block inside any store's area? Only people who commute from within 40 km are counted.

    Returns two things, saved in data/work so they are built once:
      from_outside  for each block inside a store's area, jobs held by people who live outside every store's area
                    (someone who lives inside an area is already counted there as a resident)
      open_pairs    home and work blocks that are both outside every store's area, used for white space
    """
    folder = common.out_dir(CFG, 'work', 'jobs')
    order = np.argsort(B['geo'], kind='stable')
    lat, lon = B['lat'], B['lon']
    cos = np.cos(np.radians(lat))
    out = np.zeros(len(lat))
    W, H, S = [], [], []
    for st in states or sorted({os.path.basename(f)[:2] for f in glob.glob(os.path.join(IN, 'lodes_od', '*_od_main_JT00_*.csv.gz'))}):
        f = os.path.join(folder, st + '.npz')
        if not os.path.exists(f):
            a, b, c, inside = [], [], [], np.zeros(len(lat))
            for w, h, s in _pairs(st, B['geo'], order):
                near = ((lat[w] - lat[h]) * 111.2) ** 2 + ((lon[w] - lon[h]) * 111.2 * cos[w]) ** 2 <= 1600
                k = near & ~covered[h]
                m = k & covered[w]
                np.add.at(inside, w[m], s[m])
                m = k & ~covered[w]
                a.append(w[m].astype(np.int32)), b.append(h[m].astype(np.int32)), c.append(s[m].astype(np.float32))
            i = np.flatnonzero(inside)
            np.savez(f + '.part.npz', i=i, v=inside[i], w=np.concatenate(a), h=np.concatenate(b), s=np.concatenate(c))
            os.replace(f + '.part.npz', f)          # only a finished state gets its real name
        z = np.load(f)
        out[z['i']] += z['v']
        W.append(z['w']), H.append(z['h']), S.append(z['s'])
    return out, (np.concatenate(W), np.concatenate(H), np.concatenate(S))


# ------------------------------------------------------------------ drivers
def passing_by(cars):
    """People on the road who are not already counted: cars x 1.52 people, less the 24.7% near home and 6.1% near work."""
    t = np.round(np.nan_to_num(cars) * K['people_per_car'])
    return t - np.round(t * K['near_home']) - np.round(t * K['near_work'])


_far = pd.read_csv(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'trip_lengths.csv'))


def still_driving(metres):
    """Share of all miles driven that belong to trips longer than this distance. It is the chance that a driver passing one
    store also passes another store this far down the same road: 77% at 10 miles, 49% at 25, 29% at 50."""
    return 1.0 - np.interp(np.abs(metres) / M_PER_MILE, _far.miles, _far.share_of_driving_on_shorter_trips, left=0.0)


class Roads:
    """Federal traffic counts (HPMS). Segments that meet end to end, and whose traffic is within 35% of each other, are one road."""

    def __init__(self):
        import pyproj
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        from scipy.spatial import cKDTree
        cars, rec, pts, idx = [], [], [], []
        r = n = 0
        for f in sorted(glob.glob(os.path.join(IN, 'roads', '*.jsonl'))):
            for line in open(f):
                a, parts = json.loads(line)
                if not parts or a in (None, '') or float(a) <= 0:
                    continue
                for p in parts:
                    if len(p) >= 2:
                        cars.append(float(a)), rec.append(r), pts.append(np.asarray(p, float)[:, :2]), idx.append(np.full(len(p), n))
                        n += 1
                r += 1
        self.cars, rec = np.array(cars), np.array(rec)
        xy, ix = np.concatenate(pts), np.concatenate(idx)
        self.to_m = pyproj.Transformer.from_crs(4326, 5070, always_xy=True)
        px, py = self.to_m.transform(xy[:, 0], xy[:, 1])
        self.line, self.line_m = shapely.linestrings(xy, indices=ix), shapely.linestrings(np.column_stack([px, py]), indices=ix)
        self.length = shapely.length(self.line_m)
        self.tree = shapely.STRtree(self.line)
        # each segment has two ends: 2n and 2n+1. Ends within 15 m of each other meet at one junction
        first = np.r_[0, np.flatnonzero(np.diff(ix)) + 1]
        last = np.r_[first[1:] - 1, len(ix) - 1]
        end = np.empty((2 * n, 2))
        end[0::2] = np.column_stack([px[first], py[first]])
        end[1::2] = np.column_stack([px[last], py[last]])
        meet = cKDTree(end).query_pairs(15.0, output_type='ndarray')
        same = np.flatnonzero(rec[1:] == rec[:-1])
        gap = np.hypot(*(end[2 * same + 1] - end[2 * (same + 1)]).T)
        same = same[gap < 200]
        meet = np.vstack([meet, np.column_stack([2 * same + 1, 2 * (same + 1)])])
        junction = connected_components(coo_matrix((np.ones(len(meet)), (meet[:, 0], meet[:, 1])), shape=(2 * n, 2 * n)), directed=False)[1]
        # at each junction, carry on into the segment whose traffic is closest. A jump of more than 35% ends the road there
        nxt = np.full(2 * n, -1, np.int64)
        o = np.argsort(junction, kind='stable')
        cut = np.r_[0, np.flatnonzero(np.diff(junction[o])) + 1, len(o)]
        size = np.diff(cut)
        x, y = o[cut[:-1][size == 2]], o[cut[:-1][size == 2] + 1]          # two ends meet: nothing to choose between
        a, b = self.cars[x // 2], self.cars[y // 2]
        ok = (np.maximum(a, b) / np.minimum(a, b) <= 1.35) & (x // 2 != y // 2)
        nxt[x[ok]], nxt[y[ok]] = y[ok], x[ok]
        car = self.cars.tolist()
        for s0, s1 in zip(cut[:-1][size > 2], cut[1:][size > 2]):          # three or more: pair the closest traffic first
            e, c = o[s0:s1].tolist(), []
            for i, x in enumerate(e):
                for y in e[i + 1:]:
                    q = max(car[x // 2], car[y // 2]) / min(car[x // 2], car[y // 2])
                    if x // 2 != y // 2 and q <= 1.35:
                        c.append((q, x, y))
            for q, x, y in sorted(c):
                if nxt[x] < 0 and nxt[y] < 0:
                    nxt[x], nxt[y] = y, x
        # walk each road from one end to the other and note how far along it every segment starts
        ends = np.flatnonzero((nxt[0::2] < 0) | (nxt[1::2] < 0)).tolist()
        road, start, forward, step, length = [-1] * n, [0.0] * n, [False] * n, nxt.tolist(), self.length.tolist()
        k = 0
        for group in (ends, range(n)):
            for s in group:
                if road[s] >= 0:
                    continue
                e = 2 * s if (step[2 * s] < 0 or group is not ends) else 2 * s + 1
                pos = 0.0
                while True:
                    road[s], start[s], forward[s] = k, pos, e % 2 == 0
                    pos += length[s]
                    p = step[e ^ 1]
                    if p < 0 or road[p // 2] >= 0:
                        break
                    e, s = p, p // 2
                k += 1
        self.road, self.start, self.forward = np.array(road), np.array(start), np.array(forward)

    def in_front(self, lat, lon):
        """The busiest road within half a mile of each point: cars a day, which road it is, and how far along it the point sits."""
        lat, lon, half = np.asarray(lat, float), np.asarray(lon, float), K['roadside_degrees']
        pt = shapely.points(lon, lat)
        i, g = self.tree.query(shapely.box(lon - half, lat - half, lon + half, lat + half), predicate='intersects')
        d = pd.DataFrame({'i': i, 'g': g, 'cars': self.cars[g], 'away': shapely.distance(self.line[g], pt[i])})
        d = d.sort_values(['i', 'cars', 'away'], ascending=[True, False, True]).drop_duplicates('i')
        i, g = d.i.values, d.g.values
        along = shapely.line_locate_point(self.line_m[g], shapely.points(*self.to_m.transform(lon[i], lat[i])))
        spot = shapely.line_interpolate_point(self.line[g], shapely.line_locate_point(self.line[g], pt[i]))
        out = pd.DataFrame({'cars': np.nan, 'road': -1, 'along': np.nan, 'x': np.nan, 'y': np.nan}, index=np.arange(len(lat)))
        out.loc[i, 'cars'], out.loc[i, 'road'] = d.cars.values, self.road[g]
        out.loc[i, 'along'] = self.start[g] + np.where(self.forward[g], along, self.length[g] - along)
        out.loc[i, 'x'], out.loc[i, 'y'] = shapely.get_x(spot), shapely.get_y(spot)
        return out
