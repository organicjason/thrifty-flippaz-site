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

    def test_same_organizer_zone_and_dates_merges_when_town_missing(self):
        a = record("Aptos Estate Sale", town="", where="Aptos · address emailed the evening before", source="one", organizer="Pacific Liquidators", zone="aptos")
        b = record("Christmas Treasure Hunt", town="Aptos", source="two", organizer="Pacific Liquidators", zone="aptos")
        self.assertTrue(hub.same_sale(a, b))
        c = record("Other Pacific sale", town="Aptos", day="2026-12-13", source="three", organizer="Pacific Liquidators", zone="aptos")
        self.assertFalse(hub.same_sale(b, c))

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

    def test_large_fixture_keeps_all_eligible_sales(self):
        rows = [record(f"Santa Cruz garage sale {index}", where=f"{100 + index} Test Ave, Santa Cruz", source=f"s{index}") for index in range(65)]
        kept = [item for item in rows if hub.eligible(item, set())[0]]
        result, collapsed = hub.dedupe(kept)
        self.assertEqual(65, len(result))
        self.assertEqual(0, collapsed)


if __name__ == "__main__":
    unittest.main()
