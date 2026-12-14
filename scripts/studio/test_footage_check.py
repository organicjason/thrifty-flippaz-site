"""Exercise the private preflight without Drive, credentials or provider calls."""

import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout
import footage_check as fc


class Preflight(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.rows = {}
        self.req = self.root / "request.txt"
        self.batch = self.root / "media-labels-1.json"
        self.req.write_text("a" * 22 + "\n")
        mock = patch.object(fc, "duration", return_value=(6, 6))
        self.probe = mock.start()
        self.addCleanup(mock.stop)
        paid = patch.object(
            fc.direct, "ai", side_effect=AssertionError("provider called")
        )
        paid.start()
        self.addCleanup(paid.stop)

    def clip(self, name, **opts):
        p = self.root / (name + ".mov")
        p.write_bytes(name.encode())
        row = dict(
            kind="video",
            session="trip_one",
            subject="rack",
            use="browsing",
            private=False,
            description="A rack",
            ids=[name * 22],
        )
        row.update(opts)
        self.rows[fc.digest(p)] = row
        return p

    def save(self):
        self.batch.write_text(json.dumps(dict(version=1, labels=self.rows)))

    def run_check(self):
        self.save()
        return fc.check(self.root, self.root, self.req)

    def test_distinct_same_trip_and_private_summary(self):
        p = self.clip("a")
        (self.root / "alias.mov").write_bytes(p.read_bytes())
        self.clip("b")
        self.clip("c", private=True)
        self.clip("d", session="other_trip")
        self.clip("e", label_source="ai_draft")
        self.clip("f", candidate_unit="unknown")
        self.clip("g", reviewed=False)
        results = self.run_check()
        self.assertEqual(set(results["sessions"]), {"trip_one"})
        s = results["sessions"]["trip_one"]
        self.assertEqual(s["matched"], 2)
        self.assertEqual(s["original"]["usable"], 1)
        self.assertIsNone(s["hold"])
        self.assertEqual(sum(x["dur"] for x in s["timing"]), 10)
        self.assertEqual(results["exclusions"]["duplicate"], 1)
        self.assertFalse(results["publish"])
        self.assertNotIn("c.mov", json.dumps(results))
        self.assertNotIn("a" * 22, json.dumps(results))

    def test_limited_ranges(self):
        self.clip(
            "a",
            duration=6,
            windows=[
                dict(
                    start=0.56,
                    end=2.06,
                    use="search",
                    evergreen=True,
                    illustrative_only=True,
                )
            ],
        )
        self.clip(
            "b",
            duration=6,
            windows=[dict(start=0, end=5.25, use="search", evergreen=False)],
        )
        self.clip(
            "c",
            duration=6,
            windows=[
                dict(
                    start=1, end=2, use="search", evergreen=True, illustrative_only=True
                )
            ],
        )
        s = self.run_check()["sessions"]["trip_one"]
        self.assertEqual((s["matched"], s["usable"], s["seconds"]), (3, 1, 1.25))
        self.assertEqual(s["hold"], "needs two usable videos")
        self.assertNotIn("timing", s)

    def test_unusable_anchor_and_bad_duration(self):
        self.clip(
            "a",
            duration=6,
            windows=[dict(start=0, end=5, use="search", evergreen=False)],
        )
        self.clip("b")
        self.clip("c")
        self.clip(
            "d",
            duration=7,
            windows=[
                dict(
                    start=0, end=5, use="search", evergreen=True, illustrative_only=True
                )
            ],
        )
        r = self.run_check()
        self.assertEqual(r["exclusions"]["duration mismatch"], 1)
        self.assertEqual(
            r["sessions"]["trip_one"]["hold"], "no usable requested anchor"
        )

    def test_conflicts_and_changed_bytes(self):
        p = self.clip("a")
        self.clip("b", ids=["a" * 22])
        with self.assertRaises(ValueError):
            self.run_check()
        self.clip("b")
        p.write_bytes(b"changed")
        self.assertFalse(self.run_check()["sessions"])
        self.req.write_text("z" * 22)
        with self.assertRaises(ValueError):
            self.run_check()

    def test_balance_and_time(self):
        self.clip("a")
        self.clip("b")
        self.probe.side_effect = [(2, 2), (6, 6)]
        self.assertEqual(
            self.run_check()["sessions"]["trip_one"]["hold"],
            "insufficient reviewed video time",
        )
        self.probe.side_effect = [(2, 2), (12, 12)]
        self.assertEqual(
            self.run_check()["sessions"]["trip_one"]["hold"],
            "director rejected timing or balance",
        )

    def test_safe_report_and_exit(self):
        self.clip("a")
        self.save()
        report = self.root / "report.json"
        buffer = io.StringIO()
        with patch(
            "sys.argv",
            [
                "footage",
                "--media",
                str(self.root),
                "--labels",
                str(self.root),
                "--report",
                str(report),
            ],
        ), redirect_stdout(buffer):
            self.assertEqual(fc.main(), 2)
            with self.assertRaises(FileExistsError):
                fc.main()
        self.assertNotIn("trip_one", buffer.getvalue())
        self.assertEqual(report.stat().st_mode & 0o077, 0)
