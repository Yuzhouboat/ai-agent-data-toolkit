#!/usr/bin/env python3
"""One-time helper: sign in to Google in a browser and print a Gmail refresh token.

Run this on a machine with a browser, once. Needs a *Desktop app* OAuth client
(Google Cloud console > personal mode onboarding, "Use this client for an AI-powered agent").

    (GMAIL_CLIENT_ID / GMAIL_CLIENT_SECRET come from the environment or cred.env)
    python3 scripts/gmail/get_refresh_token.py            # read-only (default)
    python3 scripts/gmail/get_refresh_token.py --scopes readonly compose

Then put the printed GMAIL_REFRESH_TOKEN into your private cred.env.
"""
import argparse
import base64
import hashlib
import http.server
import json
import os
import secrets
import sys
import threading
import urllib.parse
import urllib.request
import webbrowser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _credenv  # noqa: E402

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPES = {
    "readonly": "https://www.googleapis.com/auth/gmail.readonly",
    "compose": "https://www.googleapis.com/auth/gmail.compose",
    "modify": "https://www.googleapis.com/auth/gmail.modify",
    "settings": "https://www.googleapis.com/auth/gmail.settings.basic",
}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scopes", nargs="+", choices=SCOPES, default=["readonly"])
    ap.add_argument("--port", type=int, default=0, help="loopback port (default: random free port)")
    ap.add_argument("--no-browser", action="store_true", help="print the URL instead of opening a browser")
    ap.add_argument("--save", action="store_true", help="write GMAIL_REFRESH_TOKEN into cred.env instead of printing it")
    args = ap.parse_args()

    client_id = _credenv.get("GMAIL_CLIENT_ID")
    client_secret = _credenv.get("GMAIL_CLIENT_SECRET")
    if not client_id or not client_secret:
        sys.exit("Set GMAIL_CLIENT_ID and GMAIL_CLIENT_SECRET first.")

    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    result = {}
    done = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if "code" not in q and "error" not in q:
                self.send_response(404)
                self.end_headers()
                return
            result.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Done. You can close this tab and return to the terminal.")
            done.set()

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", args.port), Handler)
    redirect_uri = f"http://127.0.0.1:{server.server_port}"
    threading.Thread(target=server.serve_forever, daemon=True).start()

    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES[s] for s in args.scopes),
        "access_type": "offline",
        "prompt": "consent",  # forces a refresh_token to be issued
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": state,
    })
    print("Open this URL and approve access:\n\n" + url + "\n")
    if not args.no_browser:
        webbrowser.open(url)

    if not done.wait(timeout=300):
        sys.exit("Timed out waiting for the browser sign-in.")
    server.shutdown()

    if "error" in result:
        sys.exit(f"Authorization failed: {result['error']}")
    if result.get("state") != state:
        sys.exit("State mismatch; aborting.")

    body = urllib.parse.urlencode({
        "code": result["code"],
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
        "code_verifier": verifier,
    }).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(TOKEN_URL, data=body)) as r:
            tok = json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit(f"Token exchange failed: {e.read().decode()}")

    if "refresh_token" not in tok:
        sys.exit("No refresh_token returned. Revoke the app at https://myaccount.google.com/permissions and retry.")
    if args.save:
        _credenv.upsert({"GMAIL_REFRESH_TOKEN": tok["refresh_token"]})
        print(f"Saved GMAIL_REFRESH_TOKEN to {os.path.abspath(_credenv.path())}")
    else:
        print("Add this to your private cred.env (do not commit it):\n")
        print(f"export GMAIL_REFRESH_TOKEN='{tok['refresh_token']}'")


if __name__ == "__main__":
    main()
