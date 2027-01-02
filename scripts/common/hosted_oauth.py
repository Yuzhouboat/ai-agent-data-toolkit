"""Token exchange and renewal for hosted MCP services and Google OAuth."""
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
    "gmail": "https://oauth2.googleapis.com/token",
}
GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
GMAIL_ORGANIZE_SCOPE = (GMAIL_SCOPE + " https://www.googleapis.com/auth/gmail.labels"
                        " https://www.googleapis.com/auth/gmail.modify")
GMAIL_READ_SEND_SCOPE = GMAIL_SCOPE + " https://www.googleapis.com/auth/gmail.send"
GMAIL_ORGANIZE_SEND_SCOPE = GMAIL_ORGANIZE_SCOPE + " https://www.googleapis.com/auth/gmail.send"
GMAIL_SCOPES = (GMAIL_SCOPE, GMAIL_ORGANIZE_SCOPE, GMAIL_READ_SEND_SCOPE, GMAIL_ORGANIZE_SEND_SCOPE)
GMAIL_PROFILE = "https://gmail.googleapis.com/gmail/v1/users/me/profile?fields=emailAddress"


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(url, data=None, content_type=None, *, access_token=None):
    headers = {"User-Agent": "ai-agent-data-toolkit/1.0", "Accept": "application/json"}
    if content_type:
        headers["Content-Type"] = content_type
    if access_token:
        headers["Authorization"] = "Bearer " + access_token
    req = request.Request(url, data=data, headers=headers)
    with request.build_opener(NoRedirect).open(req, timeout=20) as response:
        result = json.load(response)
    if not isinstance(result, dict) or "error" in result:
        raise ValueError("Invalid OAuth response")
    return result


def exchange(grant, **params):
    provider = grant["provider"]
    form = dict(params, client_id=grant["client_id"])
    if provider in RESOURCES:
        form["resource"] = RESOURCES[provider]
    if provider in ("miro", "gmail"):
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
    update = dict(access_token=access_token, refresh_token=refresh_token, expires_at=expires_at)
    if provider == "gmail":
        # A refresh response may omit an unchanged scope. A new login must prove it.
        expected = grant["scope"]
        if expected not in GMAIL_SCOPES:
            raise ValueError("Unsupported Gmail permissions")
        actual = data.get("scope", expected if params["grant_type"] == "refresh_token" else None)
        if not isinstance(actual, str) or set(actual.split()) != set(expected.split()):
            raise ValueError("Google did not grant exactly the requested Gmail permissions")
        account = fetch(GMAIL_PROFILE, access_token=access_token).get("emailAddress")
        if not account or account != grant.get("email", account):
            raise ValueError("Missing or unexpected Gmail account")
        update.update(email=account, scope=expected)
    return update


def refresh(grant):
    return exchange(grant, grant_type="refresh_token", refresh_token=grant["refresh_token"])
