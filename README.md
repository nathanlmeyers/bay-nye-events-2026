# NYE 2026 map: San Francisco + Oakland

**Live map: <https://nathanlmeyers.github.io/bay-nye-events-2026/>**

A public map of New Year's Eve (Dec 31, 2026) parties at clubs, bars, lounges, hotel bars, concert venues and party boats in San Francisco and Oakland. Only events that run **until midnight or later** are included. Each pin is labelled with the **lowest ticket price** and styled by **ticket availability**, and links to the ticket page.

The page uses one accent colour. Purple means you can still get in; grey means you can't, or it isn't known.

| Pin | Meaning |
|---|---|
| Solid purple, `$45` | On sale (also free RSVP / pay at the door) |
| Solid bright purple, `$45!` | Few tickets left |
| Purple outline, `$45 d` | Sold out online, and the listing for this event says tickets will be sold at the door |
| Grey, struck through | Sold out |
| Grey outline, `?` | Availability unknown, so check the event page |

A listing whose organizer hasn't announced the location has no pin. It stays in the list, marked `no pin`, and opens its details there.

Every listing has its own link (`#e=<id>`, the `[ copy link ]` button in its popup), and a `[ fix ]` link that opens a pre-filled correction. The footer has a link to suggest a missing event. Both go to this repository's issues; to send them somewhere else, change `FEEDBACK_URL` in `site/app.js` and the footer link in `site/index.html`.

Under the venue, the popup links to the venue on Google Maps (`[ google reviews ]`, a plain search link, no API key) and, for events listed on Resident Advisor, shows how many people marked themselves as going there.

The popup also says what isn't certain: no posted end time, a listed end that looks like a placeholder, an AM start shown as PM, an age-restricted price, and how old a hand-checked listing is.

## How it works

`python3 -m scraper.build` runs every source, then normalizes, geocodes, filters and dedupes the events, and writes `site/data/events.json`. It needs only the Python 3.10+ standard library.

| Source | How | Price | Sold out |
|---|---|---|---|
| Eventbrite | Search pages filtered by date and bbox (embedded `__SERVER_DATA__`), then `api/v3/destination/events` | min/max ticket price | `is_sold_out`, waitlist, low remaining capacity |
| Resident Advisor | `ra.co/graphql` listings for area 218 (with the `attending` count), plus per-event ticket tiers | tier prices | all tiers `SOLDOUT` |
| 19hz.info | Bay Area listing table | price text | — |
| Manual research | `scraper/data/manual_*.json` (venue sites, DICE, Posh, Tixr, Ticketmaster, AXS…) | as listed | as listed |

Pipeline (`scraper/`):

1. **Geocoding.** Events without coordinates are geocoded with the US Census geocoder, falling back to Nominatim. Results are cached in `scraper/data/geocache.json`.
2. **City filter.** Points are tested against the SF and Oakland city polygons in `scraper/data/cities.geojson`.
3. **Scope filter.** `scope.py` drops daytime classes, tours, dating and wellness events and similar. It also classifies each venue type (club, bar, venue, comedy, event space, hotel, boat, restaurant), from the curated venue table, then `KNOWN_VENUES` for names that don't say what they are, then name patterns, then the event title (a stand-up show, a bar crawl). Anything left is `other`. After merging, `build.py` drops events whose listed end is before midnight. If no end time is listed, it keeps NYE-branded parties and 8pm+ shows at clubs, bars and concert venues.
4. **Door sales.** An event that is sold out becomes `sold_out_door` only when its own description, RA page or research notes promise door tickets. "No tickets at the door", "if any remain", a listed door price and "ID checked at the door" don't count. The sentence that made the promise is kept as `extra.door_quote` and shown in the popup.
5. **Dedupe.** `dedupe.py` merges the same party across sources. Records that share a ticket link always merge, including when a third record is what connects two others. Otherwise the venue must match, the hours must overlap and the titles must be similar. Two listings with different ids on the same ticket site (two cruises from one pier, two crawls from one bar) stay separate unless their titles and hours are nearly identical. It keeps every ticket link.
6. **Display clean-up.** Last, after merging and overrides, `titles.py` recases all-caps titles and drops what only repeats the venue, city or date (`... @ Venue`, `| NYE Party`, `| December 31, 2026`). The source's title is kept in `title_original` and is still searchable. Venue names that came with the address attached lose it. The site shows the venue name first and the title under it.
7. **Overrides.** Manual fixes go in `scraper/data/overrides.json`. A patch that sets `status` or `price` needs `"checked": "YYYY-MM-DD"`, the day someone read the ticket page, and the listing is then shown as checked by hand on that day. Update the date each time you re-check it.
8. **Freshness.** `meta.last_updated` is when the feed was rebuilt. Each event's `last_checked` is when the ticket status and price it shows were really read, and `refresh` says how: `auto` (re-read on every build), `manual` (a person checked it on that date) or `stale` (the source was unreachable and the last build's data was reused). A rebuild does not move the date of a hand-entered listing, status or price. When several hand-entered pages for one party are merged, the date is the one for the page the status came from, so re-checking another page does not make it look newer.

### Hand-entered listings

`scraper/data/manual_*.json` holds events found by hand. Nothing re-reads their pages automatically, so set `"checked": "YYYY-MM-DD"` on a row each time someone re-reads its event page; the map flags rows checked more than five days ago. Optional fields: `age` ("21+"), `price_note` (a restriction on the lowest price), `note` (any other caveat to show in the popup), `midnight` (`true` when the page confirms a countdown but posts no end time) and `also` (other URLs for the same party, which merge the row with a scraped listing that has one of them). `scraper/data/audit_log.json` records what each check found, with the page and the quote it rests on.

Rejected events go to `build/rejected.json` with a reason, so you can check for false negatives.

If a site rate-limits the scraper (HTTP 429), `scraper/http.py` retries through the Firecrawl CLI when it's installed. If a whole source fails, the build reuses that source's events from the previous build and marks them `stale`.

## Run locally

```sh
python3 -m scraper.build                       # full scrape (~5-10 min, polite rate limits)
NYE_CACHE_DIR=.context/tmp/cache python3 -m scraper.build   # reuse cached HTTP responses
cd site && python3 -m http.server 8000         # open http://localhost:8000
python3 -m unittest discover -s tests          # offline tests for merging, door wording and freshness
```

Eventbrite blocks its search pages from GitHub's servers, so the scheduled build can only refresh Eventbrite events it already knows. Run the build locally and push to pick up new Eventbrite listings.

## Deploy

`.github/workflows/refresh.yml` re-scrapes every 3 hours, and hourly on Dec 30–31. It commits the new `events.json` and deploys `site/` to GitHub Pages. To use Firecrawl as a fallback in CI, add a `FIRECRAWL_API_KEY` repository secret.

## Credits

Data: [Eventbrite](https://www.eventbrite.com/), [Resident Advisor](https://ra.co/), [19hz](https://19hz.info/eventlisting_BayArea.php), [DICE](https://dice.fm/), [Posh](https://posh.vip/), venue websites and other ticket sellers.

Map: [Esri](https://www.esri.com/) Dark Gray Canvas tiles with [OpenStreetMap](https://www.openstreetmap.org/copyright) data, drawn with [Leaflet](https://leafletjs.com/) and [Leaflet.markercluster](https://github.com/Leaflet/Leaflet.markercluster).

Type: [JetBrains Mono](https://www.jetbrains.com/lp/mono/). The "NYE" wordmark uses the letterforms of [FIGlet](http://www.figlet.org/)'s Calvin S font.

Design inspiration:

- [19hz.info](https://19hz.info/eventlisting_BayArea.php): a plain-text table of every event, one dense row each, with nothing decorative.
- [MapSCII](https://github.com/rastapasta/mapscii): a map as text in a terminal.
- Terminal UIs in general: the `>` prompt, `[x]` toggles and bracketed `[ actions ]`.
