"""Plays, likes, comments, shares and saves for every video on Wingstop's TikTok, and whether TikTok marks it as an ad.

  python tiktok.py

video_ids.txt holds the video numbers, one a line. Each video has a public page, and TikTok writes the counts into that page as plain
data, so the script reads the page and never touches TikTok's own signed calls. No sign-in needed.

Output: data/social/tiktok.csv
"""
import datetime as dt, json, os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'shared'))
import common

CFG = common.load_config()
OUT = common.out_dir(CFG, 'social')


def read_video(html):
    data = re.search(r'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>', html, re.S).group(1)
    v = json.loads(data)['__DEFAULT_SCOPE__']['webapp.video-detail']['itemInfo']['itemStruct']
    n = v['stats']
    return dict(id=v['id'], date=dt.datetime.fromtimestamp(int(v['createTime']), dt.timezone.utc).date().isoformat(), plays=n.get('playCount'),
                likes=n.get('diggCount'), comments=n.get('commentCount'), shares=n.get('shareCount'), saves=n.get('collectCount'),
                ad=bool(v.get('isAd')), account=(v.get('author') or {}).get('uniqueId', ''), caption=v.get('desc', ''))


def main():
    net, file = common.Net(CFG, 'tiktok'), common.Checkpoint(os.path.join(OUT, 'tiktok.jsonl'), 'id')
    ids = open(os.path.join(HERE, 'video_ids.txt')).read().split()
    for n, i in enumerate(ids):
        if i not in file.done:
            x = net.req('GET', f'https://www.tiktok.com/@wingstop/video/{i}', ok=(200, 404))
            if x.status_code == 200:                # 404: the video was taken down
                file.add([read_video(x.text)])
            file.mark(i)
            common.status(CFG, 'tiktok', 'videos', n + 1, len(ids), net.t0)
    rows = [r for r in common.read_jsonl(file.path) if r['account'].lower() == 'wingstop']
    common.write_csv(os.path.join(OUT, 'tiktok.csv'), list(rows[0]), sorted(rows, key=lambda r: r['date']))


if __name__ == '__main__':
    main()
