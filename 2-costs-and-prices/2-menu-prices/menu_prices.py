"""Today's price of every item at every Wingstop, from the menu on wingstop.com. No sign-in needed.

  python menu_prices.py

When you pick a store on wingstop.com, the page asks one address for that store's menu. This script asks the same address for every open
store. The number it sends is the 'id' column that the store tracker saves, not the store number on the door.
Output: data/prices/menu_YYYY-MM-DD.csv, one line per store and item.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'shared'))
import common

CFG = common.load_config()
MENU = 'https://ecomm.wingstop.com/menu-worker'
HEAD = {'origin': 'https://www.wingstop.com', 'referer': 'https://www.wingstop.com/'}


def read_menu(j):
    """[(category, item, price)]. Some lines hold one item, others a group such as a combo in several sizes."""
    rows = []
    for c in j['data']['categories']:
        for p in c.get('products') or []:
            for i in [p['item']] if p.get('item') else (p.get('itemGroup') or {}).get('items') or []:
                if i.get('price') is not None:
                    rows.append((c.get('name', ''), i['name'].strip(), i['price']))
    return rows


def main():
    net, out = common.Net(CFG, 'menu'), common.out_dir(CFG, 'prices')
    stores = [s for s in common.wingstops() if s['site_id']]
    file = common.Checkpoint(os.path.join(out, f'menu_{common.TODAY}.jsonl'))
    for n, s in enumerate(stores):
        if s['key'] in file.done:
            continue
        x = net.req('GET', MENU, params={'locationId': s['site_id'], 'serviceMode': 'carryout'}, headers=HEAD, ok=(200, 404))
        if x.status_code == 200:                    # 404: the store has no online ordering
            file.add(dict(store=s['key'], state=s['state'], date=common.TODAY, category=a, item=b, price=c) for a, b, c in read_menu(x.json()))
        file.mark(s['key'])
        common.status(CFG, 'menu_prices', 'stores', n + 1, len(stores), net.t0)
    rows = list(common.read_jsonl(file.path))
    common.write_csv(os.path.join(out, f'menu_{common.TODAY}.csv'), list(rows[0]), rows)


if __name__ == '__main__':
    main()
