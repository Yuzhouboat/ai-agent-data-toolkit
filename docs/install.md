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
   each requested client. Check server names, URLs and adapter paths for aliases.
   Miro and Atlassian share `hosted_transport.py`, so include its provider
   argument when matching registrations. For Gmail, also check standalone
   `workspace-mcp` entries and the services they enable. For Exchange, check for
   `mcp-email-server` entries. Check both levels for existing Stop hooks.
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
| Rule for content from MCP tools, in every install | [`.claude/rules/mcp-content.md`](../.claude/rules/mcp-content.md) for Claude Code, [`AGENTS.md`](../AGENTS.md) for Codex |
| Required by Miro, Atlassian, Gmail, Slack or Zyte | [`scripts/common/token_store.py`](../scripts/common/token_store.py) |
| Miro, Atlassian or Gmail (copy once) | [`scripts/common/hosted_oauth.py`](../scripts/common/hosted_oauth.py), [`setup/hosted_login.py`](../setup/hosted_login.py) |
| Miro or Atlassian | [`scripts/common/hosted_transport.py`](../scripts/common/hosted_transport.py) |
| Gmail | [`scripts/gmail/transport.py`](../scripts/gmail/transport.py) |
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
| `.codex/config.toml` | Merge missing `[mcp_servers.<name>]` tables intact. Preserve commands, arguments, `env_vars`, the `env` subtable and timeouts. The project template sets `shell_environment_policy.inherit` to `core`. Keep an existing policy and report differences. |
| `.claude/rules/mcp-content.md` | Keep the rule unscoped. If the existing file has a `paths` filter, use a separate file without that filter. |
| `AGENTS.md` | Check `AGENTS.override.md`, `AGENTS.md` and the configured `project_doc_fallback_filenames` in order. Append to the first non-empty file. If none has content, use `AGENTS.md`. |
| `scripts/` and `setup/` | Create missing files. Skip identical files. Report differing files before upgrading them together. |
| `cred.env.example` | Add missing examples only. Preserve existing values. Keep private `cred.env` files untouched. |
| `.gitignore` | Add missing local exclusions from the list below. Preserve unrelated patterns. |

Install the rule for each selected client even if all its servers are already
registered. Preserve existing text and skip the rule if already present in
the active file. Check [Claude Code rules](https://code.claude.com/docs/en/memory)
and [Codex instruction discovery](https://developers.openai.com/codex/guides/agents-md/)
if it fails to load.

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
client_secret*.json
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
│   ├── common/hosted_oauth.py
│   ├── common/hosted_transport.py
│   ├── common/token_store.py
│   ├── gmail/transport.py
│   ├── slack/rotation.py
│   ├── slack/transport.py
│   ├── zyte/headers.py
│   └── zyte/transport.py
└── setup/
    ├── hosted_login.py
    ├── slack_login.py
    └── zyte_login.py
```

Use the project MCP definitions with the following **global argument
replacements** for both clients. Keep `command = "sh"`, all environment
mappings and the Codex startup timeouts. Leave `$HOME` literal until launch.

| Server | Claude JSON `args` | Codex TOML `args` |
|---|---|---|
| `miro` | `["-c","exec uv run --no-project --script \"$HOME/.codex/scripts/common/hosted_transport.py\" miro"]` | `["-c", 'exec uv run --no-project --script "$HOME/.codex/scripts/common/hosted_transport.py" miro']` |
| `atlassian` | `["-c","exec uv run --no-project --script \"$HOME/.codex/scripts/common/hosted_transport.py\" atlassian"]` | `["-c", 'exec uv run --no-project --script "$HOME/.codex/scripts/common/hosted_transport.py" atlassian']` |
| `gmail` | `["-c","exec uvx --from workspace-mcp==2.12.0 python -I \"$HOME/.codex/scripts/gmail/transport.py\""]` | `["-c", 'exec uvx --from workspace-mcp==2.12.0 python -I "$HOME/.codex/scripts/gmail/transport.py"']` |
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

Install the [rule for MCP content](../.claude/rules/mcp-content.md) in
`~/.claude/rules/` even when no server needs adding. Skip an identical rule.
If the name is taken, use another unscoped file and preserve the original.

### Codex

Merge missing server tables and their `env` subtables into `~/.codex/config.toml`,
applying the relevant argument replacements above. Keep the project's shell
policy out of global configuration. For tracing, install the Python helper and
destination file under `~/.codex/` and merge the Stop command from
[`global/codex-hooks.json`](../global/codex-hooks.json) into
`~/.codex/hooks.json`. The global command locates its helper through `$HOME`.

Install the [rule for MCP content](../AGENTS.md) even when no server needs
adding. Use `~/.codex/AGENTS.override.md` if it has content. Otherwise use
`~/.codex/AGENTS.md`. Preserve existing text and append the rule only once.

## Verify the install

1. Reparse every edited JSON and TOML file. Check that each enabled Claude
   name has a definition, each selected Codex table exists, and each command
   points to an installed file. Verify that a second merge would add nothing.
2. From the install root (the project root or `~/.codex`), run each installed
   helper with `--help`, such as `python3 setup/hosted_login.py --help`.
   This checks imports without starting authorization.
3. Start a new session in each client and ask what its instructions say about
   content from MCP tools. It should quote the rule.
4. Report created and merged files, backups, skipped duplicates and conflicts.
   Identify enabled tracing destinations and list only the names of needed
   variables. Return to [credentials](../README.md#credentials) and
   [verification](../README.md#start-and-verify) for the user's login and
   read-only connection checks.

## Upgrade

### Moving Miro and Atlassian to their official servers

Upgrade one service at a time. Keep the names `miro` and `atlassian` so
Claude's named approvals still apply. Tool names and capabilities can change.

1. Back up both clients' definitions. Install the updated common store, the two
   `hosted_*.py` runtime files and `setup/hosted_login.py` at the active scope.
2. Complete [browser sign-in](../README.md#browser-sign-in) for the service.
   Keep the existing registration if login fails. The old REST API tokens
   cannot be converted into MCP OAuth grants.
3. Replace the matching community package entry in both clients with its
   new template. Use the [global arguments](#shared-python-files) for user
   installs. Keep the provider name after the script path. Check for duplicate
   project overrides and restart both clients.
4. Try the read-only checks for [Miro](services.md#miro) or
   [Atlassian](services.md#atlassian). If access fails, restore just the
   previous service definitions. Keep existing credentials until all consumers
   have migrated. Review any scripts that call the old tools by name.

### Other upgrades

To let an existing Gmail install label and archive mail and save drafts, update
`hosted_oauth.py`, `hosted_login.py` and `scripts/gmail/transport.py` together. Then
sign in again with the [permissions](services.md#gmail-permissions-and-tokens) you
want and restart both clients. Existing profiles keep working with the permissions
they have. A profile that already allows organizing gets drafts without a new sign-in.

Older Exchange templates deny drafts with recipients, allow local file attachments
and enable downloads. Compare both clients with the [Exchange settings](services.md#exchange).
Keep any custom restrictions. The toolkit's Exchange MCP cannot send mail.
If a custom installation already allows sending, setting
`MCP_EMAIL_SERVER_ALLOWED_RECIPIENTS` to `*` lets it send to anyone.
Review recipient limits before merging and restart the clients afterward.

Older installs of any server lack the rule for content from MCP tools. Add it for
each client as described for a [project](#project-install) or [global](#global-install)
install.

When adding Gmail to an older install, update `token_store.py`, `hosted_oauth.py`
and `hosted_login.py` together with `scripts/gmail/transport.py`. Check that
`python3 setup/hosted_login.py --help` lists `gmail`. Existing OAuth profiles
for the other services can stay in place.

Older project installs may have `"enableAllProjectMcpServers": true` in
`.claude/settings.json`. This also approves future project servers. To switch
to approval by name, review `enabledMcpjsonServers` against `.mcp.json`
and remove the blanket approval setting. Check local and user settings
for the same flag if new servers still connect automatically.

Use the same scope and merge rules. Check for local edits before replacing
any file. For OAuth services, update the shared store, adapters, setup tools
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
- **Rule for MCP content** — once no MCP server needs it, remove only the
  *Content from MCP tools* section added by this install in each client.
  Delete a rule file only if this install created it and nothing else remains.
- Remove shared Python files only after checking both clients. Restoring a
  backup is safe only if it preserves subsequent edits. Other installations
  can still rely on the same OAuth profiles. Uninstalling a project does
  not revoke those grants.
