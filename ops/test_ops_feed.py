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


from unittest.mock import patch
from datetime import datetime, timedelta, timezone
import ops_monitor as mon

class MonitorTests(unittest.TestCase):
    now = datetime(2026,12,20,0,33,tzinfo=timezone.utc)
    def run_row(self, hours=0.25, outcome='success', event='schedule', title='', status='completed'):
        when=(self.now-timedelta(hours=hours)).isoformat()
        return dict(id=123,head_branch='main',event=event,display_title=title,status=status,conclusion=outcome,created_at=when,updated_at=when)
    def test_pass_failed_missing_disabled_and_manual(self):
        self.assertEqual(mon.inspect('ebay-seller.yml','active',[self.run_row()],self.now)['status'],'COMPLETED')
        failed=mon.inspect('ebay-seller.yml','active',[self.run_row(outcome='failure')],self.now)
        self.assertIn('FAILED_IN_24H',failed['alerts'])
        self.assertEqual(failed['lastFailedRun'],123)
        self.assertIn('MISSED_CLOCK',mon.inspect('ebay-seller.yml','active',[self.run_row(31)],self.now)['alerts'])
        self.assertEqual(mon.inspect('ebay-seller.yml','disabled_manually',[],self.now)['alerts'],[])
        self.assertEqual(mon.inspect('studio.yml','active',[],self.now)['status'],'NOT_RUN')
    def test_intake_manual_does_not_mask_missed_clock(self):
        row=self.run_row(event='workflow_dispatch',title='Inventory intake - manual')
        self.assertIn('MISSED_CLOCK',mon.inspect('intake.yml','active',[row],self.now)['alerts'])
        row['display_title']='Inventory intake - 2026-12-20T00:03:00.000Z'
        self.assertEqual(mon.inspect('intake.yml','active',[row],self.now)['alerts'],[])
    def test_stuck_and_older_failure(self):
        self.assertIn('STUCK_RUN',mon.inspect('video-pipeline.yml','active',[self.run_row(2,status='in_progress')],self.now)['alerts'])
        self.assertIn('LATEST_RUN_FAILED',mon.inspect('guide-improve.yml','active',[self.run_row(29,outcome='failure')],self.now)['alerts'])
    def test_registry_and_single_history_read(self):
        calls=[]
        def get(path):
            calls.append(path)
            if path.startswith('/actions/workflows?'):
                return {'total_count':3,'workflows':[dict(id=1,path='.github/workflows/intake.yml',state='active'),dict(id=2,path='.github/workflows/ebay-seller.yml',state='active'),dict(id=3,path='.github/workflows/ops-snapshot.yml',state='active')]}
            if '2/runs' in path: raise OSError()
            return {'workflow_runs':[self.run_row(event='workflow_dispatch',title='Inventory intake - 2026-12-20T00:03:00.000Z')]}
        rows=mon.collect(get,self.now)
        self.assertEqual(len(calls),3)
        self.assertEqual(len(rows),3)
        self.assertEqual(rows[0]['alerts'],['RUN_HISTORY_UNAVAILABLE'])
        self.assertEqual(rows[1]['status'],'COMPLETED')
        self.assertEqual(rows[2]['status'],'CURRENT_RUN')
    def test_budget_and_fail_closed(self):
        budgets={'openai':{'combined':.65},'deepseek':{'combined':.55}}
        self.assertEqual(mon.report([],budgets,[])['alerts'],['API_BUDGET_AT_80_PERCENT'])
        self.assertEqual(mon.report([],{},[])['state'],'FAILED')
        budgets['openai']['combined']=.1
        self.assertEqual(mon.report([],budgets,[])['state'],'COMPLETED')
    def test_write_readback_exact_destination_and_failed_terminal(self):
        data={'budgets':{'openai':{'combined':0},'deepseek':{'combined':0}},'sourceErrors':[],'attention':[]}
        rows=[{'workflow':'ebay-seller.yml','status':'FAILED','alerts':['FAILED_IN_24H']}]
        with patch.dict(ops.os.environ, {"GITHUB_STEP_SUMMARY": ""}), patch("builtins.print"), patch.object(ops,'snapshot',return_value=data), patch.object(mon,'collect',return_value=rows), patch.object(ops,'kv') as kv, patch.object(ops,'verify_snapshot') as verify, patch.object(ops.Path,'write_text'):
            self.assertEqual(ops.run_snapshot(),1)
            kv.assert_called_once_with('tfops:snapshot',data)
            verify.assert_called_once_with(data)
            self.assertEqual(data['monitor']['state'],'FAILED')
            self.assertEqual(data['attention'],['ebay-seller.yml: FAILED_IN_24H'])


class AnalyticsTests(unittest.TestCase):
    def test_outbound_counts_and_probe_are_separate(self):
        import ops_analytics as analytics
        seen=[]
        def read(sql):
            seen.append(sql)
            return [{"platform":"ebay","clicks24h":"2","clicks7d":"5"}] if "GROUP BY blob4" in sql else [{"events":"1"}]
        counts=analytics.outbound(read)
        self.assertEqual(counts["ebay"],{"clicks24h":2,"clicks7d":5})
        self.assertEqual(counts["depop"],{"clicks24h":0,"clicks7d":0})
        self.assertEqual(analytics.probe("tfqa-abcdef1234567890",read),"VERIFIED")
        self.assertIn("blob2='outbound'",seen[0])
        self.assertIn("blob2='qa_outbound'",seen[1])
        with self.assertRaises(ValueError):
            analytics.probe("tfqa-abcdef1234567890",lambda sql:[{"events":0}])
        with self.assertRaises(ValueError):
            analytics.probe("invalid",read)
        self.assertEqual(len(seen),2)


class FinanceTests(unittest.TestCase):
    def test_recorded_subtotals_exact_and_no_fake_net(self):
        import ops_finance as finance
        header="date,slug,where,price,payment,paid\n"
        result=finance.audit(header+"2026-12-04,sku-1,Marketplace,60,venmo,7.99\n"
            "2026-12-05,,Marketplace,30,cash,\n"
            "2026-12-05,sku-2,eBay,,cash,\n")
        month=result["months"]["2026-12"]
        self.assertEqual(month["recordedPriceCents"],9000)
        self.assertEqual(month["recordedCostCents"],799)
        self.assertEqual(month["pricedRecords"],2)
        self.assertEqual(result["missing"]["sku"],1)
        self.assertEqual(result["missing"]["price"],1)
        self.assertEqual(result["missing"]["acquisitionCost"],2)
        self.assertEqual(result["state"],"FAILED")
        self.assertIsNone(result["netProfitCents"])
    def test_duplicate_or_invalid_data_never_guess(self):
        import ops_finance as finance
        header="date,slug,where,price,payment,paid\n"
        result=finance.audit(header+"2026-12-04,a,eBay,10,cash,0\n"
            "2026-12-04,a,eBay,10,cash,0\n"
            "2026-12-05,b,eBay,1.001,cash,unknown\n")
        self.assertEqual(result["duplicateRows"],1)
        self.assertEqual(result["months"]["2026-12"]["recordedPriceCents"],1000)
        self.assertEqual(result["missing"]["price"],1)
        self.assertEqual(result["months"]["2026-12"]["costedRecords"],1)
        with self.assertRaises(ValueError): finance.audit("date,price\n2026-12-01,10")
        with self.assertRaises(ValueError): finance.audit(header+"2026-12-04,a,eBay,10")
    def test_terminal_summary_does_not_publish_financial_values(self):
        import tempfile
        from unittest.mock import patch
        f={"state":"FAILED","netUnavailableReason":"ACTUAL_FEES_SHIPPING_AND_CONSIGNMENT_NOT_STRUCTURED","months":{"2026-12":{"recordedPriceCents":432100}}}
        data={"finance":f,"budgets":{"openai":{"combined":0},"deepseek":{"combined":0}},"sourceErrors":["Finance reconciliation incomplete"],"attention":[]}
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"summary"
            with patch.dict(ops.os.environ,{"GITHUB_STEP_SUMMARY":str(path)}),patch("builtins.print"),patch.object(ops,'snapshot',return_value=data),patch.object(mon,'collect',return_value=[]),patch.object(ops,'kv') as kv,patch.object(ops,'verify_snapshot'),patch.object(ops.Path,'write_text'):
                self.assertEqual(ops.run_snapshot(),1)
                kv.assert_called_once_with('tfops:snapshot',data)
            summary=path.read_text()
            self.assertIn("Finance: FAILED",summary)
            self.assertNotIn("432100",summary)
