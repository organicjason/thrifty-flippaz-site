import unittest
from continuity import BIBLE, BOOK, BEATS, ROOT, THREADS, brief, reference, voice_cases, blind_voice_cases, score_voice


def req(kind="weekly_recap", **kwargs):
    return dict(story="example", stage="review", sources=["photo"], kind=kind, **kwargs)


def sent(beat, **extra):
    return dict(beat=beat, creative_id=beat, media_id="ig", **extra)


class TestContinuity(unittest.TestCase):
    def test_reference(self):
        self.assertEqual((ROOT/"docs/RUNNING_JOKES.md").read_text(),reference())
        self.assertEqual(len(THREADS),len(BOOK["threads"]))
        self.assertEqual(len(BEATS),sum(len(t["beats"]) for t in THREADS.values()))
        self.assertEqual(set(BOOK["surfaces"]),set(BIBLE["content_types"]))
        for v in BOOK["surfaces"].values():
            self.assertTrue(set(v["threads"])<=THREADS.keys())

    def test_all_series_and_channels(self):
        for series in BIBLE["series"]:
            out=brief(req(None,series=series),[])
            self.assertFalse(out["publish"])
            self.assertEqual(set(out["formats"]),{"video","poster"})
        for kind in BOOK["post_kinds"]:
            out=brief(req(kind),[])
            self.assertIsNone(out["callback"])

    def test_every_beat_is_reachable_and_needs_its_trigger(self):
        for key,b in BEATS.items():
            name=key.split('/')[0]
            evidence={k:"checked event" for k in b["requires"]}
            request=req(None,content_type=next(k for k,s in BOOK["surfaces"].items()
                if name in s["threads"]), evidence=evidence)
            prior=[]
            if name=="first_dibs":
                if b["id"]=="preview":
                    continue
                request["unit"]="a"
                prior=[sent("first_dibs/preview",post_id="first-look-a")]
            with self.subTest(beat=key):
                self.assertEqual(brief(request,prior)["callback"]["beat"],key)
                for field in b["requires"]:
                    incomplete=dict(request,evidence={k:v for k,v in evidence.items() if k!=field})
                    self.assertNotEqual((brief(incomplete,prior)["callback"] or {}).get("beat"),key)

    def test_new_viewer_and_real_change(self):
        facts=dict(trunk_haul="footage",trunk_history="original",unit_rented="owner")
        out=brief(req(evidence=facts),[sent("warehouse/count")])
        self.assertEqual(out["callback"]["beat"],"warehouse/expansion")
        self.assertIn("trunk",out["callback"]["bridge"])
        self.assertNotIn("stock_moved",out["callback"]["evidence"])
        later=brief(req(evidence=dict(facts,stock_moved="after")),[sent("warehouse/expansion")])
        self.assertEqual(later["callback"]["beat"],"warehouse/commute")

    def test_receipts_are_shared_and_drafts_do_not_count(self):
        request=req(evidence={"trunk_haul":"source"})
        draft={"beat":"warehouse/count","creative_id":"one"}
        self.assertEqual(brief(request,[draft])["callback"]["beat"],"warehouse/count")
        actual=[dict(draft,fb_id="fb"),dict(draft,media_id="ig")]
        self.assertIsNone(brief(request,actual)["callback"])
        self.assertIsNone(brief(request,[sent("warehouse/commute")])["callback"])

    def test_first_dibs_is_per_item_and_cannot_launder_unknown_stock(self):
        preview=dict(id="first-look-a",subject="a",stage="review",purpose="first_look",
                     asking_cents=1000,sources=["photo"])
        request=req("first_look",unit="a",preview=preview)
        self.assertEqual(brief(request,[])["callback"]["beat"],"first_dibs/preview")
        self.assertEqual(brief(dict(request,unit="b"),[])["status"],"hold")
        self.assertEqual(brief(dict(request,preview=dict(preview,stage="hold")),[])["status"],"hold")
        prior=[sent("first_dibs/preview",post_id="first-look-a")]
        self.assertEqual(brief(request,prior)["status"],"hold")
        other = dict(request,unit="b",preview=dict(preview,id="first-look-b",subject="b"))
        self.assertIsNone(brief(other,prior)["callback"]["sample_only"])
        sold=req("sold",unit="a",evidence={"sold_from_preview":"order","before_listing":"timeline"})
        self.assertEqual(brief(sold,prior)["callback"]["beat"],"first_dibs/shortcut")
        self.assertIsNone(brief(dict(sold,unit="b"),prior)["callback"])
        self.assertIsNone(brief(req("item",evidence={"first_look_ready":"old"}),[])["callback"])

    def test_owner_recurring_series_uses_own_evidence_and_distinct_episode(self):
        req1=req(None,series="Lowered_Expectations",evidence={
            k:"verified-source" for k in BEATS["lowered_expectations/sale"]["requires"]})
        self.assertEqual(brief(req1,[])["callback"]["beat"],"lowered_expectations/sale")
        receipt=sent("lowered_expectations/sale",story="example")
        self.assertIsNone(brief(req1,[receipt])["callback"])
        self.assertEqual(brief(dict(req1,story="next-real-episode"),[receipt])["callback"]["beat"],
                         "lowered_expectations/sale")
        self.assertIsNone(brief(req1,[sent("lowered_expectations/sale")])["callback"])
        incomplete=dict(req1,evidence={k:v for k,v in req1["evidence"].items() if k!="completed_sale_record"})
        self.assertIsNone(brief(incomplete,[])["callback"])
        self.assertFalse(brief(req1,[])["publish"])
        for s in ("Still_On_The_Hunt","Unreasonable_Ambition","Lowered_Expectations","Marketing_Genius",
                  "Finance_Department","Forgot_I_Bought_That","Procrastination_Dividend","Twenty_Dollar_Come_Up"):
            self.assertTrue(BIBLE["series"][s]["repeatable"])
            self.assertTrue(set(BIBLE["series"][s]["editorial_threads"])<=THREADS.keys())

    def test_hold_and_disagreement(self):
        self.assertEqual(brief(dict(req(),stage="hold"),[])["status"],"hold")
        with self.assertRaises(ValueError):
            brief(req("sold",series="The_Hunt"),[])

    def test_move_to_another_joke(self):
        facts={"trunk_history":"photo","unit_rented":"owner","tracking_started":"log"}
        out=brief(req(evidence=facts),[sent("warehouse/count")])
        self.assertEqual(out["callback"]["beat"],"progress/baseline")


    def test_voice_rules_reach_every_editorial_surface_and_studio_prompt(self):
        import sys
        from pathlib import Path
        sys.path.insert(0,str(ROOT/"scripts/studio"))
        import creative_brief as cb
        expected={"Perspective","Purchasing","Expertise","Ambition","Hunt","Local sale",
                  "Language","Delivery","Format","Approval","Foreshadow","Journey","Chain"}
        rules={r.split("]",1)[0][1:]:r for r in BOOK["rules"] if r.startswith("[")}
        self.assertEqual(set(rules),expected)
        for series in BIBLE["series"]:
            preview=brief(req(None,series=series),[])
            self.assertEqual(preview["rules"],BOOK["rules"])
            self.assertEqual(preview["voice"],BOOK["voice"])
            prompt=cb.as_prompt(cb.brief_for(series))
            for rule in rules.values():
                self.assertIn(rule,prompt,series)
        for kind in BOOK["post_kinds"]:
            self.assertEqual(brief(req(kind),[])["rules"],BOOK["rules"])
        for rule in rules.values():
            self.assertIn(rule,cb.as_prompt(cb.full()))
        # Held-out labels and case IDs are never part of the creative brief.
        for case in voice_cases():
            self.assertNotIn(case["id"],cb.as_prompt(cb.full()))

    def test_owner_corrections_change_reachable_callback(self):
        ordinary={"work_paid":"checked pay","no_buy":"checked trip","goodwill_visit":"checked location"}
        request=req(None,series="Empty_Handed",evidence=ordinary)
        result=brief(request,[])
        self.assertEqual(result["status"],"hold")
        self.assertIsNone(result["callback"])
        self.assertIsNone(brief(req(None,content_type="the_hunt",evidence=ordinary),[])["callback"])
        endorsed=dict(request,evidence=dict(ordinary,owner_requested_empty_handed_story="owner note"))
        self.assertEqual(brief(endorsed,[])["callback"]["beat"],"runway/pass")
        self.assertFalse(brief(endorsed,[])["publish"])
        self.assertIn("Making content is work",THREADS["first_dibs"]["premise"])
        self.assertIn("not a social meeting",BEATS["office/branch"]["trigger"])
        self.assertIn("music bed flowing",THREADS["lowered_expectations"]["visual"])

    def test_blind_voice_benchmark_and_strict_scoring(self):
        truth=voice_cases()
        blind=blind_voice_cases()
        self.assertEqual({r["id"] for r in blind},{r["id"] for r in truth})
        self.assertTrue(all(set(r)=={"id","case"} for r in blind))
        self.assertEqual(len(truth),16)
        # These are mocked judge receipts to validate scoring, not paid model results.
        verdicts=[dict(id=c["id"],verdict=c["expected"],reason="mock test result") for c in truth]
        good=score_voice(verdicts)
        self.assertEqual(good["status"],"COMPLETED")
        self.assertEqual(good["correct"],len(truth))
        bad=[dict(v,verdict="accept") for v in verdicts]
        self.assertEqual(score_voice(bad)["status"],"FAILED")
        self.assertEqual(score_voice(bad)["false_accepts"],8)
        self.assertEqual(score_voice([dict(v,verdict="reject") for v in verdicts])["status"],"FAILED")
        for problem in (verdicts[:-1],verdicts+[verdicts[0]], [dict(verdicts[0],reason=""),*verdicts[1:]]):
            with self.assertRaises(ValueError):
                score_voice(problem)


if __name__=="__main__":
    unittest.main()
