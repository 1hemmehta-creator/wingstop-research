# Wingstop research

This repository shows where the numbers in my Wingstop model come from and how I got them. Every page takes one source, says where the data sits on the internet, explains the code in plain words, and names the sheet in the model it goes to. You can run any of it yourself.

I wrote it to explain the process, so it holds code and small samples. The full data is in the model.

## The three parts

**[1. Stores and catchments](1-stores-and-catchments).** Where every Wingstop is, who can reach it, and how many new customers each new store brings.

| Page | Question | Where the data comes from | Sheet in the model |
|---|---|---|---|
| [Store tracker](1-stores-and-catchments/1-store-tracker) | How many stores are open, where, since when? | The store finder on wingstop.com and its partners' websites | Domestic Franchised, Domestic Owned and International Locations |
| [Competitor stores](1-stores-and-catchments/2-competitor-stores) | Where are the 11 chains it competes with? | Each chain's store finder | Domestic Comps Locations |
| [Catchments](1-stores-and-catchments/3-catchments) | Who can reach each store in 10 minutes? | Mapbox drive areas, Census, traffic counts | Domestic Catchments |
| [Strict catchment](1-stores-and-catchments/4-strict-catchment) | How many of them had no Wingstop before? | The same files, in order of opening | Domestic Catchments, last column |
| [White space](1-stores-and-catchments/5-white-space) | Where is there still room for a store? | The same files, over the whole country | Potential Pipeline |

**[2. Costs and prices](2-costs-and-prices).** What a store costs to open and what it charges.

| Page | Question | Where the data comes from | Sheet in the model |
|---|---|---|---|
| [Franchise documents](2-costs-and-prices/1-franchise-documents) | What does a franchisee pay and earn, and how many stores opened and closed? | The Minnesota register of franchise documents | FDD Scrapes, Franchise Unit Economics |
| [Menu prices](2-costs-and-prices/2-menu-prices) | What does each store charge, now and since 2021? | The menu on wingstop.com, old Uber Eats pages | The four SKU sheets |

**[3. Customers](3-customers).** Whether people are ordering more or less, and how they react to the marketing.

| Page | Question | Where the data comes from | Sheet in the model |
|---|---|---|---|
| [DoorDash reviews](3-customers/1-doordash-reviews) | Are delivery orders growing? | Store pages and reviews on doordash.com | DoorDash Reviews |
| [Google reviews](3-customers/2-google-reviews) | Do all visits say the same? | The review window on google.com | DoorDash Reviews, the Google rows |
| [Reddit](3-customers/3-reddit) | What do customers and staff complain about? | Arctic Shift, a public archive | Reading, not in the model |
| [Reviews against sales](3-customers/4-reviews-vs-sales) | Do reviews track reported same-store sales? | The two review files above | DoorDash Reviews |
| [TikTok](3-customers/5-tiktok), [Instagram](3-customers/6-instagram), [Meta ads](3-customers/7-meta-ads) | Does the marketing still reach people? | Public video pages, and signed-in pages for the other two | Not in the model |

## How to find a source like these

Almost every page here started the same way. Open the website in Chrome, press F12, choose the Network tab and use the page: search for a store, open a menu, scroll through reviews. The page asks an address for its data and the answer is usually a clean table. The script asks the same address, one store after another.

## Run it

You need Python 3.11 or newer.

```
pip install -r requirements.txt
cd 1-stores-and-catchments/1-store-tracker
python store_tracker.py
```

Start with the store tracker, because every other script reads its list of stores. After that, each page can be run on its own, and its README says what it needs first.

- **Settings** are in `shared/settings.yaml`: the pause between requests for each website, the 10 minutes, the income band, the lists of names.
- **Shared code** is in `shared/`. `common.py` makes the requests, waits between them and stops when a website refuses. `people.py` counts residents, workers and drivers.
- **Results** go to `data/`, or to `output/` for the two trackers.
- **Two things need your own account.** Mapbox gives a free token for the drive areas. DoorDash reviews, Instagram and Meta ads are read from your own signed-in browser tab, and [Customers](3-customers) shows how. There are no passwords or keys of mine in here.

## What to expect when you run it

You will get the same method and very close numbers, not the same digits. Stores open every week, reviews keep coming in and counts on videos rise. Each page gives the date of my numbers.

This is the code I used, shortened and cleaned up so it can be read. I checked it on my saved data, and each page says what was checked and what I have not run again on the live website.
