"""Synthetic unit/receipt records and an actual offline video encode."""

import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image

import haul


def example(n=3, full=True):
    """No production records or original media in this fixture."""

    def item(i, kind):
        return dict(
            unit=str(i),
            src=f"item{i}.jpg",
            name=f"Fixture {i}",
            kind=kind,
            decision="Hold on the mark.",
            evidence="test image",
            paid_cents=101,
            sold=dict(kind="sold", cents=4200, shipping_cents=None, date="2026-12-12", source="fixture"),
        )

    items = [item(i, "sold") for i in range(n)]
    if full:
        items += [
            dict(item(7, "joke"), setup="Setup", punchline="Payoff"),
            dict(
                item(8, "retail_sold"),
                retail=dict(kind="retail", cents=4700, date="2026-12-10", source="test"),
            ),
        ]
    doc = dict(
        format="goodwill_haul_v1",
        category="the_hunt",
        scope="single_outing",
        place="Test",
        opening="Opener",
        aside="Aside",
        setup="First line",
        question="Delayed line?",
        closing="Ending",
        last_line="Callback.",
        items=items,
        approved_media={},
        receipt=dict(source="test", units=[x["unit"] for x in items], cents=101 * len(items)),
    )
    names = ["arrival", "question", "subtotal", "close"]
    if full:
        names += ["return", "discovery", "confirmation", "second_cost"]
        doc["return_trip"] = dict(
            source="test",
            reason="Return",
            purpose="Film",
            first="First",
            second="Second",
            unit_name="Two fixtures",
            unit_cents=703,
            units=["a", "b"],
            frames=114,
            cues={"first_mark": 22, "second_item": 78},
        )
    doc["shots"] = {key: dict(src=key + ".jpg", decision="Test", evidence="Test") for key in names}
    return doc


class Haul(unittest.TestCase):
    def test_full_edit(self):
        data = example()
        p = haul.assemble(data)
        self.assertFalse(p["publish"])
        self.assertEqual(
            [s["start"] for s in p["shots"]] + [p["frames"]],
            [0, 90, 180, 250, 320, 390, 488, 578, 650, 720, 834, 862, 905, 980],
        )
        self.assertEqual(
            [p["first_count"], p["paid_cents"], p["extra_cents"], p["total_cents"]], [5, 505, 1406, 1911]
        )
        self.assertEqual(p["shots"][5]["cues"]["punchline"], 418)
        self.assertEqual(p["shots"][6]["cues"]["switch_to_sold"], 527)
        self.assertEqual(haul.money(1911), "$19.11")
        for s in p["shots"]:
            haul.plate(s, data, p)

    def test_retime(self):
        data = example()
        data["return_trip"].update(frames=101)
        self.assertEqual(haul.assemble(data)["frames"], 967)
        data["return_trip"]["cues"]["second_item"] = 101
        with self.assertRaises(ValueError):
            haul.assemble(data)

    def test_single_trip(self):
        data = example(2, False)
        p = haul.assemble(data)
        self.assertEqual((p["total_cents"], p["frames"]), (202, 467))
        self.assertEqual(
            [s["id"] for s in p["shots"]],
            ["arrival", "question", "comparison.1", "comparison.2", "subtotal", "close"],
        )
        data["last_line"] = "Cost {extra}."
        with self.assertRaises(ValueError):
            haul.assemble(data)

    def test_hold(self):
        for field, value in [
            ("format", "weekly_haul"),
            ("category", "the_find"),
            ("scope", "short_hunt"),
        ]:
            with self.assertRaises(ValueError):
                haul.assemble(dict(example(), **{field: value}))
        with self.assertRaises(ValueError):
            haul.assemble(example(1, False))
        data = example()
        data["receipt"]["cents"] = 100
        with self.assertRaises(ValueError):
            haul.assemble(data)
        data = example()
        data["items"].pop(0)
        with self.assertRaises(ValueError):
            haul.assemble(data)
        data = example()
        data["return_trip"]["units"] = ["0", "b"]
        with self.assertRaises(ValueError):
            haul.assemble(data)

    def test_price_basis(self):
        d = example()
        d["items"][0]["sold"]["kind"] = "retail"
        with self.assertRaises(ValueError):
            haul.assemble(d)
        d["items"][0].update(kind="detail", detail="Stripe.")
        d["items"][-1].update(kind="retail_question", question="Your call?")
        p = haul.assemble(d)
        self.assertEqual(p["shots"][6]["cues"], {"question": 527})
        self.assertNotIn("SOLD", str(p["shots"][6]["readouts"]))
        self.assertEqual(p["shots"][2]["readouts"][0][1], "Stripe.")

    def test_real_text_onsets(self):
        d = example()
        p = haul.on_delivery_clock(haul.assemble(d))
        for index, frame in [(1, 46), (5, 35), (6, 49)]:
            s = p["shots"][index]
            layers = haul.plate(s, d, p)

            def image(i):
                bg = Image.new("RGB", (haul.W, haul.H))
                return haul.composite(s, bg, layers, i).crop((65, 1070, 1010, 1520)).tobytes()

            self.assertEqual(image(frame - 2), image(frame - 1))
            self.assertNotEqual(image(frame - 1), image(frame))

    def test_encode_and_binding(self):
        data = example(2, False)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i, s in enumerate(haul.assemble(data)["shots"]):
                if "src" in s:
                    src = root / s["src"]
                    Image.new("RGB", (162, 288), (i * 35, 90, 30)).save(src)
                    data["approved_media"][s["src"]] = dict(
                        role=s["id"], private=False, sha256=hashlib.sha256(src.read_bytes()).hexdigest()
                    )
            output = root / "short.mp4"
            # Exercise all six actual layouts with short fixture durations for CI.
            recipe = haul.edits.catalog()
            for step in recipe["the_hunt"]["goodwill_haul_v1"]["steps"]:
                step["frames"] = 3
                step["cues"] = {k: 1 for k in step.get("cues", {})}
            with patch.object(haul.edits, "catalog", return_value=recipe):
                plan = haul.render(data, root, output)
            self.assertEqual(plan["frames"], 23)      # 18 reference frames, 0.75 s
            streams = json.loads(
                subprocess.check_output(
                    ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(output)]
                )
            )["streams"]
            self.assertEqual([s["codec_type"] for s in streams], ["video"])
            self.assertEqual(streams[0]["nb_frames"], "23")
            record = data["approved_media"]["arrival.jpg"]
            for field, value in [("role", "other"), ("private", True), ("sha256", "changed")]:
                with patch.dict(record, {field: value}), self.assertRaises(ValueError):
                    haul.checked_media(data, plan, root)
