# Reviews against sales

## What I wanted to know

Whether the number of reviews can tell me how Wingstop's same-store sales are doing before the company reports them.

## Where it comes from

The files saved by [DoorDash reviews](../1-doordash-reviews) and [Google reviews](../2-google-reviews), the two store lists, and the same-store sales in Wingstop's earnings releases, which are in `reported_same_store_sales.csv`.

## How the code works

The plain count is no use. DoorDash itself grew so much that Wingstop's reviews rose even while its sales fell. So I compare Wingstop with its competitors in the same states:

1. Only stores that were open at least 13 months before the start of the same quarter a year earlier.
2. Wingstop's growth in reviews on that quarter, over the states where both sides have at least 20 reviews.
3. The competitors' growth in the same states, with each state weighted by how many of Wingstop's own reviews come from it.
4. The signal is how much faster or slower Wingstop grew than they did.

On DoorDash, reviews before the middle of 2022 are too few to compare with. So the first quarter is Q4 2022.

## Run it

```
python review_signal.py doordash
python review_signal.py google
```

## What you get

This is DoorDash, in percent, run on my saved reviews with this script. `sample_signal.csv` has every column.

| Quarter | Signal | Reported same-store sales |
|---|---|---|
| Q4 2022 | 25.7 | 8.7 |
| Q1 2023 | 20.8 | 20.1 |
| Q2 2023 | 16.7 | 16.8 |
| Q3 2023 | -12.1 | 15.3 |
| Q4 2023 | 19.3 | 21.2 |
| Q1 2024 | 21.5 | 21.6 |
| Q2 2024 | 30.4 | 28.7 |
| Q3 2024 | 14.6 | 20.9 |
| Q4 2024 | -1.3 | 10.1 |
| Q1 2025 | -1.3 | 0.5 |
| Q2 2025 | -7.2 | -1.9 |
| Q3 2025 | -4.8 | -5.6 |
| Q4 2025 | -6.2 | -5.8 |
| Q1 2026 | -18.0 | -8.7 |
| Q2 2026 | -18.9 | -7.5 |
| Q3 2026 | -20.8 | -5.4 |

The two move together with a correlation of 0.84 over 16 quarters. Q3 2023 is the clear miss, and Q3 and Q4 2023 are both compared with the months in 2022 when DoorDash reviews jumped, so read those two with care.

**How far to trust it.** I tried more than one version, and the result depends on the choices:

| Version | Correlation |
|---|---|
| DoorDash, the rules above | 0.84 |
| DoorDash, and each store must also have had a review before the earlier quarter | 0.75 |
| DoorDash, without Chick-fil-A among the competitors | 0.75 |
| Google, all ratings, the same rules | 0.58 |
| Google, without Chick-fil-A and without stores whose share of five-star ratings suddenly jumped, from Q3 2022 | 0.82 |

So the direction holds in all of them, and the exact strength does not. It says that Wingstop is losing ground to its competitors on DoorDash. It is not a forecast of the reported number.

## Where it goes in the model

DoorDash Reviews and DoorDash Graphs.
