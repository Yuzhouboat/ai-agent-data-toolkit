"""Run the pinned community server over stdio against a simulated Gmail account."""
import base64
from email import policy
from email.parser import BytesParser
import json
import os
from pathlib import Path
import re
import runpy
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import httplib2
from mcp import Client, StdioServerParameters

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/common"))
from hosted_oauth import GMAIL_ORGANIZE_SCOPE, GMAIL_ORGANIZE_SEND_SCOPE, GMAIL_READ_SEND_SCOPE, GMAIL_SCOPE
from token_store import TokenStore

ADDRESS = "reader@example.org"
BODY = "Synthetic Gmail message"
FILE = b"Test attachment"
LABELS = {"INBOX"}  # Labels on the simulated message.


def gmail_api(self, uri, method="GET", body=None, headers=None, *, batch=False, **kwargs):
    """Mock below the Google SDK so real authentication and request building run."""
    target = urlsplit(uri)
    if target.hostname != "gmail.googleapis.com" or headers.get("authorization") != "Bearer offline":
        raise AssertionError("Unexpected endpoint or credentials")
    if method == "POST" and target.path == "/gmail/v1/users/me/messages/send":
        raw = base64.urlsafe_b64decode(json.loads(body)["raw"])
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        if (msg["To"] != "recipient@example.org" or msg["Cc"] or msg["Bcc"]
                or msg["Subject"] != "Test send" or BODY not in msg.get_body(("plain",)).get_content()):
            raise AssertionError("Unexpected MIME message")
        return httplib2.Response({"status": "200"}), b'{"id":"sent123"}'
    if method == "POST" and target.path == "/gmail/v1/users/me/labels":
        return httplib2.Response({"status": "200"}), json.dumps(dict(json.loads(body), id="Label_1")).encode()
    if method == "POST" and target.path == "/gmail/v1/users/me/messages/batchModify":
        change = json.loads(body)
        if change["ids"] != ["abc1"]:
            raise AssertionError("Unexpected message")
        LABELS.update(change.get("addLabelIds", []))
        LABELS.difference_update(change.get("removeLabelIds", []))
        return httplib2.Response({"status": "204"}), b""
    if target.path.startswith("/gmail/v1/users/me/drafts") and method in ("POST", "PUT"):
        raw = base64.urlsafe_b64decode(json.loads(body)["message"]["raw"])
        msg = BytesParser(policy=policy.default).parsebytes(raw)
        text = BODY if method == "POST" else "Updated draft"
        if (msg["To"] or msg["Cc"] or msg["Bcc"] or msg["Subject"] != "Test subject"
                or text not in msg.get_body(("plain",)).get_content()):
            raise AssertionError("Unexpected draft")
        return httplib2.Response({"status": "200"}), b'{"id":"draft1"}'
    if method == "POST" and target.path == "/batch":
        # The Google SDK sends a multipart POST even when every operation is a GET.
        content_id = re.search(r"Content-ID: (.+)", body)[1].strip()
        url = re.search(r"GET (\S+) HTTP/1.1", body)[1]
        _, payload = gmail_api(self, "https://gmail.googleapis.com" + url, headers=headers, batch=True)
        part = (f"--test\r\nContent-ID: {content_id}\r\nContent-Type: application/http\r\n\r\n"
                "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n")
        reply = httplib2.Response({"status": "200", "content-type": "multipart/mixed; boundary=test"})
        return reply, part.encode() + payload + b"\r\n--test--\r\n"
    if method != "GET":
        raise AssertionError("Unexpected write")
    # Make a silent fallback to sequential reads visible in the batch assertions.
    content = BODY + " in batch" if batch else BODY
    message = dict(id="abc1", threadId="def2", labelIds=sorted(LABELS), payload=dict(
        mimeType="multipart/mixed", headers=[dict(name="Subject", value="Test subject")],
        parts=[dict(mimeType="text/plain", body=dict(data=base64.urlsafe_b64encode(content.encode()).decode())),
               dict(mimeType="text/plain", filename="sample.txt",
                    body=dict(attachmentId="file3", size=len(FILE)))]))
    result = {
        "labels": {"labels": [dict(id="INBOX", name="INBOX", type="system")]},
        "messages": {"messages": [dict(id="abc1", threadId="def2")]},
        "messages/abc1": message,
        "messages/abc1/attachments/file3": dict(size=len(FILE), data=base64.urlsafe_b64encode(FILE).decode()),
        "threads/def2": dict(id="def2", messages=[message]),
        "settings/sendAs": {"sendAs": [dict(sendAsEmail=ADDRESS, isPrimary=True, isDefault=True)]},
        "drafts": {"drafts": [dict(id="draft1", message=dict(id="abc1", threadId="def2"))]},
        "drafts/draft1": dict(id="draft1", message=message),
    }
    path = target.path.removeprefix("/gmail/v1/users/me/")
    if path == "messages" and parse_qs(target.query).get("q") != ["in:inbox"]:
        raise AssertionError("Search query was not forwarded")
    return httplib2.Response({"status": "200", "content-type": "application/json"}), json.dumps(result[path]).encode()


class GmailStdioTests(unittest.IsolatedAsyncioTestCase):
    async def test_workspace_server(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        with patch.dict(os.environ, HOME=home):
            store = TokenStore("gmail", "work")
            grant = dict(email=ADDRESS, scope=GMAIL_SCOPE, client_id="test", client_secret="dummy",
                         access_token="offline", refresh_token="fake", expires_at=int(time.time()) + 3600)
            store.save(dict(grant, access_token="expired", expires_at=0))
        env = dict(HOME=home, GMAIL_MCP_PROFILE="work", USER_GOOGLE_EMAIL="wrong@example.org",
                   WORKSPACE_MCP_PERMISSIONS="drive:full", GOOGLE_SERVICE_ACCOUNT_KEY_JSON="invalid")
        server = StdioServerParameters(command=sys.executable, args=["-I", __file__, "--server"], env=env)
        calls = {
            "list_gmail_labels": ({}, "INBOX"),
            "search_gmail_messages": ({"query": "in:inbox"}, "abc1"),
            "get_gmail_message_content": ({"message_id": "abc1"}, BODY),
            "get_gmail_thread_content": ({"thread_id": "def2"}, BODY),
            "get_gmail_messages_content_batch": ({"message_ids": ["abc1"]}, BODY + " in batch"),
            "get_gmail_threads_content_batch": ({"thread_ids": ["def2"]}, BODY + " in batch"),
            "get_gmail_attachment_content": (dict(message_id="abc1", attachment_id="file3"), "Saved to:"),
        }
        async with Client(server) as client:
            tools = (await client.list_tools()).tools
            self.assertCountEqual([tool.name for tool in tools], calls)
            for tool in tools:
                self.assertNotIn("user_google_email", tool.input_schema.get("required", []))
            for name, (args, expected) in calls.items():
                reply = await client.call_tool(name, args)
                text = reply.content[0].text
                self.assertFalse(reply.is_error, (name, text))
                self.assertIn(expected, text, name)
                if name == "get_gmail_attachment_content":
                    attachment = Path(re.search(r"Saved to: (.+)", text)[1])
                    self.assertEqual(attachment.read_bytes(), FILE)
                    self.assertEqual(attachment.stat().st_mode & 0o077, 0)
            for name in ("start_google_auth", "send_gmail_message", "draft_gmail_message",
                         "modify_gmail_message_labels"):
                blocked = await client.call_tool(name, {})
                self.assertTrue(blocked.is_error)
                self.assertIn("Unknown tool", blocked.content[0].text)
            renewed = json.loads(store.path.read_text())
            self.assertEqual(renewed["access_token"], "offline")
            self.assertEqual(renewed["refresh_token"], "renewed")
            wrong = await client.call_tool("list_gmail_labels", {"user_google_email": "other@example.org"})
            self.assertTrue(wrong.is_error)
            self.assertIn("active Gmail profile", wrong.content[0].text)
            store.save(dict(grant, scope=GMAIL_READ_SEND_SCOPE), replace=True)
            self.assertTrue((await client.call_tool("list_gmail_labels", {})).is_error)
            store.save(dict(grant, email="other@example.org"), replace=True)
            self.assertTrue((await client.call_tool("list_gmail_labels", {})).is_error)
        self.assertFalse(attachment.exists())

        store.save(dict(grant, scope=GMAIL_READ_SEND_SCOPE), replace=True)
        async with Client(server) as client:
            tools = (await client.list_tools()).tools
            self.assertCountEqual([tool.name for tool in tools], [*calls, "send_gmail_message"])
            self.assertFalse((await client.call_tool("list_gmail_labels", {})).is_error)
            send = dict(to="recipient@example.org", subject="Test send", body=BODY,
                        include_signature=False, from_name="Test Sender")
            result = await client.call_tool("send_gmail_message", send)
            self.assertFalse(result.is_error, result.content)
            self.assertIn("sent123", result.content[0].text)
            store.save(grant, replace=True)
            self.assertTrue((await client.call_tool("send_gmail_message", send)).is_error)

        # gmail.modify also covers sending, so check that the server keeps the send tool apart.
        organize = ["manage_gmail_label", "modify_gmail_message_labels", "batch_modify_gmail_message_labels",
                    "draft_gmail_message"]
        for scope, extra in ((GMAIL_ORGANIZE_SCOPE, []), (GMAIL_ORGANIZE_SEND_SCOPE, ["send_gmail_message"])):
            store.save(dict(grant, scope=scope), replace=True)
            async with Client(server) as client:
                tools = (await client.list_tools()).tools
                self.assertCountEqual([tool.name for tool in tools], [*calls, *organize, *extra])
                if not extra:
                    blocked = await client.call_tool("send_gmail_message", {})
                    self.assertIn("Unknown tool", blocked.content[0].text)
                label = await client.call_tool("manage_gmail_label", dict(action="create", name="People"))
                self.assertIn("ID: Label_1", label.content[0].text)
                filed = await client.call_tool("batch_modify_gmail_message_labels", dict(
                    message_ids=["abc1"], add_label_ids=["Label_1"], remove_label_ids=["INBOX"]))
                self.assertFalse(filed.is_error, filed.content)
                self.assertIn("Applied: 1/1", filed.content[0].text)
                for args, expected in ((dict(subject="Test subject", body=BODY), "Draft created"),
                                       (dict(action="list", query="subject:test"), "Subject: Test subject"),
                                       (dict(action="update", draft_id="draft1", body="Updated draft"), "Draft updated")):
                    draft = await client.call_tool("draft_gmail_message", args)
                    self.assertFalse(draft.is_error, draft.content)
                    self.assertIn(expected, draft.content[0].text)
                    self.assertIn("Draft ID: draft1", draft.content[0].text)


if __name__ == "__main__":
    if sys.argv[1:] == ["--server"]:
        refreshed = dict(token_type="Bearer", access_token="offline", refresh_token="renewed",
                         expires_in=3600, scope=GMAIL_SCOPE)
        with (patch.object(httplib2.Http, "request", gmail_api),
              patch("hosted_oauth.fetch", side_effect=[refreshed, dict(emailAddress=ADDRESS)])):
            runpy.run_path(str(ROOT / "scripts/gmail/transport.py"), run_name="__main__")
    else:
        unittest.main()
