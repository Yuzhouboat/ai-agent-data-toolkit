# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp==1.30.0"]
# ///
"""Relay stdio to Miro or Atlassian with a per-user OAuth grant."""
import argparse
import json
import sys

import anyio
import httpx
from mcp.client.streamable_http import streamable_http_client
from mcp.server.stdio import stdio_server

from hosted_oauth import RESOURCES, refresh
from token_store import TokenStore


class HostedClient(httpx.AsyncClient):
    def __init__(self, provider, **kwargs):
        super().__init__(timeout=httpx.Timeout(30, read=300), **kwargs)
        self.endpoint = httpx.URL(RESOURCES[provider])
        self.store = TokenStore(provider)

    async def send(self, request, **kwargs):
        if request.url != self.endpoint:
            raise ValueError("Unexpected MCP endpoint")
        provider = self.store.provider
        hint = f"Check the profile or run setup/hosted_login.py {provider} (--replace to renew)."
        # Miro rotates the refresh token but keeps the existing expiry on an
        # early exchange. A positive margin would renew on every request then.
        margin = 0 if provider == "miro" else 60
        try:
            token = await anyio.to_thread.run_sync(self.store.access_token, refresh, margin)
            request.headers["Authorization"] = "Bearer " + token
        except Exception:
            return self.failure(request, f"{provider} authentication failed. {hint}")
        kwargs["follow_redirects"] = False
        try:
            response = await super().send(request, **kwargs)
        except httpx.HTTPError:
            return self.failure(request, f"{provider} MCP connection failed.")
        if response.is_success:
            return response
        status = response.status_code
        await response.aclose()
        message = f"{provider} MCP returned HTTP {status}."
        if status == 401:
            message += " " + hint
        return self.failure(request, message, status)

    @staticmethod
    def failure(request, message, status=502):
        # An unhandled HTTP error in the SDK's POST task leaves stdio callers
        # waiting. Reply to this ID only, without replaying a potential write.
        if request.method != "POST":
            return httpx.Response(status, request=request)
        payload = json.loads(request.content)
        if "id" not in payload or "method" not in payload:
            print(message, file=sys.stderr)
            return httpx.Response(202, request=request)
        error = dict(code=-32000, message=message)
        reply = dict(jsonrpc="2.0", id=payload["id"], error=error)
        return httpx.Response(200, request=request, json=reply)


async def relay(client, incoming, outgoing):
    async with (
        streamable_http_client(str(client.endpoint), http_client=client) as (responses, requests, _),
        responses,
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


async def main(provider):
    async with (stdio_server() as (incoming, outgoing), incoming, outgoing,
                HostedClient(provider) as client):
        await relay(client, incoming, outgoing)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=RESOURCES)
    anyio.run(main, parser.parse_args().provider)
