# Instagram

## What I wanted to know

Whether people still react to Wingstop's posts, as the company posts more and more.

## Where it comes from

`instagram.com/wingstop`, signed in with a normal account. Signed out, Instagram shows only the first few posts.

As you scroll, the page asks `instagram.com/graphql/query` for the next 12 posts. Two of these requests matter:

| Request name | Page | What it holds |
|---|---|---|
| `PolarisProfilePostsTabContentQuery` | /wingstop | Date, likes, comments, shares, reposts, paid partnerships |
| `...ProfileReelsTabContentQuery` | /wingstop/reels | Plays |

Plays are only on the reels page, so I read both and join them by post.

## How the code works

1. `posts.js` scrolls once and listens for the request the page makes.
2. It sends the same request again with the marker for the next page, 12 posts at a time, 2.5 seconds apart, until there are no more.
3. After every page it saves what it has in the browser, so a stop loses nothing.
4. At the end it opens the receiver's page in the same tab and hands over 400 posts at a time.

## Run it

```
python ../receiver.py
```

Then sign in, open `instagram.com/wingstop`, press F12 and paste `posts.js` into the console. Do the same on `instagram.com/wingstop/reels`. [Customers](..) explains the signed-in part.

## What you get

`sample_instagram.csv` shows the latest ten of the 1,480 posts I have, read on 29 November 2026. Wingstop hides the counts on 12 of them, and I leave those out of the averages.

This script repeats the requests I used in November, tidied up. I have not run this version on the live site.

## Where it goes in the model

It has no sheet in the model. It feeds the quarterly table on the [Customers](..) page.
