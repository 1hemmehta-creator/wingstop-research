"""Franchise disclosure documents: find them, download them and read the store counts out of them.

  python fdd_tables.py list                  every filing for the names in shared/settings.yaml
  python fdd_tables.py get 16571-202103-03   download a document by its number in that list
  python fdd_tables.py item20 <pdf>          stores at the start and end of each year, opened and closed. Every row is checked by adding it up
  python fdd_tables.py pages <pdf> 7         print one section to read it yourself
  python fdd_tables.py dump <pdf>            save all the text

Every US franchisor files this document each year, and Minnesota puts it online. Section 7 is the cost to open a store, section 11 the
advertising fund, section 19 sales per store and section 20 the store counts. Sections 7, 11 and 19 change layout every year and from
brand to brand, so I read those from the printed pages. Only section 20 is read by code.
"""
import glob, html, json, os, re, sys, urllib.parse
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'shared'))
import common

CFG = common.load_config()
REGISTRY = 'https://cards.web.commerce.state.mn.us'
OUT = common.out_dir(CFG, 'fdd')
INDEX = os.path.join(OUT, 'mn_filings.json')


def parse_list(h):
    out = []
    for r in re.findall(r'<tr[^>]*>(.*?)</tr>', h, re.S):
        c = [html.unescape(re.sub(r'\s+', ' ', re.sub('<[^>]+>', '', x)).strip()) for x in re.findall(r'<td[^>]*>(.*?)</td>', r, re.S)]
        a = re.findall(r'href="([^"]+download[^"]+)"', r)
        if len(c) >= 9:
            out.append(dict(doc=c[0], franchisor=c[1], names=c[2], type=c[3], year=c[4], fileno=c[5], notes=c[6], received=c[7], url=html.unescape(a[0]) if a else ''))
    return out


def listing():
    """Search the Minnesota registry for each name in shared/settings.yaml."""
    net, rows = common.Net(CFG, 'mn'), []
    for n in CFG['fdd_names']:
        rows += parse_list(net.req('GET', REGISTRY + '/franchise-registrations?doSearch=true&franchiseName=' + urllib.parse.quote(n), timeout=120).text)
    if not rows:
        raise SystemExit('No filing found. Check the spelling of the names in shared/settings.yaml.')
    common.replace_text(INDEX, json.dumps(rows, indent=0))
    for r in rows:
        print(r['doc'], r['year'], r['received'], r['type'][:40], '|', r['names'][:40], '|', r['notes'][:40])


def get(docs):
    """Download documents by their number in the list."""
    net, idx = common.Net(CFG, 'mn'), {r['doc']: r for r in json.load(open(INDEX, encoding='utf-8'))}
    for n, d in enumerate(docs):
        p = os.path.join(OUT, d + '.pdf')
        if not os.path.exists(p):
            x = net.req('GET', REGISTRY + idx[d]['url'].replace('{', '%7B').replace('}', '%7D'), timeout=600)
            if x.content[:4] != b'%PDF':
                raise RuntimeError(f'{d} is not a PDF')
            with open(p, 'wb') as f:
                f.write(x.content)
        common.status(CFG, 'fdd', d, n + 1, len(docs), net.t0)


def page_texts(pdf):
    """Text as it stands after the edits: red spans (deleted words) are left out, blue spans (inserted words) stay."""
    import fitz
    out, removed = [], 0
    for pg in fitz.open(pdf):
        t = []
        for b in pg.get_text('dict')['blocks']:
            for l in b.get('lines', []):
                s = [x['text'] for x in l['spans'] if x['color'] != 0xff0000]
                removed += sum(x['color'] == 0xff0000 for x in l['spans'])
                if ''.join(s).strip():
                    t.append(''.join(s).strip())
        out.append('\n'.join(t))
    if removed:
        print(os.path.basename(pdf), 'shows its edits:', removed, 'deleted pieces of text left out')
    if sum(len(x) for x in out) < 200 * len(out):
        print('CHECK', os.path.basename(pdf), 'has almost no text: scanned pages, read them as images')
    return out


def item_pages(pages, n):
    """Pages from the last 'ITEM n' heading outside the table of contents to the next Item's heading."""
    at = lambda k: [i for i, t in enumerate(pages) if re.search(rf'(?m)^\s*ITEM\s+{k}\b', t) and len(re.findall(r'(?m)^\s*ITEM\s+\d+', t)) < 5]
    a = at(n)
    if not a:
        return []
    b = [i for i in at(n + 1) if i >= a[0]]
    return list(range(a[0], (b[0] if b else a[0] + 8) + 1))


num = lambda s: int(re.sub(r'[,+\s]', '', s).replace('(', '-').replace(')', '').replace('\u2212', '-').replace('\u2013', '-'))
NUM = re.compile(r'^[+\-\u2212\u2013(]?\d[\d,]*\)?$')


def rows_after(tokens, width):
    """(label, year, numbers) for each year token followed by exactly `width` numbers. The last text line above is the label."""
    label, i = '', 0
    while i < len(tokens):
        t = tokens[i]
        nxt = tokens[i + 1:i + 1 + width]
        if re.fullmatch(r'(19|20)\d\d', t) and len(nxt) == width and all(NUM.match(x) for x in nxt):
            yield label, int(t), [num(x) for x in nxt]
            i += width + 1
        else:
            if not NUM.match(t):
                label = t
            i += 1


def item20(text):
    """Table 1: stores at the start and end of each year. Table 3: opened, closed and left. Every row must add up."""
    tok = [x.strip() for x in text.split('\n') if x.strip()]
    cut = {}
    for i, t in enumerate(tok):
        m = re.match(r'(?i)table\s+(?:no\.?\s*)?(\d)\b', t)
        if m:
            cut.setdefault(int(m.group(1)), i)
    part = lambda k: tok[cut[k]:min([v for v in cut.values() if v > cut[k]] or [len(tok)])] if k in cut else []
    t1 = [dict(table=1, outlets=l, year=y, start=a, end=b, change=c, ok=b - a == c) for l, y, (a, b, c) in rows_after(part(1), 3)]
    t3 = [dict(table=3, outlets='Franchised total', year=y, start=v[0], opened=v[1], terminated=v[2], not_renewed=v[3], reacquired=v[4], ceased=v[5], end=v[6],
               ok=v[0] + v[1] - sum(v[2:6]) == v[6]) for l, y, v in rows_after(part(3), 7) if re.match(r'(?i)totals?\b', l)]
    return t1 + t3


def files(p):
    return sorted(glob.glob(os.path.join(p, '*.pdf'))) if os.path.isdir(p) else [p]


def main(cmd, rest):
    if cmd == 'list':
        listing()
    elif cmd == 'get':
        get(rest)
    elif cmd == 'pages':
        pages = page_texts(rest[0])
        for i in item_pages(pages, int(rest[1])):
            print(f'\n=== page {i + 1}\n{pages[i]}')
    else:
        for p in files(rest[0]):
            pages = page_texts(p)
            if cmd == 'dump':
                common.replace_text(os.path.join(OUT, os.path.basename(p)[:-4] + '.txt'), '\n'.join(f'=== page {i + 1}\n{t}' for i, t in enumerate(pages)))
                continue
            rows = item20('\n'.join(pages[i] for i in item_pages(pages, 20)) or '\n'.join(pages))
            print('\n' + os.path.basename(p), '' if rows else 'NO TABLE READ: open the Item 20 pages')
            for r in rows:
                print(' ', 'ok   ' if r['ok'] else 'CHECK', {k: v for k, v in r.items() if k not in ('table', 'ok')})


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else print(__doc__)
