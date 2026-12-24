# Franchise documents

## What I wanted to know

What it costs to open a Wingstop, what the franchisee pays the company, and how many stores really opened and closed each year, next to the other chicken chains.

## Where it comes from

Every US franchisor has to give buyers a franchise disclosure document (FDD) each year. Minnesota puts them online for free: `https://cards.web.commerce.state.mn.us/franchise-registrations`. The parts I use:

| Section | What it holds |
|---|---|
| 6 and 11 | Royalty and advertising fund |
| 7 | Cost to open a store, line by line |
| 19 | Sales per store |
| 20 | Stores opened, closed, sold and signed but not open |

## How the code works

1. `list` searches the register for each name in `shared/settings.yaml` and saves the list of filings.
2. `get` downloads one, waiting 8 seconds between requests because the site blocks faster readers.
3. `item20` finds the store tables and reads every row. Start plus opened less closed has to equal the end. A row that does not add up is marked CHECK and left as it is.
4. `pages` prints any other section. Sections 7, 11 and 19 change layout every year and between brands, so I read those myself and typed the numbers with the page they came from.

Some filings show their edits, with old words in red and new words in blue. The code leaves out the red words, so you read the final version.

## Run it

```
python fdd_tables.py list
python fdd_tables.py get 16571-202103-03
python fdd_tables.py item20 ../../data/fdd/16571-202103-03.pdf
python fdd_tables.py pages ../../data/fdd/16571-202103-03.pdf 7
```

## What you get

`sample_fdd.csv` shows Wingstop's 2025 numbers with their page. Some of them:

| 2025 | |
|---|---|
| Cost to open a store | $310,400 to $1,048,500 |
| Middle franchised store's sales | $1,890,866 |
| Franchised stores, start and end of the year | 2,154 and 2,529 |
| Opened | 384 |

My full table has 5,377 numbers from 150 documents and covers ten brands.

I checked the table reader on a saved 2021 filing and every row added up. I did not download the documents again with this version.

## Where it goes in the model

FDD Scrapes and Franchise Unit Economics.
