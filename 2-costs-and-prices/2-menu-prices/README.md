# Menu prices

## What I wanted to know

What every Wingstop charges for every item today, and how that has changed since 2021. Franchisees set their own prices, so there is no national menu.

## Where it comes from

| Script | Source |
|---|---|
| `menu_prices.py` | The menu on wingstop.com: `GET https://ecomm.wingstop.com/menu-worker?locationId={id}&serviceMode=carryout` |
| `delivery_prices.py` | Old copies of Uber Eats store pages in the Internet Archive. Uber Eats writes the full menu into each page as plain data |

## How the code works

**Today.** It asks the website for the menu of each open store and saves every item with its price.

**The past.** For each store and quarter it takes the archived page nearest to the middle of the quarter, and no more than 45 days away. Every price keeps the date of its page. Nothing is filled in between two dates.

**Delivery to carryout.** Delivery prices are higher than Wingstop's own. `markup` compares the same item at the same store at the same time and takes the middle ratio:

| Period | Uber Eats price over Wingstop's own |
|---|---|
| To July 2025 | 1.152 |
| August 2025 to August 2026 | 1.182 |
| From September 2026 | 1.200 |

Dividing an old Uber Eats price by that ratio gives the carryout price. In the model those rows say "Uber Eats ÷ 1.182" in the source column, so you can always tell them from prices read on wingstop.com.

## Run it

```
python menu_prices.py
python delivery_prices.py fetch stores.csv --calls 2000
```

`menu_prices.py` takes over an hour, because it waits between stores. The Internet Archive is a free charity and blocks heavy users, so `delivery_prices.py` makes one request every 30 seconds and stops when it is refused. Please keep it that way.

## What you get

`sample_prices.csv` shows a few items at a few stores. My full file has 363,443 prices from September 2021 to November 2026.

I checked both readers on saved pages. I did not run them again on the live sites. My own run also read archived pages from wingstop.com, Postmates and Common Crawl, which this script leaves out to keep it simple.

## Where it goes in the model

Domestic Owned SKU Prices and Domestic Franchised SKU Prices for today, Carryout SKU History and Delivery SKU History for the past.
