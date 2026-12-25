# AdeptiCon 2027 planner

An unofficial schedule planner for AdeptiCon 2027 (April 7 to 11, Baird Center, Milwaukee). Browse the preview schedule, pick events, see where they clash, and export the result to a calendar.

Site: https://xer0byt.github.io/adepticon-planner/

This project is not affiliated with AdeptiCon and does not register you for anything. Check times and rooms on the [official event page](https://web.cvent.com/event/87256d17-b08a-4038-ab37-b47bbbea1702/websitePage:645d57e4-75eb-4769-b2c0-f201a0bfc6ce) before you register.

## How it works

It is a static site with no build step, server or account.

| File | Purpose |
| --- | --- |
| `index.html` | The whole app: markup, styles and script |
| `events.json` | The built-in schedule |
| `favicon.svg` | Tab icon |
| `.nojekyll` | Tells GitHub Pages to serve the files as they are |

Picks are kept in the visitor's own browser (`localStorage`) and do not sync between devices. The only third-party request is to Google Fonts; without it the page falls back to system fonts.

## Run it locally

The page fetches `events.json`, so open it through a web server rather than as a file:

```bash
python3 -m http.server 8000 --bind 127.0.0.1
```

Then go to http://127.0.0.1:8000/.

## Publish with GitHub Pages

In the repository, open **Settings > Pages**, choose **Deploy from a branch**, then **main** and **/ (root)**. Later pushes to `main` redeploy the site.

If the repository is renamed or gets a custom domain, change the `canonical` and `og:url` addresses at the top of `index.html` and the link above.

## Update the schedule

AdeptiCon says events can change through January 9. Visitors can load a newer official `.xlsx` themselves under **My schedule > Schedule updates**; it stays in their browser.

To change the built-in schedule for everyone:

1. Replace `events.json`. It is an array with one row per event:
   `[code, name, type, game, start, end, cost, capacity, experience, materials, instructor, seminar format, skill level]`.
   `start` and `end` are minutes since midnight on Wednesday, April 7, 2027, local time, or `null` for all-weekend events.
2. In `index.html`, change `DATA_V` to the new schedule's date and update the date in the page header. A new `DATA_V` also retires any older spreadsheet a visitor loaded.
