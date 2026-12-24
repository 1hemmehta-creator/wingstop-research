"""TikTok, Instagram and Meta ads side by side, one row a quarter.

  python social_by_quarter.py

It reads what 5-tiktok, 6-instagram and 7-meta-ads saved, whichever of them exist. Medians are used for plays and likes, because one
video with 61 million plays would otherwise decide the whole quarter.
Output: data/social/by_quarter.csv
"""
import os, sys
import pandas as pd
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'shared'))
import common

CFG = common.load_config()
DATA = CFG['paths']['data_dir']


def quarter(days):
    d = pd.to_datetime(days)
    return d.dt.year.astype(str) + '-Q' + d.dt.quarter.astype(str)


def tiktok(t):
    t['q'], t['ad'] = quarter(t.date), t.ad.astype(str).str.lower().eq('true')
    g = t.groupby('q')
    engaged = t[['likes', 'comments', 'shares', 'saves']].sum(axis=1).groupby(t.q).sum()
    return pd.DataFrame({'tiktok_videos': g.size(), 'tiktok_ads': g.ad.sum(), 'tiktok_plays': g.plays.sum(), 'tiktok_median_plays': g.plays.median(),
                         'tiktok_median_plays_not_ads': t[~t.ad].groupby('q').plays.median(), 'tiktok_engagement_per_play': (engaged / g.plays.sum()).round(4)})


def instagram(posts, reels):
    p = posts.drop_duplicates('id').merge(reels.drop_duplicates('id')[['id', 'plays']], on='id', how='left')
    p['q'] = quarter(p.date)
    seen = p[~p.counts_hidden.astype(str).str.lower().eq('true')]                       # Wingstop hides the counts on some posts
    g = seen.groupby('q')
    return pd.DataFrame({'instagram_posts': p.groupby('q').size(), 'instagram_reels': p[p.kind == 'clips'].groupby('q').size(),
                         'instagram_median_likes': g.likes.median(), 'instagram_median_comments': g.comments.median(),
                         'instagram_median_reel_plays': seen[seen.kind == 'clips'].groupby('q').plays.median()})


def meta(ads, read_on):
    a = ads[ads.page == 'Wingstop'].drop_duplicates('id').copy()
    a['first'] = pd.to_datetime(a.start)
    a['last'] = pd.to_datetime(a.end.replace('', None)).where(~a.active.astype(bool)).fillna(pd.Timestamp(read_on))
    a['q'], a['days'] = quarter(a.start), (a['last'] - a['first']).dt.days + 1
    live = pd.Series([d for x, y in zip(a['first'], a['last']) for d in pd.date_range(x, y)])
    return pd.DataFrame({'meta_ads_started': a.groupby('q').size(), 'meta_median_days_run': a.groupby('q').days.median(), 'meta_ad_days': quarter(live).value_counts()})


def load(name):
    f = os.path.join(DATA, 'signed_in', name + '.jsonl')
    return pd.DataFrame(common.read_jsonl(f)) if os.path.exists(f) else None


def main():
    parts, f = [], os.path.join(DATA, 'social', 'tiktok.csv')
    if os.path.exists(f):
        parts.append(tiktok(pd.read_csv(f)))
    if load('instagram_posts') is not None:
        parts.append(instagram(load('instagram_posts'), load('instagram_reels')))
    if load('meta_ads') is not None:
        parts.append(meta(load('meta_ads'), common.arg('--meta-read-on', common.TODAY)))
    out = pd.concat(parts, axis=1).sort_index()
    out = out[out.index >= '2021-Q1']
    out.to_csv(os.path.join(common.out_dir(CFG, 'social'), 'by_quarter.csv'), index_label='quarter')
    print(out.to_string())


if __name__ == '__main__':
    main()
