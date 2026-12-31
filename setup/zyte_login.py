"""Use an isolated Codex login once. Save the grant in the private OAuth directory."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
import subprocess
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "common"))
from token_store import TokenStore

URL = "https://mcp.zyte.com/v1/mcp"


def login(profile=None, replace=False):
    store = TokenStore("zyte", profile)
    store.check_destination(replace)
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
        grant = {key: entry[key] for key in ("client_id", "issuer", "refresh_token")}
        # Codex serializes its OAuth expiry as Unix milliseconds.
        if entry.get("access_token") and isinstance(entry.get("expires_at"), int):
            expiry = entry["expires_at"]
            grant.update(access_token=entry["access_token"],
                         expires_at=expiry // 1000 if expiry > 10**12 else expiry)
        store.save(grant, replace)
    print(f"Zyte authorization saved to {store.path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", help="Profile name (defaults to ZYTE_MCP_PROFILE or default)")
    parser.add_argument("--replace", action="store_true", help="Replace an existing authorization")
    args = parser.parse_args()
    try:
        login(args.profile, args.replace)
    except (FileExistsError, PermissionError) as exc:
        raise SystemExit(str(exc)) from None
    except (OSError, KeyError, ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Zyte login failed ({type(exc).__name__}). Check Codex and authorization.") from None
