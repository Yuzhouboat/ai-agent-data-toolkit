"""Start the pinned email server with each client's template and check its permissions offline."""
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
                # Keep uv's cache, but no mailbox settings from the real home directory.
                env.update(HOME=home, UV_CACHE_DIR=str(Path.home() / ".cache/uv"))
                server = StdioServerParameters(command=entry["command"], args=entry["args"], env=env)
                async with stdio_client(server) as streams, ClientSession(*streams) as session:
                    await session.initialize()
                    reply = await session.call_tool("list_available_accounts", {})
                    account, = reply.structuredContent["result"]
                    self.assertEqual(account["account_name"], "exchange")
                    self.assertEqual(account["email_address"], CREDENTIALS["MAILBOX_EXCHANGE_USERNAME"])
                    self.assertCountEqual(account["allowed_mutations"], ["draft", "organize"])
                    self.assertFalse(account["can_send"])
                    for name, change, args in (
                        ("delete_emails", "delete", dict(email_ids=["1"])),
                        ("send_email", "send", dict(to=["other@example.org"], subject="Test", body="Test")),
                    ):
                        refused = await session.call_tool(name, dict(args, account_name="exchange"))
                        self.assertTrue(refused.isError, name)
                        self.assertIn(f"'{change}' is not allowed", refused.content[0].text)


if __name__ == "__main__":
    unittest.main()
