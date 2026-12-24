"""Use an isolated Codex login once. Export the grant to a new private shell file."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

URL = "https://mcp.zyte.com/v1/mcp"


def login(output):
    if output.exists() or output.is_symlink():
        raise SystemExit("Choose a new output file. Existing credentials are never overwritten.")
    with tempfile.TemporaryDirectory(dir=Path.home(), prefix=".zyte-login-") as tmp:
        root = Path(tmp)
        (root / "config.toml").write_text(
            'mcp_oauth_credentials_store = "file"\n'
            f'[mcp_servers.zyte-transfer]\nurl = "{URL}"\n'
        )
        subprocess.run(["codex", "mcp", "login", "zyte-transfer",
                        "--scopes", "zapi:read,offline_access"],
                       cwd=root, env=dict(os.environ, CODEX_HOME=tmp), check=True)
        records = json.loads((root / ".credentials.json").read_text())
        entry, = records.values()
        if (entry["server_name"] != "zyte-transfer" or entry["server_url"] != URL
                or not re.fullmatch(r"https://auth\.app\.zyte\.com/v1/apps/agentic/[\w-]+/[\w-]+",
                                    entry["issuer"])):
            raise SystemExit("Unexpected OAuth issuer or server.")
        lines = []
        for field in ("client_id", "issuer", "refresh_token"):
            value = entry.get(field)
            if not value or not value.isprintable():
                raise SystemExit(f"Missing or invalid {field}.")
            lines.append(f"export ZYTE_MCP_{field.upper()}={shlex.quote(value)}\n")
        # Override any access token from an earlier grant in the parent shell.
        lines.append("unset ZYTE_MCP_ACCESS_TOKEN ZYTE_MCP_EXPIRES_AT\n")
        with output.open("x") as dest:
            os.fchmod(dest.fileno(), 0o600)
            dest.writelines(lines)
    print("Saved private environment file. Source it before starting Codex.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    login(parser.parse_args().output)
