import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import ops_feed as ops

class OpsTests(unittest.TestCase):
    def test_legacy_and_unknown(self):
        day=ops.DATE.date().isoformat()
        self.assertEqual(ops.budgets(None),{})
        self.assertIsNone(ops.budgets({"openai_daily":{day:500000}})["openai"]["actual"])
    def test_atomic_totals(self):
        day=ops.DATE.date().isoformat()
        state={"openai_daily":{day:5000000},"openai_settled":{day:1000000},"deepseek":{
        "pending":{"day":day,"maximum":2000000},"done":{"day":day,"maximum":2000000,"actual":1000000}}}
        result=ops.budgets(state)
        self.assertAlmostEqual(result["openai"]["held"],.4)
        self.assertAlmostEqual(result["deepseek"]["combined"],.3)
    def test_redacts_research_links(self):
        self.assertIsNone(ops.safe_url("https://person:password@example.org/a"))
        self.assertEqual(ops.safe_url("https://example.org/a?secret=x#token"),"https://example.org/a")

    def test_website_analytics_unknown_and_window_counts(self):
        from unittest.mock import patch
        with patch.dict(ops.os.environ,{"OPS_ANALYTICS_ENABLED":"false"}):
            self.assertEqual(ops.website_analytics(lambda *_: None),{"status":"disabled"})
        with patch.dict(ops.os.environ,{"OPS_ANALYTICS_ENABLED":"true"}):
            self.assertEqual(ops.website_analytics(lambda *_:None)["status"],"unavailable")
            self.assertEqual(ops.website_analytics(lambda *_:[])["status"],"collecting")
            queries=[]
            def run(sql):
                queries.append(sql)
                return [{"action":"page_view","d7":"4","d28":"12"}]
            with patch.object(ops,"analytics_query",side_effect=run):
                result=ops.website_analytics(lambda _,fn:fn())
            self.assertEqual(result["status"],"available")
            self.assertEqual(result["actions"][0]["d7"],4)
            self.assertEqual(len(queries),4)
            self.assertTrue(all("blob8='v2'" in q and "_sample_interval" in q for q in queries))
