"""Exercise the hosted MCP login, renewal and stdio relay without real credentials."""
import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

import anyio
import httpx
from mcp.shared.message import SessionMessage
from mcp.types import JSONRPCMessage

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "setup"))
import hosted_login as login
import hosted_oauth as oauth
from hosted_transport import HostedClient, relay
from token_store import TokenStore

ATLASSIAN = dict(resource="https://mcp.atlassian.com/v2/mcp",
                 authorization_servers=["https://auth.atlassian.com/issuer-id"])
TOKENS = dict(token_type="bearer", access_token="access", refresh_token="once", expires_in=3600)


class PrivateHome:
    def setUp(self):
        self.home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=self.home,
                                     MIRO_MCP_PROFILE="work", ATLASSIAN_MCP_PROFILE="work"))


class LoginTests(PrivateHome, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.browser = self.enterContext(patch("webbrowser.open"))
        self.register = self.enterContext(patch("hosted_login.fetch"))
        self.exchange = self.enterContext(patch("hosted_oauth.fetch", return_value=TOKENS))
        self.output = self.enterContext(patch("builtins.print"))

    @staticmethod
    def callback(url, denied=False):
        params = parse_qs(urlsplit(url).query)
        target = urlsplit(params["redirect_uri"][0])
        statuses = []
        for state in ("wrong", params["state"][0]):
            query = dict(state=state)
            query.update(dict(error="access_denied") if denied else dict(code="temporary"))
            conn = HTTPConnection(target.hostname, target.port, timeout=3)
            try:
                conn.request("GET", target.path + "?" + urlencode(query))
                response = conn.getresponse()
                statuses.append(response.status)
                response.read()
            finally:
                conn.close()
        return statuses

    def sign_in(self, service, denied=False, **kwargs):
        with ThreadPoolExecutor(1) as pool:
            def launch(url):
                self.result = pool.submit(self.callback, url, denied)
                return True
            self.browser.side_effect = launch
            login.login(service, **kwargs)

    def test_browser_login_and_pkce(self):
        for service, registration, authorizer, token_url, method in (
            ("miro", "https://mcp.miro.com/register", "https://mcp.miro.com/authorize",
             "https://mcp.miro.com/token", "client_secret_post"),
            ("atlassian", "https://auth.atlassian.com/issuer-id/dcr/register",
             "https://auth.atlassian.com/authorize", "https://auth.atlassian.com/oauth/token", "none"),
        ):
            with self.subTest(service=service):
                client = dict(client_id="local", client_secret="private-secret")
                self.register.side_effect = [client] if service == "miro" else [ATLASSIAN, client]
                self.sign_in(service)
                self.assertEqual(self.result.result(timeout=3), [400, 200])
                reg, data, content_type = self.register.call_args.args
                self.assertEqual((reg, content_type), (registration, "application/json"))
                metadata = json.loads(data)
                self.assertEqual(metadata["token_endpoint_auth_method"], method)
                self.assertIn("refresh_token", metadata["grant_types"])
                url, = self.browser.call_args.args
                self.assertEqual(url.split("?")[0], authorizer)
                self.assertNotIn("private-secret", url)
                params = parse_qs(urlsplit(url).query)
                self.assertEqual(params["redirect_uri"], metadata["redirect_uris"])
                self.assertEqual(urlsplit(params["redirect_uri"][0]).hostname, "127.0.0.1")
                self.assertEqual(params["resource"], [oauth.RESOURCES[service]])
                self.assertEqual(params["code_challenge_method"], ["S256"])
                self.assertEqual(params["scope"], [login.SCOPES[service]])
                token, data, content_type = self.exchange.call_args.args
                self.assertEqual((token, content_type), (token_url, "application/x-www-form-urlencoded"))
                form = parse_qs(data.decode())
                self.assertEqual(form["grant_type"], ["authorization_code"])
                self.assertEqual(form["code"], ["temporary"])
                self.assertEqual(form["redirect_uri"], params["redirect_uri"])
                self.assertEqual(form["resource"], params["resource"])
                digest = hashlib.sha256(form["code_verifier"][0].encode()).digest()
                self.assertEqual(params["code_challenge"],
                                 [base64.urlsafe_b64encode(digest).decode().rstrip("=")])
                path = TokenStore(service).path
                self.assertEqual(path.name, f"{service}-work.json")
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                record = json.loads(path.read_text())
                fields = {"provider", "client_id", "access_token", "refresh_token", "expires_at"}
                if service == "miro":
                    fields.add("client_secret")
                self.assertEqual(set(record), fields)
                self.assertEqual(record["refresh_token"], "once")
                self.assertGreater(record["expires_at"], time.time())
                self.assertEqual(record["provider"], service)
                self.assertEqual("client_secret" in form, service == "miro")
                self.assertNotIn("private-secret", str(self.output.call_args_list))

    def test_denied_or_incomplete_login_preserves_profile(self):
        store = TokenStore("miro")
        client = dict(client_id="local", client_secret="private")
        store.save(dict(client, refresh_token="original"))
        before = store.path.read_bytes()
        with self.assertRaises(FileExistsError):
            login.login("miro")
        self.register.assert_not_called()
        self.register.return_value = client
        with self.assertRaises(SystemExit):
            self.sign_in("miro", denied=True, replace=True)
        self.assertEqual(self.result.result(timeout=3), [400, 400])
        self.exchange.assert_not_called()
        self.exchange.return_value = dict(TOKENS, refresh_token="")
        with self.assertRaises(ValueError):
            self.sign_in("miro", replace=True)
        self.assertEqual(store.path.read_bytes(), before)

    def test_reject_unexpected_discovery_and_registration(self):
        for change in (dict(resource="https://other.example"),
                       dict(authorization_servers=["https://auth.atlassian.com.example/issuer"]),
                       dict(authorization_servers=["https://auth.atlassian.com/id/other"])):
            self.register.return_value = dict(ATLASSIAN, **change)
            with self.assertRaises(ValueError):
                login.login("atlassian")
        self.register.return_value = dict(client_id="x", client_secret="secret",
                                          redirect_uris=["https://other.example/"])
        with self.assertRaises(ValueError):
            login.login("miro")
        self.browser.assert_not_called()
        self.exchange.assert_not_called()
        self.assertIsNone(oauth.NoRedirect().redirect_request(None))

    def test_bad_refresh_cannot_replace_a_grant(self):
        store = TokenStore("miro")
        store.save(dict(client_id="local", client_secret="private", refresh_token="old"))
        before = store.path.read_bytes()
        for change in (dict(token_type="basic"), dict(access_token="bad\nheader"),
                       dict(expires_in=True), dict(expires_in=0), dict(refresh_token="")):
            with self.subTest(change=change):
                self.exchange.return_value = dict(TOKENS, **change)
                with self.assertRaises(ValueError):
                    store.access_token(oauth.refresh, 60)
                self.assertEqual(store.path.read_bytes(), before)

    def test_renewal_reuses_or_rotates_refresh_token(self):
        for service in oauth.RESOURCES:
            with self.subTest(service=service):
                store = TokenStore(service)
                grant = dict(client_id="local", refresh_token="old")
                if service == "miro":
                    grant["client_secret"] = "private"
                store.save(grant)
                self.exchange.return_value = dict(TOKENS)
                if service == "miro":
                    self.exchange.return_value.pop("refresh_token")
                self.assertEqual(store.access_token(oauth.refresh, 60), "access")
                url, data, _ = self.exchange.call_args.args
                form = parse_qs(data.decode())
                self.assertEqual(url, oauth.TOKEN_URLS[service])
                self.assertEqual(form["resource"], [oauth.RESOURCES[service]])
                self.assertEqual(form["grant_type"], ["refresh_token"])
                self.assertEqual(form["refresh_token"], ["old"])
                self.assertEqual("client_secret" in form, service == "miro")
                record = json.loads(store.path.read_text())
                self.assertEqual(record["refresh_token"], "old" if service == "miro" else "once")
                self.assertEqual(TokenStore(service).access_token(None, 60), "access")


class RelayTests(PrivateHome, unittest.IsolatedAsyncioTestCase):
    async def test_streamed_confirmation_round_trip(self):
        # A service can ask for confirmation while a tool request is outstanding.
        # Pass it through and wait for the client's decision.
        answered = anyio.Event()
        prompt = dict(jsonrpc="2.0", id="approval", method="elicitation/create",
                      params=dict(message="Approve?", requestedSchema={"type": "object"}))
        decision = dict(jsonrpc="2.0", id="approval", result=dict(action="decline"))
        result = dict(jsonrpc="2.0", id=10, result=dict(content=[], isError=True))

        class Events(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield f"data: {json.dumps(prompt)}\n\n".encode()
                await answered.wait()
                yield f"data: {json.dumps(result)}\n\n".encode()

        def respond(request):
            payload = json.loads(request.content)
            if payload["id"] == 10:
                return httpx.Response(200, headers={"content-type": "text/event-stream"},
                                      stream=Events())
            self.assertEqual(payload, decision)
            answered.set()
            return httpx.Response(202)

        async with HostedClient("atlassian", transport=httpx.MockTransport(respond)) as client:
            client.store.save(dict(client_id="client", refresh_token="old", access_token="access",
                                   expires_at=int(time.time()) + 3600))
            send, incoming = anyio.create_memory_object_stream(0)
            outgoing, receive = anyio.create_memory_object_stream(0)
            async with send, incoming, outgoing, receive, anyio.create_task_group() as group:
                group.start_soon(relay, client, incoming, outgoing)
                with anyio.fail_after(5):
                    call = dict(jsonrpc="2.0", id=10, method="tools/call", params={"name": "example"})
                    await send.send(SessionMessage(JSONRPCMessage.model_validate(call)))
                    question = (await receive.receive()).message
                    self.assertEqual(question.model_dump(exclude_none=True), prompt)
                    self.assertFalse(answered.is_set())
                    await send.send(SessionMessage(JSONRPCMessage.model_validate(decision)))
                    reply = (await receive.receive()).message
                    self.assertEqual(reply.model_dump(exclude_none=True), result)
                    await send.aclose()

    async def test_errors_answer_original_id_and_keep_relay_alive(self):
        seen = []

        def respond(request):
            self.assertEqual(request.headers["Authorization"], "Bearer private")
            payload = json.loads(request.content)
            seen.append(payload["id"])
            if payload["id"] == "broken":
                raise httpx.ConnectError("private network details")
            if payload["id"] == 0:
                return httpx.Response(401, text="private response body")
            if payload["id"] == 1:
                return httpx.Response(307, headers={"Location": "https://other.example/"})
            return httpx.Response(200, json=dict(jsonrpc="2.0", id=payload["id"], result={"tools": []}))

        async with HostedClient("miro", transport=httpx.MockTransport(respond)) as client:
            client.store.save(dict(client_id="client", client_secret="secret", refresh_token="old",
                                   access_token="private", expires_at=int(time.time()) + 3600))
            send, incoming = anyio.create_memory_object_stream(0)
            outgoing, receive = anyio.create_memory_object_stream(0)
            ids = [0, 1, "broken", "after"]
            async with send, incoming, outgoing, receive, anyio.create_task_group() as group:
                group.start_soon(relay, client, incoming, outgoing)
                with anyio.fail_after(5):
                    for ident in ids:
                        message = dict(jsonrpc="2.0", id=ident, method="tools/list")
                        await send.send(SessionMessage(JSONRPCMessage.model_validate(message)))
                        reply = (await receive.receive()).message.root
                        self.assertEqual(reply.id, ident)
                        if ident == "after":
                            self.assertEqual(reply.result, {"tools": []})
                        else:
                            self.assertNotIn("private", reply.error.message)
                            if ident == 0:
                                self.assertIn("401", reply.error.message)
                    await send.aclose()
            self.assertEqual(seen, ids)

    async def test_missing_profile_and_endpoint_guard(self):
        async with HostedClient("atlassian", transport=httpx.MockTransport(self.fail)) as client:
            with self.assertRaises(ValueError):
                await client.get(str(client.endpoint) + "/other")
            message = dict(jsonrpc="2.0", method="initialize", id=12)
            response = await client.post(client.endpoint, json=message)
            self.assertEqual(response.json()["id"], 12)
            self.assertIn("hosted_login.py atlassian", response.json()["error"]["message"])

    async def test_unauthorized_notification_has_no_rpc_reply(self):
        async with HostedClient("miro", transport=httpx.MockTransport(self.fail)) as client:
            with patch("builtins.print") as log:
                response = await client.post(client.endpoint,
                                             json=dict(jsonrpc="2.0", method="notifications/initialized"))
            self.assertEqual(response.status_code, 202)
            self.assertFalse(response.content)
            self.assertIs(log.call_args.kwargs["file"], sys.stderr)

    async def test_two_clients_share_one_renewal(self):
        def respond(request):
            self.assertEqual(request.headers["Authorization"], "Bearer access")
            return httpx.Response(202)

        def renew(*args):
            time.sleep(0.05)
            return TOKENS

        TokenStore("atlassian").save(dict(client_id="local", refresh_token="old"))
        async with (HostedClient("atlassian", transport=httpx.MockTransport(respond)) as a,
                    HostedClient("atlassian", transport=httpx.MockTransport(respond)) as b):
            with patch("hosted_oauth.fetch", side_effect=renew) as post:
                await asyncio.gather(a.post(a.endpoint, json={}), b.post(b.endpoint, json={}))
                post.assert_called_once()

    async def test_miro_renews_once_at_expiry(self):
        seen = []

        def respond(request):
            seen.append(request.headers["Authorization"])
            return httpx.Response(202)

        async with HostedClient("miro", transport=httpx.MockTransport(respond)) as client:
            client.store.save(dict(client_id="local", client_secret="secret", refresh_token="old",
                                   access_token="current", expires_at=1000))
            with patch("hosted_oauth.fetch", return_value=TOKENS) as post:
                for now in (941, 999, 1000, 1001):
                    with patch("time.time", return_value=now):
                        await client.post(client.endpoint, json={})
                post.assert_called_once()
            self.assertEqual(seen, ["Bearer current"] * 2 + ["Bearer access"] * 2)


if __name__ == "__main__":
    unittest.main()
