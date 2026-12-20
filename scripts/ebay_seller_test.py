"""No network or live credentials needed."""
import io
import json
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch, Mock
from urllib import parse, error

import ebay_seller as seller


class SellerTests(unittest.TestCase):
    def setUp(self):
        self.opener = Mock()
        p = patch.object(seller.request, "build_opener", return_value=self.opener)
        p.start()
        self.addCleanup(p.stop)
        self.stdout = io.StringIO()
        out = redirect_stdout(self.stdout)
        out.__enter__()
        self.addCleanup(out.__exit__, None, None, None)

    def replies(self, *rows):
        self.opener.open.side_effect = [
            io.BytesIO(json.dumps(row).encode()) if isinstance(row, dict) else row for row in rows]

    def test_consent(self):
        url = parse.urlsplit(seller.consent_url("app", "ru", "nonce"))
        self.assertEqual(url.netloc, "auth.ebay.com")
        query = parse.parse_qs(url.query)
        self.assertEqual(query["redirect_uri"], ["ru"])
        self.assertEqual(query["state"], ["nonce"])
        self.assertEqual([s.rsplit("/", 1)[1] for s in query["scope"][0].split()],
                         ["sell.inventory", "sell.account.readonly", "sell.fulfillment.readonly"])

    def test_callback(self):
        for url in ("https://auth.ebay.com/?state=x&code=y",
                    "https://auth.ebay.com/?state=n&code=y&code=z",
                    "https://auth.ebay.com/?state=n&error=access_denied",
                    "https://auth.ebay.com.example.com/?state=n&code=x",
                    "http://auth.ebay.com/?state=n&code=x"):
            with self.subTest(url=url), self.assertRaises(seller.Hold):
                seller.extract_code(url, "n")

    def test_connect_and_dispatch(self):
        self.replies({"access_token":"short", "refresh_token":"sensitive"},
                     {"access_token":"next"}, {"total":0}, {"total":0}, {"total":0})
        with patch.object(seller.sys.stdin, "isatty", return_value=True), \
             patch.dict(os.environ, {"CI":""}), patch.object(seller.webbrowser, "open"), \
             patch.object(seller.secrets, "token_urlsafe", return_value="n"), \
             patch("builtins.input", side_effect=["Ru-name", "YES"]), \
             patch.object(seller.getpass, "getpass", side_effect=["app", "private",
                 "https://auth2.ebay.com/?state=n&code=v%5E1%23a%2Bb%3D"]), \
             patch.object(seller.subprocess, "run") as gh:
            seller.main(["connect"])
        args = parse.parse_qs(self.opener.open.call_args_list[0].args[0].data.decode())
        self.assertEqual(args["code"], ["v^1#a+b="])
        self.assertEqual(args["redirect_uri"], ["Ru-name"])
        self.assertEqual(gh.call_args_list[1].kwargs["input"], b"sensitive")
        self.assertIn("EBAY_REFRESH_TOKEN", gh.call_args_list[1].args[0])
        self.assertIn("ebay-seller.yml", gh.call_args.args[0])
        self.assertNotIn("sensitive", self.stdout.getvalue())

    def test_live_contract(self):
        self.replies({"access_token":"sensitive"}, {"total":10,"inventoryItems":[{"sku":"private"}]},
                     {"total":1,"orders":[{"buyer":"private"}]}, {"total":0})
        seller.check("app", "secret", "refresh")
        reqs = [x.args[0] for x in self.opener.open.call_args_list]
        self.assertEqual([r.get_method() for r in reqs], ["POST","GET","GET","GET"])
        self.assertEqual(reqs[0].full_url,"https://api.ebay.com/identity/v1/oauth2/token")
        self.assertEqual(parse.parse_qs(reqs[0].data.decode())["grant_type"], ["refresh_token"])
        for r in reqs[1:]:
            self.assertTrue(r.full_url.startswith("https://api.ebay.com/sell/"))
            self.assertEqual(r.get_header("Authorization"), "Bearer sensitive")
        self.assertNotRegex(self.stdout.getvalue(), "sensitive|private")

    def test_incomplete_config(self):
        for args in [("", "s", "r"), ("c", "s", "")]:
            with self.assertRaises(seller.Hold):
                seller.check(*args)
        self.opener.open.assert_not_called()

    def test_expired_and_insufficient(self):
        for code in (400,401,403,429,503):
            fail = error.HTTPError("url", code, "private", {},
                io.BytesIO(b'{"error":"invalid_grant","message":"private"}'))
            self.replies(*([] if code == 400 else [{"access_token":"secret"}]), fail)
            with self.assertRaises(seller.Hold) as ctx:
                seller.check("app","secret","r")
            self.assertIn(str(code), str(ctx.exception))
            self.assertNotIn("private", str(ctx.exception))

    def test_bad_responses(self):
        for row in ({}, {"total":-1}, {"total":1}, {"total":True}, {"errors":[{}]}):
            self.replies({"access_token":"a"}, row)
            with self.assertRaises(seller.Hold):
                seller.check("app","s","r")

    def test_no_credential_forwarding(self):
        with self.assertRaises(seller.Hold):
            seller.NoRedirect().redirect_request(None,None,302,None,None,"https://example.com")
        with self.assertRaises(seller.Hold):
            seller.call("orders","auth",{"data":1})
        self.opener.open.assert_not_called()

    def test_price_preview(self):
        plan = seller.price_preview("TEST", "123", "35", "30", "25", "10", "5", "LISTED")
        self.assertTrue(plan["dry_run"])
        self.assertEqual(plan["requests"][0]["offers"][0]["price"]["value"], "30.00")
        for price in ("35.00","-9","NaN","0","1.001",""):
            with self.assertRaises(seller.Hold):
                seller.price_preview("TEST","123","35",price,"25","10","5","LISTED")
        self.opener.open.assert_not_called()


    def test_price_preview_requires_explicit_floor_cost_and_expenses(self):
        for floor, cost, expenses in [(None, "10", "5"), ("25", None, "5"),
                                       ("25", "10", None), ("31", "10", "5"),
                                       ("25", "26", "5"), ("25", "0", "-1")]:
            with self.assertRaises(seller.Hold):
                seller.price_preview("TEST", "123", "35", "30", floor, cost, expenses, "LISTED")
        with self.assertRaises(seller.Hold):
            seller.price_preview("TEST", "123", "35", "36", "25", "10", "5", "LISTED")
        self.opener.open.assert_not_called()

    def test_markdown_clamps_at_floor_and_expenses(self):
        cases = [("100", "50", "20", "10", "90.00"),
                 ("100", "95", "20", "10", "95.00"),
                 ("100", "50", "70", "24", "94.00"),
                 ("10.01", "5", "1", "1", "9.01")]
        for current, floor, cost, expenses, expected in cases:
            plan = seller.markdown_preview("TEST", "123", current, floor, cost, expenses,
                                            "2026-10-01", "never", "2026-12-19", "LISTED")
            self.assertEqual(plan["state"], "COMPLETED")
            self.assertEqual(plan["requests"][0]["offers"][0]["price"]["value"], expected)
        self.opener.open.assert_not_called()

    def test_markdown_requires_verified_dates_and_cooldown(self):
        for listed, prior in [("2026-12-01", "never"), ("2026-10-01", "2026-12-01"),
                               ("2026-10-01", ""), ("2026-10-01", "2026-12-20"),
                               ("2026-10-01", "2026-09-01"), ("2026-02-30", "never")]:
            with self.assertRaises(seller.Hold):
                seller.markdown_preview("TEST", "123", "100", "50", "20", "10",
                                        listed, prior, "2026-12-19", "LISTED")
        with self.assertRaises(seller.Hold):
            seller.markdown_preview("TEST", "123", "50", "50", "30", "20",
                                    "2026-10-01", "never", "2026-12-19", "LISTED")
        self.opener.open.assert_not_called()


    def test_price_preview_requires_confirmed_listed_state(self):
        for state in (None, "RAW", "READY_TO_LIST", "SOLD", "FAILED"):
            with self.assertRaisesRegex(seller.Hold, "NOT_VERIFIED_LISTED"):
                seller.price_preview("TEST", "123", "100", "90", "40", "20", "10", state)
        self.opener.open.assert_not_called()
