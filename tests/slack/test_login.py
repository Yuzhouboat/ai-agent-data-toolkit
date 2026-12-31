"""Exercise the local OAuth callback without sending credentials to Slack."""
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
from http.client import HTTPConnection
from io import BytesIO
import json
import os
import time
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "setup"))
import slack_login as login


class LoginTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"HOME": str(home), "SLACK_MCP_PROFILE": "default"}))
        self.output = login.TokenStore("slack").path
        self.enterContext(patch.object(login, "ADDRESS", ("127.0.0.1", 0)))
        self.enterContext(patch("getpass.getpass", return_value="secret"))
        self.enterContext(patch("builtins.print"))
        self.browser = self.enterContext(patch("webbrowser.open"))
        self.post = self.enterContext(patch("slack_login.request.build_opener")).return_value.open

    def test_loopback_and_exchange(self):
        self.post.return_value = BytesIO(json.dumps({
            "ok": True, "access_token": "access", "refresh_token": "refresh", "expires_in": 43200,
        }).encode())
        with ThreadPoolExecutor(1) as pool:
            def launch(url):
                self.callback_result = pool.submit(self.callback, url)
                return True
            self.browser.side_effect = launch
            login.login("123.456")
            params = self.callback_result.result(timeout=5)

        url, body = self.post.call_args.args
        self.assertEqual(url, login.TOKEN_URL)
        form = parse_qs(body.decode())
        self.assertEqual(form["client_secret"], ["secret"])
        self.assertEqual(form["code"], ["auth-code"])
        self.assertEqual(form["redirect_uri"], params["redirect_uri"])
        digest = hashlib.sha256(form["code_verifier"][0].encode()).digest()
        self.assertEqual(params["code_challenge"], [base64.urlsafe_b64encode(digest).decode().rstrip("=")])
        record = json.loads(self.output.read_text())
        self.assertGreater(record.pop("expires_at"), time.time())
        self.assertEqual(record, dict(provider="slack", client_id="123.456",
                                      access_token="access", refresh_token="refresh"))
        self.assertEqual(stat.S_IMODE(self.output.stat().st_mode), 0o600)

    def callback(self, url):
        endpoint = urlsplit(url)
        params = parse_qs(endpoint.query)
        redirect = urlsplit(params["redirect_uri"][0])
        statuses = []
        for state in ("wrong", params["state"][0]):
            conn = HTTPConnection(redirect.hostname, redirect.port, timeout=5)
            try:
                conn.request("GET", redirect.path + "?" + urlencode(dict(state=state, code="auth-code")))
                response = conn.getresponse()
                statuses.append(response.status)
                response.read()
            finally:
                conn.close()
        self.assertEqual(statuses, [400, 200])
        self.assertEqual(endpoint.scheme + "://" + endpoint.netloc + endpoint.path, login.AUTHORIZE)
        self.assertEqual(redirect.hostname, "127.0.0.1")
        self.assertEqual(params["scope"], [",".join(login.SCOPES)])
        self.assertEqual(params["code_challenge_method"], ["S256"])
        self.assertNotIn("client_secret", params)
        return params

    def test_denied_callback(self):
        def deny(url):
            params = parse_qs(urlsplit(url).query)
            redirect = urlsplit(params["redirect_uri"][0])
            conn = HTTPConnection(redirect.hostname, redirect.port, timeout=5)
            try:
                query = urlencode(dict(state=params["state"][0], error="access_denied"))
                conn.request("GET", "/callback?" + query)
                response = conn.getresponse()
                response.read()
                return response.status
            finally:
                conn.close()

        with ThreadPoolExecutor(1) as pool:
            def launch(url):
                self.callback_result = pool.submit(deny, url)
                return True
            self.browser.side_effect = launch
            with self.assertRaises(SystemExit):
                login.login("123.456")
            self.assertEqual(self.callback_result.result(timeout=5), 400)
        self.post.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_no_refresh_token(self):
        self.post.return_value = BytesIO(b'{"ok":true,"access_token":"access"}')
        with patch.object(login, "authorize", return_value=("code", "redirect")), self.assertRaises(SystemExit):
            login.login("123.456")
        self.assertFalse(self.output.exists())

    def test_public_client_omits_secret(self):
        self.post.return_value = BytesIO(b'{"ok":true,"refresh_token":"refresh","access_token":"access","expires_in":43200}')
        self.assertEqual(login.exchange("123.456", "", "code", "redirect", "verifier")["refresh_token"], "refresh")
        self.assertNotIn(b"client_secret", self.post.call_args.args[1])

    def test_refuse_existing_or_symlink(self):
        self.output.parent.mkdir(mode=0o700, parents=True)
        self.output.write_text("keep")
        with self.assertRaises(FileExistsError):
            login.login("123.456")
        self.assertEqual(self.output.read_text(), "keep")
        self.output.unlink()
        self.output.symlink_to(self.output.parent / "absent")
        with self.assertRaises(FileExistsError):
            login.login("123.456", replace=True)
        self.browser.assert_not_called()


if __name__ == "__main__":
    unittest.main()
