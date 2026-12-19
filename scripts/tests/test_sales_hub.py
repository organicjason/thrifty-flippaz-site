import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("sales_hub", ROOT / "scripts" / "sales_hub.py")
hub = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(hub)

GMAIL_SPEC = importlib.util.spec_from_file_location("sales_hub_gmail", ROOT / "scripts" / "sales_hub_gmail.py")
gmail = importlib.util.module_from_spec(GMAIL_SPEC)
assert GMAIL_SPEC.loader
GMAIL_SPEC.loader.exec_module(gmail)


def record(title, day="2026-12-12", town="Santa Cruz", where=None, source="one", **extra):
    value = {
        "title": title,
        "days": [day],
        "when": f"Saturday {day} · 9 AM–2 PM",
        "where": where or town,
        "town": town,
        "type": "yard",
        "status": "source-listed",
        "source": {"id": source, "label": source.title(), "url": f"https://example.test/{source}"},
    }
    value.update(extra)
    return hub.normalize(value)


class SalesHubTests(unittest.TestCase):
    def test_three_source_duplicate_collapses_and_keeps_sources(self):
        rows = [
            record("Aptos estate sale", town="Aptos", where="123 Main Street, Aptos", source="one", type="estate"),
            record("Huge Aptos Estate Sale", town="Aptos", where="123 Main St Aptos", source="two", type="estate"),
            record("Estate Sale in Aptos", town="Aptos", where="123 Main St, Aptos", source="three", type="estate"),
        ]
        result, collapsed = hub.dedupe(rows)
        self.assertEqual(1, len(result))
        self.assertEqual(2, collapsed)
        self.assertEqual(3, len(result[0]["sources"]))

    def test_same_listing_url_from_two_sources_merges(self):
        a = record("Hollister Estate Sale", town="Hollister", source="one", type="estate")
        b = record("Hollister Estate Sale: Mustang GT, Furniture", town="Hollister (95023)", source="two", type="estate")
        b["sources"] = [{"id": "two", "label": "Two", "url": "https://example.test/one/"}]
        self.assertTrue(hub.same_sale(a, b))

    def test_same_street_number_with_different_town_labels_merges(self):
        a = record("San Jose Flea Market", town="San Jose", where="San Jose · 1590 Berryessa Rd", source="one", type="flea")
        b = record("Flea market (weekend)", town="San Jose (95133)", where="San Jose (95133) · 1590 Berryessa Road", source="two", type="flea")
        self.assertTrue(hub.same_sale(a, b))

    def test_same_organizer_zone_and_dates_needs_more_evidence(self):
        a = record("Aptos Estate Sale", town="", where="Aptos · address emailed the evening before", source="one", organizer="Pacific Liquidators", zone="aptos")
        b = record("Christmas Treasure Hunt", town="Aptos", source="two", organizer="Pacific Liquidators", zone="aptos")
        self.assertFalse(hub.same_sale(a, b))
        c = record("Other Pacific sale", town="Aptos", day="2026-12-13", source="three", organizer="Pacific Liquidators", zone="aptos")
        self.assertFalse(hub.same_sale(b, c))

    def test_pending_city_only_records_do_not_merge(self):
        a = record("Costume jewelry sale", town="Aptos", where="Aptos · address pending", source="a")
        b = record("Sewing supplies sale", town="Aptos", where="Aptos · address pending", source="b")
        self.assertFalse(hub.same_sale(a, b))
        self.assertFalse(a["routeReady"])

    def test_shared_index_not_identity(self):
        a = record("First sale", source="a")
        b = record("Second sale", source="b")
        a["sources"] = b["sources"] = [{"id": "index", "url": "https://example.test/county", "index": True}]
        self.assertFalse(hub.same_sale(a, b))

    def test_same_receipt_id_rebuild_does_not_repeat_index_lead(self):
        a = record("Capitola garage sale", town="Capitola", id="capitola-dec19")
        a["sources"] = [{"id":"index", "url":"https://example.test/county","index":True}]
        b = dict(a)
        self.assertEqual(1, len(hub.dedupe([a,b])[0]))

    def test_organizer_distinct_addresses_never_merge(self):
        a = record("Estate sale", where="Aptos · 100 Main St", town="Aptos", organizer="Pacific Liquidators", source="a")
        b = record("Estate sale", where="Aptos · 300 Main St", town="Aptos", organizer="Pacific Liquidators", source="b")
        self.assertFalse(hub.same_sale(a, b))

    def test_zip_or_online_only_is_not_route_ready(self):
        self.assertFalse(record("Auction", where="Santa Cruz 95060 · online only")["routeReady"])
        self.assertFalse(record("Pending sale", where="Aptos 95003")["routeReady"])

    def test_dated_discovery_distinguishes_old_receipt_from_fresh_search(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            sale = record("Sale with jewelry", town="Aptos")
            receipt = {"searchedOn": "2026-12-12", "sales": [sale], "searches": [{"sourceId":"public-web-review","zones":["aptos"],"status":"results"}]}
            (p/"discovery-2026-12-12.json").write_text(json.dumps(receipt))
            rows, search = hub.load_discovery(p, "2026-12-12")
            self.assertEqual((1,1), (len(rows), len(search)))
            self.assertEqual([], hub.load_discovery(p, "2026-12-13")[1])

    def test_fresh_cancellation_replaces_prior_record(self):
        a = record("Estate sale", where="Aptos · 100 Main St", town="Aptos", source="a", lastSeen="2026-12-11")
        b = record("Estate sale", where="Aptos · 100 Main St", town="Aptos", source="a", lastSeen="2026-12-12", canceled=True)
        rows, _ = hub.dedupe([a,b])
        self.assertEqual(1, len(rows))
        self.assertEqual((False, "canceled"), hub.eligible(rows[0], set()))

    def test_raw_list_input_and_empty_queries(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            source = {"id":"x","name":"X","url":"https://example.test","adapter":"manual"}
            row = {"title":"Yard sale","days":["2026-12-12"],"town":"Aptos","url":"https://example.test/sale"}
            (p/"x-1.json").write_text(json.dumps([row]))
            records, attempts = hub.load_inputs(p,[source])
            self.assertEqual(1, len(records))
            self.assertEqual("succeeded", attempts[0]["status"])
            self.assertEqual(0, attempts[0]["freshRecords"])
            (p/"x-1.json").write_text(json.dumps([{**row, "lastSeen":"2026-12-12"}]))
            self.assertEqual(0, hub.load_inputs(p,[source],today="2026-12-13")[1][0]["freshRecords"])
            self.assertEqual(1, hub.load_inputs(p,[source],today="2026-12-12")[1][0]["freshRecords"])
            (p/"x-1.json").unlink()
            self.assertEqual("not-searched", hub.load_inputs(p,[source])[1][0]["status"])

    def test_also_url_becomes_second_source(self):
        item = hub.normalize({"title": "Flea", "days": ["2026-12-12"], "town": "San Jose", "url": "https://a.test/x", "alsoUrl": "https://b.test/y"}, {"id": "s", "name": "S", "url": "https://a.test"})
        self.assertEqual([src["url"] for src in item["sources"]], ["https://a.test/x", "https://b.test/y"])

    def test_two_sales_on_same_street_do_not_merge(self):
        left = record("Tools sale", where="100 Ocean Street, Santa Cruz", source="one")
        right = record("Record sale", where="500 Ocean Street, Santa Cruz", source="two")
        result, collapsed = hub.dedupe([left, right])
        self.assertEqual(2, len(result))
        self.assertEqual(0, collapsed)

    def test_core_sale_is_kept_with_pending_details(self):
        item = record("Live Oak garage sale", town="Live Oak", where="Live Oak · address pending")
        keep, reason = hub.eligible(item, set())
        self.assertTrue(keep)
        self.assertEqual("core", reason)
        self.assertFalse(item["detailsComplete"])

    def test_south_bay_single_item_noise_is_rejected(self):
        item = record("Single item couch sale", town="San Jose", where="San Jose", blurb="One item only")
        keep, _ = hub.eligible(item, set())
        self.assertFalse(keep)

    def test_south_bay_estate_is_kept(self):
        item = record("San Jose estate sale", town="San Jose", where="San Jose", type="estate")
        keep, _ = hub.eligible(item, set())
        self.assertTrue(keep)

    def test_canceled_sale_is_rejected(self):
        item = record("Canceled sale", canceled=True)
        keep, reason = hub.eligible(item, set())
        self.assertFalse(keep)
        self.assertEqual("canceled", reason)

    def test_alert_email_extracts_iso_date_and_url(self):
        source = {"id": "alert", "name": "Alert", "url": "https://example.test", "adapter": "email"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "alert-1.eml"
            path.write_text(
                "From: alerts@example.test\nSubject: Capitola estate sale\nContent-Type: text/plain; charset=utf-8\n\n"
                "Sale date 2026-12-12 in Capitola. https://example.test/sale/1\n"
            )
            rows = hub.parse_alert_email(path, source)
        self.assertEqual(1, len(rows))
        self.assertEqual(["2026-12-12"], rows[0]["days"])
        self.assertEqual("https://example.test/sale/1", rows[0]["url"])

    def test_alert_email_extracts_common_newsletter_date(self):
        source = {"id": "alert", "name": "Alert", "url": "https://example.test", "adapter": "email"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "alert-2.eml"
            path.write_text(
                "From: alerts@example.test\nSubject: Felton estate sale\nContent-Type: text/plain; charset=utf-8\n\n"
                "Saturday, December 12, 2026 in Felton. https://example.test/sale/2\n"
            )
            rows = hub.parse_alert_email(path, source)
        self.assertEqual(["2026-12-12"], rows[0]["days"])

    def test_structured_submission_maps_public_fields(self):
        source = {"id": "direct-submission", "name": "Direct submissions", "url": "https://thriftyflippaz.com/submit-sale/", "adapter": "email"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "direct-submission-1.eml"
            path.write_text(
                "From: organizer@example.test\nSubject: [TF SALE SUBMISSION] Aptos sale\nContent-Type: text/plain; charset=utf-8\n\n"
                "Organizer: Aptos Neighbors\n\nEvent title: Aptos Community Sale\n\nEvent type: Community or neighborhood sale\n\n"
                "Start date: 2026-12-12\n\nEnd date: 2026-12-13\n\nHours by day: 9 AM-2 PM\n\n"
                "Location / address release: 100 Main St, Aptos\n\nTown / neighborhood: Aptos\n\n"
                "Original source URL: https://example.test/aptos\n\nInventory highlights: tools and vintage clothing\n"
            )
            rows = hub.parse_alert_email(path, source)
        self.assertEqual("Aptos Community Sale", rows[0]["title"])
        self.assertEqual(["2026-12-12", "2026-12-13"], rows[0]["days"])
        self.assertEqual("100 Main St, Aptos", rows[0]["where"])
        self.assertEqual("Aptos Neighbors", rows[0]["organizer"])

    def test_gmail_source_matching_uses_official_domain(self):
        raw = b"From: alerts@estatesales.org\nSubject: New sales\n\nBody"
        sources = [{"id": "estatesales-org", "name": "EstateSales.org alerts", "url": "https://estatesales.org/email-signup"}]
        self.assertEqual("estatesales-org", gmail.source_for(raw, sources))

    def test_craigslist_root_sender_routes_to_regional_alert(self):
        sources = [{"id":"craigslist-santa-cruz","name":"Craigslist Santa Cruz","url":"https://sfbay.craigslist.org/search/scz/gms"},
                   {"id":"craigslist-south-bay","name":"Craigslist South Bay","url":"https://sfbay.craigslist.org/search/sby/gms"}]
        raw = b"From: alerts@craigslist.org\nSubject: South Bay saved search\n\nBody"
        self.assertEqual("craigslist-south-bay", gmail.source_for(raw,sources))

    def test_direct_submission_subject_routes_to_submission_source(self):
        raw = b"From: organizer@example.test\nSubject: [TF SALE SUBMISSION] Aptos sale\n\nBody"
        self.assertEqual("direct-submission", gmail.source_for(raw, []))

    def test_full_build_is_repeatable_and_reports_empty_zones(self):
        calendar = {
            "from": "2026-12-08", "to": "2026-12-22", "sales": [
                record("Seabright garage sale", town="Santa Cruz", where="Seabright, Santa Cruz")
            ]
        }
        sources = {"sources": [], "vettedOrganizers": []}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "calendar.json").write_text(json.dumps(calendar))
            (root / "sources.json").write_text(json.dumps(sources))
            (root / "inbox").mkdir()
            args = type("Args", (), {
                "calendar": str(root / "calendar.json"), "sources": str(root / "sources.json"),
                "inbox": str(root / "inbox"), "output": str(root / "out.json"),
                "report": str(root / "report.json"), "today": "2026-12-08", "fetch": False,
            })()
            hub.build(args)
            first = (root / "out.json").read_text()
            hub.build(args)
            second = (root / "out.json").read_text()
            report = json.loads((root / "report.json").read_text())
        self.assertEqual(first, second)
        self.assertIn("live-oak", report["zeroResultCoreZones"])
        self.assertTrue(report["coverageAlarm"])

    def test_same_day_corrected_receipt_wins_and_remains_pending(self):
        a = record("Warehouse", where="100 Main St, Soquel", town="Soquel", source="old", lastSeen="2026-12-18", detailsComplete=True, rechecked=True)
        b = record("Warehouse", where="100 Main St, Soquel", town="Soquel", source="new", lastSeen="2026-12-18", observedAt="2026-12-19T04:15:00Z", when="10 AM; close not confirmed", detailsComplete=False, rechecked=False)
        result, _ = hub.dedupe([a, b])
        self.assertEqual("10 AM; close not confirmed", result[0]["when"])
        self.assertFalse(result[0]["detailsComplete"])
        self.assertEqual(2, len(result[0]["sources"]))
        self.assertEqual(result, hub.dedupe(result + [b])[0])

    def test_default_gmail_query_includes_authorized_domains_only(self):
        sources = [
            {"id":"craigslist-santa-cruz","url":"https://sfbay.craigslist.org/search","adapter":"email","automationPermitted":True},
            {"id":"estate","url":"https://www.estatesales.org/alerts","adapter":"email","automationPermitted":True},
            {"id":"manual","url":"https://manual.test/","adapter":"manual","automationPermitted":False},
        ]
        query = gmail.default_query(sources)
        self.assertIn("from:craigslist.org", query)
        self.assertIn("from:estatesales.org", query)
        self.assertIn("label:tf-sales-sources", query)
        self.assertNotIn("manual.test", query)

    def test_large_fixture_keeps_all_eligible_sales(self):
        rows = [record(f"Santa Cruz garage sale {index}", where=f"{100 + index} Test Ave, Santa Cruz", source=f"s{index}") for index in range(65)]
        kept = [item for item in rows if hub.eligible(item, set())[0]]
        result, collapsed = hub.dedupe(kept)
        self.assertEqual(65, len(result))
        self.assertEqual(0, collapsed)


if __name__ == "__main__":
    unittest.main()
