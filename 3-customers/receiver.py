"""Saves what a signed-in browser tab sends it.

DoorDash's written reviews, Instagram and Meta's Ad Library only answer a signed-in browser. So the short scripts in those folders run
inside your own tab, and hand their results to this program, which writes them to data/signed_in/. It listens only on this computer.

DoorDash's page may send to it directly. Instagram and Facebook do not let their pages talk to other addresses, so there the script opens
http://127.0.0.1:8765/save/... in the same tab with the rows in the address, and the small page below stores them.

  python receiver.py          leave it running, then follow the README of the page you want
"""
import json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'shared'))
import common

OUT = common.out_dir(common.load_config(), 'signed_in')
FILES = {n: common.Checkpoint(os.path.join(OUT, n + '.jsonl'), 'id') for n in ('doordash_reviews', 'instagram_posts', 'instagram_reels', 'meta_ads')}
SITES = ('https://www.doordash.com', 'http://127.0.0.1:8765')
SAVE_PAGE = '''<body style="font:18px Garamond;margin:3em"><p id="m">Saving...</p><script>
const name = location.pathname.split('/')[2], rows = JSON.parse(decodeURIComponent(location.hash.slice(1)));
fetch('/' + name, {method: 'POST', body: JSON.stringify({rows})}).then(r => r.json()).then(j =>
  document.getElementById('m').textContent = rows.length + ' rows received, ' + j.saved + ' new. Go back in this tab and paste the script again.');
</script>'''


def doordash_todo():
    """DoorDash store ids that have not been read yet, from 1-doordash-reviews/doordash_ratings.py."""
    f = os.path.join(OUT, '..', 'doordash', 'store_ids.csv')
    rows = common.read_csv(f) if os.path.exists(f) else []
    return [[r['doordash_id'], r['store']] for r in rows if r['doordash_id'] not in FILES['doordash_reviews'].done]


class Handler(BaseHTTPRequestHandler):
    def reply(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        site = self.headers.get('Origin', '')
        if site in SITES:
            self.send_header('Access-Control-Allow-Origin', site)
            self.send_header('Access-Control-Allow-Headers', 'content-type')
            self.send_header('Access-Control-Allow-Private-Network', 'true')
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.reply({})

    def do_GET(self):
        if self.path == '/doordash_todo':
            return self.reply(doordash_todo())
        if self.path.startswith('/save/'):
            body = SAVE_PAGE.encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            return self.wfile.write(body)
        self.reply({}, 404)

    def do_POST(self):
        name = self.path.strip('/')
        if name not in FILES or self.headers.get('Origin') not in SITES:
            return self.reply({}, 404)
        j = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        n = FILES[name].add(j['rows'])                      # a row already saved is skipped, so running twice is safe
        if j.get('done'):
            FILES[name].mark(j['done'])
        print(f'{name}: {n} new rows, {len(FILES[name].seen):,} saved', flush=True)
        self.reply({'saved': n})

    def log_message(self, *a):
        pass


if __name__ == '__main__':
    print('Listening on http://127.0.0.1:8765. Press Ctrl+C to stop.')
    HTTPServer(('127.0.0.1', 8765), Handler).serve_forever()
