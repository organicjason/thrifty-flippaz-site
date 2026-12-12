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
