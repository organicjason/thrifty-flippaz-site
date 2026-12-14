"""Offline checks with generated data and no account credentials."""

import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
import video_check as check


class StudioChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.report = self.root / "report.json"

    def run_cli(self, *args):
        with patch(
            "sys.argv",
            ["video_check.py", "--report", str(self.report), *map(str, args)],
        ), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return check.main()

    def test_no_shared_output(self):
        self.report = check.ROOT / "should-never-write.json"
        with self.assertRaises(SystemExit):
            self.run_cli("--photos", self.root)

    def test_same_bytes_only_once(self):
        p = self.root / "one.jpg"
        Image.new("RGB", (48, 64), "red").save(p)
        (self.root / "two.jpg").write_bytes(p.read_bytes())
        self.assertEqual(self.run_cli("--photos", self.root), 0)
        report = check.read(self.report)
        self.assertEqual(report["photos"][1]["copy_of"], "one.jpg")
        with patch.object(check.Image, "open", side_effect=AssertionError):
            self.assertEqual(self.run_cli("--photos", self.root), 0)
        Image.new("RGB", (48, 64), "blue").save(p)
        self.assertEqual(self.run_cli("--photos", self.root), 0)
        self.assertFalse(any("copy_of" in x for x in check.read(self.report)["photos"]))

    def test_sold_override_and_ambiguous_search(self):
        data = self.root / "src/data"
        products = self.root / "src/content/products"
        for d in data, products:
            d.mkdir(parents=True)
        (data / "recent-sales.json").write_text('{"sales":[]}')
        (data / "sold-overrides.json").write_text('{"items":{"123":{}}}')
        (data / "availability-holds.json").write_text('{"itemIds":["456"]}')
        audit = self.root / "items.json"
        audit.write_text(
            json.dumps(
                {
                    i: dict(
                        title="shirt " + i, images=["https://i.ebayimg.com/img.jpg"] * 2
                    )
                    for i in ("123", "456")
                }
            )
        )
        for i in ("123", "456"):
            (products / (i + ".md")).write_text(
                f"---\nslug: shirt-{i}\nebayUrl: https://www.ebay.com/itm/{i}\nstatus: available\n---\n"
            )
        with patch.object(check, "ROOT", self.root / "src"):
            rows = check.inventory(self.root, audit)
        self.assertEqual(rows["123"]["status"], "sold")
        self.assertEqual(rows["456"]["status"], "hold")
        self.assertEqual(len(rows["123"]["links"]), 1)
        with patch.object(check, "inventory", return_value=rows):
            self.assertEqual(self.run_cli("--audit", audit, "--find", "shirt"), 1)
            self.assertEqual(self.run_cli("--audit", audit, "--find", "123"), 0)

    def test_reject_invalid_frame_coordinates_before_decode(self):
        for value in (True, -1, 0.5, 24, "1"):
            plan = dict(
                mode="private_preview",
                publish=False,
                fps=24,
                frames=24,
                shots=[dict(start=0, end=24, cues={"title": value})],
            )
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "cue"):
                check.film(self.root / "unused.mp4", plan, {})

    def test_probe_rejects_audio_and_decode_errors(self):
        movie = self.root / "mock.mp4"
        movie.write_bytes(b"fixture")
        plan = dict(
            mode="private_preview",
            publish=False,
            fps=24,
            frames=24,
            shots=[dict(start=0, end=24)],
        )
        for error, reason in [(b"", "silent"), (b"decode failed", "Decode")]:
            streams = [{"codec_type": "video"}, {"codec_type": "audio"}]
            result = check.subprocess.CompletedProcess(
                [], 0, json.dumps({"streams": streams}), error
            )
            with patch.object(
                check.subprocess, "run", return_value=result
            ), self.assertRaisesRegex(ValueError, reason):
                check.film(movie, plan, {})

    def test_cached_movie_still_checks_timeline(self):
        movie = self.root / "private.mp4"
        movie.write_bytes(b"fixture")
        plan = dict(
            mode="private_preview",
            publish=False,
            fps=24,
            frames=24,
            shots=[dict(start=0, end=24, cues={"line": 1})],
        )
        stream = dict(
            width=1080,
            height=1920,
            codec_type="video",
            avg_frame_rate="24/1",
            r_frame_rate="24/1",
            duration="1.0",
            nb_read_frames="24",
        )
        result = check.subprocess.CompletedProcess(
            [], 0, json.dumps({"streams": [stream]}), b""
        )
        cache = {}
        with patch.object(
            check.subprocess, "run", return_value=result
        ) as probe, redirect_stdout(io.StringIO()):
            self.assertEqual(check.film(movie, plan, cache)["frames"], 24)
            plan["frames"] = plan["shots"][0]["end"] = 25
            with self.assertRaisesRegex(ValueError, "length"):
                check.film(movie, plan, cache)
            plan["shots"][0]["cues"]["line"] = 25
            with self.assertRaisesRegex(ValueError, "cue"):
                check.film(movie, plan, cache)
            self.assertEqual(probe.call_count, 1)
