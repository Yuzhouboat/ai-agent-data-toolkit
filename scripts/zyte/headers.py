#!/usr/bin/python3 -I
"""Codex HTTP headers helper for the hosted Zyte MCP. stdout is confidential."""
import hashlib
import json
import os
import socket
import re
import sys
import time
from urllib import error, parse, request

AUTH = "https://auth.app.zyte.com"
PREFIX = "ZYTE_MCP_"


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(url, data=None):
    req = request.Request(url, data=data, headers={"User-Agent": "codex-zyte-helper/1.0"})
    with request.build_opener(NoRedirect).open(req, timeout=8) as response:
        return json.load(response)


def environment():
    return {key: os.environ[PREFIX + key] for key in
            ("CLIENT_ID", "ISSUER", "REFRESH_TOKEN", "ACCESS_TOKEN", "EXPIRES_AT")
            if os.environ.get(PREFIX + key)}


def valid(values):
    return values.get("ACCESS_TOKEN") and int(values.get("EXPIRES_AT", 0)) > time.time() + 30


def access_token(values):
    if valid(values) or (values.get("ACCESS_TOKEN") and "EXPIRES_AT" not in values):
        return values["ACCESS_TOKEN"]

    # A child cannot change its parent's environment. Keep rotated grants in
    # Secret Service, isolated by the initial grant, across helper invocations.
    import gi
    gi.require_version("Secret", "1")
    from gi.repository import Secret

    seed = [values[k] for k in ("ISSUER", "CLIENT_ID", "REFRESH_TOKEN")]
    grant = hashlib.sha256(json.dumps(seed).encode()).hexdigest()
    schema = Secret.Schema.new("com.zyte.McpLocalRefresh", Secret.SchemaFlags.NONE,
                               {"grant": Secret.SchemaAttributeType.STRING})
    attrs = {"grant": grant}
    with socket.socket(socket.AF_UNIX) as lock:
        # Linux abstract sockets have no filesystem path and release on exit.
        for _ in range(200):
            try:
                lock.bind("\0zyte-mcp-" + grant)
                break
            except OSError as exc:
                import errno
                if exc.errno != errno.EADDRINUSE:
                    raise
                time.sleep(0.05)
        else:
            raise TimeoutError("Refresh in progress")
        cached = Secret.password_lookup_sync(schema, attrs, None)
        if cached:
            record = json.loads(cached)
            if valid(record):
                return record["ACCESS_TOKEN"]
            values["REFRESH_TOKEN"] = record["REFRESH_TOKEN"]
        else:
            store(Secret, schema, attrs, {"REFRESH_TOKEN": values["REFRESH_TOKEN"]})
        record = refresh(values)
        store(Secret, schema, attrs, record)
        return record["ACCESS_TOKEN"]


def store(secret, schema, attrs, record):
    if not secret.password_store_sync(schema, attrs, secret.COLLECTION_DEFAULT,
                                      "Zyte MCP OAuth rotation", json.dumps(record), None):
        raise RuntimeError("Keyring unavailable")


def refresh(values):
    issuer = values["ISSUER"]
    suffix = issuer.removeprefix(AUTH)
    if not re.fullmatch(r"/v1/apps/agentic/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+", suffix):
        raise ValueError("Unknown issuer")
    meta = fetch(AUTH + "/.well-known/oauth-authorization-server" + suffix)
    endpoint = meta["token_endpoint"]
    if meta["issuer"] != issuer or endpoint != AUTH + "/oauth2" + suffix + "/token":
        raise ValueError("Unexpected issuer metadata")
    form = parse.urlencode(dict(grant_type="refresh_token", client_id=values["CLIENT_ID"],
                                refresh_token=values["REFRESH_TOKEN"])).encode()
    start = int(time.time())
    result = fetch(endpoint, form)
    return dict(ACCESS_TOKEN=result["access_token"],
                EXPIRES_AT=str(start + int(result["expires_in"])),
                REFRESH_TOKEN=result.get("refresh_token") or values["REFRESH_TOKEN"])


def main():
    if sys.stdout.isatty():
        raise RuntimeError("Do not display authorization headers")
    token = access_token(environment())
    print(json.dumps({"Authorization": "Bearer " + token}))


if __name__ == "__main__":
    try:
        main()
    except error.HTTPError as exc:
        sys.exit(f"Zyte authorization failed (HTTP {exc.code})")
    except Exception as exc:
        sys.exit(f"Zyte authorization failed ({type(exc).__name__})")
