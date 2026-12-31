"""Authorize Slack MCP once and save the user grant in the private OAuth directory."""
import argparse
import base64
import getpass
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import secrets
import sys
import time
from urllib import error, parse, request
import warnings
import webbrowser

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "slack"))
from rotation import TOKEN_URL, TokenStore, token_fields

AUTHORIZE = "https://slack.com/oauth/v2_user/authorize"
ADDRESS = ("127.0.0.1", 3118)
SCOPES = ("channels:history", "channels:read", "users:read",
          "search:read.public", "search:read.users")


class Callback(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass  # Request URLs contain the OAuth code.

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
        self.wfile.write(b"Return to your terminal to check the login result.")


def authorize(client_id, verifier):
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
    with HTTPServer(ADDRESS, Callback) as server:
        server.host = "%s:%s" % server.server_address
        server.state = secrets.token_urlsafe(32)
        server.code = None
        redirect = f"http://{server.host}/callback"
        url = AUTHORIZE + "?" + parse.urlencode(dict(
            response_type="code", client_id=client_id, scope=",".join(SCOPES),
            redirect_uri=redirect, state=server.state,
            code_challenge=challenge, code_challenge_method="S256"))
        print("Review the read-only Slack permissions in your browser.")
        if not webbrowser.open(url):
            print("Open this URL in a browser on this computer:", url)
        deadline = time.monotonic() + 300
        while server.code is None:
            server.timeout = deadline - time.monotonic()
            if server.timeout <= 0:
                raise SystemExit("Timed out waiting for Slack authorization.")
            server.handle_request()
        if not server.code:
            raise SystemExit("Slack authorization was declined or incomplete.")
        return server.code, redirect


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def exchange(client_id, client_secret, code, redirect, verifier):
    form = dict(grant_type="authorization_code", client_id=client_id, code=code,
                redirect_uri=redirect, code_verifier=verifier)
    if client_secret:
        form["client_secret"] = client_secret
    opener = request.build_opener(NoRedirect)
    started = int(time.time())
    with opener.open(TOKEN_URL, parse.urlencode(form).encode(), timeout=20) as response:
        data = json.load(response)
    if not isinstance(data, dict) or not data.get("ok"):
        raise SystemExit("Slack denied the code exchange. Check the app credentials and redirect URL.")
    if not data.get("refresh_token"):
        raise SystemExit("Slack did not issue a refresh token. Check desktop OAuth settings.")
    return dict(token_fields(data, started, {}), client_id=client_id)


def login(client_id=None, profile=None, replace=False):
    store = TokenStore("slack", profile)
    store.check_destination(replace)
    if not client_id:
        client_id = input("Slack app Client ID: ").strip()
    if not client_id or not client_id.isprintable():
        raise SystemExit("Missing or invalid Slack Client ID.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        secret = getpass.getpass("Slack Client Secret (leave empty for a public PKCE client): ")
    verifier = secrets.token_urlsafe(64)
    code, redirect = authorize(client_id, verifier)
    grant = exchange(client_id, secret, code, redirect, verifier)
    store.save(grant, replace)
    print(f"Slack authorization saved to {store.path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", help="Profile name (defaults to SLACK_MCP_PROFILE or default)")
    parser.add_argument("--replace", action="store_true", help="Replace an existing authorization")
    parser.add_argument("--client-id", help="Slack app Client ID (prompted if omitted)")
    args = parser.parse_args()
    try:
        login(args.client_id, args.profile, args.replace)
    except (EOFError, getpass.GetPassWarning):
        raise SystemExit("Run this command in a private interactive terminal.") from None
    except error.HTTPError as exc:
        raise SystemExit(f"Slack code exchange failed (HTTP {exc.code}).") from None
    except (FileExistsError, PermissionError) as exc:
        raise SystemExit(str(exc)) from None
    except (OSError, KeyError, ValueError, RuntimeError) as exc:
        raise SystemExit(f"Slack login failed ({type(exc).__name__}). Check the app and port 3118.") from None
