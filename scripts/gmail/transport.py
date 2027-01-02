"""Start Workspace MCP for one Gmail profile, with optional organizing and sending."""
import logging
import os
from pathlib import Path
import shlex
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
from hosted_oauth import (GMAIL_ORGANIZE_SCOPE, GMAIL_ORGANIZE_SEND_SCOPE, GMAIL_READ_SEND_SCOPE,
                          GMAIL_SCOPE, refresh)
from token_store import TokenStore

LOGIN = shlex.join(["python3", str(Path(__file__).resolve().parents[2] / "setup/hosted_login.py"), "gmail"])
# A single "send" level is cumulative and would include organize and drafts.
# Organizing needs gmail.modify, which already covers drafts.
PERMISSIONS = {GMAIL_SCOPE: "gmail:readonly", GMAIL_ORGANIZE_SCOPE: "gmail:readonly+organize+drafts",
               GMAIL_READ_SEND_SCOPE: "gmail:readonly+send",
               GMAIL_ORGANIZE_SEND_SCOPE: "gmail:readonly+organize+drafts+send"}


class GmailCredentials(TokenStore):
    """Implement workspace-mcp's credential store using the toolkit's locked grant."""

    def __init__(self):
        super().__init__("gmail")
        self.email = None
        self.scope = None
        with self._locked():
            grant, _ = self._read()
            self.email = grant["email"]
            self.scope = grant["scope"]

    def _validate(self, record):
        super()._validate(record)
        if record["scope"] not in PERMISSIONS:
            raise ValueError("Unsupported Gmail permissions")
        # A running agent must not silently change accounts or tools after --replace.
        if self.email and (record["email"] != self.email or record["scope"] != self.scope):
            raise ValueError("Gmail profile changed. Restart the MCP client.")

    def list_users(self):
        return [self.email]

    def get_credential(self, user_email):
        from fastmcp.exceptions import ToolError
        from google.oauth2.credentials import Credentials

        if user_email != self.email:
            raise ToolError("Requested account does not match the active Gmail profile.")
        try:
            token = self.access_token(refresh, margin=300)
        except Exception:
            options = "".join(f" --allow-{level}" for level in ("organize", "send")
                              if level in PERMISSIONS[self.scope])
            raise ToolError("Gmail authorization failed. Check the profile and restart the client. "
                            f"To renew, run {LOGIN} --replace{options}.") from None
        # The server asks again on each tool call. Only the toolkit handles refresh.
        return Credentials(token=token, scopes=self.scope.split())

    def store_credential(self, user_email, credentials):
        return False

    def delete_credential(self, user_email):
        return False


def main():
    try:
        store = GmailCredentials()
    except (OSError, RuntimeError, ValueError) as exc:
        raise SystemExit(f"Gmail profile unavailable ({type(exc).__name__}). "
                         f"Check GMAIL_MCP_PROFILE and run {LOGIN}.") from None

    # Workspace reads its environment at import time. Do not pick up another
    # Google account, service account key, remote backend or server configuration.
    for key in list(os.environ):
        if key.startswith(("GOOGLE_", "WORKSPACE_", "MCP_", "OTEL_")) or key in (
            "EXTERNAL_OAUTH21_PROVIDER", "TRUST_GATEWAY_IDENTITY", "PORT",
        ):
            del os.environ[key]
    os.umask(0o077)
    logging.basicConfig(level=logging.WARNING)  # Before upstream logs the account at import time.
    # The HTTP middleware warns on every stdio request without a bearer header.
    logging.getLogger("auth.auth_info_middleware").setLevel(logging.ERROR)
    with tempfile.TemporaryDirectory(prefix="toolkit-gmail-") as runtime:
        os.environ.update(
            USER_GOOGLE_EMAIL=store.email,
            PYTHON_DOTENV_DISABLED="1",
            WORKSPACE_MCP_BASE_URI="http://127.0.0.1",
            WORKSPACE_MCP_HOST="127.0.0.1",
            WORKSPACE_MCP_CREDENTIALS_DIR=runtime,
            WORKSPACE_MCP_LOG_DIR=runtime,
            WORKSPACE_MCP_LOG_LEVEL="WARNING",
            WORKSPACE_ATTACHMENT_DIR=str(Path(runtime) / "attachments"),
            WORKSPACE_MCP_DISABLE_LOCAL_FILES="true",
        )
        from auth.credential_store import set_credential_store
        from main import main as workspace_main

        set_credential_store(store)
        sys.argv[1:] = ["--transport", "stdio", "--single-user",
                        "--permissions", PERMISSIONS[store.scope], "--disabled-tools", "start_google_auth"]
        workspace_main()


if __name__ == "__main__":
    main()
