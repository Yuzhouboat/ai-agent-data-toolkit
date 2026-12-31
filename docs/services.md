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

Set `ATLASSIAN_SITE_URL` to the site root, such as `https://your-site.atlassian.net`.
Set `ATLASSIAN_EMAIL` and `ATLASSIAN_API_TOKEN` for the same account. These
templates use the plain [Atlassian API token](https://id.atlassian.com/manage-profile/security/api-tokens)
flow with [mcp-atlassian](https://github.com/sooperset/mcp-atlassian)
`0.24.10` via `uvx`. The adapter configuration adds `/wiki` for Confluence.
Ask it to read a known Jira issue or Confluence page.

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

The toolkit runs [mcp-miro](https://github.com/k-jarzyna/mcp-miro) locally
with `npx -y @k-jarzyna/mcp-miro@1.0.11`. It expects a Miro REST API access
token. The [hosted Miro MCP server](https://developers.miro.com/docs/miro-mcp-server-frequently-asked-questions)
uses a separate sign-in flow.

1. Open [Your apps](https://miro.com/app/settings/user-profile/apps). If you
   cannot create an app, check **Developer Hub → Your apps** and your access
   to a [Developer team](https://developers.miro.com/docs/the-developer-team).
2. Select an existing app or [create one](https://developers.miro.com/docs/manually-create-an-app).
   Enable `boards:read` and add `boards:write` only for editing.
3. Choose **Install app and get OAuth token** and select the team that owns
   the boards. Set `MIRO_ACCESS_TOKEN` to the installation's access token.
4. Restart the agent and ask it to run `list-boards`. An empty result can mean
   the selected team has no accessible boards. For HTTP 401, check token
   validity. For HTTP 403, check scopes and team access. Repeat installation
   after changing scopes.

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
renewing. Slack renews within five minutes of expiry and Zyte within 30 seconds.

### Multiple accounts

The default profile requires no environment variables. Select another account
by using the same profile name at login and when launching the client. The
following example uses a project installation.

```sh
python3 setup/slack_login.py --profile work
export SLACK_MCP_PROFILE=work
```

This selects `slack-work.json`. For Zyte, use `setup/zyte_login.py --profile work`
and `ZYTE_MCP_PROFILE=work`. For global installs use the login scripts in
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
For Zyte, use the callback port in the Codex login flow. If it is assigned
dynamically, set up the matching forward in a second terminal before approving.
Log in separately on each machine, including EC2 instances.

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
