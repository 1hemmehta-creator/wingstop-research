# Strict catchment

## What I wanted to know

How many new customers each store brought when it opened. If a store opens where another Wingstop already delivers, most of its catchment is not new. The strict catchment counts only the people no earlier Wingstop could reach, and only those who are likely to buy.

## Where it comes from

The same drive areas and public files as [Catchments](../3-catchments), plus two more:

- households by income band, from the 2024 American Community Survey
- how far people drive on one trip, from the National Household Travel Survey. This is saved as `shared/trip_lengths.csv`

## How the code works

Stores are put in order of opening date. For each store:

1. **Residents.** People in blocks that no earlier store reaches, in households earning $25,000 to $200,000. That is my core customer.
2. **Workers.** Jobs in those blocks held by people who live outside every store's area. 73.35% of US households are in the income band, so the count is multiplied by 0.7335.
3. **Drivers.** The same road count as in Catchments, times 0.7335. If an earlier Wingstop is on the same road, the two share the drivers. The trip length file says what share of drivers go far enough to pass both. If the road in front is already inside an earlier store's area, the count is zero.

The three are added up.

## Run it

```
python ../3-catchments/catchments.py areas --calls 2900
python strict_catchment.py
```

It needs the downloads from the Catchments page and takes a while, because it goes through every home and work pair in the country.

## What you get

`stores_used.csv` has the 2,862 stores in the model, with the strict catchment for each. This is the middle store by opening year:

| Opened | Stores | Strict catchment |
|---|---|---|
| 2021 | 173 | 68,087 |
| 2022 | 182 | 52,775 |
| 2023 | 207 | 58,503 |
| 2024 | 288 | 53,255 |
| 2025 | 379 | 44,470 |
| 2026 | 269 | 43,334 |

So a store opened this year adds about a third fewer new customers than one opened in 2021.

I ran this script on the 2,828 stores in my own run. Residents and workers match to within one person, and every store's total is within 1%. A handful of stores in the model were updated after that run and are slightly lower.

## Where it goes in the model

Domestic Catchments, last column, "Strict Catchment". It drives the Catchment Trends graphs.
