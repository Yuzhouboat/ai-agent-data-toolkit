"""Sign in to Miro or Atlassian once for both Claude Code and Codex."""
import argparse
import base64
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import re
import secrets
import sys
import time
from urllib import error, parse
import webbrowser

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "common"))
from hosted_oauth import RESOURCES, exchange, fetch
from token_store import TokenStore

SCOPES = {
    "miro": "boards:read boards:write",
    "atlassian": ("read:me read:account offline_access "
                  "read:jira:agent-interface search:jira:agent-interface write:jira:agent-interface "
                  "read:confluence:agent-interface search:confluence:agent-interface "
                  "write:confluence:agent-interface"),
}


class Callback(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass  # The callback URL contains the temporary code.

    def do_GET(self):
        path, _, params = self.path.partition("?")
        query = parse.parse_qs(params, keep_blank_values=True)
        if (self.headers.get("Host") != self.server.host or path != "/callback"
                or query.get("state") != [self.server.state]):
            self.send_error(400, "Invalid callback")
            return
        codes = query.get("code", [])
        ok = "error" not in query and len(codes) == 1 and bool(codes[0])
        self.server.code = codes[0] if ok else ""
        self.send_response(200 if ok else 400)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"Return to the terminal to check the login result.")


def endpoints(provider):
    if provider == "miro":
        return "https://mcp.miro.com/register", "https://mcp.miro.com/authorize"
    # The v2 issuer includes a server-selected ID. Never trust an arbitrary URL.
    resource = fetch("https://mcp.atlassian.com/.well-known/oauth-protected-resource/v2/mcp")
    issuer, = resource["authorization_servers"]
    if (resource["resource"] != RESOURCES[provider]
            or not re.fullmatch(r"https://auth\.atlassian\.com/[A-Za-z0-9_-]+", issuer)):
        raise ValueError("Unexpected Atlassian resource or issuer")
    return issuer + "/dcr/register", "https://auth.atlassian.com/authorize"


def register(provider, url, redirect):
    method = "client_secret_post" if provider == "miro" else "none"
    metadata = dict(client_name="AI Agent Data Toolkit", redirect_uris=[redirect],
                    grant_types=["authorization_code", "refresh_token"],
                    response_types=["code"], token_endpoint_auth_method=method,
                    scope=SCOPES[provider])
    client = fetch(url, json.dumps(metadata).encode(), "application/json")
    if (not client.get("client_id") or (provider == "miro" and not client.get("client_secret"))
            or client.get("token_endpoint_auth_method", method) != method
            or client.get("redirect_uris", [redirect]) != [redirect]):
        raise ValueError("Unexpected OAuth client registration")
    grant = dict(provider=provider, client_id=client["client_id"])
    if provider == "miro":
        grant["client_secret"] = client["client_secret"]
    return grant


def authorize(server, url, grant, redirect, verifier):
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
    server.state = secrets.token_urlsafe(32)
    server.code = None
    provider = grant["provider"]
    params = dict(response_type="code", client_id=grant["client_id"],
                  redirect_uri=redirect, scope=SCOPES[provider], state=server.state,
                  resource=RESOURCES[provider], code_challenge=challenge.decode(),
                  code_challenge_method="S256")
    url += "?" + parse.urlencode(params)
    print(f"Review the {provider} account and permissions in your browser. Callback: {redirect}")
    if not webbrowser.open(url):
        print("Open this private URL on the machine with the callback port:", url, flush=True)
    deadline = time.monotonic() + 600
    while server.code is None:
        server.timeout = deadline - time.monotonic()
        if server.timeout <= 0:
            raise SystemExit("Timed out waiting for browser authorization.")
        server.handle_request()
    if not server.code:
        raise SystemExit("Authorization was declined or incomplete.")
    return server.code


def login(provider, profile=None, replace=False):
    store = TokenStore(provider, profile)
    store.check_destination(replace)
    registration, authorization = endpoints(provider)
    with HTTPServer(("127.0.0.1", 0), Callback) as server:
        server.host = "%s:%s" % server.server_address
        redirect = f"http://{server.host}/callback"
        grant = register(provider, registration, redirect)
        verifier = secrets.token_urlsafe(64)
        code = authorize(server, authorization, grant, redirect, verifier)
    grant.update(exchange(grant, grant_type="authorization_code", code=code,
                          redirect_uri=redirect, code_verifier=verifier))
    store.save(grant, replace)
    print(f"{provider} authorization saved to {store.path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=RESOURCES)
    parser.add_argument("--profile", help="Profile name (defaults to the service profile or default)")
    parser.add_argument("--replace", action="store_true", help="Replace an existing authorization")
    args = parser.parse_args()
    try:
        login(args.provider, args.profile, args.replace)
    except error.HTTPError as exc:
        raise SystemExit(f"{args.provider} OAuth request failed (HTTP {exc.code}).") from None
    except (FileExistsError, PermissionError) as exc:
        raise SystemExit(str(exc)) from None
    except (OSError, KeyError, ValueError, TypeError) as exc:
        raise SystemExit(f"{args.provider} login failed ({type(exc).__name__}). "
                         "Check the OAuth client, refresh grant and callback.") from None
