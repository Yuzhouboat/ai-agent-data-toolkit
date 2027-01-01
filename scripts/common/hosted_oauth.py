"""Token exchange and renewal for the official hosted MCP services."""
import json
import time
from urllib import parse, request

RESOURCES = {
    "miro": "https://mcp.miro.com/",
    "atlassian": "https://mcp.atlassian.com/v2/mcp",
}
TOKEN_URLS = {
    "miro": "https://mcp.miro.com/token",
    "atlassian": "https://auth.atlassian.com/oauth/token",
}


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(url, data=None, content_type=None):
    headers = {"User-Agent": "ai-agent-data-toolkit/1.0", "Accept": "application/json"}
    if content_type:
        headers["Content-Type"] = content_type
    req = request.Request(url, data=data, headers=headers)
    with request.build_opener(NoRedirect).open(req, timeout=20) as response:
        result = json.load(response)
    if not isinstance(result, dict) or "error" in result:
        raise ValueError("Invalid OAuth response")
    return result


def exchange(grant, **params):
    provider = grant["provider"]
    form = dict(params, client_id=grant["client_id"], resource=RESOURCES[provider])
    if provider == "miro":
        form["client_secret"] = grant["client_secret"]
    started = int(time.time())
    data = fetch(TOKEN_URLS[provider], parse.urlencode(form).encode(),
                 "application/x-www-form-urlencoded")
    access_token = data.get("access_token")
    if (str(data.get("token_type", "")).lower() != "bearer"
            or not isinstance(access_token, str) or not access_token.isascii()
            or not access_token.isprintable() or not access_token or " " in access_token):
        raise ValueError("Invalid OAuth bearer token")
    refresh_token = data.get("refresh_token", grant.get("refresh_token"))
    if not refresh_token:
        raise ValueError("Missing refresh token")
    lifetime = data.get("expires_in")
    if not str(lifetime).isascii() or not str(lifetime).isdecimal():
        raise ValueError("Invalid OAuth token lifetime")
    expires_at = started + int(lifetime)
    if expires_at <= time.time():
        raise ValueError("Expired access token")
    return dict(access_token=access_token, refresh_token=refresh_token, expires_at=expires_at)


def refresh(grant):
    return exchange(grant, grant_type="refresh_token", refresh_token=grant["refresh_token"])
