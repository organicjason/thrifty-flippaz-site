"""Offline daily inventory, match and editorial safety regressions."""

import tempfile
import unittest
import json
import os
import sys
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import daily, insert_reviewed


def photo(**changes):
    return dict(
        dict(
            license="CC BY-SA 4.0",
            license_url="https://creativecommons.org/licenses/by-sa/4.0",
            creator="A. Maker",
            title="Dovetail joint.jpg",
            page="https://commons.wikimedia.org/wiki/File:Joint.jpg",
            source="Wikimedia Commons",
            image="https://upload.wikimedia.org/photo.jpg",
        ),
        **changes
    )


class Daily(unittest.TestCase):
    def test_usable(self):
        self.assertTrue(daily.usable(photo()))
        for change in [
            dict(creator=""),
            dict(creator="Author. Please contact me at photo@example.org"),
            dict(license="CC BY-NC"),
            dict(license_url="https://example.org/"),
            dict(page="http://commons.wikimedia.org/"),
            dict(image="file:///tmp/test"),
        ]:
            self.assertFalse(daily.usable(photo(**change)))
        self.assertEqual(
            daily.shortlist([photo(), photo()], "dovetail joints", set()), [photo()]
        )
        self.assertEqual(
            daily.shortlist([photo()], "dovetail joints", {photo()["page"]}), []
        )
        self.assertEqual(
            daily.shortlist(
                [photo(title="Matchbox label for clothing")], "clothing label", set()
            ),
            [],
        )

    def test_all_guides_even_when_held_and_no_double_count(self):
        with tempfile.TemporaryDirectory() as td, patch.dict(
            os.environ, GUIDE_PHOTO_EXCLUDE="g1"
        ):
            root = Path(td)
            p = root / "guide.md"
            p.write_text("body")
            rows = [
                (0, False, "g" + str(i), str(p), {"title": "Dovetail joints"}, "")
                for i in range(125)
            ]
            queries = []

            def fetch(q, **kwargs):
                queries.append(q)
                return [photo()]

            report, h = daily.search(rows, root, "2026-12-14", fetch, 0)
            self.assertEqual((len(report), len(queries)), (125, 1))
            self.assertTrue(report["g1"]["held"])
            one = [
                (
                    2,
                    False,
                    "g1",
                    str(p),
                    {"title": "Dovetail joints"},
                    '![generic](cover.jpg) <figure class="tf-idfig">',
                )
            ]
            measured, _ = daily.search(one, root, "2026-12-14", fetch, 0)
            self.assertEqual(measured["g1"]["photos"], 1)
            daily.store(root, "2026-12-14", report, h)
            self.assertEqual(
                json.loads((root / "2026-12-14.json").read_text())["counts"][
                    "unique_sources"
                ],
                1,
            )
            later, _ = daily.search(rows, root, "2026-12-15", fetch, 0)
            self.assertTrue(all(e["status"] == "no new match" for e in later.values()))

    def test_provider_errors_retry_without_losing_place(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            p = root / "guide.md"
            p.write_text("body")
            rows = [(0, False, "coins", str(p), {"title": "Dovetail joints"}, "")]
            report, h = daily.search(rows, root, "2026-12-14", lambda *a, **kw: None, 0)
            self.assertEqual(report["coins"]["status"], "provider error")
            self.assertEqual(len(report["coins"]["attempts"]), 3)
            self.assertEqual(h["coins"]["next"], 0)

    def test_ambiguous_and_occupied_sections_are_never_overwritten(self):
        f = dict(
            alt="Wooden drawer joint",
            caption="Trace the edge of the cut.",
            section="Joints",
        )
        for raw, js in [
            ("## Joints\n\nA\n\n## Joints\n\nB", False),
            (json.dumps({"checks": [{"title": "Joints", "figures": [{}]}]}), True),
        ]:
            with self.assertRaises(ValueError):
                insert_reviewed.place(raw, js, "sample", "r1-1A", photo(), f, 400, 300)
