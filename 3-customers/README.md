# Customers

What customers do and say, from DoorDash, Google, Reddit, TikTok, Instagram and Meta's ad library.

| Page | Sign-in needed |
|---|---|
| [DoorDash reviews](1-doordash-reviews) | No for ratings, yes for the reviews |
| [Google reviews](2-google-reviews) | No |
| [Reddit](3-reddit) | No |
| [Reviews against sales](4-reviews-vs-sales) | No, it reads the files above |
| [TikTok](5-tiktok) | No |
| [Instagram](6-instagram) | Yes |
| [Meta ads](7-meta-ads) | Yes |

## How the signed-in pages work

DoorDash, Instagram and Facebook show some things only to people who are signed in. A script outside the browser cannot see them, and I did not want to put a password into code. So the script runs inside your own browser tab, where you are already signed in.

1. Run `python receiver.py`. It is a small program on your own computer that waits for data and writes it to `data/signed_in/`. Nothing leaves your computer.
2. Open the website in Chrome and sign in as you normally would.
3. Press F12, open the Console tab, paste the script from the page and press Enter. Chrome may first ask you to type "allow pasting".
4. The script makes the same request the page makes when you scroll, one page at a time with a pause in between, and passes the results to `receiver.py`.

If the website refuses, the script stops and says so. What it has read so far is kept, and it goes on from there next time.

When I did this in November, the DoorDash reviews came down this way. For Instagram and Meta I used the same requests with a slightly different way of saving the rows. I tested these cleaned-up scripts on made-up answers in each site's format, and have not run them on the live sites.

## Social media by quarter

`social_by_quarter.py` puts TikTok, Instagram and Meta next to each other, one row a quarter. This is a normal post, meaning the middle one, in the third quarter of each year:

| | Q3 2024 | Q3 2025 | Q3 2026 |
|---|---|---|---|
| TikTok plays, videos that are not ads | 99,600 | 60,050 | 9,955 |
| Instagram likes | 13,897 | 2,722 | 666 |
| Instagram reel plays | 345,026 | 153,365 | 48,748 |

`sample_by_quarter.csv` has every quarter. I ran this script on my saved files, and it gives the same numbers as my own quarterly file.
