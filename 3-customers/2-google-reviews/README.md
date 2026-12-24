# Google reviews

## What I wanted to know

The same as on DoorDash, but for everyone who visits a store and not only for delivery. It is a second, separate check.

## Where it comes from

Two calls that google.com makes itself. No sign-in is needed.

| Step | Call |
|---|---|
| Find the store's listing | `GET https://www.google.com/search?tbm=map&q={name and address}` |
| Read its ratings | `GET https://www.google.com/httpservice/web/PrivateLocalSearchUiDataService/GetLocalBoqProxy?reqpld=...` |

The second one fills the "Google reviews" window on a search page. It gives 60 ratings at a time, newest first, with the exact time of each. It also gives ratings that have stars and no words, which is what most people leave.

## How the code works

1. It searches for each store and keeps the listing only if the name matches and it is within 1.5 km of the store, or 0.3 km for competitors.
2. It reads that listing's ratings page by page until January 2020.
3. It saves the date, the stars and the text. The reviewer's name is not saved.

## Run it

```
python google_reviews.py
python google_reviews.py --comps
```

It makes about three requests a second and stops if Google refuses. Wingstop takes a few hours and the competitors much longer. You can stop it and start again at any time.

## What you get

695,975 ratings for Wingstop and 3.86 million for the competitors, up to December 2026.

My own run used three of these readers side by side. This version uses one, which is slower but simpler. I checked it on a saved page and did not run it on the live site.

## Where it goes in the model

The Google rows of DoorDash Reviews. Some stores ran promotions to get more ratings, and [Reviews against sales](../4-reviews-vs-sales) takes those stores out first.
