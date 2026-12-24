# White space

## What I wanted to know

How many places are left in the US where a new Wingstop would reach enough customers that no Wingstop reaches today.

## Where it comes from

The same drive areas, Census and traffic files as [Catchments](../3-catchments) and [Strict catchment](../4-strict-catchment), used for the whole country. The site tests add:

| Input | Source |
|---|---|
| Shopping and commercial land | Overture Maps, an open map of the world |
| Towns that limit chain restaurants | The Institute for Local Self-Reliance's list, saved as `formula_business_towns.csv` |
| San Francisco's neighbourhood shopping streets | The city's zoning map, saved as `sf_shopping_streets.geojson` |

## How the code works

`white_space.py` finds the areas:

1. It lays a grid of points over every populated part of the country that no Wingstop reaches. The points are only places to ask about.
2. For each point it works out the most people a 10-minute drive could reach. Below 20,000 it stops there.
3. It asks Mapbox for the real drive area, best points first, and counts the customers inside: residents in $25,000 to $200,000 households, workers who live elsewhere, and drivers shared with every other Wingstop on the same road.
4. It takes the best area and locks it. Then it takes the next best that does not touch a locked one, and so on down to 20,000. So no customer is counted in two areas.

`site_tests.py` then takes out areas where a store cannot or would not open:

- **Banned.** The town limits chain restaurants and has no Wingstop.
- **Affluent.** More households above $200,000 than in 95% of the areas Wingstop has chosen so far.
- **Avoided.** A town of 50,000 or more where Wingstop has no store, although it is already in that metro area.
- **No site.** Fewer than four shopping or commercial plots and no competitor there.

## Run it

```
python ../../shared/download_inputs.py retail
python white_space.py --calls 30000
python site_tests.py
```

It needs the downloads from the Catchments page and both store lists. My own run used about 12,700 Mapbox calls. This version skips fewer points, so a full run can ask for up to 30,000. The script saves every answer, so you can stop and go on another day.

## What you get

`sample_pipeline.csv` shows the 25 largest areas. I found 2,012 areas and kept 1,494:

| Customers in the area | Areas |
|---|---|
| 150,000 and over | 5 |
| 120,000 to 150,000 | 17 |
| 50,000 to 120,000 | 293 |
| 20,000 to 50,000 | 1,179 |

So four out of five places left have fewer than 50,000 customers. The middle store that opened in 2021 brought 68,087.

I ran both scripts on my saved drive areas and store lists. `white_space.py` finds 2,012 areas, and 2,011 of them are the same ones I had. The total number of customers in them differs by 34 out of 80 million. `site_tests.py` gives the same answer on 2,011 of the 2,012. I also took out 11 areas separately, where a store had just opened, was coming soon, or is not shown on Wingstop's website. With a current store list the script does that by itself.

## Where it goes in the model

Potential Pipeline, and the White Space map.
