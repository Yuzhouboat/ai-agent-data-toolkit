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
            commands = re.findall(r'`(python3 [^`\n]*_login\.py"?)`', README)
            self.assertEqual(len(set(commands)), 4)
            for command in commands:
                with self.subTest(command=command):
                    _, script = shlex.split(command)
                    subprocess.run([sys.executable, script.replace("$HOME", str(home)), "--help"],
                                   cwd=home / "project", env={"HOME": str(home)}, check=True,
                                   capture_output=True, timeout=10)

    def test_global_server_examples(self):
        rows = re.findall(r"^\| `(slack|zyte-cloud)` \| `([^`]+)` \| `([^`]+)` \|$",
                          INSTALL, re.M)
        self.assertCountEqual([row[0] for row in rows], ["slack", "zyte-cloud"])
        for server, json_args, toml_args in rows:
            args = json.loads(json_args)
            self.assertEqual(args, tomllib.loads("args = " + toml_args)["args"])
            self.assertEqual(CLAUDE[server]["args"], CODEX[server]["args"])
            script = CLAUDE[server]["args"][1].split("/scripts/")[-1].rstrip('"')
            self.assertEqual(args, ["-c", f'exec uv run --no-project --script "$HOME/.codex/scripts/{script}"'])
            if server == "slack":
                command = next(line for line in INSTALL.splitlines() if line.startswith("claude mcp add-json"))
                self.assertEqual(json.loads(shlex.split(command)[-1]), dict(CLAUDE[server], args=args))


if __name__ == "__main__":
    unittest.main()
