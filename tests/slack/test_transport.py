"""Run with uv run --no-project --with mcp==1.30.0 python tests/slack/test_transport.py."""
from io import BytesIO
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts" / "slack"))
import rotation
import transport

GRANT = {"client_id": "client", "refresh_token": "once"}


class TransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_authorization(self):
        with patch("rotation.access_token", return_value="cached"):
            flow = transport.SlackAuth().async_auth_flow(httpx.Request("POST", transport.URL))
            self.assertEqual((await anext(flow)).headers["Authorization"], "Bearer cached")

    async def test_error_does_not_leak_credentials(self):
        with patch("rotation.access_token", side_effect=RuntimeError("secret")):
            flow = transport.SlackAuth().async_auth_flow(httpx.Request("POST", transport.URL))
            with self.assertRaises(RuntimeError) as error:
                await anext(flow)
        self.assertNotIn("secret", str(error.exception))

    async def test_unexpected_endpoint(self):
        with patch("rotation.access_token") as helper:
            flow = transport.SlackAuth().async_auth_flow(httpx.Request("GET", transport.URL + "/other"))
            with self.assertRaises(ValueError):
                await anext(flow)
            helper.assert_not_called()


class SlackResponseTests(unittest.TestCase):
    def setUp(self):
        self.post = self.enterContext(patch("rotation.request.build_opener")).return_value.open
        self.reply = dict(ok=True, user_id="U1", team={"id": "T1"}, access_token="fresh",
                          refresh_token="next", expires_in=43200)

    def test_refresh_request(self):
        self.post.return_value = BytesIO(json.dumps(self.reply).encode())
        with patch("rotation.time.time", return_value=1000):
            result = rotation.refresh(GRANT)
        self.assertEqual(result, dict(access_token="fresh", refresh_token="next", expires_at=44200,
                                      user_id="U1", team_id="T1"))
        url, body = self.post.call_args.args
        self.assertEqual(url, rotation.TOKEN_URL)
        self.assertEqual(parse_qs(body.decode()), dict(client_id=["client"],
                         grant_type=["refresh_token"], refresh_token=["once"]))

    def test_pinned_identity_survives_missing_response_fields(self):
        self.reply.pop("user_id")
        self.reply.pop("team")
        self.post.return_value = BytesIO(json.dumps(self.reply).encode())
        grant = dict(GRANT, user_id="U1", team_id="T1")
        result = rotation.refresh(grant)
        self.assertEqual((result["user_id"], result["team_id"]), ("U1", "T1"))

    def test_bad_response(self):
        for change in (dict(ok=False), dict(user_id="U2"), dict(team={"id": "T2"}),
                       dict(refresh_token="")):
            self.post.return_value = BytesIO(json.dumps(dict(self.reply, **change)).encode())
            with self.assertRaises(RuntimeError):
                rotation.refresh(dict(GRANT, user_id="U1", team_id="T1"))


if __name__ == "__main__":
    unittest.main()
