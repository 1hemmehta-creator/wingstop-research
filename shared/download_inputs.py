"""Downloads the free public files the catchment and white space scripts read. No key and no sign-in needed.

  python download_inputs.py blocks     every Census block with its 2020 population and centre point
  python download_inputs.py jobs       where people work and where those workers live, block by block (about 8 GB)
  python download_inputs.py income     households by income band, county population growth, town borders, metro areas
  python download_inputs.py roads      every road segment with 10,000 cars a day or more
  python download_inputs.py retail     every retail and commercial parcel (needs the package duckdb)

Each file is downloaded once. Everything goes into data/inputs. Run all five once before the first catchment run.
"""
import io, json, os, re, sys, zipfile
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common

CFG = common.load_config()
IN = common.out_dir(CFG, 'inputs')
NET = common.Net(CFG, 'inputs', impersonate=None)
STATES = dict(zip('AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY'.split(),
                  '01 02 04 05 06 08 09 10 11 12 13 15 16 17 18 19 20 21 22 23 24 25 26 27 28 29 30 31 32 33 34 35 36 37 38 39 40 41 42 44 45 46 47 48 49 50 51 53 54 55 56'.split()))


def save(url, *path):
    """Download one file, unless it is already here. It is written under a temporary name first, so a half file is never used."""
    file = os.path.join(IN, *path)
    if not os.path.exists(file):
        os.makedirs(os.path.dirname(file), exist_ok=True)
        with open(file + '.part', 'wb') as f:
            f.write(NET.req('GET', url, timeout=1800).content)
        common.replace(file + '.part', file)
        print('saved', os.path.basename(file))
    return file


def blocks():
    """US Census Bureau, TIGER 2020 block files. The table inside each zip holds the population (POP20) and the centre point."""
    import shapefile
    parts = []
    for st, fips in STATES.items():
        z = zipfile.ZipFile(save(f'https://www2.census.gov/geo/tiger/TIGER2020/TABBLOCK20/tl_2020_{fips}_tabblock20.zip', 'blocks', f'{fips}.zip'))
        table = shapefile.Reader(dbf=io.BytesIO(z.read(next(n for n in z.namelist() if n.endswith('.dbf')))))
        rows = [(r['GEOID20'], float(r['INTPTLAT20']), float(r['INTPTLON20']), int(r['POP20'])) for r in table.iterRecords(fields=['GEOID20', 'INTPTLAT20', 'INTPTLON20', 'POP20'])]
        parts.append(pd.DataFrame(rows, columns=['GEOID20', 'lat', 'lon', 'pop']))
        print(st, len(rows), 'blocks')
    pd.concat(parts, ignore_index=True).to_parquet(os.path.join(IN, 'blocks_2020.parquet'))


def jobs():
    """US Census Bureau, LODES 8. 'od' is home block to work block, 'wac' is jobs by work block. Newest year each state has."""
    base = 'https://lehd.ces.census.gov/data/lodes/LODES8'
    for st in map(str.lower, STATES):
        for kind, names in (('od', [f'{st}_od_main_JT00', f'{st}_od_aux_JT00']), ('wac', [f'{st}_wac_S000_JT00'])):
            listing = NET.req('GET', f'{base}/{st}/{kind}/').text
            for name in names:
                year = max(re.findall(name + r'_(\d{4})\.csv\.gz', listing))
                save(f'{base}/{st}/{kind}/{name}_{year}.csv.gz', f'lodes_{kind}', f'{name}_{year}.csv.gz')


def income():
    save('https://www2.census.gov/programs-surveys/acs/summary_file/2024/table-based-SF/data/5YRData/acsdt5y2024-b19001.dat', 'acsdt5y2024-b19001.dat')
    save('https://www2.census.gov/programs-surveys/popest/datasets/2020-2025/counties/totals/co-est2025-alldata.csv', 'co-est2025-alldata.csv')
    save('https://www2.census.gov/geo/tiger/GENZ2024/shp/cb_2024_us_place_500k.zip', 'cb_2024_us_place_500k.zip')
    x = save('https://www2.census.gov/programs-surveys/metro-micro/geographies/reference-files/2023/delineation-files/list1_2023.xlsx', 'metro_areas.xlsx')
    m = pd.read_excel(x, header=2, dtype=str).dropna(subset=['FIPS County Code'])
    m.assign(county=m['FIPS State Code'] + m['FIPS County Code'], metro=m['CBSA Title'])[['county', 'metro']].to_csv(os.path.join(IN, 'metro_areas.csv'), index=False)


def roads():
    """US Department of Transportation, Highway Performance Monitoring System: cars a day (AADT) on each road segment, newest year per state."""
    base = 'https://geo.dot.gov/server/rest/services/Hosted'
    newest = {}
    for s in NET.req('GET', base + '?f=pjson').json()['services']:
        m = re.search(r'HPMS_FULL_([A-Z]{2})_(\d{4})$', s['name'], re.I)
        if m and m.group(1).upper() in STATES:
            newest[m.group(1).upper()] = max(newest.get(m.group(1).upper(), ('', '')), (m.group(2), s['name'].split('/')[-1]))
    for st, (year, service) in sorted(newest.items()):
        file = os.path.join(IN, 'roads', f'{st}.jsonl')
        if os.path.exists(file):
            continue
        os.makedirs(os.path.dirname(file), exist_ok=True)
        for layer in NET.req('GET', f'{base}/{service}/FeatureServer?f=pjson').json()['layers']:
            layer = f"{base}/{service}/FeatureServer/{layer['id']}"
            info = NET.req('GET', layer + '?f=pjson').json()
            kind = {f['name'].lower(): f['type'] for f in info['fields']}.get('aadt')
            if kind:
                break
        oid, last, n = info.get('objectIdField') or 'objectid', -1, 0
        where = "aadt>=10000" if 'String' not in kind else "aadt IS NOT NULL AND aadt<>''"
        with open(file + '.part', 'w', encoding='utf-8') as f:
            while True:
                page = NET.req('GET', layer + '/query', timeout=120, params={
                    'where': f'({where}) AND {oid}>{last}', 'outFields': f'aadt,{oid}', 'orderByFields': oid, 'outSR': 4326, 'maxAllowableOffset': 0.0002,
                    'geometryPrecision': 5, 'resultRecordCount': info.get('maxRecordCount', 1000), 'f': 'json'}).json()
                if 'error' in page:
                    raise RuntimeError(f"{st}: {page['error']}")
                if not page['features']:
                    break
                for x in page['features']:
                    a = {k.lower(): v for k, v in x['attributes'].items()}
                    last, cars = a[oid.lower()], float(str(a['aadt'] or 0).replace(',', ''))
                    if cars >= 10000 and x.get('geometry'):
                        f.write(json.dumps([cars, x['geometry']['paths']]) + '\n')
                        n += 1
        common.replace(file + '.part', file)
        print(st, year, n, 'road segments')


def retail():
    """Overture Maps, an open map of the world. The query runs on their public files and brings back only US retail and commercial land."""
    import duckdb
    c = duckdb.connect()
    c.sql("INSTALL httpfs; LOAD httpfs; INSTALL spatial; LOAD spatial; SET s3_region='us-west-2';")
    c.sql(f"""COPY (SELECT id, class, (bbox.xmin + bbox.xmax) / 2 AS lon, (bbox.ymin + bbox.ymax) / 2 AS lat, ST_Area_Spheroid(ST_FlipCoordinates(geometry)) AS m2
        FROM read_parquet('s3://overturemaps-us-west-2/release/{CFG['whitespace']['overture_release']}/theme=base/type=land_use/*', hive_partitioning=1)
        WHERE bbox.xmin > -170 AND bbox.xmax < -65 AND bbox.ymin > 17 AND bbox.ymax < 72 AND class IN ('retail', 'commercial'))
        TO '{os.path.join(IN, 'retail_parcels.parquet').replace(os.sep, '/')}' (FORMAT parquet)""")


if __name__ == '__main__':
    todo = [f for f in (blocks, jobs, income, roads, retail) if f.__name__ in sys.argv[1:]]
    for f in todo:
        f()
    if not todo:
        print(__doc__)
