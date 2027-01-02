"""Sign in to Miro, Atlassian or Gmail once for both Claude Code and Codex."""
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
from hosted_oauth import (GMAIL_ORGANIZE_SCOPE, GMAIL_ORGANIZE_SEND_SCOPE, GMAIL_READ_SEND_SCOPE,
                          GMAIL_SCOPE, RESOURCES, exchange, fetch)
from token_store import TokenStore

SCOPES = {
    "gmail": GMAIL_SCOPE,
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
        if (self.headers.get("Host") != self.server.host or path != self.server.callback_path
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
    if provider == "gmail":
        return None, "https://accounts.google.com/o/oauth2/v2/auth"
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


def gmail_client(path):
    if not path:
        path = input("Path to your Google Desktop app OAuth JSON file: ").strip()
    if not path:
        raise SystemExit("A Google Desktop app OAuth JSON file is required.")
    try:
        with Path(path).expanduser().open(encoding="utf-8") as src:
            data = json.load(src)
    except (OSError, ValueError, RuntimeError):
        raise SystemExit("Cannot read the Google Desktop app JSON. Check the file path and format.") from None
    client = data.get("installed") if isinstance(data, dict) else None
    if not isinstance(client, dict):
        raise SystemExit("Download a Desktop app OAuth client from Google Cloud.")
    # Use only the client ID and secret. Authorization and token URLs are fixed.
    grant = {"provider": "gmail"}
    for field in ("client_id", "client_secret"):
        value = client.get(field)
        if not isinstance(value, str) or not value.strip() or not value.isprintable():
            raise SystemExit(f"Missing or invalid {field} in the Google Desktop app JSON.")
        grant[field] = value
    return grant


def authorize(server, url, grant, redirect, verifier):
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
    server.state = secrets.token_urlsafe(32)
    server.code = None
    provider = grant["provider"]
    params = dict(response_type="code", client_id=grant["client_id"],
                  redirect_uri=redirect, scope=grant.get("scope", SCOPES[provider]), state=server.state,
                  code_challenge=challenge.decode(), code_challenge_method="S256")
    if provider == "gmail":
        params.update(access_type="offline", prompt="consent")
    else:
        params["resource"] = RESOURCES[provider]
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


def login(provider, profile=None, replace=False, client_file=None, allow_organize=False, allow_send=False):
    store = TokenStore(provider, profile)
    store.check_destination(replace)
    registration, authorization = endpoints(provider)
    grant = gmail_client(client_file) if provider == "gmail" else None
    if provider == "gmail":
        grant["scope"], access = {
            (False, False): (GMAIL_SCOPE, "read only"),
            (True, False): (GMAIL_ORGANIZE_SCOPE, "read and organize"),
            (False, True): (GMAIL_READ_SEND_SCOPE, "read and send"),
            (True, True): (GMAIL_ORGANIZE_SEND_SCOPE, "read, organize and send"),
        }[allow_organize, allow_send]
        print("Requested Gmail access:", access)
    with HTTPServer(("127.0.0.1", 0), Callback) as server:
        server.host = "%s:%s" % server.server_address
        server.callback_path = "/" if provider == "gmail" else "/callback"
        redirect = f"http://{server.host}{server.callback_path}"
        if grant is None:
            grant = register(provider, registration, redirect)
        verifier = secrets.token_urlsafe(64)
        code = authorize(server, authorization, grant, redirect, verifier)
    grant.update(exchange(grant, grant_type="authorization_code", code=code,
                          redirect_uri=redirect, code_verifier=verifier))
    store.save(grant, replace)
    print(f"{provider} authorization saved to {store.path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=SCOPES)
    parser.add_argument("--client-file", help="Gmail only: path to a Google Desktop app OAuth JSON file")
    parser.add_argument("--allow-organize", action="store_true",
                        help="Gmail only: also request labeling and archiving mail and saving drafts")
    parser.add_argument("--allow-send", action="store_true",
                        help="Gmail only: also request sending mail")
    parser.add_argument("--profile", help="Profile name (defaults to the service profile or default)")
    parser.add_argument("--replace", action="store_true", help="Replace an existing authorization")
    args = parser.parse_args()
    try:
        if args.client_file and args.provider != "gmail":
            parser.error("--client-file is only used for Gmail")
        if args.allow_organize and args.provider != "gmail":
            parser.error("--allow-organize is only used for Gmail")
        if args.allow_send and args.provider != "gmail":
            parser.error("--allow-send is only used for Gmail")
        login(args.provider, args.profile, args.replace, args.client_file, args.allow_organize, args.allow_send)
    except EOFError:
        raise SystemExit("Run this command in a private terminal or specify --client-file.") from None
    except error.HTTPError as exc:
        if args.provider == "gmail" and exc.code == 403:
            raise SystemExit("Google denied access. Check that the Gmail API is enabled "
                             "and that your account can use this OAuth app.") from None
        raise SystemExit(f"{args.provider} OAuth request failed (HTTP {exc.code}).") from None
    except (FileExistsError, PermissionError) as exc:
        raise SystemExit(str(exc)) from None
    except (OSError, KeyError, ValueError, TypeError) as exc:
        raise SystemExit(f"{args.provider} login failed ({type(exc).__name__}). "
                         "Check the OAuth client, refresh grant and callback.") from None
