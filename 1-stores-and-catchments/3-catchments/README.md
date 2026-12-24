# Catchments

## What I wanted to know

How many people can reach each Wingstop in a 10-minute drive, and how many other Wingstops and competitors sit in the same area.

## Where it comes from

| Input | Source |
|---|---|
| The 10-minute drive area | Mapbox, `GET https://api.mapbox.com/isochrone/v1/mapbox/driving/{lon},{lat}?contours_minutes=10`. It follows real roads and speed limits, so it is not a circle. The token is free |
| Residents | 2020 Census, every block in the country |
| Workers | Census LODES 8, which counts jobs block by block and says where those workers live |
| Drivers | US Department of Transportation, cars a day on every main road |

`shared/download_inputs.py` downloads everything except the drive areas.

## How the code works

There are three groups of customers, and nobody is counted twice.

1. **Residents.** Everyone in a Census block whose centre is inside the drive area.
2. **Workers.** All jobs in the area, less the jobs held by people who also live in it, because they are already residents.
3. **Drivers.** Cars a day on the busiest road in front of the store, times 1.52 people per car. Then 24.7% comes off for trips near home and 6.1% for trips near work, because those people are residents or workers already. Both shares come from the National Household Travel Survey.

`overlap` then counts the other Wingstops and competitors inside each area at the end of every year and on the day the store opened.

## Run it

```
python ../../shared/download_inputs.py blocks jobs income roads
python catchments.py areas --calls 2900
python catchments.py people
python catchments.py overlap
```

Mapbox gives you a token when you sign up. Put it in the `MAPBOX_TOKEN` environment variable. The jobs files are about 8 GB, so the first download is slow.

## What you get

`sample_people.csv` shows the first 25 stores. Across the 2,862 stores in the model, the middle store has 61,655 residents, 24,049 workers and 43,116 drivers.

I checked this version of the code on all 66 stores in Alaska, Hawaii, New Mexico and Utah. Residents and workers were the same as in the model for every one. I did not run it again for the whole country.

## Where it goes in the model

Domestic Catchments, columns "Residents Within 10 Minutes" to "Comps Within 10 Minutes".
