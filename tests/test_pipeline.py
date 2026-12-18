"""Offline regression tests for the scraper pipeline.  Run:  python3 -m unittest discover -s tests"""
import itertools
import json
import os
import tempfile
import unittest
from unittest import mock

from scraper import build, geo
from scraper.dedupe import dedupe
from scraper.model import door_evidence, door_signal, make_event


def ev(source, sid, title, url, venue="Shed A at Pier 48", lat=37.7745, lng=-122.3866, via=None, **kw):
    e = make_event(source=source, source_id=sid, title=title, url=url, venue_name=venue, lat=lat, lng=lng,
                   start="2026-12-31T20:00", **kw)
    if via:
        e["links"][0]["source"] = via
    e["checked"] = {source: "2026-12-10" if source == "manual" else "2026-12-17T19:40:34+00:00"}
    return e


def jamie_xx():
    """One show seen three ways. The manual row and the RA row don't match each other (different venue name,
    location and title); the 19hz row carries the manual row's AXS link and the RA row's title."""
    return [
        ev("ra", "2575318", "Jamie xx w/ Honey Dijon", "https://ra.co/events/2575318",
           price_min=151, price_max=178, status="unknown", end="2027-01-01T02:00"),
        ev("manual", "6e1a9518b0da", "Club Darc NYE", "https://www.axs.com/events/1629414",
           venue="Goldenvoice Waterfront Stage", lat=37.7790, lng=-122.3900, via="axs",
           price_min=161.36, price_max=161.36, status="available"),
        ev("19hz", "shed-a-jamie-xx", "Jamie Xx w/ Honey Dijon, 3kelves b2b Dylan C. Greene",
           "https://www.axs.com/events/1629414/", price_min=151, price_max=178, status="unknown"),
    ]


class DedupeTest(unittest.TestCase):
    def test_bridging_record_merges_all_three_in_any_order(self):
        for order in itertools.permutations(jamie_xx()):
            out = dedupe([dict(e) for e in order])
            self.assertEqual(len(out), 1, [e["id"] for e in order])
            one = out[0]
            self.assertEqual(sorted(one["sources"]), ["19hz", "manual", "ra"])
            self.assertIn("https://ra.co/events/2575318", [l["url"] for l in one["links"]])
            self.assertEqual(one["status"], "available")
            self.assertEqual(one["end"], "2027-01-01T02:00")
            self.assertEqual(one["price"]["min"], 161.36)

    def test_the_two_records_alone_stay_separate_without_the_bridge(self):
        ra, manual, _ = jamie_xx()
        self.assertEqual(len(dedupe([ra, manual])), 2)

    def test_distinct_shows_at_one_venue_stay_separate(self):
        a = ev("manual", "a", "Hubba Hubba Revue: New Year's Eve", "https://www.dnalounge.com/calendar/2026/12-31.html",
               venue="DNA Lounge", via="venue site")
        b = ev("manual", "b", "Death Guild NYE", "https://www.dnalounge.com/calendar/2026/12-31d.html",
               venue="Above DNA (DNA Lounge)", via="venue site")
        self.assertEqual(len(dedupe([a, b])), 2)

    def test_two_listings_on_one_ticket_site_stay_separate_even_with_a_hand_entered_row_for_each(self):
        pier = dict(venue="Pier 3", lat=37.7985, lng=-122.3955)
        spirit = ev("eventbrite", "1985351659257", "2027 SF New Year's Eve Party Under the Fireworks Cruise",
                    "https://www.eventbrite.com/e/under-the-fireworks-cruise-tickets-1985351659257", **pier)
        belle = ev("eventbrite", "1985354057430", "2027 San Francisco VIP Fireworks New Year's Eve | Gatsby's Party Cruise",
                   "https://www.eventbrite.com/e/gatsbys-party-cruise-tickets-1985354057430", **pier)
        hand_spirit = ev("manual", "s", "2027 SF VIP New Year's Eve Party Under the Fireworks Cruise",
                         "https://www.eventbrite.com/e/1985351659257", via="eventbrite", **pier)
        hand_belle = ev("manual", "b", "2027 San Francisco VIP Fireworks NYE Gatsby's Party Cruise",
                        "https://www.eventbrite.com/e/1985354057430", via="eventbrite", **pier)
        out = dedupe([spirit, belle, hand_belle, hand_spirit])
        self.assertEqual(sorted(len(e["merged_ids"]) for e in out), [2, 2])

    def test_same_title_listings_with_different_hours_stay_separate_and_a_third_joins_the_one_it_matches(self):
        comet = dict(venue="Comet Club", lat=37.7982, lng=-122.4360)
        early = ev("eventbrite", "2003959943135", "San Francisco New Years Eve Bar Crawl 2027",
                   "https://www.eventbrite.com/e/bar-crawl-2027-tickets-2003959943135", end="2026-12-31T22:00", **comet)
        late = ev("eventbrite", "2005156804981", "2027 San Francisco New Year's Eve Bar Crawl Party",
                  "https://www.eventbrite.com/e/bar-crawl-party-tickets-2005156804981", end="2027-01-01T02:00", **comet)
        hand = ev("manual", "h", "2027 San Francisco New Year's Eve Bar Crawl Party (VIPnightlife)",
                  "https://app.discotech.me/events/38323399-bar-crawl-party", via="discotech",
                  end="2027-01-01T02:00", **comet)
        out = dedupe([early, late, hand])
        self.assertEqual([e.get("merged_ids", [e["id"]]) for e in out],
                         [["eventbrite:2003959943135"], ["eventbrite:2005156804981", "manual:h"]])

    def test_links_that_differ_only_in_their_query_are_different_pages(self):
        ot = "https://www.opentable.com/booking/experiences-availability?"
        starlite = ev("manual", "s", "Midnite at Starlite", ot + "rid=1328065&experienceId=814760",
                      venue="Starlite", lat=37.7887, lng=-122.4085, via="opentable")
        waterbar = ev("manual", "w", "Reflections on the Bay", ot + "rid=17035&restref=17035&experienceId=772639",
                      venue="Waterbar", lat=37.7905, lng=-122.3889, via="opentable")
        self.assertEqual(len(dedupe([starlite, waterbar])), 2)
        tagged = ev("19hz", "t", "Reflections on the Bay", ot + "experienceId=772639&rid=17035&utm_source=19hz",
                    venue="Waterbar SF", lat=37.7905, lng=-122.3889)
        self.assertEqual(len(dedupe([starlite, waterbar, tagged])), 2)

    def test_early_and_late_shows_at_one_venue_stay_separate(self):
        early = ev("manual", "e", "New Year's Eve Blues Bash", "https://www.soundroom.org/events/new-years-eve-blues-bash-2",
                   venue="The Sound Room", via="venue site", end="2026-12-31T21:30")
        early["start"] = "2026-12-31T19:30"
        late = ev("19hz", "l", "New Year's Eve Blues Bash", "https://www.soundroom.org/events/ring-in-the-new-year",
                  venue="The Sound Room", end="2027-01-01T00:15")
        late["start"] = "2026-12-31T22:00"
        self.assertEqual(len(dedupe([early, late])), 2)

    def test_status_and_check_date_follow_the_record_that_supplied_the_status(self):
        seller = ev("eventbrite", "1", "Disco NYE", "https://www.eventbrite.com/e/disco-nye-tickets-2005226150395",
                    venue="Madrone Art Bar", status="sold_out", price_min=23)
        hand = ev("manual", "2", "Disco NYE at Madrone", "https://madroneartbar.com/nye", venue="Madrone Art Bar",
                  via="venue site", status="available", price_min=25)
        one = dedupe([seller, hand])[0]
        build.freshness(one)
        self.assertEqual((one["status"], one["status_source"], one["refresh"]), ("sold_out", "eventbrite", "auto"))
        self.assertEqual(one["last_checked"], "2026-12-17T19:40:34+00:00")

    def test_hand_entered_rows_keep_the_date_a_person_checked_them(self):
        hand = ev("manual", "2", "NYE at Mother", "https://www.mothersf.com/events-1/mother-new-years-eve",
                  venue="Mother", via="venue site")
        build.freshness(hand)
        self.assertEqual((hand["refresh"], hand["last_checked"]), ("manual", "2026-12-10"))

    def test_rechecking_one_hand_entered_page_does_not_refresh_the_status_from_another(self):
        hill = dict(venue="Bottom of the Hill", lat=37.7650, lng=-122.3962)
        for order in (0, 1):
            dice = ev("manual", "d", "Shannon Shaw + Will Sprott NYE", "https://dice.fm/event/shannon-shaw-nye",
                      via="dice", status="sold_out", **hill)
            site = ev("manual", "v", "Shannon Shaw + Will Sprott + DJs (NYE)",
                      "http://www.bottomofthehill.com/20261231.html", via="venue site", status="available", **hill)
            dice["checked"], site["checked"] = {"manual": "2026-12-17"}, {"manual": "2026-12-30"}
            out = dedupe([dice, site][::-1] if order else [dice, site])
            self.assertEqual(len(out), 1)
            build.freshness(out[0])
            self.assertEqual(out[0]["checked"], {"manual": "2026-12-30"})
            self.assertEqual((out[0]["status"], out[0]["last_checked"], out[0]["refresh"]),
                             ("available", "2026-12-30", "manual") if order else ("sold_out", "2026-12-17", "manual"))

    def test_the_date_survives_a_later_merge_with_a_third_record(self):
        hill = dict(venue="Bottom of the Hill", lat=37.7650, lng=-122.3962)
        dice = ev("manual", "d", "Shannon Shaw + Will Sprott NYE", "https://dice.fm/event/shannon-shaw-nye",
                  via="dice", status="sold_out", **hill)
        site = ev("manual", "v", "Shannon Shaw + Will Sprott + DJs (NYE)",
                  "http://www.bottomofthehill.com/20261231.html", via="venue site", status="available", **hill)
        feed = ev("19hz", "h", "Shannon Shaw, Will Sprott", "http://www.bottomofthehill.com/20261231.html", **hill)
        dice["checked"], site["checked"] = {"manual": "2026-12-17"}, {"manual": "2026-12-30"}
        one, = dedupe([dice, site, feed])
        build.freshness(one)
        self.assertEqual((one["status"], one["status_source"], one["last_checked"]), ("sold_out", "manual", "2026-12-17"))

    def test_two_hand_entered_pages_that_agree_use_the_later_check(self):
        hill = dict(venue="Bottom of the Hill", lat=37.7650, lng=-122.3962)
        dice = ev("manual", "d", "Shannon Shaw + Will Sprott NYE", "https://dice.fm/event/shannon-shaw-nye",
                  via="dice", status="sold_out", **hill)
        site = ev("manual", "v", "Shannon Shaw + Will Sprott + DJs (NYE)",
                  "http://www.bottomofthehill.com/20261231.html", via="venue site", status="sold_out", **hill)
        dice["checked"], site["checked"] = {"manual": "2026-12-17"}, {"manual": "2026-12-30"}
        one, = dedupe([dice, site])
        build.freshness(one)
        self.assertEqual((one["status"], one["last_checked"]), ("sold_out", "2026-12-30"))


class OverrideTest(unittest.TestCase):
    NOW = "2026-12-20T09:00:00+00:00"

    def patched(self, patch, **kw):
        e = ev("19hz", "recreation", "Recreation 14", "https://19hz.info/recreation", venue="7th West", **kw)
        e["checked"] = {"19hz": self.NOW}
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "overrides.json")
            with open(path, "w") as f:
                json.dump({"patch": {e["id"]: patch}}, f)
            with mock.patch.object(build, "OVERRIDES", path):
                one, = build.apply_overrides([e])
        build.freshness(one)
        return one

    def test_a_hand_entered_status_is_dated_by_the_person_who_checked_it(self):
        one = self.patched({"status": "available", "checked": "2026-12-17", "price": {"min": 25}})
        self.assertEqual((one["status"], one["status_source"], one["refresh"], one["last_checked"]),
                         ("available", "manual", "manual", "2026-12-17"))
        self.assertEqual(one["checked"], {"19hz": self.NOW})  # the patch's date is not written over the read times
        self.assertNotIn("status_checked", one)
        self.assertNotIn("price_checked", one)

    def test_a_hand_entered_price_is_too_even_when_the_status_is_scraped(self):
        one = self.patched({"price": {"min": 25, "max": 25}, "checked": "2026-12-17"}, status="few_left")
        self.assertEqual((one["status"], one["status_source"], one["refresh"], one["last_checked"]),
                         ("few_left", "19hz", "manual", "2026-12-17"))

    def test_a_ticket_patch_without_a_date_gets_the_day_the_rows_were_entered(self):
        one = self.patched({"status": "door_only"})
        self.assertEqual((one["refresh"], one["last_checked"]), ("manual", "2026-12-17"))

    def test_other_patches_leave_the_scraped_date_alone(self):
        one = self.patched({"end": "2027-01-01T02:00", "extra": {"age": "21+"}}, status="available")
        self.assertEqual((one["refresh"], one["last_checked"]), ("auto", self.NOW))

    def test_listings_marked_same_become_one_named_by_the_first_with_the_cheapest_price(self):
        a = ev("eventbrite", "2005156804981", "SF NYE Bar Crawl Party", "https://www.eventbrite.com/e/2005156804981",
               venue="Comet Club", price_min=41, price_max=52, status="available")
        b = ev("eventbrite", "1985360864791", "SF NYE Pub Crawl", "https://www.eventbrite.com/e/1985360864791",
               venue="Comet Club", price_min=24, price_max=41, status="available")
        other = ev("eventbrite", "1", "Something else", "https://www.eventbrite.com/e/1", venue="Comet Club")
        out = build.merge_same([a, other, b], [[a["id"], b["id"]]])
        self.assertEqual([e["title"] for e in out], ["SF NYE Bar Crawl Party", "Something else"])
        self.assertEqual(out[0]["price"]["min"], 24)
        self.assertEqual(len(out[0]["links"]), 2)
        led, _ = build.merge_same([dict(a), other, dict(b)], [[b["id"], a["id"]]])
        self.assertEqual((led["title"], led["url"]), (b["title"], b["url"]))  # the first id names the party

    def test_every_ticket_override_in_the_repo_says_when_it_was_checked(self):
        with open(build.OVERRIDES) as f:
            patch = json.load(f)["patch"]
        missing = [k for k, v in patch.items() if ("status" in v or "price" in v) and not v.get("checked")]
        self.assertEqual(missing, [])


class DoorTest(unittest.TestCase):
    def test_promises(self):
        for text in ("Sold out online. Limited tickets available at the door.",
                     "Presale ends at 6pm — more tickets will be sold at the door",
                     "$30 presale / $35 door", "$40 at the door", "Door: $25", "Walk-ins welcome",
                     "At the door: $50 cash", "No refunds. Door tickets from 9pm."):
            self.assertTrue(door_signal(text), text)

    def test_refusals_hedges_and_unrelated_door_talk(self):
        for text in ("No tickets at the door.", "Tickets will not be sold at the door",
                     "There won't be any door sales", "Tickets may be available at the door",
                     "If not sold out, tickets will be available at the door",
                     "Valid ID required at the door", "Show your QR code at the door", "No walk-ins",
                     "This event is sold out and door sales aren't planned", None, ""):
            self.assertFalse(door_signal(text), text)

    def test_evidence_is_the_clause_that_made_the_promise(self):
        self.assertEqual(door_evidence("21+. No cover before 10pm, $20 at the door after."), "$20 at the door after")


class LocateTest(unittest.TestCase):
    def test_city_centre_placeholder_is_listed_without_a_pin(self):
        crawl = ev("eventbrite", "9", "NYE Experience Crawl", "https://www.eventbrite.com/e/crawl-tickets-2005822776921",
                   venue="San Francisco area — final route/check-in pending", lat=37.77493, lng=-122.41942,
                   address="San Francisco, CA", city="San Francisco")
        with mock.patch.object(geo, "save_cache"), mock.patch.object(geo, "geocode", return_value=None):
            build.locate([crawl])
        v = crawl["venue"]
        self.assertEqual((v["lat"], v["lng"], v["geo"], v["city"]), (None, None, "unlisted", "San Francisco"))


    def test_an_unpinned_listing_reused_from_the_last_build_stays_listed(self):
        """The first build removes the placeholder pin; the next one (--offline, or a source that is down) gets
        the record back with no coordinates and must not look the city up again."""
        crawl = ev("eventbrite", "9", "NYE Experience Crawl", "https://www.eventbrite.com/e/crawl-tickets-2005822776921",
                   venue="San Francisco area — final route/check-in pending", lat=37.77493, lng=-122.41942,
                   address="San Francisco, CA", city="San Francisco")
        castle = ev("eventbrite", "8", "Secret Castle NYE", "https://www.eventbrite.com/e/castle-tickets-2006827913311",
                    venue="Secret Castle", lat=37.77493, lng=-122.41942, address="San Francisco, CA",
                    city="San Francisco")
        with mock.patch.object(geo, "save_cache"), mock.patch.object(geo, "geocode", return_value=None) as lookup:
            build.locate([crawl, castle])
            reused = json.loads(json.dumps([crawl, castle]))  # as read back from events.json
            build.locate(reused)
            lookup.assert_not_called()
        for e in reused:
            v = e["venue"]
            self.assertEqual((v["lat"], v["lng"], v["geo"], v["city"]), (None, None, "unlisted", "San Francisco"))

    def test_a_reused_listing_keeps_the_label_for_how_its_pin_was_found(self):
        stork = ev("manual", "s", "NYE at Thee Stork Club", "https://theestorkclub.com/nye", venue="Thee Stork Club",
                   lat=37.812979459521, lng=-122.268604568586, address="2330 Telegraph Ave, Oakland, CA 94612")
        stork["venue"]["geo"] = "address"
        with mock.patch.object(geo, "save_cache"), mock.patch.object(geo, "geocode", return_value=None):
            build.locate([stork])
        self.assertEqual((stork["venue"]["geo"], stork["venue"]["city"]), ("address", "Oakland"))

    def test_a_reused_listing_keeps_the_date_its_status_was_read(self):
        prev = ev("eventbrite", "1", "Disco NYE", "https://www.eventbrite.com/e/disco-nye-tickets-2005226150395",
                  venue="Madrone Art Bar", status="sold_out")
        prev.update(sources=["eventbrite", "manual"], last_checked="2026-12-17T19:40:34+00:00", refresh="auto",
                    checked={"eventbrite": "2026-12-17T19:40:34+00:00", "manual": "2026-12-30"})
        with mock.patch.object(build, "_previous", return_value=[prev]), \
                mock.patch.object(build, "SOURCES", {"eventbrite": mock.Mock(collect=mock.Mock(side_effect=OSError("blocked")))}), \
                mock.patch("traceback.print_exc"), mock.patch.object(build, "log"):
            (one,), health = build.collect(set(), now="2026-12-31T01:00:00+00:00")
        build.freshness(one)
        self.assertFalse(health["eventbrite"]["ok"])
        self.assertEqual((one["refresh"], one["last_checked"]), ("stale", "2026-12-17T19:40:34+00:00"))


class TidyTest(unittest.TestCase):
    def test_titles(self):
        from scraper.titles import clean_title
        cases = [
            ("NEW YEAR'S EVE 2027 - LIVE FIREWORKS ON THE EMBARCADERO - OPEN BAR", "Sens",
             "New Year's Eve 2027 - Live Fireworks on the Embarcadero - Open Bar"),
            ("CHAMPAGNE LIFE NEW YEAR'S EVE 2027 @ M2 MIMOSA ON GRAND OAKLAND", "M2 Mimosa On Grand",
             "Champagne Life New Year's Eve 2027"),
            ("New Year's Eve 2027 at Privé San Francisco | NYE in SoMa", "Prive San Francisco", "New Year's Eve 2027"),
            ("NYE Double Venue Countdown - New Year's Eve 2027 - 12/31/2026", "Skylark",
             "NYE Double Venue Countdown - New Year's Eve 2027"),
            ("Oakland New Year's Eve Bar Crawl 2027 | NYE Party | The Countdown Crawl", "811 Oakland",
             "Oakland New Year's Eve Bar Crawl 2027 | The Countdown Crawl"),
            ("BEFORE THE CLOCK STRIKES: New Year's Eve at Meski SF with DJ SM", "Meski",
             "Before the Clock Strikes: New Year's Eve at Meski SF with DJ SM"),
            ("AFRO HOUSE NEW YEARS EVE 2027 - DARNA w/ RONY [MoBLACK]", "Madarae",
             "Afro House New Years Eve 2027 - Darna w/ Rony [MoBLACK]"),
            ("HellaSecret New Year's Eve 2027", "Columbus Cafe", "HellaSecret New Year's Eve 2027"),
            ("NSFW: NYE", "There/There", "NSFW: NYE"),
        ]
        for title, venue, want in cases:
            self.assertEqual(clean_title(title, venue), want, title)

    def test_venue_types(self):
        from scraper.scope import classify_venue
        self.assertEqual(classify_venue("Cobb's Comedy Club"), "comedy")
        self.assertEqual(classify_venue("Sessions on 15th", "Laugh City"), "comedy")
        self.assertEqual(classify_venue("It’s Your Move Games", "Stand Up Comedy"), "comedy")
        self.assertEqual(classify_venue("Pier 80 Warehouse"), "event_space")
        self.assertEqual(classify_venue("Klamath (Historic Ship)"), "boat")
        self.assertEqual(classify_venue("Bourbon & Branch"), "bar")
        self.assertEqual(classify_venue("Somewhere Unknown", "NYE San Francisco Experience Crawl"), "bar")
        self.assertEqual(classify_venue("Somewhere Unknown", "A party"), "other")

    def test_tidy_names_keeps_originals_and_strips_glued_addresses(self):
        e = ev("eventbrite", "1", "NEW YEAR'S EVE 2027 | ZOË SF", "https://x/1",
               venue="ZOE Cocktail Bar, 579 Howard Street, San Francisco, CA, USA")
        e["venue"]["type"] = "other"
        build.tidy_names(e)
        self.assertEqual(e["venue"]["name"], "ZOE Cocktail Bar")
        self.assertEqual(e["venue"]["type"], "bar")
        self.assertEqual(e["title"], "New Year's Eve 2027 | Zoë SF")
        self.assertEqual(e["title_original"], "NEW YEAR'S EVE 2027 | ZOË SF")
        # A record reused from the last build merges under the names its source used.
        build._reused(e)
        self.assertEqual(e["title"], "NEW YEAR'S EVE 2027 | ZOË SF")
        self.assertEqual(e["venue"]["name"], "ZOE Cocktail Bar, 579 Howard Street, San Francisco, CA, USA")

    def test_parenthesised_venue_name_is_not_cut(self):
        e = ev("manual", "2", "NYE", "https://x/2", venue="Starlite (Beacon Grand Hotel, 21st floor)")
        build.tidy_names(e)
        self.assertEqual(e["venue"]["name"], "Starlite (Beacon Grand Hotel, 21st floor)")

    def test_foreign_address(self):
        self.assertTrue(build.FOREIGN_ADDRESS.search("1449 Rue Crescent, Montréal, QC H3G 2B9, Canada"))
        self.assertFalse(build.FOREIGN_ADDRESS.search("444 Battery St, San Francisco, CA 94111"))


if __name__ == "__main__":
    unittest.main()
