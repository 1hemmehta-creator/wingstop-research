# Meta ads

## What I wanted to know

How many ads Wingstop runs on Facebook and Instagram, and how long it keeps each one.

## Where it comes from

Meta's Ad Library, which shows every ad a company is running and those that ended recently:

`https://www.facebook.com/ads/library/?active_status=all&ad_type=all&country=US&view_all_page_id=84579814673`

84579814673 is Wingstop's page number. As you scroll, the page asks `facebook.com/api/graphql/` for the next 30 ads with a request named `AdLibrarySearchPaginationQuery`.

## How the code works

1. `ads.js` scrolls once and listens for that request.
2. It sends it again with the marker for the next page, 30 ads at a time, 1.5 seconds apart, until there are no more.
3. For each ad it keeps the start and end date, the format, where it was shown, how many versions it has and the text.
4. At the end it opens the receiver's page in the same tab and hands over 200 ads at a time.

## Run it

```
python ../receiver.py
```

Then sign in to Facebook, open the address above, press F12 and paste `ads.js` into the console. [Customers](..) explains the signed-in part.

## What you get

`sample_meta.csv` shows the latest ten of Wingstop's 1,048 ads, read on 29 November 2026. 288 of them were still running.

The oldest one started on 13 April 2026, because Meta drops ordinary ads some time after they end. So this shows what is running now and cannot show earlier years. Meta gives no spend for ordinary ads either.

This script repeats the request I used in November, tidied up. I have not run this version on the live site.

## Where it goes in the model

It has no sheet in the model. It feeds the quarterly table on the [Customers](..) page.
