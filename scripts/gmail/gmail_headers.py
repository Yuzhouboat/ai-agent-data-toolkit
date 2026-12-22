#!/usr/bin/env python3
"""headersHelper for the Gmail MCP server in .mcp.json.

Claude Code runs this on every (re)connect and after a 401/403. It exchanges
GMAIL_REFRESH_TOKEN (environment variables) for a short-lived access token and prints the Authorization
header as JSON on stdout. The access token is cached on disk (mode 0600) until
shortly before it expires, so reconnects do not hit Google every time.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request

TOKEN_URL = "https://oauth2.googleapis.com/token"
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "gmail-mcp-token.json")
MARGIN = 120  # seconds


def cached(client_id):
    try:
        with open(CACHE) as f:
            c = json.load(f)
        if c.get("client_id") == client_id and c["expires_at"] - MARGIN > time.time():
            return c["access_token"]
    except (OSError, ValueError, KeyError):
        pass
    return None


def main():
    env = {k: os.environ.get(k) for k in ("GMAIL_CLIENT_ID", "GMAIL_CLIENT_SECRET", "GMAIL_REFRESH_TOKEN")}
    missing = [k for k, v in env.items() if not v]
    if missing:
        sys.exit("gmail_headers: missing env var(s): " + ", ".join(missing)
                 + ". Export them (see the README's Gmail steps), then start Claude Code from that shell.")

    token = None if os.environ.get("GMAIL_FORCE_REFRESH") else cached(env["GMAIL_CLIENT_ID"])
    if not token:
        body = urllib.parse.urlencode({
            "client_id": env["GMAIL_CLIENT_ID"],
            "client_secret": env["GMAIL_CLIENT_SECRET"],
            "refresh_token": env["GMAIL_REFRESH_TOKEN"],
            "grant_type": "refresh_token",
        }).encode()
        try:
            with urllib.request.urlopen(urllib.request.Request(TOKEN_URL, data=body), timeout=8) as r:
                tok = json.load(r)
        except urllib.error.HTTPError as e:
            # Print Google's error code only; never echo secrets.
            try:
                err = json.loads(e.read().decode()).get("error", "unknown")
            except ValueError:
                err = "unknown"
            sys.exit(f"gmail_headers: token refresh failed ({e.code}: {err}). "
                     "If invalid_grant, the refresh token expired or was revoked; rerun get_refresh_token.py.")
        token = tok["access_token"]
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        fd = os.open(CACHE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"client_id": env["GMAIL_CLIENT_ID"], "access_token": token,
                       "expires_at": time.time() + int(tok.get("expires_in", 3600))}, f)

    print(json.dumps({"Authorization": f"Bearer {token}"}))


if __name__ == "__main__":
    main()
