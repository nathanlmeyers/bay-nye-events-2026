# NYE 2027 map: San Francisco + Oakland

A public map of New Year's Eve (Dec 31, 2026) parties at clubs, bars, lounges, hotel bars, concert venues and party boats in San Francisco and Oakland. Only events that run **until midnight or later** are included. Each pin is labelled with the **lowest ticket price** and coloured by **ticket availability**, and links to the ticket page.

| Pin colour | Meaning |
|---|---|
| Green | On sale (also free RSVP / pay at the door) |
| Amber | Few tickets left |
| Purple | Sold out online, but the listing or venue says tickets will be sold at the door |
| Red | Sold out |
| Grey | Availability unknown, so check the event page |

## How it works

`python3 -m scraper.build` runs every source, then normalizes, geocodes, filters and dedupes the events, and writes `site/data/events.json`. It needs only the Python 3.10+ standard library.

| Source | How | Price | Sold out |
|---|---|---|---|
| Eventbrite | Search pages filtered by date and bbox (embedded `__SERVER_DATA__`), then `api/v3/destination/events` | min/max ticket price | `is_sold_out`, waitlist, low remaining capacity |
| Resident Advisor | `ra.co/graphql` listings for area 218, plus per-event ticket tiers | tier prices | all tiers `SOLDOUT` |
| 19hz.info | Bay Area listing table | price text | — |
| Manual research | `scraper/data/manual_*.json` (venue sites, DICE, Posh, Tixr, Ticketmaster, AXS…) | as listed | as listed |

Pipeline (`scraper/`):

1. **Geocoding.** Events without coordinates are geocoded with the US Census geocoder, falling back to Nominatim. Results are cached in `scraper/data/geocache.json`.
2. **City filter.** Points are tested against the SF and Oakland city polygons in `scraper/data/cities.geojson`.
3. **Scope filter.** `scope.py` drops daytime classes, tours, dating and wellness events and similar. It also classifies each venue type. After merging, `build.py` drops events whose listed end is before midnight. If no end time is listed, it keeps NYE-branded parties and 8pm+ shows at clubs, bars and concert venues.
4. **Door sales.** An event that is sold out but whose description, RA page or research notes mention door sales becomes `sold_out_door`.
5. **Dedupe.** `dedupe.py` merges the same party across sources when the venue matches and the titles are similar. It keeps every ticket link.
6. **Overrides.** Manual fixes go in `scraper/data/overrides.json`.

Rejected events go to `build/rejected.json` with a reason, so you can check for false negatives.

If a site rate-limits the scraper (HTTP 429), `scraper/http.py` retries through the Firecrawl CLI when it's installed. If a whole source fails, the build reuses that source's events from the previous build and marks them `stale`.

## Run locally

```sh
python3 -m scraper.build                       # full scrape (~5-10 min, polite rate limits)
NYE_CACHE_DIR=.context/tmp/cache python3 -m scraper.build   # reuse cached HTTP responses
cd site && python3 -m http.server 8000         # open http://localhost:8000
```

## Deploy

`.github/workflows/refresh.yml` re-scrapes every 3 hours, and hourly on Dec 30–31. It commits the new `events.json` and deploys `site/` to GitHub Pages. To use Firecrawl as a fallback in CI, add a `FIRECRAWL_API_KEY` repository secret.
