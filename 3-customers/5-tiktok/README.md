# TikTok

## What I wanted to know

How many people watch Wingstop's own videos, and how many of those views were paid for.

## Where it comes from

Each video's public page, `https://www.tiktok.com/@wingstop/video/{number}`. TikTok writes the counts into the page as plain data, in a block called `__UNIVERSAL_DATA_FOR_REHYDRATION__`. No sign-in is needed.

`video_ids.txt` has the 1,162 video numbers. I collected them from Wingstop's profile page and from urlebird.com, a public site that lists TikTok videos.

## How the code works

It opens each page and reads plays, likes, comments, shares, saves and the date. It also reads `isAd`, TikTok's own mark for a video that was used as an ad.

## Run it

```
python tiktok.py
```

At one page a second it takes about 20 minutes. To add new videos, put their numbers in `video_ids.txt`.

## What you get

`sample_tiktok.csv` shows the latest ten. The counts are from the end of November 2026.

| | Videos | Used as ads | Share |
|---|---|---|---|
| 2024 | 164 | 12 | 7% |
| 2025 | 292 | 222 | 76% |
| 2026 | 576 | 451 | 78% |

So Wingstop posts far more than before, and most of it is now paid. Counts keep rising after a video is posted, so a page read today shows more than I have.

I checked the reader on a made-up page in TikTok's format. I did not run this version on the live site.

## Where it goes in the model

It has no sheet in the model. It feeds the quarterly table on the [Customers](..) page.
