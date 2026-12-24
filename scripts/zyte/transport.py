# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp==1.30.0"]
# ///
"""Relay Codex stdio messages to Zyte's hosted MCP with per-request OAuth."""
import json
from pathlib import Path

import anyio
import httpx
from mcp.client.streamable_http import streamable_http_client
from mcp.server.stdio import stdio_server

URL = "https://mcp.zyte.com/v1/mcp"
HELPER = Path(__file__).with_name("headers.py")


class ZyteAuth(httpx.Auth):
    async def async_auth_flow(self, request):
        if request.url.host != "mcp.zyte.com" or request.url.scheme != "https":
            raise ValueError("Unexpected Zyte endpoint")
        # Use system Python for Secret Service bindings outside uv's environment.
        result = await anyio.run_process(
            ["/usr/bin/python3", "-I", str(HELPER)], check=False
        )
        if result.returncode:
            raise RuntimeError("Zyte authorization failed. Check launch variables and keyring.")
        request.headers["Authorization"] = json.loads(result.stdout)["Authorization"]
        yield request


async def main():
    async with (
        stdio_server() as (incoming, outgoing),
        httpx.AsyncClient(auth=ZyteAuth(), timeout=httpx.Timeout(30, read=300)) as client,
        streamable_http_client(URL, http_client=client) as (responses, requests, _),
        anyio.create_task_group() as tasks,
    ):
        async def forward(source, destination):
            async for message in source:
                if isinstance(message, Exception):
                    raise message
                await destination.send(message)
            tasks.cancel_scope.cancel()

        tasks.start_soon(forward, incoming, requests)
        tasks.start_soon(forward, responses, outgoing)


if __name__ == "__main__":
    anyio.run(main)
