# DoorDash reviews

## What I wanted to know

How many people order from each Wingstop on DoorDash, and whether that number is growing faster or slower than at the competitors nearby. DoorDash does not publish orders. Customers can rate after each order, so the number of reviews moves with the number of orders.

## Where it comes from

| Step | Address on doordash.com | Sign-in |
|---|---|---|
| Find each store's DoorDash number | The city pages in `sitemap-city_business-doordash-index.xml` | No |
| Ratings and stars per store | `POST /graphql/storepageFeed`, the call that fills a store page | No |
| Every review with its date | `GET /unified-gateway/ratings/v1/get_ratings_reviews_page?...&limit=1000` | Yes |

The last one is what the page asks for when you click "See all reviews". The page asks for a few at a time. With `limit=1000` it returns up to a thousand at once, so most stores need one call.

## How the code works

1. `doordash_ratings.py` finds each store on DoorDash. It keeps a match only if DoorDash's own map point is within 0.5 km of the store, or if the street number and city are the same.
2. It saves the number of ratings, the average and the split by stars for that day.
3. `written_reviews.js` runs in your signed-in tab and saves every review with its date and stars. [Customers](..) explains how.

## Run it

```
python doordash_ratings.py
python doordash_ratings.py --comps
python ../receiver.py
```

Then paste `written_reviews.js` into the signed-in tab.

## What you get

I matched 2,823 of 2,855 Wingstops and saved 658,649 of their reviews, plus about 455,000 from the competitors:

| Chain | Reviews | Stores |
|---|---|---|
| Popeyes | 119,700 | 1,889 |
| Chick-fil-A | 99,910 | 1,950 |
| KFC | 86,116 | 1,783 |
| Buffalo Wild Wings | 52,829 | 734 |
| It's Just Wings | 29,064 | 557 |
| Zaxby's | 24,254 | 497 |
| Church's | 14,608 | 470 |
| Dave's Hot Chicken | 14,121 | 266 |
| Chicken Salad Chick | 7,552 | 229 |
| BWW GO | 3,611 | 169 |
| Krispy Krunchy | 202 | 18 |

Reviews are other people's words, so I have not put them here. [Reviews against sales](../4-reviews-vs-sales) shows what I did with them.

I checked the reader on a saved store page. I did not run this version on the live site.

## Where it goes in the model

DoorDash Reviews and DoorDash Graphs.
