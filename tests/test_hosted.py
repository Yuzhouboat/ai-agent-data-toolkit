"""Exercise the hosted MCP login, renewal and stdio relay without real credentials."""
import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
from http.client import HTTPConnection
from io import BytesIO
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
DESKTOP = dict(client_id="local", client_secret="private-secret",
               auth_uri="https://untrusted.example/auth", token_uri="https://untrusted.example/token")
GMAIL = dict(emailAddress="reader@example.org")


class PrivateHome:
    def setUp(self):
        self.home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, HOME=self.home,
                                     MIRO_MCP_PROFILE="work", ATLASSIAN_MCP_PROFILE="work",
                                     GMAIL_MCP_PROFILE="work"))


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

    def test_gmail_desktop_login_and_pkce(self):
        client_file = Path(self.home) / "Desktop app.json"
        client_file.write_text(json.dumps(dict(installed=DESKTOP)))
        scope = "https://www.googleapis.com/auth/gmail.readonly"
        self.exchange.side_effect = [dict(TOKENS, scope=scope), GMAIL]
        with patch("builtins.input", return_value=str(client_file)):
            self.sign_in("gmail")
        self.assertEqual(self.result.result(timeout=3), [400, 200])
        self.register.assert_not_called()
        url, = self.browser.call_args.args
        self.assertEqual(url.split("?")[0], "https://accounts.google.com/o/oauth2/v2/auth")
        self.assertNotIn("private-secret", url)
        query = parse_qs(urlsplit(url).query)
        redirect = query["redirect_uri"][0]
        self.assertRegex(redirect, r"^http://127\.0\.0\.1:\d+/$")
        self.assertEqual(query["scope"], [scope])
        self.assertEqual(query["access_type"], ["offline"])
        self.assertEqual(query["prompt"], ["consent"])
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertNotIn("resource", query)
        token, profile = self.exchange.call_args_list
        self.assertEqual(token.args[0], "https://oauth2.googleapis.com/token")
        fields = parse_qs(token.args[1].decode())
        self.assertNotIn("resource", fields)
        self.assertEqual(fields["client_id"], ["local"])
        self.assertEqual(fields["client_secret"], ["private-secret"])
        self.assertEqual(fields["redirect_uri"], [redirect])
        self.assertEqual(fields["code"], ["temporary"])
        digest = hashlib.sha256(fields["code_verifier"][0].encode()).digest()
        self.assertEqual(query["code_challenge"], [base64.urlsafe_b64encode(digest).decode().rstrip("=")])
        self.assertEqual(profile.args, ("https://gmail.googleapis.com/gmail/v1/users/me/profile?fields=emailAddress",))
        self.assertEqual(profile.kwargs, {"access_token": "access"})
        store = TokenStore("gmail")
        self.assertEqual(store.path.name, "gmail-work.json")
        record = json.loads(store.path.read_text())
        self.assertGreater(record.pop("expires_at"), time.time())
        self.assertEqual(record, dict(provider="gmail", email=GMAIL["emailAddress"], scope=scope,
                                      access_token="access", refresh_token="once", client_id="local",
                                      client_secret="private-secret"))
        self.assertEqual(store.path.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("private-secret", str(self.output.call_args_list))

    def test_gmail_send_requires_exact_consent_and_preserves_permissions(self):
        path = Path(self.home) / "client.json"
        path.write_text(json.dumps(dict(installed=DESKTOP)))
        store = TokenStore("gmail")
        store.save(dict(DESKTOP, email=GMAIL["emailAddress"], scope=oauth.GMAIL_SCOPE, refresh_token="old"))
        before = store.path.read_bytes()
        scopes = [oauth.GMAIL_SCOPE, "https://www.googleapis.com/auth/gmail.send"]
        reverse = " ".join(reversed(scopes))
        for scope in (scopes[0], scopes[1], reverse + " https://www.googleapis.com/auth/gmail.modify",
                      None, ["unexpected"]):
            with self.subTest(scope=scope):
                self.exchange.side_effect = [dict(TOKENS, scope=scope)]
                with self.assertRaises(ValueError):
                    self.sign_in("gmail", client_file=path, replace=True, allow_send=True)
                self.assertEqual(store.path.read_bytes(), before)
        self.exchange.side_effect = [dict(TOKENS, scope=reverse), GMAIL]
        self.sign_in("gmail", client_file=path, replace=True, allow_send=True)
        query = parse_qs(urlsplit(self.browser.call_args.args[0]).query)
        self.assertEqual(query["scope"], [" ".join(scopes)])
        saved = json.loads(store.path.read_text())
        self.assertEqual(saved["scope"], " ".join(scopes))

        for response in (TOKENS, dict(TOKENS, scope=reverse)):
            self.exchange.side_effect = [response, GMAIL]
            self.assertEqual(oauth.refresh(saved)["scope"], saved["scope"])
        for scope in (scopes[0], reverse + " https://mail.google.com/"):
            self.exchange.side_effect = [dict(TOKENS, scope=scope)]
            with self.assertRaises(ValueError):
                oauth.refresh(saved)
        self.exchange.side_effect = [dict(TOKENS, scope=oauth.GMAIL_SCOPE), GMAIL]
        self.sign_in("gmail", client_file=path, replace=True)
        self.assertEqual(json.loads(store.path.read_text())["scope"], oauth.GMAIL_SCOPE)

    def test_gmail_organize_requires_exact_consent(self):
        path = Path(self.home) / "client.json"
        path.write_text(json.dumps(dict(installed=DESKTOP)))
        store = TokenStore("gmail")
        base = "https://www.googleapis.com/auth/gmail."
        organize = [base + "readonly", base + "labels", base + "modify"]
        for send, scopes in ((True, [*organize, base + "send"]), (False, organize)):
            with self.subTest(send=send):
                granted = dict(TOKENS, scope=" ".join(reversed(scopes)))
                self.exchange.side_effect = [granted, GMAIL]
                self.sign_in("gmail", client_file=path, replace=True, allow_organize=True, allow_send=send)
                query = parse_qs(urlsplit(self.browser.call_args.args[0]).query)
                self.assertEqual(query["scope"], [" ".join(scopes)])
                saved = json.loads(store.path.read_text())
                self.assertEqual(saved["scope"], " ".join(scopes))
                self.exchange.side_effect = [granted, GMAIL]
                self.assertEqual(oauth.refresh(saved)["scope"], saved["scope"])
        before = store.path.read_bytes()
        for scopes in (organize[:1], organize[:2], [*organize, base + "send"]):
            with self.subTest(scopes=scopes):
                self.exchange.side_effect = [dict(TOKENS, scope=" ".join(scopes))]
                with self.assertRaises(ValueError):
                    self.sign_in("gmail", client_file=path, replace=True, allow_organize=True)
                self.assertEqual(store.path.read_bytes(), before)

    def test_gmail_invalid_login_preserves_existing_authorization(self):
        path = Path(self.home) / "client.json"
        store = TokenStore("gmail")
        store.save(dict(DESKTOP, email=GMAIL["emailAddress"], scope=oauth.GMAIL_SCOPE, refresh_token="old"))
        before = store.path.read_bytes()
        with self.assertRaises(FileExistsError):
            login.login("gmail", client_file=path)
        for invalid in ({"web": DESKTOP}, {"installed": {}}, []):
            path.write_text(json.dumps(invalid))
            with self.assertRaises(SystemExit):
                login.login("gmail", client_file=path, replace=True)
        self.browser.assert_not_called()
        path.write_text(json.dumps(dict(installed=DESKTOP)))
        with self.assertRaises(SystemExit):
            self.sign_in("gmail", denied=True, client_file=path, replace=True)
        self.exchange.assert_not_called()
        tokens = dict(TOKENS, scope=oauth.GMAIL_SCOPE)
        with patch.object(login, "authorize", return_value="temporary"):
            for response in ([TOKENS], [dict(tokens, scope=oauth.GMAIL_SCOPE + " other")],
                             [dict(tokens, refresh_token="")], [tokens, {}],
                             [tokens, dict(emailAddress="invalid")]):
                self.exchange.side_effect = response
                with self.assertRaises(ValueError):
                    login.login("gmail", client_file=path, replace=True)
                self.assertEqual(store.path.read_bytes(), before)

    def test_gmail_refresh_checks_account_and_scope(self):
        store = TokenStore("gmail")
        store.save(dict(client_id="local", client_secret="secret", email=GMAIL["emailAddress"],
                        scope=oauth.GMAIL_SCOPE, refresh_token="old"))
        before = store.path.read_bytes()
        for response in ([dict(TOKENS, scope="https://www.googleapis.com/auth/gmail.modify")],
                         [TOKENS, dict(emailAddress="other@example.org")]):
            self.exchange.side_effect = response
            with self.assertRaises(ValueError):
                store.access_token(oauth.refresh, 300)
            self.assertEqual(store.path.read_bytes(), before)

        tokens = dict(TOKENS)
        del tokens["refresh_token"]
        self.exchange.side_effect = [tokens, GMAIL]
        self.assertEqual(store.access_token(oauth.refresh, 300), "access")
        token, profile = self.exchange.call_args_list[-2:]
        self.assertEqual(parse_qs(token.args[1].decode()), dict(client_id=["local"], client_secret=["secret"],
                         grant_type=["refresh_token"], refresh_token=["old"]))
        self.assertEqual(profile.kwargs, {"access_token": "access"})
        self.assertEqual(json.loads(store.path.read_text())["refresh_token"], "old")
        self.assertEqual(TokenStore("gmail").access_token(None, 300), "access")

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


class ProfileTests(unittest.TestCase):
    def test_gmail_profile_uses_only_bearer_header(self):
        with patch("hosted_oauth.request.build_opener") as build:
            send = build.return_value.open
            send.return_value = BytesIO(json.dumps(GMAIL).encode())
            self.assertEqual(oauth.fetch(oauth.GMAIL_PROFILE, access_token="private-token"), GMAIL)
            req, = send.call_args.args
            self.assertEqual(req.get_method(), "GET")
            self.assertEqual(req.full_url, oauth.GMAIL_PROFILE)
            self.assertEqual(req.get_header("Authorization"), "Bearer private-token")
            self.assertIs(build.call_args.args[0], oauth.NoRedirect)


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
