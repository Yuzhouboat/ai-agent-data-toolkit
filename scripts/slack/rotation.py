"""Refresh a Slack user grant and verify the account on each renewal."""
import json
from pathlib import Path
import sys
import time
from urllib import parse, request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
from token_store import TokenStore

TOKEN_URL = "https://slack.com/api/oauth.v2.user.access"
MARGIN = 300


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def refresh(grant):
    form = parse.urlencode({
        "client_id": grant["client_id"],
        "grant_type": "refresh_token",
        "refresh_token": grant["refresh_token"],
    }).encode()
    started = int(time.time())
    with request.build_opener(NoRedirect).open(TOKEN_URL, form, timeout=20) as response:
        data = json.load(response)
    return token_fields(data, started, grant)


def token_fields(data, started, grant):
    if not data.get("ok") or not data.get("access_token") or not data.get("refresh_token"):
        raise RuntimeError("Slack refresh failed. Renew your user authorization.")
    renewed = dict(access_token=data["access_token"], refresh_token=data["refresh_token"],
                   expires_at=started + int(data["expires_in"]))
    # Pin identity on the first response that provides it, and retain it on later refreshes.
    for field, value in (("user_id", data.get("user_id")),
                         ("team_id", (data.get("team") or {}).get("id"))):
        if value and grant.get(field) and value != grant[field]:
            raise RuntimeError("Unexpected Slack account during refresh")
        if value or grant.get(field):
            renewed[field] = value or grant[field]
    return renewed


store = TokenStore("slack")


def access_token():
    return store.access_token(refresh, margin=MARGIN)
