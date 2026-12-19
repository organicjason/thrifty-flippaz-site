"""Offline test of the existing intake command and rclone transport, no providers."""
from pathlib import Path
from PIL import Image
import json
import os
import subprocess
import sys
import tempfile
import unittest
import hashlib
import zipfile
import io

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from prepare import IntakeError, parse_listing_facts, sku_for

COMPLETE = "cost: 10.50\nbin: A1\nprice: 40\nitem: lamp\ncategory: lighting\ncondition: intact shade; scuff at base"

class IntakeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.source = self.base / "source"
        self.source.mkdir()
        self.root = self.base / "repo"
        self.root.mkdir()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.ledger = self.root / "src/data/platform-listings.json"
        self.ledger.parent.mkdir(parents=True)
        self.original = {"version": 1, "items": {"existing-sold": {"pipeline_state": "SOLD",
                          "last_error": "", "facebook_marketplace": {"status": "posted"}}}}
        self.ledger.write_text(json.dumps(self.original))
        # Existing photos for the Studio are not inventory.
        Image.new("RGB", (30, 40)).save(self.source / "loose.png")
        (self.source / "capture.mov").write_bytes(b"video")
        self.env = {k: v for k, v in os.environ.items() if not any(
            s in k.upper() for s in ("API_KEY", "VIDEO_DRIVE", "G_TOKEN", "G_SECRET", "G_ID"))}

    def tearDown(self):
        self.tmp.cleanup()

    def group(self, name, note=COMPLETE, corrupt=False):
        f = self.source / name
        f.mkdir()
        if note is not None:
            (f / "note.txt").write_text(note)
        im = Image.new("RGB", (200, 100), "red")
        im.save(f / "1.jpg")
        if corrupt:
            (f / "2.jpg").write_bytes(b"invalid image")
        else:
            im.save(f / "2.png")
        return f

    def run_intake(self, *args):
        return subprocess.run([sys.executable, str(HERE / "prepare.py"), "--root", str(self.root),
                               "--local", str(self.source), *args], env=self.env,
                              text=True, capture_output=True, timeout=60)

    def rows(self):
        return json.loads(self.ledger.read_text())["items"]

    def test_complete_dry_repeat_no_public_output(self):
        self.group("lamp")
        original = self.ledger.read_bytes()
        dry = self.run_intake("--dry")
        self.assertEqual(dry.returncode, 0, dry.stdout + dry.stderr)
        self.assertIn("ready=1", dry.stdout)
        self.assertEqual(self.ledger.read_bytes(), original)
        run = self.run_intake()
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("COMPLETED intake: ready=1", run.stdout)
        self.assertEqual(self.rows()[sku_for("local:lamp")], {"pipeline_state":"READY_TO_LIST","last_error":""})
        self.assertEqual(self.rows()["existing-sold"], self.original["items"]["existing-sold"])
        after = self.ledger.read_bytes()
        Image.new("RGB", (200, 100), "blue").save(self.source / "lamp/1.jpg")
        repeat = self.run_intake()
        self.assertEqual(repeat.returncode, 0, repeat.stdout)
        self.assertIn("ready=0", repeat.stdout)
        self.assertEqual(self.ledger.read_bytes(), after)
        self.assertEqual([p.relative_to(self.root).as_posix() for p in self.root.rglob("*")
                          if p.is_file() and ".git" not in p.parts], ["src/data/platform-listings.json"])

    def test_bad_input_terminal_no_requeue(self):
        self.group("broken", corrupt=True)
        self.group("missing", note=None)
        self.group("no-cost", note="bin: A1")
        self.group("no-bin", note="cost: 5")
        self.group("valid")
        outcome = self.run_intake()
        self.assertEqual(outcome.returncode, 1, outcome.stdout + outcome.stderr)
        self.assertIn("ready=1 failed=3", outcome.stdout)
        for name, error in (("broken","PHOTO_INVALID"),
                            ("no-cost","MISSING_OR_INVALID_COST"), ("no-bin","MISSING_OR_INVALID_BIN")):
            self.assertEqual(self.rows()[sku_for("local:"+name)],
                             {"pipeline_state":"FAILED","last_error":"intake:"+error})
        self.assertNotIn(sku_for("local:missing"), self.rows())
        after = self.ledger.read_bytes()
        # Even a corrected item is not automatically requeued.
        Image.new("RGB", (10,10)).save(self.source/"broken/2.jpg")
        repeat = self.run_intake()
        self.assertEqual(repeat.returncode, 0, repeat.stdout)
        self.assertIn("ready=0 failed=0 skipped=4", repeat.stdout)
        self.assertEqual(self.ledger.read_bytes(), after)

    def test_owner_prices_exact_no_inferred_floor_or_research(self):
        facts = parse_listing_facts(COMPLETE)
        self.assertEqual(facts, {"cost_cents": 1050, "bin": "A1",
            "asking_price_cents": 4000, "floor_price_cents": None,
            "item": "lamp", "category": "lighting", "condition": "intact shade; scuff at base"})
        note = COMPLETE.replace("price: 40", "asking price: $12.01") + "\nfloor: 10.99"
        facts = parse_listing_facts(note)
        self.assertEqual((facts["asking_price_cents"], facts["floor_price_cents"]), (1201, 1099))
        # A price explicitly chosen by the owner is not an appraisal or an automatic margin calculation.
        self.assertEqual(parse_listing_facts(COMPLETE.replace("price: 40", "price: 3"))["asking_price_cents"], 300)
        self.assertIsNone(parse_listing_facts(COMPLETE + "\nfloor:")["floor_price_cents"])
        extra = parse_listing_facts((COMPLETE + "\nmaker/mark: Example label\nmeasurements: 12 in").replace("\n", "\r\n"))
        self.assertEqual((extra["maker"], extra["measurements"]), ("Example label", "12 in"))

    def test_unpriced_or_incomplete_submission_fails_once(self):
        cases = [
            ("missing-price", COMPLETE.replace("price: 40\n", ""), "MISSING_OR_INVALID_PRICE"),
            ("bad-price", COMPLETE.replace("price: 40", "price: 0"), "MISSING_OR_INVALID_PRICE"),
            ("fraction", COMPLETE.replace("price: 40", "price: 40.001"), "MISSING_OR_INVALID_PRICE"),
            ("duplicate", COMPLETE + "\nasking_price: 55", "MISSING_OR_INVALID_PRICE"),
            ("floor-high", COMPLETE + "\nfloor: 41", "FLOOR_ABOVE_PRICE"),
            ("floor-invalid", COMPLETE + "\nfloor: -1", "INVALID_FLOOR"),
            ("item", COMPLETE.replace("item: lamp\n", ""), "MISSING_OR_INVALID_ITEM"),
            ("category", COMPLETE.replace("category: lighting", "category: unknown"), "MISSING_OR_INVALID_CATEGORY"),
            ("condition", COMPLETE.replace("condition: intact shade; scuff at base", "condition: unknown"), "MISSING_OR_INVALID_CONDITION"),
        ]
        for name, note, code in cases:
            with self.subTest(name=name):
                self.group(name, note=note)
                with self.assertRaisesRegex(IntakeError, code):
                    parse_listing_facts(note)
        _, zip_sku = self.packet(note=COMPLETE + "\nfloor: 99")
        result = self.run_intake()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("ready=0 failed=10", result.stdout)
        for name, _, code in cases:
            self.assertEqual(self.rows()[sku_for("local:"+name)], {"pipeline_state":"FAILED","last_error":"intake:"+code})
        self.assertEqual(self.rows()[zip_sku], {"pipeline_state":"FAILED","last_error":"intake:FLOOR_ABOVE_PRICE"})
        before = self.ledger.read_bytes()
        (self.source / "missing-price/note.txt").write_text(COMPLETE)
        repeat = self.run_intake()
        self.assertEqual(repeat.returncode, 0, repeat.stdout)
        self.assertIn("ready=0 failed=0 skipped=10", repeat.stdout)
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_empty_and_source_failure(self):
        before = self.ledger.read_bytes()
        empty = self.run_intake()
        self.assertEqual(empty.returncode, 0, empty.stdout)
        self.assertIn("ready=0 failed=0", empty.stdout)
        self.source.rename(self.base/"missing")
        fail = self.run_intake()
        self.assertEqual(fail.returncode, 1)
        self.assertIn("SOURCE_MISSING", fail.stdout)
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_existing_product_not_overwritten(self):
        self.group("existing")
        p = self.root/"src/content/products"
        p.mkdir(parents=True)
        (p/(sku_for("local:existing")+".md")).write_text("existing product")
        self.assertEqual(self.run_intake().returncode, 0)
        self.assertNotIn(sku_for("local:existing"), self.rows())

    def packet(self, note=COMPLETE, bad=None):
        draft = self.source / "draft.zip"
        with zipfile.ZipFile(draft, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("note.txt", note)
            im = io.BytesIO()
            Image.new("RGB", (80, 40), "red").save(im, format="JPEG")
            z.writestr("front.jpg", im.getvalue())
            if bad == "traversal":
                z.writestr("../escape.jpg", im.getvalue())
            elif bad == "corrupt":
                z.writestr("other.jpg", b"not a real photo")
            elif bad == "duplicate":
                z.writestr("FRONT.JPG", im.getvalue())
            elif bad == "nonphoto":
                z.writestr("clip.mov", b"not an image")
        digest = hashlib.sha256(draft.read_bytes()).hexdigest()
        name = self.source / ("TFI-" + digest + ".zip")
        draft.rename(name)
        return name, sku_for("zip:" + digest)

    def test_mobile_packet_real_transport(self):
        path, sku = self.packet()
        (self.source / "regular.zip").write_bytes(b"unrelated")
        dry = self.run_intake("--dry")
        self.assertEqual(dry.returncode, 0, dry.stdout + dry.stderr)
        self.assertNotIn(sku, self.rows())
        run = self.run_intake()
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("ready=1", run.stdout)
        self.assertEqual(self.rows()[sku], {"pipeline_state":"READY_TO_LIST","last_error":""})
        before = self.ledger.read_bytes()
        # Re-upload with the same content address, even if filename case changes.
        (self.source / ("TFI-" + path.stem[4:].upper() + ".zip")).write_bytes(path.read_bytes())
        again = self.run_intake()
        self.assertEqual(again.returncode, 0, again.stdout)
        self.assertIn("ready=0 failed=0 skipped=1", again.stdout)
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_mobile_packet_rejects_bad_archives(self):
        for case, code in (("traversal","UNSAFE_FILENAME"),("corrupt","PHOTO_INVALID"),
                           ("duplicate","DUPLICATE_FILENAME"),("nonphoto","PACKET_CONTENTS")):
            _, sku = self.packet(bad=case)
            run = self.run_intake()
            self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
            self.assertEqual(self.rows()[sku], {"pipeline_state":"FAILED",
                                                "last_error":"intake:"+code})
        _, sku = self.packet(note="bin: A1")
        run = self.run_intake()
        self.assertEqual(run.returncode, 1, run.stdout)
        self.assertEqual(self.rows()[sku]["last_error"],"intake:MISSING_OR_INVALID_COST")
        fake = self.source / ("TFI-" + "a"*64 + ".zip")
        fake.write_bytes(b"wrong hash")
        run = self.run_intake()
        self.assertEqual(run.returncode, 1, run.stdout)
        self.assertEqual(self.rows()[sku_for("zip:"+"a"*64)]["last_error"],
                         "intake:PACKET_HASH_MISMATCH")
        self.assertEqual(self.run_intake().returncode, 0)
        self.assertFalse((self.base/"escape.jpg").exists())

    def test_heic_and_exif(self):
        try:
            import pillow_heif
        except ImportError:
            self.skipTest("HEIC codec required in hosted workflow")
        f = self.group("heic")
        img = Image.new("RGB", (80,40))
        exif = img.getexif()
        exif[274] = 6
        img.save(f/"rotated.jpg", exif=exif)
        pillow_heif.from_pillow(img).save(f/"phone.heic")
        draft = self.source / "heic-draft.zip"
        with zipfile.ZipFile(draft, "w") as z:
            z.writestr("note.txt", COMPLETE)
            z.write(f/"phone.heic", "phone.heic")
            z.write(f/"rotated.jpg", "rotated.jpg")
        digest = hashlib.sha256(draft.read_bytes()).hexdigest()
        draft.rename(self.source / ("TFI-" + digest + ".zip"))
        run = self.run_intake()
        self.assertEqual(run.returncode, 0, run.stdout+run.stderr)
        self.assertEqual(self.rows()[sku_for("local:heic")]["pipeline_state"], "READY_TO_LIST")
        self.assertEqual(self.rows()[sku_for("zip:"+digest)]["pipeline_state"], "READY_TO_LIST")

if __name__ == "__main__":
    unittest.main()
