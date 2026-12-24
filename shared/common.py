"""Shared helpers: settings, one paced request at a time per website, resumable files, CSV reading and writing.

Three rules run through every script that uses this file:
  - one request at a time per website, with the wait set in settings.yaml;
  - a refusal (403, 429 or a captcha page) stops that website at once, it is never retried in a loop;
  - an empty answer is an error, never a zero.
"""
import csv, datetime as dt, glob, json, math, os, re, sys, time
from urllib.parse import urlparse

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TODAY = dt.date.today().isoformat()
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')


class Blocked(Exception):
    """The website refused. Stop using it for now."""


def arg(name, default=None):
    if name in sys.argv and sys.argv.index(name) + 1 < len(sys.argv):
        return sys.argv[sys.argv.index(name) + 1]
    return default


def load_config():
    """settings.yaml, plus the folder where everything is saved (data/ in this repository, or WINGSTOP_DATA)."""
    import yaml
    with open(arg('--config') or os.path.join(REPO, 'shared', 'settings.yaml'), encoding='utf-8') as f:
        c = yaml.safe_load(f)
    data = os.environ.get('WINGSTOP_DATA') or os.path.join(REPO, 'data')
    c['paths'] = {'data_dir': data, 'status_dir': os.path.join(data, 'status')}
    for p in c['paths'].values():
        os.makedirs(p, exist_ok=True)
    return c


def out_dir(c, *parts):
    p = os.path.join(c['paths']['data_dir'], *parts)
    os.makedirs(p, exist_ok=True)
    return p


def status(c, job, step, done=0, total=0, t0=None, note=''):
    """Write progress to data/status/<job>.txt. The time left is measured from this run."""
    left = ''
    if t0 and done and total and done < total:
        left = f', about {(total - done) * (time.time() - t0) / done / 60:.0f} min left'
    replace_text(os.path.join(c['paths']['status_dir'], job + '.txt'), f'{job}: {step}\ndone {done} of {total}{left}\n{note}\n')


# ------------------------------------------------------------------ files
def replace(tmp, path):
    """os.replace with a short retry, because Windows refuses while another program holds the file."""
    for k in range(20):
        try:
            return os.replace(tmp, path)
        except PermissionError:
            time.sleep(0.25)
    os.replace(tmp, path)


def replace_text(path, text):
    tmp = f'{path}.{os.getpid()}.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(text)
    replace(tmp, path)


def read_csv(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def write_csv(path, cols, rows):
    """Refuses to write zero rows, so an empty pull never overwrites good data."""
    rows = list(rows)
    if not rows:
        raise RuntimeError(f'refusing to write zero rows to {path}')
    tmp = f'{path}.{os.getpid()}.tmp'
    with open(tmp, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)
    replace(tmp, path)


def read_jsonl(path):
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            for line in f:
                try:
                    yield json.loads(line)
                except ValueError:      # a line cut short by a stop
                    continue


class Checkpoint:
    """A file that is saved row by row, so a stopped run carries on where it stopped."""
    def __init__(self, path, key=None):
        self.path, self.key, self.done_path = path, key, path + '.done'
        self.seen = {r.get(key) for r in read_jsonl(path)} if key else set()
        self.done = set(open(self.done_path, encoding='utf-8').read().split('\n')) if os.path.exists(self.done_path) else set()

    def add(self, rows):
        n = 0
        with open(self.path, 'a', encoding='utf-8', newline='') as f:
            for r in rows:
                if self.key:
                    if r.get(self.key) in self.seen:
                        continue
                    self.seen.add(r.get(self.key))
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
                n += 1
            f.flush()
            os.fsync(f.fileno())
        return n

    def mark(self, unit):
        if unit not in self.done:
            self.done.add(unit)
            with open(self.done_path, 'a', encoding='utf-8') as f:
                f.write(str(unit) + '\n')


# ------------------------------------------------------------------ network
CHALLENGE = re.compile(r'(?i)captcha|cf-chl|px-captcha|just a moment|unusual traffic|access denied')


class Net:
    def __init__(self, c, label='', impersonate='chrome'):
        self.c, self.label, self.calls, self.t0 = c, label, 0, time.time()
        self.s, self.imp, self.last = None, impersonate, {}

    def rule(self, host):
        h = self.c.get('hosts') or {}
        return h.get(host) or h.get('default') or {'gap': 3.0}

    def req(self, method, url, ok=(200,), gap=None, **kw):
        host = urlparse(url).netloc
        if self.s is None:
            from curl_cffi import requests as cr
            self.s = cr.Session(impersonate=self.imp) if self.imp else cr.Session()
        r = self.rule(host)
        kw.setdefault('timeout', 60)
        for attempt in (1, 2):
            wait = self.last.get(host, 0) + (gap or r.get('gap', 3.0)) - time.time()
            if wait > 0:
                time.sleep(wait)
            self.calls += 1
            try:
                x = self.s.request(method, url, **kw)
                st = x.status_code
            except Exception:
                x, st = None, -1
            self.last[host] = time.time()
            body = x.text[:5000] if x is not None and 'pdf' not in x.headers.get('content-type', '') else ''
            if st in (401, 403, 429) or (st != 200 and CHALLENGE.search(body)) or 'Just a moment' in body[:3000]:
                raise Blocked(f'HTTP {st} from {host}. {r.get("if_refused") or "Stop and come back later."}')
            if st in ok:
                return x
            if attempt == 1 and (st == -1 or st >= 500):
                time.sleep(30)
                continue
            raise RuntimeError(f'HTTP {st} {url[:200]}')

    def rate(self):
        el = time.time() - self.t0
        return self.calls / el * 60 if el > 1 else 0.0


def archive_nearest(net, url, day, max_days=45):
    """The Wayback Machine copy of a page closest to a date: (timestamp, html), or (None, None) if none is close enough.
    The archive is a free library: settings.yaml keeps this to one page every 30 seconds."""
    day = dt.date.fromisoformat(str(day)[:10])
    x = net.req('GET', f'https://web.archive.org/web/{day:%Y%m%d}120000id_/{url}', ok=(200, 404), timeout=120)
    m = re.search(r'/web/(\d{14})', str(x.url))
    if x.status_code == 404 or not m or abs((dt.datetime.strptime(m.group(1)[:8], '%Y%m%d').date() - day).days) > max_days:
        return None, None
    return m.group(1), x.text


def confirm_calls(what, planned):
    """Some services have a monthly allowance, so the script says how many calls it needs and waits for you to pass --calls N."""
    if planned > int(arg('--calls', '0')):
        raise SystemExit(f'{what}: this needs {planned:,} calls. If that is fine, run it again with --calls {planned}')


# ------------------------------------------------------------------ small helpers
def km(a, b, c, d):
    return 6371 * 2 * math.asin(math.sqrt(math.sin(math.radians(c - a) / 2) ** 2 + math.cos(math.radians(a)) * math.cos(math.radians(c))
                                          * math.sin(math.radians(d - b) / 2) ** 2))


# ------------------------------------------------------------------ store lists made by the first two folders
def _newest(folder, stem):
    f = sorted(glob.glob(os.path.join(REPO, '1-stores-and-catchments', folder, 'output', stem + '_20*.csv')))
    if not f:
        raise SystemExit(f'No store list yet. Run the script in 1-stores-and-catchments/{folder} first.')
    return read_csv(f[-1])


def wingstops(coming_soon=False):
    """US Wingstops from the newest daily file. Coming-soon stores are left out unless asked for.
    site_id is the number wingstop.com uses for the store on its own pages."""
    return [dict(key=r['store_number'], brand='Wingstop', address=r['address'], city=r['city'], state=r['region'], zip=r['postal_code'],
                 lat=float(r['lat']), lon=float(r['lon']), open_date=r['open_date'][:10], status=r['status'], site_id=r['id'])
            for r in _newest('1-store-tracker', 'stores')
            if r['country'] == 'United States' and r['lat'] and (coming_soon or 'coming' not in r['status'].lower())]


def competitors():
    """US stores of the 11 competitor chains from the newest daily file, without closed and coming-soon stores."""
    return [dict(key=r['brand'] + '|' + r['store_id'], brand=r['brand'], address=r['address'], city=r['city'], state=r['state'], zip=r['zip'],
                 lat=float(r['lat']), lon=float(r['lon']), open_date=r['open_date'][:10], status=r['status'])
            for r in _newest('2-competitor-stores', 'comps')
            if r['lat'] and not r['status'].lower().startswith(('closed', 'coming'))]
