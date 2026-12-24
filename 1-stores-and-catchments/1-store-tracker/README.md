# Store tracker

## What I wanted to know

How many Wingstops are open today, where each one is, and when it opened. The company reports this once a quarter. Its website shows it every day.

## Where it comes from

Open Wingstop's store finder with the browser's developer tools on the Network tab, and you can see the calls the page makes to fill itself in. Two of them matter for the US:

| Call | What it returns |
|---|---|
| `GET https://ecomm.wingstop.com/api/locations/states` | The id of every US store, by state and city |
| `POST https://ecomm.wingstop.com/location-worker?type=ids` | Full details for up to 100 stores at a time |

The second call returns the address, the coordinates, the open date, and flags for "coming soon" and "newly opened". The whole country takes about 30 calls.

Outside the US there is no single list, because each country is run by a franchise partner with its own website. Ten countries and two more ordering sites share the same system, so one function reads all of them. Mexico, Indonesia, Qatar, the UAE and the Gulf partner each have their own function.

## How the code works

1. It reads each website in turn and turns every store into the same row: country, store number, address, coordinates, status, open date.
2. It adds 17 US stores that Wingstop counts but does not show on its website. Eleven are delivery kitchens. They are listed in the 2026 franchise document and saved here in `offlocator_stores.csv`.
3. It compares today's list with the last one and writes down what changed.
4. If a website does not answer, that country keeps its last list and is marked as carried.

## Run it

```
pip install -r ../../requirements.txt
python store_tracker.py
```

It takes a few minutes and writes to `output/`. Run it daily and `changes.csv` builds up on its own.

Mexico needs one extra step. Its ordering site sends a public token with every call. Open wingstopmexico.com, start an order, find the call to `cms.wingstopmexico.com` on the Network tab, and copy the value after "Bearer" into the `WINGSTOP_MX_TOKEN` environment variable. Without it, the other countries still run.

## What you get

`sample_stores.csv` and `sample_changes.csv` show the two files. This was the count on 20 December 2026, when every website answered:

| | Reported, 26 Sep 2026 | Open, 20 Dec 2026 | Coming soon |
|---|---|---|---|
| US | 2,787 | 2,869 | 6 |
| International | 544 | 561 | not shown |
| Total | 3,331 | 3,430 | 6 |

Your count will be later than mine, so it will be higher or lower. The method is the same.

Coming-soon stores appear only a week or two before they open, so that column is not the full pipeline.

## Where it goes in the model

Domestic Franchised Locations, Domestic Owned Locations and International Locations. Every other page in this repository starts from this store list.
