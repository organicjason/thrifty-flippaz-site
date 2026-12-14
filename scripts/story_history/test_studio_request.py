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

    # Codex regressions on 7380aa5 (#270)
    def workspace_ids(self, text):
        import sys, tempfile
        from pathlib import Path
        from unittest import mock
        sys.path.insert(0, str(ROOT / "scripts/studio"))
        import workspace
        with tempfile.TemporaryDirectory() as d:
            req = Path(d, "studio-request.txt")
            req.write_text(text)
            with mock.patch.object(workspace, "REQUEST", req):
                return workspace.request_ids()

    def test_workspace_reads_exactly_the_selected_ids(self):
        h = self.history()
        text, _ = request(h, self.hunt(h))
        self.assertEqual(self.workspace_ids(text), [V1, S1, V2])

    def test_newline_in_header_field_cannot_inject_an_id(self):
        self.event["id"] = "goodwill/hunt\n" + P1 + "\nx"
        h = self.history()
        o = next(o for o in h["outputs"] if o["subject"] == self.event["id"])
        self.assertEqual(request(h, o), (None, "unsafe field"))

    def test_unindexed_video_is_not_cleared(self):
        self.scan["indexes"] = [r for r in self.scan["indexes"] if r["id"] != V2]
        h = self.history()
        self.assertEqual(request(h, self.hunt(h)), (None, "needs two distinct videos"))

    def test_alias_of_rendered_clip_stays_covered(self):
        alias = "5" * 25 + "alias"
        self.scan["media"][alias] = "IMG_1 copy.MOV"
        self.scan["indexes"].append(dict(id=alias, sha256="h" + V1, captured=1797196121, routing={"series": "The_Hunt", "private": False}))
        src = {"a": dict(id=V1, sha256="h" + V1), "b": dict(id=V2, sha256="h" + V2)}
        self.scan["plans"]["plan1"] = dict(studio=dict(sources=src), shots=[dict(src="a", at=0, dur=2.5),
                                                                           dict(src="b", at=0, dur=2.5)])
        self.event["media"] = [dict(id=alias, role="context"), dict(id=V2, role="context")]
        h = self.history()
        self.assertEqual(request(h, self.hunt(h)), (None, "already rendered in plan1"))

    def test_private_only_event_stays_out_of_recap_notes(self):
        day2 = dict(id="home/private", story="home", date="2026-12-14", evidence="note",
                    summary="Private errand that must not appear.", media=[dict(id=P1, role="context")])
        self.event.pop("route")
        h = json.loads(json.dumps(build(self.scan, [self.event, day2], DAY, BIBLE, posted={}), default=list))
        recap = next(o for o in h["outputs"] if o["subject"].startswith("week/"))
        text, reason = request(h, recap)
        self.assertIsNone(reason)
        self.assertNotIn("Private errand", text)
        self.assertIn("Fresh rack at Goodwill", text)

    # Codex regressions on 9544bdf (#270): clearance is explicit, through history.build
    def labelled(self, drop_index=(), labels=None):
        self.scan["indexes"] = [r for r in self.scan["indexes"] if r["id"] not in drop_index]
        self.scan["labels"] = labels or {}
        return self.history()

    def public(self, key, kind="video", subject="rack"):
        """A fully reviewed public label (passes video_labels.audit_row)."""
        use = {"rack": "browsing", "tag": "identification"}[subject]
        return {"h" + key: dict(ids=[key], private=False, subject=subject, kind=kind,
                                description="Reviewed test source.", use=use)}

    def test_label_clears_an_unindexed_photo_in_order(self):
        h = self.labelled(drop_index=(S1,), labels=self.public(S1, kind="photo", subject="tag"))
        text, reason = request(h, self.hunt(h))
        self.assertIsNone(reason)
        self.assertEqual(self.workspace_ids(text), [V1, S1, V2])

    def test_reviewed_video_labels_clear_unindexed_videos(self):
        labels = {**self.public(V2), **self.public(S1, kind="photo", subject="tag")}
        h = self.labelled(drop_index=(S1, V2), labels=labels)
        self.assertEqual(self.workspace_ids(request(h, self.hunt(h))[0]), [V1, S1, V2])

    def test_missing_privacy_alone_never_clears(self):
        for r in self.scan["indexes"]:
            if r["id"] == V2:
                r["routing"].pop("private")
        h = self.labelled()
        self.assertEqual(request(h, self.hunt(h)), (None, "needs two distinct videos"))

    def test_private_or_screen_label_stays_held(self):
        for bad in (dict(private=True, subject="rack"), dict(private=False, subject="screen")):
            h = self.labelled(labels={"h" + V2: dict(ids=[V2], kind="video", **bad)})
            self.assertEqual(request(h, self.hunt(h)), (None, "needs two distinct videos"), bad)

    def test_conflicting_label_digest_stays_held(self):
        h = self.labelled(labels={"other-digest": dict(ids=[V2], private=False, subject="rack", kind="video")})
        self.assertEqual(request(h, self.hunt(h)), (None, "needs two distinct videos"))

    # Codex regressions on a083edc (#270)
    def test_private_index_is_sticky_in_either_order(self):
        def private_then_public(order):
            rows = [dict(id=V2, sha256="h" + V2, captured=1797196121, routing={"series": "The_Hunt", "private": p})
                    for p in order]
            self.scan["indexes"] = [r for r in self.scan["indexes"] if r["id"] != V2] + rows
            h = self.history()
            return request(h, self.hunt(h))
        for order in ((True, False), (False, True)):
            self.setUp()
            self.assertEqual(private_then_public(order), (None, "needs two distinct videos"), order)

    def test_incomplete_label_never_clears(self):
        label = {"h" + V2: dict(ids=[V2], kind="video", private=False)}       # no subject, use or description
        h = self.labelled(drop_index=(V2,), labels=label)
        self.assertEqual(request(h, self.hunt(h)), (None, "needs two distinct videos"))


if __name__ == "__main__":
    unittest.main()
