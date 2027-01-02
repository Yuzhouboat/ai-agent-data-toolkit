"""Start the pinned email server with each client's template and check its permissions offline."""
import asyncio
import base64
from email import message_from_bytes
from email.message import EmailMessage
from email.policy import SMTP
from functools import partial
import json
from pathlib import Path
import re
import tempfile
import tomllib
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
CREDENTIALS = dict(MAILBOX_EXCHANGE_SERVER="127.0.0.1", MAILBOX_EXCHANGE_USERNAME="reader@example.org",
                   MAILBOX_EXCHANGE_PASSWORD="dummy")
MESSAGE = dict(to=["other@example.org"], subject="Test", body="Test")
ATTACHMENT = b"\x00Test attachment\xff"


async def mailbox(drafts, reader, writer):
    """Serve a synthetic attachment and capture draft writes on loopback."""
    state = b"* 1 EXISTS\r\n* OK [UIDVALIDITY 1] ok\r\n* OK [UIDNEXT 2] ok\r\n"
    replies = {b"CAPABILITY": b"* CAPABILITY IMAP4rev1\r\n", b"LIST": b'* LIST (\\Drafts) "/" "Drafts"\r\n',
               b"SELECT": state, b"EXAMINE": state, b"LOGOUT": b"* BYE\r\n"}
    writer.write(b"* OK ready\r\n")
    while line := await reader.readline():
        tag, command, *_ = line.split()
        if command.upper() == b"APPEND":
            writer.write(b"+ ready\r\n")
            drafts.append(await reader.readexactly(int(re.search(rb"{(\d+)}", line)[1])))
            await reader.readline()
        elif b"UID FETCH 1 (FLAGS BODY.PEEK[])" in line.upper():
            msg = EmailMessage(policy=SMTP)
            msg["From"] = "other@example.org"
            msg.set_content("Test message")
            msg.add_attachment(ATTACHMENT, maintype="application", subtype="octet-stream", filename="a.bin")
            raw = msg.as_bytes()
            writer.write(b"* 1 FETCH (UID 1 FLAGS () BODY[] {%d}\r\n" % len(raw) + raw + b")\r\n")
        writer.write(replies.get(command.upper(), b"") + tag + b" OK done\r\n")
        await writer.drain()
    writer.close()
    await writer.wait_closed()


def templates():
    claude = json.loads((ROOT / ".mcp.json").read_text())["mcpServers"]["exchange"]
    yield "claude", claude, {name: re.sub(r"\$\{(\w+)\}", lambda match: CREDENTIALS[match[1]], value)
                             for name, value in claude["env"].items()}
    codex = tomllib.loads((ROOT / ".codex/config.toml").read_text())["mcp_servers"]["exchange"]
    yield "codex", codex, dict(codex["env"], **{name: CREDENTIALS[name] for name in codex["env_vars"]})


class ExchangeStdioTests(unittest.IsolatedAsyncioTestCase):
    async def test_permissions(self):
        for client, entry, env in templates():
            with self.subTest(client=client), tempfile.TemporaryDirectory() as home:
                drafts = []
                imap = await asyncio.start_server(partial(mailbox, drafts), "127.0.0.1", 0)
                # Keep uv's cache, but no mailbox settings from the real home directory.
                env.update(HOME=home, UV_CACHE_DIR=str(Path.home() / ".cache/uv"),
                           MCP_EMAIL_SERVER_IMAP_PORT=str(imap.sockets[0].getsockname()[1]),
                           MCP_EMAIL_SERVER_IMAP_SSL="false")
                server = StdioServerParameters(command=entry["command"], args=entry["args"], env=env)
                async with imap, stdio_client(server) as streams, ClientSession(*streams) as session:
                    await session.initialize()
                    reply = await session.call_tool("list_available_accounts", {})
                    account, = reply.structuredContent["result"]
                    self.assertEqual(account["account_name"], "exchange")
                    self.assertEqual(account["email_address"], CREDENTIALS["MAILBOX_EXCHANGE_USERNAME"])
                    self.assertCountEqual(account["allowed_mutations"], ["draft", "organize"])
                    self.assertFalse(account["can_send"])
                    reply = await session.call_tool("save_draft", dict(MESSAGE, account_name="exchange"))
                    self.assertFalse(reply.isError, reply.content)
                    self.assertEqual(message_from_bytes(drafts.pop())["To"], "other@example.org")
                    attachment = dict(email_id="1", attachment_name="a.bin")
                    reply = await session.call_tool("get_attachment_content", dict(attachment, account_name="exchange"))
                    self.assertFalse(reply.isError, reply.content)
                    self.assertEqual(base64.b64decode(reply.content[0].resource.blob), ATTACHMENT)
                    for name, reason, args in (
                        ("delete_emails", "'delete' is not allowed", dict(email_ids=["1"])),
                        ("send_email", "'send' is not allowed", MESSAGE),
                        # A malicious email could ask the agent to share a private file or replace one.
                        ("save_draft", "attachment files are disabled", dict(MESSAGE, attachments=[__file__])),
                        ("download_attachment", "download is disabled", attachment),
                    ):
                        refused = await session.call_tool(name, dict(args, account_name="exchange"))
                        self.assertTrue(refused.isError, name)
                        self.assertIn(reason, refused.content[0].text)
                    self.assertFalse(drafts)


if __name__ == "__main__":
    unittest.main()
