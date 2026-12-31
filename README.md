# ai-agent-data-toolkit

Connect **Claude Code** and **Codex** to nine MCP servers. Install the configuration
in one project or across all your projects. Both clients can share the same
Slack and Zyte logins on a machine.

[Install](#install) · [Credentials](#credentials) · [Slack](#slack-setup) · [Zyte](#zyte-setup) · [Verify](#start-and-verify) · [Troubleshooting](#troubleshooting)

> [!WARNING]
> The supplied MLflow Stop hooks can send prompts and replies, including content
> from connected services, to **`https://mlflow.yliumono.click`** (experiment
> `yliu`, ID `2`). A global hook applies in private projects too. Review
> [tracing settings](docs/services.md#mlflow-tracing) before installing.
> To skip tracing, add **“Install MCP servers only. Omit MLflow tracing.”**
> to either request below.

## Install

### Prerequisites

For the full toolkit, install Git, Node.js **22.7.5+** with `npx`, Python
**3.11+**, [uv](https://docs.astral.sh/uv/getting-started/installation/) with
`uvx`, and your preferred coding agent. Check the terminal you will launch it from.

```sh
git --version
node --version
npx --version
python3 --version
uv --version
uvx --version
```

Slack and Zyte use POSIX file locks on a local filesystem. They target Linux
(including headless EC2 hosts) and macOS. Zyte's first login also needs the
Codex CLI, even if you use Claude Code.

### Choose one scope

| | Project (default) | Global |
|---|---|---|
| Where it applies | One repository or project folder | Every project for this OS user |
| Where to start | Open your agent in the target project | Open your agent in any folder |
| Login scripts | `<project>/setup/` | `~/.codex/setup/` for both clients |
| OAuth credentials | Shared across projects for this OS user | Same private files |

### Project install

Paste this request into your agent in the target folder.

```text
Please install https://github.com/Yuzhouboat/ai-agent-data-toolkit into this project.
Use docs/install.md in that repository. Merge with my existing settings.
```

### Global install (all projects)

```text
Please install https://github.com/Yuzhouboat/ai-agent-data-toolkit globally for my user.
Use docs/install.md in that repository. Leave project folders untouched.
```

You can name a subset, for example “Only install Slack and Zyte for Codex.”
Register each server and tracing hook once per client. Installing a second
copy in a project can cause duplicate tools or traces.

**For installing agents** — use project scope unless the user explicitly
requests global scope. Read the [file list and merge rules](docs/install.md)
from the same revision as the templates. Keep existing credentials private.

**Installing from a local copy?** Replace the GitHub URL in the request with
the absolute path to your toolkit checkout. This includes unpublished changes.
For a manual install, follow
the [project](docs/install.md#project-install) or [global](docs/install.md#global-install)
file list and merge rules.

## Credentials

Choose the setup path for each installed service. If you only use Slack and
Zyte with default profiles and no tracing, skip the environment file and go
straight to browser login.

| Service | MCP name | How to connect |
|---|---|---|
| MySQL | `mysql` | [Database credentials](docs/services.md#mysql) |
| AWS / Redshift | `aws-mcp` | [AWS profile or credentials](docs/services.md#aws-and-redshift) |
| GitHub | `github` | [Personal access token](docs/services.md#github) |
| Jira and Confluence | `atlassian` | [Atlassian site, email and API token](docs/services.md#atlassian) |
| Tableau | `tableau` | [Server, site and personal access token](docs/services.md#tableau) |
| Cloudflare | `cloudflare` | [API token](docs/services.md#cloudflare) |
| Slack | `slack` | [Browser login](#slack-setup) |
| Miro | `miro` | [Team access token](docs/services.md#miro) |
| Zyte / Scrapy Cloud | `zyte-cloud` | [Browser login](#zyte-setup) |

### Environment variables

For either install scope, keep static credentials in a private shell file such
as `~/cred.env`. If you already have one, add only the missing exports from
[cred.env.example](cred.env.example). For a new file, run this from a directory
containing the template (the project root, toolkit checkout or your home
directory if the global installer placed it there).

```sh
(umask 077 && cp -n cred.env.example "$HOME/cred.env")
chmod 600 "$HOME/cred.env"
```

Edit the private copy. Remove unused examples so empty values cannot override
existing variables. If you prefer a project-specific `./cred.env`, verify
that Git ignores it before adding secrets. Never paste credentials into chat.

In Bash or Zsh, load the trusted file **before launching the agent**.

```sh
source "$HOME/cred.env"
```

For project-specific credentials use `source ./cred.env` instead. If you use
Orca or another IDE, launch it from the prepared shell or configure its
environment. An already running IDE keeps its original environment.

### Slack setup

Use a [Slack MCP app](https://docs.slack.dev/ai/slack-mcp-server/connect-to-harnesses/)
with the MCP server enabled. Register `http://127.0.0.1:3118/callback` under
**OAuth & Permissions → Redirect URLs**. The app must issue a rotating user
token that supports renewal without a client secret.

In a private terminal, pick the command for your install scope. Skip login if
the account already works. On EC2, set up [port forwarding](docs/services.md#headless-hosts) first.

| Scope | First login |
|---|---|
| Project, from the project root | `python3 setup/slack_login.py` |
| Global, from any folder | `python3 "$HOME/.codex/setup/slack_login.py"` |

Enter the app Client ID and follow the hidden Client Secret prompt. Review the
workspace, account and [requested read permissions](docs/services.md#slack)
in your browser. The helper saves `~/.config/ai-agent-data-toolkit/slack.json`.

### Zyte setup

Skip login if Zyte already works. The helper uses an isolated Codex
configuration and requests `zapi:read` and `offline_access`.

| Scope | First login |
|---|---|
| Project, from the project root | `python3 setup/zyte_login.py` |
| Global, from any folder | `python3 "$HOME/.codex/setup/zyte_login.py"` |

Sign in to Zyte and review the permissions. The helper saves
`~/.config/ai-agent-data-toolkit/zyte.json`.

### Shared renewal for Slack and Zyte

**Log in once per service, machine, OS user and account.** Claude Code and
Codex share the resulting files, including across project installs. Each agent
caches its access token. When renewal is due, one process refreshes the token
under a file lock and the others reuse the result. No background daemon or
desktop keyring is required.

> [!IMPORTANT]
> OAuth files contain **plaintext tokens**. The directory must be private
> (`0700`) and the JSON and lock files owner-only (`0600`). Processes running
> as your user can read them. Keep them outside Git and sync folders. Log in
> separately on each machine. Copying a rotating token can break renewal.

See [profiles, EC2 login and upgrading from Keyring](docs/services.md#oauth-files)
for additional accounts and existing installations.

<a id="start"></a>

## Start and verify

Restart `claude` or `codex` from the target folder after setup. Review
project trust and MCP approval prompts. If you installed Codex tracing,
review and trust the intended Stop hook in `/hooks`.

| Check | Claude Code | Codex |
|---|---|---|
| List configured servers from the terminal | `claude mcp list` | `codex mcp list` |
| Inspect the current session | `/mcp` | `/mcp` |

A server entry alone does not establish access. Ask the agent to perform a
read-only check for an installed service. Try one of these prompts.

```text
Use the slack MCP server to search for the public channel "general". Do not send messages.
```

```text
Use zyte-cloud to list my Scrapy Cloud projects. Do not start a job.
```

## Troubleshooting

| Symptom | First check |
|---|---|
| Server missing or duplicated | Check the active client and installation scope. Restart the agent from the target folder. |
| Missing environment variables | Source the private file in the launch shell, then restart the agent or IDE. |
| Slack or Zyte cannot start | Check the [runtime file list](docs/install.md#source-files), including `scripts/common/token_store.py`. |
| OAuth file already exists | Reuse it, select a different profile, or use `--replace` to reauthorize that account. |
| Login fails on a remote host | Check [callback forwarding](docs/services.md#headless-hosts) and the registered port. |
| No traces or duplicate traces | Check the [destination, credentials and hooks](docs/services.md#mlflow-tracing) at both scopes. |

<a id="whats-included"></a>

## Project guide

- [Installation and upgrades](docs/install.md) covers file merging, backups,
  [verification](docs/install.md#verify-the-install) and [removal](docs/install.md#remove-an-install).
- [Service reference](docs/services.md) covers authentication, profiles and
  troubleshooting for each integration.
- [`setup/`](setup/) contains first-login helpers. [`scripts/`](scripts/)
  contains the runtime adapters and shared token store. [`tests/`](tests/)
  is for development only.

Run the tests from the toolkit checkout with Python 3.11+ and uv. The tests
use fixtures and local callbacks. They do not require service credentials.

```sh
uv run --no-project --with mcp==1.30.0 python -m unittest discover -s tests
```
