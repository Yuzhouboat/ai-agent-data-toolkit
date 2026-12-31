"""Refresh the Zyte grant against the issuer's verified OAuth endpoint."""
import json
from pathlib import Path
import re
import sys
import time
from urllib import error, parse, request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
from token_store import TokenStore

AUTH = "https://auth.app.zyte.com"
store = TokenStore("zyte")


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(url, data=None):
    req = request.Request(url, data=data, headers={"User-Agent": "codex-zyte-helper/1.0"})
    with request.build_opener(NoRedirect).open(req, timeout=8) as response:
        return json.load(response)


def access_token():
    return store.access_token(refresh, margin=30)


def refresh(values):
    issuer = values["issuer"]
    suffix = issuer.removeprefix(AUTH)
    if not re.fullmatch(r"/v1/apps/agentic/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+", suffix):
        raise ValueError("Unknown issuer")
    meta = fetch(AUTH + "/.well-known/oauth-authorization-server" + suffix)
    endpoint = meta["token_endpoint"]
    if meta["issuer"] != issuer or endpoint != AUTH + "/oauth2" + suffix + "/token":
        raise ValueError("Unexpected issuer metadata")
    form = parse.urlencode(dict(grant_type="refresh_token", client_id=values["client_id"],
                                refresh_token=values["refresh_token"])).encode()
    start = int(time.time())
    result = fetch(endpoint, form)
    return dict(access_token=result["access_token"],
                expires_at=start + int(result["expires_in"]),
                refresh_token=result.get("refresh_token") or values["refresh_token"])


# Compatibility for already-running transports that still call this file.
def main():
    if sys.stdout.isatty():
        raise RuntimeError("Do not display authorization headers")
    token = access_token()
    print(json.dumps({"Authorization": "Bearer " + token}))


if __name__ == "__main__":
    try:
        main()
    except error.HTTPError as exc:
        sys.exit(f"Zyte authorization failed (HTTP {exc.code})")
    except Exception as exc:
        sys.exit(f"Zyte authorization failed ({type(exc).__name__})")
