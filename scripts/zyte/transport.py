# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp==1.30.0"]
# ///
"""Relay Codex stdio messages to Zyte's hosted MCP with per-request OAuth."""

import anyio
import httpx
from mcp.client.streamable_http import streamable_http_client
from mcp.server.stdio import stdio_server

import headers

URL = "https://mcp.zyte.com/v1/mcp"


class ZyteAuth(httpx.Auth):
    async def async_auth_flow(self, request):
        if request.url != httpx.URL(URL):
            raise ValueError("Unexpected zyte MCP endpoint")
        try:
            token = await anyio.to_thread.run_sync(headers.access_token)
        except Exception as exc:
            raise RuntimeError(
                f"zyte authentication failed ({type(exc).__name__}). "
                "Check the private credentials or run setup/zyte_login.py."
            ) from None
        request.headers["Authorization"] = "Bearer " + token
        yield request


async def main():
    async with (
        stdio_server() as (incoming, outgoing),
        outgoing,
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
