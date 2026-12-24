# Reviews against sales

## What I wanted to know

Whether the number of reviews can tell me how Wingstop's same-store sales are doing before the company reports them.

## Where it comes from

The files saved by [DoorDash reviews](../1-doordash-reviews) and [Google reviews](../2-google-reviews), and the same-store sales in Wingstop's earnings releases, which are in `reported_same_store_sales.csv`.

`stores_doordash.csv` and `stores_google.csv` hold the state and opening date of every store I used. The DoorDash list has the dates from the store sheets in my model, because five of the chains show few or no opening dates on their websites.

## How the code works

The plain count is no use, because DoorDash and Google themselves changed. On DoorDash, Wingstop's reviews kept rising through 2025 while its sales fell. So I compare Wingstop with its competitors in the same states:

1. Take out the promotions, on Google only. See below.
2. Keep only stores that were open at least 13 months before the start of the same quarter a year earlier. A store with no known opening date is marked 1900-01-01 in the DoorDash list and counts as open throughout.
3. Work out Wingstop's growth in reviews on that quarter, over the states where both sides have at least 20 reviews.
4. Work out the competitors' growth in the same states, with each state weighted by how many of Wingstop's own reviews come from it.
5. The signal is how much faster or slower Wingstop grew than they did.

**Google promotions.** From 2024 the five-star ratings of some stores suddenly jump. I read that as the store running a promotion for ratings, so its count says nothing about demand. The script takes a store out completely if its share of five-star ratings rose by 25 points or more over its own 2023 share, in any quarter from 2024 on. It does this for both sides, and it takes out 493 Wingstops and 743 competitors. No other store loses any of its ratings.

Chick-fil-A also comes out on Google. Its number of ratings fell 65% in Q4 2024 and rose 132% a year later, which is too much to be demand.

DoorDash needs neither step. Only someone who ordered can leave a review there, and the same promotion test finds no Wingstop at all.

## Run it

```
python review_signal.py doordash
python review_signal.py google
python review_signal.py average
```

## What you get

The signal in percent, next to what Wingstop reported. `sample_signal.csv` has the same table.

| Quarter | DoorDash | Google | Average | Reported same-store sales |
|---|---|---|---|---|
| Q4 2022 | 6.4 | 20.5 | 13.5 | 8.7 |
| Q1 2023 | 9.2 | 18.6 | 13.9 | 20.1 |
| Q2 2023 | 8.9 | 6.6 | 7.7 | 16.8 |
| Q3 2023 | -14.7 | -3.8 | -9.2 | 15.3 |
| Q4 2023 | 4.4 | 6.2 | 5.3 | 21.2 |
| Q1 2024 | 15.9 | 15.4 | 15.6 | 21.6 |
| Q2 2024 | 26.1 | 38.0 | 32.0 | 28.7 |
| Q3 2024 | 12.6 | 42.3 | 27.5 | 20.9 |
| Q4 2024 | -3.2 | 19.7 | 8.3 | 10.1 |
| Q1 2025 | -2.8 | 7.0 | 2.1 | 0.5 |
| Q2 2025 | -8.0 | -6.2 | -7.1 | -1.9 |
| Q3 2025 | -5.9 | -16.1 | -11.0 | -5.6 |
| Q4 2025 | -7.9 | -15.9 | -11.9 | -5.8 |
| Q1 2026 | -19.9 | -23.5 | -21.7 | -8.7 |
| Q2 2026 | -20.1 | -16.6 | -18.3 | -7.5 |
| Q3 2026 | -21.8 | -16.1 | -18.9 | -5.4 |

| Correlation with reported same-store sales | All 16 quarters | Without Q3 and Q4 2023 |
|---|---|---|
| DoorDash | 0.85 | 0.94 |
| Google | 0.84 | 0.91 |
| Average of the two | 0.87 | 0.95 |

Q3 and Q4 2023 are shown separately because they are compared with the second half of 2022, when written reviews on DoorDash jumped. Before that there were very few, so the series starts in Q4 2022.

The steps on Google matter. With the promotion stores and Chick-fil-A left in, it is 0.58. On DoorDash, taking Chick-fil-A out gives 0.80.

I ran this script on my saved reviews. The correlations are the ones in my model, and no quarter differs from it by more than 0.3 points.

## Where it goes in the model

DoorDash Reviews, which also has the Google rows and the average, and DoorDash Graphs.
