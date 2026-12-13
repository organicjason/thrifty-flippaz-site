import unittest
from types import SimpleNamespace
from unittest.mock import patch, Mock
import connect_guide_research as setup


class Connection(unittest.TestCase):
    client = {"installed":{"client_id":"id", "client_secret":"secret","token_uri":"invalid"}}

    def test_requires_verified_offline_grant(self):
        for token, ok in [(None, True), ("fake",False)]:
            with self.assertRaises(ValueError):
                setup.credentials_for(self.client,lambda c: SimpleNamespace(refresh_token=token),lambda g:ok)

    def test_pin_endpoints(self):
        login = Mock(return_value=SimpleNamespace(refresh_token="test"))
        values = setup.credentials_for(self.client,login,lambda g:True)
        self.assertEqual(values["GSC_REFRESH_TOKEN"],"test")
        self.assertEqual(login.call_args.args[0]["installed"]["token_uri"],"https://oauth2.googleapis.com/token")

    def test_stdin_only(self):
        with patch.object(setup.subprocess,"run",return_value=SimpleNamespace(stdout=b"")) as run:
            setup.save({"SERPER_API_KEY":"fake-key"})
            self.assertNotIn("fake-key"," ".join(run.call_args.args[0]))
            self.assertEqual(run.call_args.kwargs["input"],b"fake-key")
            with self.assertRaises(ValueError):
                setup.save({"GUIDE_AUTOMATION_ENABLED":"true"})

    def test_no_write_or_paid_dispatch_when_credentials_skipped(self):
        with patch.object(setup.sys.stdin,"isatty",return_value=True), patch.dict(setup.os.environ,CI=""), \
             patch.object(setup,"gh") as gh,patch("builtins.input",return_value=""),patch.object(setup,"getpass",return_value=""):
            setup.main()
        self.assertEqual(gh.call_count,2)
        self.assertEqual(gh.call_args.args[:3],("workflow","run","guide-improve.yml"))
        self.assertTrue(gh.call_args.args[-1].startswith("readiness_slot=20"))


if __name__=="__main__":
    unittest.main()
