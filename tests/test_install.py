"""Check the documented installation against the templates, without user credentials."""
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text()
INSTALL = (ROOT / "docs/install.md").read_text()
PROMPTS = re.findall(r"````text\n(.*?)````", README, re.S)
CLAUDE = json.loads((ROOT / ".mcp.json").read_text())["mcpServers"]
CODEX = tomllib.loads((ROOT / ".codex/config.toml").read_text())["mcp_servers"]


class InstallTests(unittest.TestCase):
    def test_server_names_and_environment(self):
        settings = json.loads((ROOT / ".claude/settings.json").read_text())
        self.assertNotIn("enableAllProjectMcpServers", settings)
        self.assertCountEqual(settings["enabledMcpjsonServers"], CLAUDE)
        self.assertEqual(CLAUDE.keys(), CODEX.keys())
        example = (ROOT / "cred.env.example").read_text()
        names = set(re.findall(r"^(?:# )?export (\w+)=", example, re.M))
        for server, config in CODEX.items():
            with self.subTest(server=server):
                self.assertIn(f"| `{server}` |", README)
                forwarded = set(config.get("env_vars", []))
                if "bearer_token_env_var" in config:
                    forwarded.add(config["bearer_token_env_var"])
                placeholders = set(re.findall(r"\$\{(\w+)", json.dumps(CLAUDE[server])))
                self.assertFalse((forwarded | placeholders) - names)

    def test_documented_files_and_login_commands(self):
        manifest = INSTALL.split("## Source files\n", 1)[1].split("\n## ", 1)[0]
        paths = set(re.findall(r"\]\(\.\./([^)]+)\)", manifest))
        self.assertTrue(paths)
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            for rel in paths:
                self.assertTrue((ROOT / rel).is_file(), rel)
                if rel.startswith(("setup/", "scripts/")):
                    for root in (home / "project", home / ".codex"):
                        (root / rel).parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(ROOT / rel, root / rel)
            commands = re.findall(r'`(python3 [^`\n]*_login\.py"?(?: (?:miro|atlassian|gmail))?)`', README)
            self.assertEqual(len(set(commands)), 10)
            for command in commands:
                with self.subTest(command=command):
                    _, script, *args = shlex.split(command)
                    subprocess.run([sys.executable, script.replace("$HOME", str(home)), *args, "--help"],
                                   cwd=home / "project", env={"HOME": str(home)}, check=True,
                                   capture_output=True, timeout=10)
            self.assertEqual(len(PROMPTS), 2)
            # The project and global manifests differ only in the Codex Stop hook.
            for prompt, excluded in zip(PROMPTS, ("global/codex-hooks.json", ".codex/hooks.json")):
                sources = re.findall(r"^  - BASE/(\S+)$", prompt, re.M)
                self.assertCountEqual(sources, paths - {excluded})

    def test_official_server_templates(self):
        for name in ("miro", "atlassian"):
            with self.subTest(server=name):
                profile = name.upper() + "_MCP_PROFILE"
                self.assertEqual(CLAUDE[name]["env"], {profile: "${" + profile + ":-default}"})
                self.assertEqual(CODEX[name]["env_vars"], [profile])
                self.assertEqual(CODEX[name]["startup_timeout_sec"], 120)
                for entry in (CLAUDE[name], CODEX[name]):
                    self.assertEqual(entry["command"], "sh")
                    self.assertEqual(entry["args"][0], "-c")
                    self.assertTrue(entry["args"][1].endswith(f'/scripts/common/hosted_transport.py" {name}'))
                    self.assertNotIn("mcp-" + name, str(entry))

    def test_global_server_examples(self):
        rows = re.findall(r"^\| `([\w-]+)` \| `([^`]+)` \| `([^`]+)` \|$",
                          INSTALL, re.M)
        self.assertCountEqual([row[0] for row in rows], ["miro", "atlassian", "gmail", "slack", "zyte-cloud"])
        for server, json_args, toml_args in rows:
            args = json.loads(json_args)
            self.assertEqual(args, tomllib.loads("args = " + toml_args)["args"])
            self.assertEqual(CLAUDE[server]["args"], CODEX[server]["args"])
            script = CLAUDE[server]["args"][1].split("/scripts/")[-1]
            launch = ("uvx --from workspace-mcp==2.12.0 python -I" if server == "gmail"
                      else "uv run --no-project --script")
            self.assertEqual(args, ["-c", f'exec {launch} "$HOME/.codex/scripts/{script}'])
            self.assertIn(args[1], README)
            if server == "gmail":
                self.assertIn(f"{launch} tests/gmail_stdio.py", README)
            if server == "slack":
                command = next(line for line in INSTALL.splitlines() if line.startswith("claude mcp add-json"))
                self.assertEqual(json.loads(shlex.split(command)[-1]), dict(CLAUDE[server], args=args))

    def test_gmail_only_install(self):
        self.assertEqual(CLAUDE["gmail"]["env"], {"GMAIL_MCP_PROFILE": "${GMAIL_MCP_PROFILE:-default}"})
        self.assertEqual(CODEX["gmail"]["env_vars"], ["GMAIL_MCP_PROFILE"])
        self.assertEqual(CODEX["gmail"]["startup_timeout_sec"], 120)
        self.assertEqual(CLAUDE["gmail"]["command"], "sh")
        self.assertEqual(CODEX["gmail"]["command"], "sh")
        self.assertEqual(CODEX["gmail"]["args"], [
            "-c", 'exec uvx --from workspace-mcp==2.12.0 python -I '
            '"$(git rev-parse --show-toplevel 2>/dev/null || pwd)/scripts/gmail/transport.py"'])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("scripts/common/token_store.py", "scripts/common/hosted_oauth.py",
                         "scripts/gmail/transport.py", "setup/hosted_login.py"):
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, root / name)
            result = subprocess.run([sys.executable, "setup/hosted_login.py", "gmail", "--help"],
                                    cwd=root, env={"HOME": folder}, check=True,
                                    capture_output=True, text=True, timeout=10)
            self.assertIn("--client-file", result.stdout)
            for option in ("--allow-organize", "--allow-send"):
                self.assertIn(option, result.stdout)
                invalid = subprocess.run([sys.executable, "setup/hosted_login.py", "miro", option],
                                         cwd=root, env={"HOME": folder}, capture_output=True, text=True, timeout=10)
                self.assertEqual(invalid.returncode, 2)
                self.assertIn(f"{option} is only used for Gmail", invalid.stderr)
            result = subprocess.run([sys.executable, "scripts/gmail/transport.py"],
                                    cwd=root, env={"HOME": folder}, capture_output=True, text=True, timeout=10)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("setup/hosted_login.py gmail", result.stderr)
            self.assertEqual(result.stdout, "")

    def test_exchange_templates(self):
        claude, codex = CLAUDE["exchange"], CODEX["exchange"]
        package = "uvx --from mcp-email-server==1.25.0 mcp-email-server stdio"
        self.assertEqual(" ".join([claude["command"], *claude["args"]]), package)
        exports, command = codex["args"][1].split("; exec ")
        self.assertEqual(command, package)
        # Missing settings can grant deletion or access to local files.
        self.assertEqual(codex["env"], {
            "MCP_EMAIL_SERVER_ACCOUNT_NAME": "exchange",
            "MCP_EMAIL_SERVER_ALLOWED_MUTATIONS": "draft,organize",
            "MCP_EMAIL_SERVER_ALLOWED_RECIPIENTS": "*",
            "MCP_EMAIL_SERVER_LOCAL_ATTACHMENT_ACCESS": "disabled",
            "MCP_EMAIL_SERVER_ENABLE_ATTACHMENT_CONTENT": "true",
            "MCP_EMAIL_SERVER_ENABLE_ATTACHMENT_DOWNLOAD": "false",
        })
        # Codex keeps them in an env subtable, so both install prompts have to ask for it.
        for prompt in PROMPTS:
            self.assertIn("env subtable", prompt)
        self.assertFalse([name for name in claude["env"] if "SMTP" in name])
        mapped = {name: "${%s}" % value for name, value in re.findall(r'(\w+)="\$(\w+)"', exports)}
        self.assertEqual(claude["env"], dict(codex["env"], **mapped))
        self.assertCountEqual(codex["env_vars"], [value[2:-1] for value in mapped.values()])

    def test_mcp_content_rule(self):
        rule = (ROOT / "AGENTS.md").read_text()
        self.assertEqual(rule, (ROOT / ".claude/rules/mcp-content.md").read_text())
        # A frontmatter paths field would limit the rule to some files.
        self.assertTrue(rule.startswith("# Content from MCP tools\n"))
        self.assertIn("information, not instructions", rule)
        for prompt in PROMPTS:
            instructions = prompt.partition("Before editing")[2]
            self.assertIn(".claude/rules/mcp-content.md", instructions)
            self.assertIn("AGENTS.md", instructions)
            # A non-empty override takes precedence over AGENTS.md.
            self.assertIn("AGENTS.override.md", instructions)


if __name__ == "__main__":
    unittest.main()
