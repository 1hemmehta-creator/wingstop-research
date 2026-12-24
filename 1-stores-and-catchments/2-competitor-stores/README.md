# Competitor stores

## What I wanted to know

Where every store of the 11 chains Wingstop competes with is, every day, so I can see who else sits in each catchment and who is opening.

## Where it comes from

Each chain's own store finder. No sign-in is needed for any of them.

| Chain | Where the store finder gets its list |
|---|---|
| Chick-fil-A, KFC | The search on `locator.chick-fil-a.com` and `locations.kfc.com`, asked for every store within 250,000 miles |
| Church's, Krispy Krunchy | Yext, the service that runs their store search: `cdn.yextapis.com/v2/accounts/me/search/vertical/query` |
| Zaxby's | The same service, but as a full list: `cdn.yextapis.com/v2/accounts/me/entities` |
| Popeyes | `czqk28jt.apicdn.sanity.io/v1/graphql/prod_plk_us/default` |
| Dave's Hot Chicken | `daveshotchicken.com/api/v2/locations` |
| Chicken Salad Chick | `www.chickensaladchick.com/api/v2/locations` |
| Buffalo Wild Wings and BWW GO | `api-idp.buffalowildwings.com` |
| It's Just Wings | The store pages at `locations.itsjustwings.com` |

The keys in the script are the public ones each website sends to every visitor's browser. None of them is mine.

## How the code works

1. One small function per chain reads its list and turns each store into the same row: brand, store number, address, coordinates, status, open date.
2. Coming-soon and projected stores are kept with their date, because they show what is opening next.
3. The new list is compared with the last one, and every opening, closing and changed date goes into `comps_changes.csv`.
4. If a chain's website does not answer, or suddenly shows far fewer stores, the last good list is kept and marked.

## Run it

```
python comps_tracker.py
```

Files go to `output/`.

## What you get

`sample_comps.csv` has one store of each chain and `sample_changes.csv` the latest changes. This is the count on 23 December 2026, without closed and coming-soon stores:

| Chain | Stores |
|---|---|
| Krispy Krunchy Chicken | 3,814 |
| KFC | 3,595 |
| Chick-fil-A | 3,485 |
| Popeyes | 3,440 |
| Buffalo Wild Wings | 1,157 |
| It's Just Wings | 1,150 |
| Zaxby's | 1,043 |
| Church's Chicken | 775 |
| Dave's Hot Chicken | 457 |
| Chicken Salad Chick | 364 |
| Buffalo Wild Wings GO | 294 |

I have run this tracker daily since 4 December. The version here is the same code tidied up, and I have not run the tidy version on the live sites.

## Where it goes in the model

Domestic Comps Locations, and the competitor columns in Domestic Catchments.
