"""#270 acceptance tests: story history -> Studio request (dry run)."""
import json
import re
import unittest
from datetime import date

from history import ROOT, build, read
from studio_request import plan, request

BIBLE = read(ROOT / "config/story_bible.json")
DAY = date(2026, 12, 14)
V1, V2, S1, P1 = "1" * 25 + "rackA", "2" * 25 + "rackB", "3" * 25 + "still", "4" * 25 + "privat"
ROUTE = {"series": "The_Hunt", "content": None, "fmt": "Reel", "payoff": "watch"}


def studio_ids(text):
    """The same parser scripts/studio/workspace.py uses."""
    return list(dict.fromkeys(re.findall(r'^[A-Za-z0-9_-]{20,}$', text, re.M)))


class StudioBridge(unittest.TestCase):
    def setUp(self):
        self.scan = dict(media={V1: "IMG_1.MOV", V2: "IMG_2.MOV", S1: "IMG_3.jpg", P1: "IMG_4.MOV"},
                         indexes=[], graphs={}, plans={})
        for k in (V1, V2, S1, P1):
            self.scan["indexes"].append(dict(id=k, sha256="h" + k, captured=1797196121,
                                              routing={"series": "The_Hunt", "private": k == P1}))
        self.event = dict(id="goodwill/hunt", story="goodwill", date="2026-12-13", evidence="clips",
                          summary="Fresh rack at Goodwill; two Young LA sweats.",
                          units={"sweats": {"name": "Young LA sweats", "paid_cents": 700}},
                          media=[dict(id=V1, role="context"), dict(id=S1, role="context"),
                                 dict(id=V2, role="context"), dict(id=P1, role="context")],
                          route=ROUTE)

    def history(self):
        return json.loads(json.dumps(build(self.scan, [self.event], DAY, BIBLE, posted={}), default=list))

    def hunt(self, h):
        return next(o for o in h["outputs"] if o["subject"] == "goodwill/hunt")

    def test_request_from_recorded_facts_only(self):
        h = self.history()
        text, reason = request(h, self.hunt(h))
        self.assertIsNone(reason)
        self.assertIn("motion: b\n", text)
        notes = re.search(r"^notes: (.*)$", text, re.M)[1]
        self.assertEqual(notes, "2026-12-13. Fresh rack at Goodwill; two Young LA sweats. Young LA sweats: paid $7.")
        self.assertEqual(studio_ids(text), [V1, S1, V2])        # order kept, private clip never listed

    def test_deterministic(self):
        self.assertEqual(plan(self.history()), plan(self.history()))

    def test_single_video_held(self):
        self.event["media"] = [dict(id=V1, role="context"), dict(id=S1, role="context")]
        h = self.history()
        self.assertEqual(request(h, self.hunt(h)), (None, "needs two distinct videos"))

    def test_same_clip_twice_is_one_video(self):
        self.scan["indexes"][1]["sha256"] = "h" + V1
        h = self.history()
        self.assertEqual(request(h, self.hunt(h))[1], "needs two distinct videos")

    def test_already_rendered_skipped(self):
        src = {"a": dict(id=V1, sha256="h" + V1), "b": dict(id=V2, sha256="h" + V2)}
        self.scan["plans"]["plan1"] = dict(studio=dict(sources=src), shots=[dict(src="a", at=0, dur=2.5),
                                                                           dict(src="b", at=0, dur=2.5)])
        h = self.history()
        self.assertEqual(request(h, self.hunt(h)), (None, "already rendered in plan1"))

    def test_held_output_never_requests(self):
        h = self.history()
        o = dict(self.hunt(h), stage="hold", reason="missing visuals")
        self.assertEqual(request(h, o), (None, "missing visuals"))

    def test_plan_lists_held_reasons(self):
        out = plan(self.history())
        self.assertEqual([r["subject"] for r in out["ready"]], ["goodwill/hunt"])


if __name__ == "__main__":
    unittest.main()
