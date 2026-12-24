# Reddit

## What I wanted to know

What customers and staff say about Wingstop when nobody is asking them, and what they complain about.

## Where it comes from

Arctic Shift, a free public archive of Reddit: `https://arctic-shift.photon-reddit.com/api`. Reddit's own search only shows a small part of its history, and this has all of it. No sign-in is needed.

## How the code works

1. It reads every post and comment in the three Wingstop subreddits, `wingstop`, `wingstopemployees` and `wingstopworkers`, week by week.
2. In 391 other subreddits it asks for every post and comment that names Wingstop. The list is in `shared/settings.yaml`. It covers food, delivery drivers, big cities, sport and general chat, and it stays the same for every year, so years can be compared.
3. For each post that names Wingstop it also reads the whole thread, because the replies often say more than the post.

"Wing stop", "wing-stop" and "WingStop" all count.

## Run it

```
python reddit_pull.py
```

It waits two seconds between requests, so it takes hours. You can stop it and start again.

## What you get

I saved 206,919 posts and comments since 2020, and 24,087 of them name Wingstop. The rest are replies in the same threads. They are other people's words, so I have not put them here.

This is a shorter version of the script I ran, and I have not run it on the live site.

## Where it goes in the model

It has no sheet in the model. I read it to understand the numbers on the other pages.
