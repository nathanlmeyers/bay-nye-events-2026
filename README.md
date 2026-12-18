# NYE 2026 map: San Francisco + Oakland

**Live map: <https://nathanlmeyers.github.io/bay-nye-events-2026/>**

A map of New Year's Eve (Dec 31, 2026) parties in San Francisco and Oakland that run until midnight or later. Each pin shows the lowest ticket price and whether you can still get in, and links to the ticket page.

| Pin | Meaning |
|---|---|
| Solid purple, `$45` | On sale (or free RSVP / pay at the door) |
| Bright purple, `$45!` | Few tickets left |
| Purple outline, `$45 d` | Sold out online; the listing says tickets will be sold at the door |
| Grey, struck through | Sold out |
| Grey outline, `?` | Unknown, so check the event page |

Spotted a mistake or a missing party? Use the `[ fix ]` link on a listing or the link in the page footer. Both open an issue here.

## How it works

`python3 -m scraper.build` collects events, geocodes them, keeps the ones inside the SF and Oakland city limits that run past midnight, merges duplicates and writes `site/data/events.json`. It needs only the Python 3.10+ standard library.

Sources: Eventbrite, Resident Advisor, 19hz.info, and listings entered by hand in `scraper/data/manual_*.json` (venue sites, DICE, Posh, Tixr and others). Hand-entered rows carry a `checked` date, and the map flags any that are more than five days old. Manual corrections go in `scraper/data/overrides.json`.

`.github/workflows/refresh.yml` rebuilds once a day through Jan 1, 2027 and deploys `site/` to GitHub Pages.

## Run locally

```sh
python3 -m scraper.build                 # full scrape, 5-10 min
cd site && python3 -m http.server 8000   # open http://localhost:8000
python3 -m unittest discover -s tests    # offline tests
```

Eventbrite blocks its search pages from GitHub's servers, so the scheduled build only refreshes Eventbrite events it already knows. Run the build locally and push to pick up new ones.

## Credits

Data: [Eventbrite](https://www.eventbrite.com/), [Resident Advisor](https://ra.co/), [19hz](https://19hz.info/eventlisting_BayArea.php), [DICE](https://dice.fm/), [Posh](https://posh.vip/), venue websites and other ticket sellers. This project isn't affiliated with any of them; prices and availability can be out of date, so check the event page before you buy.

Map: [Esri](https://www.esri.com/) Dark Gray Canvas tiles with [OpenStreetMap](https://www.openstreetmap.org/copyright) data, drawn with [Leaflet](https://leafletjs.com/) and [Leaflet.markercluster](https://github.com/Leaflet/Leaflet.markercluster), both bundled in `site/vendor/` with their licences. Type: [JetBrains Mono](https://www.jetbrains.com/lp/mono/).

Design inspiration: [19hz.info](https://19hz.info/eventlisting_BayArea.php), [MapSCII](https://github.com/rastapasta/mapscii) and terminal UIs.

## Licence

The code is under the [MIT licence](LICENSE). The listings in `site/data/` and `scraper/data/` come from the sources credited above and stay theirs; the licence doesn't cover them.
