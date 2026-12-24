"""White space: 10-minute drive areas that no Wingstop reaches and that hold enough customers for a new store.

  python white_space.py

1. Search points: the centre of every hexagon of about 36 square km (H3 level 6) that has people in it and that no store's drive area
   covers. They are only places to ask Mapbox about. The real drive area decides everything.
2. For each point, the people a 10-minute drive could reach at the very most. This only decides the order in which Mapbox is asked,
   and below the floor of 20,000 it is not asked at all.
3. Take the best area, lock it, take the next best that does not touch a locked one, and stop at the floor. So no two areas overlap.
4. Only customers no store reaches are counted: residents in $25,000 to $200,000 households, workers who live outside every store's
   area, and drivers, who are shared with every Wingstop and every chosen area on the same road.

It needs MAPBOX_TOKEN and --calls N, the most Mapbox calls you allow. My run used about 12,700 and a full run of this version can use up to 30,000. Every answer is saved, so you can stop and go on.
Output: data/whitespace/areas.csv. Then run site_tests.py, which takes out areas where a store cannot or would not open.
"""
import heapq, json, os, sys
import numpy as np, pandas as pd, shapely
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'shared'))
sys.path.insert(0, os.path.join(HERE, '..', '3-catchments'))
import common, people, catchments
from people import CFG, SHARE

OUT = common.out_dir(CFG, 'whitespace')
SAVED = os.path.join(OUT, 'drive_areas.jsonl')
FLOOR = CFG['whitespace']['floor']


# ------------------------------------------------------------------ steps 1 and 2: where to look, in which order
def search_points(B, areas):
    import h3
    k = B['people'] > 0
    cells = pd.unique(np.array([h3.latlng_to_cell(a, b, 6) for a, b in zip(B['lat'][k].tolist(), B['lon'][k].tolist())]))
    at = np.array([h3.cell_to_latlng(c) for c in cells])
    c = pd.DataFrame({'id': cells, 'lat': at[:, 0], 'lon': at[:, 1]})
    find = people.Inside(c.lat.values, c.lon.values)
    return c.drop(index=np.unique(np.concatenate([find(a) for a in areas]))).reset_index(drop=True)


def ball(lat, lon):
    a, b = np.radians(lat), np.radians(lon)
    return 6371 * np.c_[np.cos(a) * np.cos(b), np.cos(a) * np.sin(b), np.sin(a)]


def most_reachable(c, B, free, jobs_there, S, areas):
    """Everyone within the longest reach of the store areas nearby plus 20%, never more than 20 km."""
    from scipy.spatial import cKDTree
    box = shapely.bounds(areas)
    reach = np.array([max(common.km(a, o, y, x) for x in (b[0], b[2]) for y in (b[1], b[3])) for a, o, b in zip(S.lat, S.lon, box)])
    near = cKDTree(ball(S.lat.values, S.lon.values)).query_ball_point(ball(c.lat.values, c.lon.values), 15)
    radius = np.array([min(20.0, 1.2 * reach[i].max()) if i else 20.0 for i in near])
    who = np.where(free, B['customers'] + SHARE * jobs_there, 0)
    k = who > 0
    sq = pd.DataFrame({'a': np.floor(B['lat'][k] / 0.01), 'b': np.floor(B['lon'][k] / 0.01), 'n': who[k]}).groupby(['a', 'b']).n.sum().reset_index()
    tree, n, out = cKDTree(ball((sq.a.values + .5) * 0.01, (sq.b.values + .5) * 0.01)), sq.n.values, np.zeros(len(c))
    at = ball(c.lat.values, c.lon.values)
    for i in range(0, len(c), 5000):
        out[i:i + 5000] = [n[r].sum() for r in tree.query_ball_point(at[i:i + 5000], radius[i:i + 5000] + 0.8)]      # 0.8 km: half a square
    return out


# ------------------------------------------------------------------ step 4: the customers inside one area
class Customers:
    def __init__(self, B, free, pairs, find):
        self.B, self.free, self.find = B, free, find
        work, home, n = pairs
        o = np.argsort(work, kind='stable')
        self.first = np.searchsorted(work[o], np.arange(len(free) + 1))
        self.home, self.n, self.mark = home[o], n[o], np.zeros(len(free), bool)

    def __call__(self, area):
        i = self.find(area)
        i = i[self.free[i]]
        residents = self.B['customers'][i].sum()
        a, b = self.first[i], self.first[i + 1]
        rows = np.repeat(a - np.r_[0, np.cumsum(b - a)[:-1]], b - a) + np.arange((b - a).sum()) if len(i) else np.array([], int)
        self.mark[i] = True
        workers = SHARE * self.n[rows][~self.mark[self.home[rows]]].sum()       # someone who lives in the area is already a resident
        self.mark[i] = False
        return residents, workers


class Drivers:
    """Drivers in front of a point, divided by the Wingstops and chosen areas a car on that road is expected to pass."""
    def __init__(self, c, S, roads):
        f, s = roads.in_front(c.lat.values, c.lon.values), roads.in_front(S.lat.values, S.lon.values)
        self.cars, self.road, self.along = SHARE * people.passing_by(f.cars.values), f.road.values, f.along.values
        self.passed = {r: g.along.tolist() for r, g in s[s.road >= 0].groupby('road')}

    def add(self, i):
        if self.road[i] >= 0:
            self.passed.setdefault(self.road[i], []).append(self.along[i])

    def drop(self, i):
        if self.road[i] >= 0:
            self.passed[self.road[i]].remove(self.along[i])

    def __call__(self, i, chosen=False):
        if not self.cars[i] > 0:
            return 0.0
        others = people.still_driving(np.array(self.passed.get(self.road[i], [])) - self.along[i]).sum() - chosen
        return self.cars[i] / (1 + others)


# ------------------------------------------------------------------ step 3: best first, none touching
class DriveAreas:
    def __init__(self, stores):
        self.file, self.left = common.Checkpoint(SAVED, 'key'), int(common.arg('--calls', '0'))
        self.have = {j['key']: j['g'] for j in common.read_jsonl(SAVED)}
        self.net, self.stores, self.not_asked = common.Net(CFG, 'mapbox', impersonate=None), stores, set()

    def __call__(self, key, lat, lon):
        """The drive area, False if a store already sits in it, None if the allowance of calls is used up."""
        if key not in self.have:
            if self.left <= 0:
                self.not_asked.add(key)
                return None
            self.left -= 1
            j = self.net.req('GET', f'https://api.mapbox.com/isochrone/v1/mapbox/driving/{lon:.6f},{lat:.6f}',
                             params={'contours_minutes': CFG['catchment']['minutes'], 'polygons': 'true', 'access_token': os.environ['MAPBOX_TOKEN']}).json()
            self.have[key] = j['features'][0]['geometry']
            self.file.add([{'key': key, 'lat': lat, 'lon': lon, 'g': self.have[key]}])
        area = shapely.from_geojson(json.dumps(self.have[key]))
        return False if shapely.contains_xy(area, self.stores[:, 0], self.stores[:, 1]).any() else area


def choose(c, bound, drive_area, customers, drivers):
    total = lambda i: known.get(i, (0, bound[i], 0))[1] + drivers(i)
    known, chosen, boxes = {}, [], np.empty((len(c), 4))       # known: search point -> (area, residents + workers, residents)
    lat, lon = c.lat.tolist(), c.lon.tolist()

    def near(x0, y0, x1, y1):                                  # chosen areas whose surrounding box touches this box
        b = boxes[:len(chosen)]
        return [known[chosen[k]][0] for k in np.flatnonzero((b[:, 0] <= x1) & (b[:, 2] >= x0) & (b[:, 1] <= y1) & (b[:, 3] >= y0))]

    heap = [(-v, i) for i in range(len(c)) if (v := total(i)) >= FLOOR]
    heapq.heapify(heap)
    while heap:
        v, i = heapq.heappop(heap)
        now = total(i)
        if now < FLOOR:
            continue
        if now < -v - 1e-6:                                    # a chosen area took some of its drivers: back in the queue
            heapq.heappush(heap, (-now, i))
            continue
        if i not in known:                                     # best so far on its upper limit: now measure it properly
            if any(shapely.contains_xy(a, lon[i], lat[i]) for a in near(lon[i], lat[i], lon[i], lat[i])):
                continue
            area = drive_area(c.id[i], lat[i], lon[i])
            if area is not None and area is not False:
                residents, workers = customers(area)
                known[i] = (area, residents + workers, residents)
                heapq.heappush(heap, (-total(i), i))
            continue
        area = known[i][0]
        if any(area.intersects(a) for a in near(*area.bounds)):
            continue
        boxes[len(chosen)] = area.bounds
        chosen.append(i)
        drivers.add(i)
    while True:                                                # later choices share the same roads, so look again at the finished list
        low = [i for i in chosen if known[i][1] + drivers(i, True) < FLOOR]
        if not low:
            break
        for i in low:
            drivers.drop(i)
        chosen = [i for i in chosen if i not in set(low)]
    out = c.loc[chosen].copy()
    out['residents'] = [known[i][2] for i in chosen]
    out['workers'] = [known[i][1] - known[i][2] for i in chosen]
    out['drivers'] = [drivers(i, True) for i in chosen]
    out['total'] = out.residents + out.workers + out.drivers
    return out.sort_values('total', ascending=False)


def main():
    S = pd.DataFrame(common.wingstops())
    areas = catchments.load_areas(S.key)
    B = people.blocks()
    free, find = np.ones(len(B['lat']), bool), people.Inside(B['lat'], B['lon'])
    for a in areas:
        free[find(a)] = False
    _, pairs = people.jobs(B, ~free)
    c = search_points(B, areas)
    bound = most_reachable(c, B, free, np.bincount(pairs[0], weights=pairs[2], minlength=len(free)), S, areas)
    drivers = Drivers(c, S, people.Roads())
    everywhere = pd.DataFrame(common.wingstops(coming_soon=True))              # a coming-soon store also serves the area around it
    drive_area = DriveAreas(everywhere[['lon', 'lat']].values)
    out = choose(c, bound, drive_area, Customers(B, free, pairs, find), drivers)
    out.round({'residents': 0, 'workers': 0, 'drivers': 0, 'total': 0}).to_csv(os.path.join(OUT, 'areas.csv'), index=False)
    print(f'{len(out)} areas of {FLOOR:,} customers or more; {len(drive_area.not_asked)} search points still need a Mapbox call')


if __name__ == '__main__':
    main()
