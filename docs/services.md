# Service reference

[Back to installation](../README.md#install) · [Environment variables](../README.md#environment-variables) · [OAuth files](#oauth-files) · [MLflow tracing](#mlflow-tracing)

The names below match [Claude Code](../.mcp.json) and [Codex](../.codex/config.toml).
Use the [credential template](../cred.env.example) in a private terminal.
Restart the agent or parent IDE after changing its launch environment.
Check access with a read-only request before trying a write or a paid job.

## MySQL

Set `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_DATABASE`, `MYSQL_USER` and
`MYSQL_PASSWORD`. The template defaults to `localhost` and port `3306`.
Both clients use the MySQL preset of `@toolbox-sdk/server@latest` via `npx`.
Ask for the current database name. If the connection fails, check network
access from the machine running the agent and the database user's grants.

## AWS and Redshift

Use an existing AWS profile (`AWS_PROFILE`) or an access key pair
(`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`). Include `AWS_SESSION_TOKEN`
for temporary credentials. Codex also forwards `AWS_REGION`,
`AWS_DEFAULT_REGION`, `AWS_CONFIG_FILE` and `AWS_SHARED_CREDENTIALS_FILE`.

Both clients start `mcp-proxy-for-aws@1.6.3` with
`https://aws-mcp.us-east-1.api.aws/mcp`. Check the AWS identity and intended
region. Redshift data access depends on the permissions of that identity and
database user.

## GitHub

Set `GITHUB_PERSONAL_ACCESS_TOKEN` for the repositories the agent needs.
Both clients send a bearer token to `https://api.githubcopilot.com/mcp/`.
Ask for metadata about a known repository. For a private repository, check
the token's repository access and any organization approval requirements.

## Atlassian

Use [browser sign-in](../README.md#browser-sign-in) for the
[official Atlassian MCP v2 server](https://support.atlassian.com/atlassian-ai-gateway/docs/how-to-upgrade-from-atlassian-mcp-v1-to-atlassian-mcp-v2/)
at `https://mcp.atlassian.com/v2/mcp`. Choose your work account and the site
that contains the Jira projects and Confluence spaces you need. The helper
requests account information, offline access, and read, search and write
scopes for Jira and Confluence. Check the consent screen before approving.

Ask the agent to list accessible sites with `getAccessibleAtlassianResources`
and read a known issue or page on the intended site. A successful handshake
alone does not establish access. The [v2 tools](https://support.atlassian.com/atlassian-ai-gateway/docs/supported-tools/)
include `discover` and `executeRead` for operations outside the primary list.
If sign-in is blocked, check the organization's [OAuth redirect policy](https://support.atlassian.com/rovo/kb/fix-oauth-consent-block-for-atlassian-rovo-mcp-server-in-atlassian-cloud/)
for the loopback address shown by the helper. If sign-in succeeds but a
read fails, check site permissions and the organization's IP allowlist.
The adapter needs no site URL, account email or API token in `cred.env`.

## Tableau

The templates use [Tableau MCP](https://tableau.github.io/tableau-mcp/docs/getting-started)
`6.0.4` via `npx` and default to personal access token authentication.

| Launch variable | Value | Server variable |
|---|---|---|
| `TABLEAU_SERVER` | Tableau Cloud pod URL or Tableau Server URL | `SERVER` |
| `TABLEAU_SITE_NAME` | Site Content URL. Use an empty string for the default Tableau Server site. | `SITE_NAME` |
| `TABLEAU_PAT_NAME` | Name assigned to the token | `PAT_NAME` |
| `TABLEAU_PAT_VALUE` | Token secret | `PAT_VALUE` |
| `TABLEAU_AUTH` | Optional. Defaults to `pat`. | `AUTH` |

Create a token in your Tableau account settings. Ask the agent to list a
workbook you can access. If authentication fails, check the site Content URL,
the token **name** and the expiry of the token.

## Cloudflare

Create an [API token](https://dash.cloudflare.com/profile/api-tokens) limited
to the resources and operations the agent needs. Set `CLOUDFLARE_API_TOKEN`.
The templates send it as a bearer token to `https://mcp.cloudflare.com/mcp`.
Ask for a known zone or account covered by the token.

## Miro

Use [browser sign-in](../README.md#browser-sign-in) for the
[official Miro MCP server](https://developers.miro.com/docs/connecting-to-miro-mcp)
at `https://mcp.miro.com/`. The helper requests `boards:read` and `boards:write`.
Review the permissions and choose the team that owns your boards. There is
no developer app to create or REST API token to export.

Verify [board access](https://developers.miro.com/docs/miro-mcp-tools) by
searching for a known board title with `content_search` and reading its
overview with `canvas_search`. If `space_list` returns `Access forbidden`,
check [Spaces availability and permissions](https://help.miro.com/hc/en-us/articles/21040490154898-Spaces)
separately. Board search and reading can still work.

Miro [keeps one active MCP connection](https://developers.miro.com/docs/miro-mcp-server-faq-and-troubleshooting).
Signing in to a different team or client can disconnect the previous one,
even across machines or local profiles. Reuse the shared login for both
clients. On Enterprise plans, an admin may need to enable MCP for the team.

## Slack

Follow [Slack setup](../README.md#slack-setup) in the README. The toolkit
connects to `https://mcp.slack.com/mcp` independently of the ChatGPT Slack
connector. It uses [Slack user OAuth](https://docs.slack.dev/reference/methods/oauth.v2.user.access/)
with PKCE. The helper listens on `127.0.0.1:3118` for up to five minutes and
checks callback state. It requests these user scopes.

| Purpose | Scopes |
|---|---|
| Read public channel metadata and history | `channels:read`, `channels:history` |
| Search public messages | `search:read.public` |
| Find workspace members | `users:read`, `search:read.users` |

Review the actual Slack consent screen. The helper requests no message
writes, DMs or private-channel scopes. Enter the app secret only at the
hidden prompt for a confidential client. Leave it empty for a public
[PKCE client](https://docs.slack.dev/authentication/using-pkce/). The secret
is never written to the grant file.

If the browser reports a redirect mismatch, check the exact registered URL
`http://127.0.0.1:3118/callback`. Check that port 3118 is free. If the
response has no refresh token, the helper stops. Check that the app permits
a rotating user grant that can renew without a client secret.

## Zyte

Follow [Zyte setup](../README.md#zyte-setup). The helper starts
`codex mcp login` in a temporary Codex home with a file-backed credential
store. It validates the server and OAuth issuer before saving the grant.
The runtime connects to `https://mcp.zyte.com/v1/mcp`. For a failed login,
check that `codex` is on the terminal's PATH and that the intended account
has access to the Scrapy Cloud organization.

## OAuth files

The default files live under `~/.config/ai-agent-data-toolkit/` on Linux and
macOS. Each profile has a plaintext JSON grant and an empty lock file.
The runtime checks ownership and permissions. Inspect file metadata without
printing tokens.

```sh
ls -ld "$HOME/.config/ai-agent-data-toolkit"
ls -l "$HOME/.config/ai-agent-data-toolkit"
```

Expect `drwx------` for the directory and `-rw-------` for the files.
Use a local home directory. The store rejects symlinks and hard-linked
credentials. Keep lock files in place while agents are running. The adapters
check for changes between requests and replace the JSON atomically when
renewing. On a request, Slack renews within five minutes of expiry, Atlassian
within one minute and Zyte within 30 seconds. Miro renews on the first
request at or after expiry. An early Miro refresh can rotate the refresh
token while leaving the original expiry in place.

Miro and Atlassian use dynamic client registration and a browser authorization
code with PKCE. The helper listens on an ephemeral `127.0.0.1` port for up to
ten minutes and checks the callback state. The relay forwards confirmation
requests to the client and reports HTTP failures without replaying the operation.

### Miro and Atlassian grant fields

Both agents use the same file for each service and profile. Default profiles
need no entries in `cred.env`. Keep the JSON files private.

| Field | `miro.json` | `atlassian.json` |
|---|---|---|
| `provider` | `miro` | `atlassian` |
| `client_id` | Registered client ID | Registered client ID |
| `client_secret` | Required for token exchange and renewal | Omitted for this public client |
| `access_token` | Bearer token for Miro MCP | Bearer token for Atlassian MCP v2 |
| `refresh_token` | Latest Miro refresh token | Latest Atlassian refresh token |
| `expires_at` | Access token expiry in Unix seconds | Access token expiry in Unix seconds |

The store calculates `expires_at` from the provider's `expires_in` response.
It treats token strings as opaque and saves a replacement refresh token
when the provider issues one. Each `.lock` file stays empty and coordinates
concurrent renewals. A revoked or expired refresh grant requires a new sign-in.

### Multiple accounts

The default profile requires no environment variables. Select another account
by using the same profile name at login and when launching the client. The
following example uses a project installation.

```sh
python3 setup/slack_login.py --profile work
export SLACK_MCP_PROFILE=work
```

This selects `slack-work.json`. Use `--profile work` with the corresponding
[login command](../README.md#browser-sign-in) and set `MIRO_MCP_PROFILE`,
`ATLASSIAN_MCP_PROFILE` or `ZYTE_MCP_PROFILE` to `work` for the other services.
For global installs use the login scripts in
`~/.codex/setup/`. Profile names accept 1–64 ASCII letters, digits, underscores
or hyphens. If a grant expired or was revoked, use the same login command with
`--replace`. Replacing a profile affects every agent using it.

### Headless hosts

Run setup **on the machine that runs the agent**. Forward the callback port
to that machine from a computer with a browser. For Slack, replace the SSH
destination in this example with your host and keep the connection open.

```sh
ssh -L 127.0.0.1:3118:127.0.0.1:3118 user@host
```

Run the Slack helper in the remote shell. If a browser cannot open there,
use the printed authorization URL in your local browser. Keep the URL private.
For Miro or Atlassian, use the port shown by the helper. For Zyte, use the
callback port in the Codex login flow. When assigned dynamically, set up
the matching forward in a second terminal before approving. For Miro, keep
the [single active connection](#miro) limitation in mind.

### Upgrading from Keyring

The file-based adapters read local JSON grants. A previous refresh token
left in an environment variable can already be stale. Do not copy it into
a new JSON file.

1. Update every active project and global copy of the affected adapter,
   including the common store and login helper. Check both clients for
   registrations that still point to old scripts.
2. If you already have a working private JSON file, reuse it. Otherwise run
   [Slack login](../README.md#slack-setup) or [Zyte login](../README.md#zyte-setup).
3. Restart both clients and verify access. Retire only the old
   `SLACK_MCP_*` and `ZYTE_MCP_*` OAuth exports. Keep any chosen profile
   variables and unrelated API keys. A stale keyring record cannot reliably
   restore a grant after rotation.

## MLflow tracing

The bundled Stop hooks can send conversation content to
`https://mlflow.yliumono.click`, experiment `yliu` (ID `2`). For example, the
[Codex helper](../.codex/hooks/mlflow_stop.py) reads the last user prompt
from the session transcript and passes it and the assistant's final message
to the MLflow notify hook. Output from connected services may appear in
conversation traces. Review the destination before enabling hooks.

| Setting | Project | Global |
|---|---|---|
| Claude environment and Stop hook | `.claude/settings.json` | `~/.claude/settings.json` |
| Codex destination | `.codex/mlflow-tracing.json` | `~/.codex/mlflow-tracing.json` |
| Codex Stop hook | `.codex/hooks.json` | `~/.codex/hooks.json` |
| Codex Python helper | `.codex/hooks/mlflow_stop.py` | `~/.codex/hooks/mlflow_stop.py` |

- Set `MLFLOW_TRACKING_USERNAME` and `MLFLOW_TRACKING_PASSWORD` in the launch
  environment when authentication is required. Keep secrets out of hooks.
- To change the destination, edit Claude's `MLFLOW_TRACKING_URI`,
  `MLFLOW_EXPERIMENT_ID` and `MLFLOW_EXPERIMENT_NAME`, plus Codex's
  `trackingUri` and `experimentId`. Keep the project Codex
  `[shell_environment_policy.set]` values consistent.
- If Codex traces are missing, check project trust and the Stop hook in
  `/hooks`. The Python helper reports failures without printing the transcript.
- To disable tracing, omit the toolkit's Stop hooks during installation or
  remove just those commands at the active scope. Check both scopes for
  duplicates. Claude also has `MLFLOW_CLAUDE_TRACING_ENABLED` in its settings.
