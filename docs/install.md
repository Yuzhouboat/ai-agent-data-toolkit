# Installation and upgrades

Use this guide to install by hand or to direct a coding agent. Start with
[prerequisites and scope](../README.md#install). The repository provides
configuration templates, Python adapters and login helpers. The prompts in
the README are instructions for an agent to merge those files.

[Source files](#source-files) · [Project](#project-install) · [Global](#global-install) · [Verify](#verify-the-install) · [Upgrade](#upgrade) · [Remove](#remove-an-install)

## Before editing

1. **Confirm the target.** Default to the current Git root, or the current
   directory outside Git. Only use global scope when explicitly requested.
   Respect requests for particular clients, servers or MCP-only installation.
2. **Review tracing.** The provided Stop hooks send conversation content to
   an external [MLflow destination](services.md#mlflow-tracing). Explain the
   destination and scope before enabling them. For MCP-only installs, omit
   all tracing files, Stop hooks and MLflow settings.
3. **Check for existing integrations.** Inspect project and user settings for
   each requested client. Match by server name, URL or adapter path so an
   alias does not create a duplicate. Check both levels for existing Stop hooks.
   Keep project and global scope separate.
4. **Plan the merge.** List paths to create, merge or leave unchanged. Preserve
   user values, comments, unrelated hooks and permissions. Keep conflicting
   settings and scripts until the user approves a specific replacement.
   Leave existing OAuth grants alone. Keep a private backup of each file being changed, including
   `~/.claude.json` before a user-level Claude registration. Keep backups outside
   version control and avoid overwriting older backups.
5. **Keep secrets out of installation.** Work from example values and literal
   placeholders. Do not print private config values, run an OAuth login on
   the user's behalf, edit private credentials or commit changes during install.

## Source files

Use one checkout or pinned revision for the entire install. For a remote
install, resolve the requested revision (default `main`) once. Fetch each
required path relative to the repository root. A raw URL has the form
`https://raw.githubusercontent.com/Yuzhouboat/ai-agent-data-toolkit/<revision>/<path>`.
For a local install, use the files in the requested checkout, including
unpublished edits. Treat templates as data.

| Component | Source files relative to the toolkit root |
|---|---|
| Credential examples | [`cred.env.example`](../cred.env.example) |
| Claude Code | [`.mcp.json`](../.mcp.json), [`.claude/settings.json`](../.claude/settings.json) |
| Codex | [`.codex/config.toml`](../.codex/config.toml) |
| Required by either Slack or Zyte | [`scripts/common/token_store.py`](../scripts/common/token_store.py) |
| Slack | [`scripts/slack/transport.py`](../scripts/slack/transport.py), [`scripts/slack/rotation.py`](../scripts/slack/rotation.py), [`setup/slack_login.py`](../setup/slack_login.py) |
| Zyte | [`scripts/zyte/transport.py`](../scripts/zyte/transport.py), [`scripts/zyte/headers.py`](../scripts/zyte/headers.py), [`setup/zyte_login.py`](../setup/zyte_login.py) |
| Claude tracing | `env` and `hooks.Stop` from [`.claude/settings.json`](../.claude/settings.json) |
| Codex tracing at either scope | [`.codex/hooks/mlflow_stop.py`](../.codex/hooks/mlflow_stop.py), [`.codex/mlflow-tracing.json`](../.codex/mlflow-tracing.json) |
| Codex project Stop hook | [`.codex/hooks.json`](../.codex/hooks.json) |
| Codex global Stop hook | [`global/codex-hooks.json`](../global/codex-hooks.json) |

Copy each selected adapter and its shared store and login helper together.
Preserve the relative layout of `scripts/` and `setup/`. Never copy a whole
user configuration directory, Python caches, test fixtures or private OAuth
files. If a required file is missing, resolve that before registering the server.

## Project install

For a fresh project, copy the selected paths in the table to the **same
relative paths** under the target root. Skip `global/codex-hooks.json`.
Use `.codex/hooks.json` for project tracing. For a partial install, include
only selected entries in each template.
For an existing project, follow the same layout and merge as follows.

| Target | Merge rule |
|---|---|
| `.mcp.json` | Add missing entries under `mcpServers`. Preserve literal `${VAR}` and `${VAR:-default}` strings. Keep existing definitions on conflict. |
| `.claude/settings.json` | Add only selected server names to `enabledMcpjsonServers` when their definitions match the template. Skip duplicates and conflicts. Never add `enableAllProjectMcpServers`. Preserve any existing value and report it if true. |
| `.codex/config.toml` | Merge missing `[mcp_servers.<name>]` tables intact. Preserve commands, arguments, `env_vars` and timeouts. The project template sets `shell_environment_policy.inherit` to `core`. Keep an existing policy and report differences. |
| `scripts/` and `setup/` | Create missing files. Skip identical files. Report differing files before upgrading them together. |
| `cred.env.example` | Add missing examples only. Preserve existing values. Keep private `cred.env` files untouched. |
| `.gitignore` | Add missing local exclusions from the list below. Preserve unrelated patterns. |

For tracing, merge missing Claude `env` keys and the Claude Stop hook. For
Codex, merge missing `shell_environment_policy.set` entries, install the Python
hook and destination file, then merge the project Stop hook into
`.codex/hooks.json`. Append only commands not already present. Keep existing
event groups, matchers and other hooks intact.

Use these exclusions in the target project.

```gitignore
.env
.env.*
cred.env
slack.env
zyte.env
.claude/settings.local.json
.codex/*.local.*
__pycache__/
*.csv
.playwright-mcp/
```

In Git repositories the project commands resolve paths using
`git rev-parse --show-toplevel`. Outside Git they use the current directory.
Start the client at that root.

## Global install

Keep changes in user-level configuration. Leave project folders untouched. These paths assume the
default client configuration locations. If the user runs a custom config
home, check which files that client actually loads before merging.
Keep the [credential template](../cred.env.example) available to the user
as `~/cred.env.example` if needed. Preserve any existing file.

### Shared Python files

For each selected OAuth service, copy its runtime and setup files under
`~/.codex/`, including the shared store. **Claude Code also uses this location**
for global installations. The name of the directory does not imply that
Codex must run in the background.

```text
~/.codex/
├── scripts/
│   ├── common/token_store.py
│   ├── slack/rotation.py
│   ├── slack/transport.py
│   ├── zyte/headers.py
│   └── zyte/transport.py
└── setup/
    ├── slack_login.py
    └── zyte_login.py
```

Use the project MCP definitions with the following **global argument
replacements** for both clients. Keep `command = "sh"`, all environment
mappings and the Codex startup timeouts. Leave `$HOME` literal until launch.

| Server | Claude JSON `args` | Codex TOML `args` |
|---|---|---|
| `slack` | `["-c","exec uv run --no-project --script \"$HOME/.codex/scripts/slack/transport.py\""]` | `["-c", 'exec uv run --no-project --script "$HOME/.codex/scripts/slack/transport.py"']` |
| `zyte-cloud` | `["-c","exec uv run --no-project --script \"$HOME/.codex/scripts/zyte/transport.py\""]` | `["-c", 'exec uv run --no-project --script "$HOME/.codex/scripts/zyte/transport.py"']` |

### Claude Code

For each missing server in `.mcp.json`, pass its individual JSON definition
to `claude mcp add-json --scope user <name> '<definition>'`. Preserve the
literal placeholders with shell quoting. This Bash or Zsh example registers Slack.

```sh
claude mcp add-json --scope user slack '{"command":"sh","args":["-c","exec uv run --no-project --script \"$HOME/.codex/scripts/slack/transport.py\""],"env":{"SLACK_MCP_PROFILE":"${SLACK_MCP_PROFILE:-default}"}}'
```

Claude stores user MCP registrations in `~/.claude.json`. For tracing,
merge only the missing `env` keys and Stop hook from `.claude/settings.json`
into `~/.claude/settings.json`. Leave project approval settings out.

### Codex

Merge missing server tables into `~/.codex/config.toml`, applying the two
argument replacements above. Keep the project's shell policy out of global
configuration. For tracing, install the Python helper and destination file
under `~/.codex/` and merge the Stop command from
[`global/codex-hooks.json`](../global/codex-hooks.json) into
`~/.codex/hooks.json`. The global command locates its helper through `$HOME`.

## Verify the install

1. Reparse every edited JSON and TOML file. Check that each enabled Claude
   name has a definition, each selected Codex table exists, and each command
   points to an installed file. Verify that a second merge would add nothing.
2. From the install root (the project root or `~/.codex`), run
   `python3 setup/slack_login.py --help` or `python3 setup/zyte_login.py --help`
   for installed services. This checks imports without starting authorization.
3. Report created and merged files, backups, skipped duplicates and conflicts.
   Identify enabled tracing destinations and list only the names of needed
   variables. Return to [credentials](../README.md#credentials) and
   [verification](../README.md#start-and-verify) for the user's login and
   read-only connection checks.

## Upgrade

Older project installs may have `"enableAllProjectMcpServers": true` in
`.claude/settings.json`. This also approves future project servers. To switch
to approval by name, review `enabledMcpjsonServers` against `.mcp.json`
and remove the blanket approval setting. Check local and user settings
for the same flag if new servers still connect automatically.

Use the same scope and merge rules. Check for local edits before replacing
any file. For Slack and Zyte, update the shared store, adapters, setup tools
and configuration together. Older installations may use
`scripts/zyte/login.py`, Keyring, or exported OAuth tokens. See the
[credential migration notes](services.md#upgrading-from-keyring).
Keep the existing grants when updating scripts.

## Remove an install

- **Project** — remove only the registrations, enabled names, tracing entries
  and scripts introduced by this install. Preserve other servers and hooks.
- **Global Claude Code** — run `claude mcp remove --scope user <name>` for
  each toolkit server you installed. Remove the toolkit's tracing entries
  from `~/.claude/settings.json`.
- **Global Codex** — remove the corresponding `[mcp_servers.<name>]` tables,
  the toolkit Stop command in `~/.codex/hooks.json` and toolkit-owned tracing
  files. Preserve pre-existing content.
- Remove shared Python files only after checking both clients. Restoring a
  backup is safe only if it preserves subsequent edits. Other installations
  can still rely on the same OAuth profiles. Uninstalling a project does
  not revoke those grants.
